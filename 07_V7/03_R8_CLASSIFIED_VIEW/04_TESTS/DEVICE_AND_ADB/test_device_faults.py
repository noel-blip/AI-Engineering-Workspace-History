from __future__ import annotations

import os
import struct
import tempfile
import unittest
import zlib
from pathlib import Path
from unittest.mock import patch

from helpers import make_apk, make_contract
from workspace.device_verify import (
    ADBResult,
    ConnectedDevice,
    DeviceVerifier,
    FakeADBTransport,
    find_adb,
    parse_adb_devices_output,
    select_device,
)
from workspace.io_utils import sha256_file
from workspace.models import ArtifactSpec, DeviceStep


def response(args, stdout="", stderr="", returncode=0):
    return ADBResult(list(args), returncode, stdout, stderr)


def png_chunk(kind: bytes, data: bytes) -> bytes:
    crc = zlib.crc32(kind)
    crc = zlib.crc32(data, crc) & 0xFFFFFFFF
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", crc)


def valid_png() -> bytes:
    signature = b"\x89PNG\r\n\x1a\n"
    ihdr = struct.pack(">IIBBBBB", 1, 1, 8, 6, 0, 0, 0)
    raw = b"\x00\x00\x00\x00\xff"
    return signature + png_chunk(b"IHDR", ihdr) + png_chunk(b"IDAT", zlib.compress(raw)) + png_chunk(b"IEND", b"")


def base_fixture(root: Path, steps: list[DeviceStep], *, logcat: str = "", locked: bool = False):
    apk = root / "app.apk"
    make_apk(apk)
    contract = make_contract(
        root,
        artifacts=[ArtifactSpec("app.apk", package_name="pkg", require_apk_metadata=True)],
        require_device=True,
        device_steps=steps,
    )
    responses = {}

    def add(args, stdout="", stderr="", code=0):
        responses[tuple(args)] = response(args, stdout, stderr, code)

    add(["get-state"], "device\n")
    add(["get-serialno"], "serial\n")
    setting_values = {
        ("global", "stay_on_while_plugged_in"): ("0", "3", "0"),
        ("system", "screen_off_timeout"): ("60000", "86400000", "60000"),
        ("system", "screen_brightness"): ("128", "128"),
        ("system", "screen_brightness_mode"): ("1", "1"),
        ("system", "accelerometer_rotation"): ("1", "1"),
        ("system", "user_rotation"): ("0", "0"),
    }
    for (namespace, key), values in setting_values.items():
        command = ["shell", "settings", "get", namespace, key]
        responses[tuple(command)] = [response(command, value + "\n") for value in values]

    add(["shell", "dumpsys", "window", "policy"], f"showing={'true' if locked else 'false'}\n")
    add(["shell", "settings", "put", "global", "stay_on_while_plugged_in", "3"])
    add(["shell", "settings", "put", "system", "screen_off_timeout", "86400000"])
    add(["shell", "input", "keyevent", "KEYCODE_WAKEUP"])
    add(["shell", "dumpsys", "power"], "mWakefulness=Awake\n")
    add(["logcat", "-c"])
    add(["install", "-r", "-g", str(apk)], "Success\n")
    add(["shell", "dumpsys", "package", "pkg"], "Package [pkg]\n")
    pm_path = ["shell", "pm", "path", "pkg"]
    responses[tuple(pm_path)] = [
        response(pm_path, ""),
        response(pm_path, "package:/data/app/pkg/base.apk\n"),
    ]
    add(["shell", "sha256sum", "/data/app/pkg/base.apk"], sha256_file(apk) + "  /data/app/pkg/base.apk\n")
    add(["shell", "monkey", "-p", "pkg", "-c", "android.intent.category.LAUNCHER", "1"], "Events injected: 1\n")
    add(["logcat", "-d", "-v", "threadtime"], logcat)
    add(["shell", "pidof", "pkg"], "1234\n")
    add(["shell", "settings", "put", "global", "stay_on_while_plugged_in", "0"])
    add(["shell", "settings", "put", "system", "screen_off_timeout", "60000"])
    add(["shell", "settings", "put", "system", "screen_brightness", "128"])
    add(["shell", "settings", "put", "system", "screen_brightness_mode", "1"])
    add(["shell", "settings", "put", "system", "accelerometer_rotation", "1"])
    add(["shell", "settings", "put", "system", "user_rotation", "0"])
    return apk, contract, responses, {}


class DeviceDiscoveryTests(unittest.TestCase):
    def test_parse_all_adb_states(self):
        devices = parse_adb_devices_output(
            "List of devices attached\n"
            "good\tdevice product:x model:y\n"
            "off\toffline transport_id:2\n"
            "unauth\tunauthorized usb:1\n"
            "denied\tno permissions (user in plugdev group)\n"
        )
        self.assertEqual([(d.serial, d.state) for d in devices], [
            ("good", "device"), ("off", "offline"), ("unauth", "unauthorized"), ("denied", "no permissions")
        ])

    def test_expected_authorized_device_selected(self):
        result = select_device([ConnectedDevice("wanted", "device")], "wanted")
        self.assertTrue(result.ready)
        self.assertEqual(result.serial, "wanted")

    def test_expected_unauthorized_device_blocks_with_state(self):
        result = select_device([ConnectedDevice("wanted", "unauthorized")], "wanted")
        self.assertFalse(result.ready)
        self.assertIn("unauthorized", result.reason)

    def test_wrong_serial_blocks_even_when_other_device_ready(self):
        result = select_device([ConnectedDevice("other", "device")], "wanted")
        self.assertFalse(result.ready)
        self.assertIn("not connected", result.reason)

    def test_multiple_authorized_devices_block_without_sealed_serial(self):
        result = select_device([ConnectedDevice("one", "device"), ConnectedDevice("two", "device")])
        self.assertFalse(result.ready)
        self.assertIn("Multiple", result.reason)

    def test_disconnect_then_reconnect_selection(self):
        first = select_device([ConnectedDevice("serial", "offline")], "serial")
        second = select_device([ConnectedDevice("serial", "device")], "serial")
        self.assertFalse(first.ready)
        self.assertTrue(second.ready)

    def test_find_adb_uses_windows_localappdata_sdk(self):
        with tempfile.TemporaryDirectory() as temp:
            local_app_data = Path(temp) / "LocalAppData"
            adb = local_app_data / "Android" / "Sdk" / "platform-tools" / "adb.exe"
            adb.parent.mkdir(parents=True)
            adb.write_bytes(b"fake-adb")
            with patch("workspace.device_verify.shutil.which", return_value=None), patch.dict(os.environ, {"LOCALAPPDATA": str(local_app_data)}, clear=True):
                self.assertEqual(find_adb(), adb.resolve())


    def test_find_adb_missing_blocks(self):
        with tempfile.TemporaryDirectory() as temp, patch("workspace.device_verify.shutil.which", return_value=None), patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(Exception, "ADB was not found"):
                find_adb(temp)


class DeviceFaultTests(unittest.TestCase):
    def verify(self, root: Path, apk: Path, contract, responses, byte_responses=None, **kwargs):
        transport = FakeADBTransport(responses, byte_responses)
        result = DeviceVerifier(transport, "serial", root / "logs", **kwargs).verify(apk, contract)
        return result, transport


    def test_required_command_reconnects_exact_device_once_then_retries(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            command = ("shell", "echo", "ok")
            responses = {
                command: [
                    response(command, "", "error: device offline", 1),
                    response(command, "ok\n"),
                ],
                ("get-state",): response(["get-state"], "device\n"),
                ("get-serialno",): response(["get-serialno"], "serial\n"),
            }
            transport = FakeADBTransport(responses)
            verifier = DeviceVerifier(
                transport,
                "serial",
                root / "logs",
                reconnect_timeout_seconds=1,
                sleep_fn=lambda _seconds: None,
            )
            result = verifier._run_required(list(command), "Reconnect fixture")
            self.assertTrue(result.success)
            self.assertEqual(result.stdout.strip(), "ok")
            self.assertEqual(transport.calls, [
                command,
                ("get-state",),
                ("get-serialno",),
                command,
            ])

    def test_serial_quoted_device_not_found_reconnects_exact_device_once_then_retries(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            command = ("shell", "echo", "ok")
            responses = {
                command: [
                    response(command, "", "adb.exe: device 'serial' not found", 1),
                    response(command, "ok\n"),
                ],
                ("get-state",): response(["get-state"], "device\n"),
                ("get-serialno",): response(["get-serialno"], "serial\n"),
            }
            transport = FakeADBTransport(responses)
            verifier = DeviceVerifier(
                transport,
                "serial",
                root / "logs",
                reconnect_timeout_seconds=1,
                sleep_fn=lambda _seconds: None,
            )
            result = verifier._run_required(list(command), "Quoted serial reconnect fixture")
            self.assertTrue(result.success)
            self.assertEqual(result.stdout.strip(), "ok")
            self.assertEqual(transport.calls, [
                command,
                ("get-state",),
                ("get-serialno",),
                command,
            ])

    def test_exact_preinstalled_apk_skips_reinstall_and_preserves_verified_identity(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            apk, contract, responses, binary = base_fixture(root, [DeviceStep("wait", {"seconds": 0})])
            responses[("shell", "pm", "path", "pkg")] = response([], "package:/data/app/pkg/base.apk\n")
            result, transport = self.verify(root, apk, contract, responses, binary)
            self.assertTrue(result.success, result.failures)
            self.assertEqual(result.installed_artifact_sha256, sha256_file(apk))
            self.assertNotIn(("install", "-r", "-g", str(apk)), transport.calls)
            receipt = root / "logs" / "installed-artifact.json"
            self.assertTrue(receipt.is_file())
            self.assertIn('"install_action": "SKIPPED_EXACT_MATCH"', receipt.read_text(encoding="utf-8"))

    def test_streamed_install_transport_loss_probes_reconnect_and_retries_once(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            apk, contract, responses, binary = base_fixture(root, [DeviceStep("wait", {"seconds": 0})])
            install_command = ("install", "-r", "-g", str(apk))
            responses[("shell", "pm", "path", "pkg")] = [
                response([], ""),
                response([], "package:/data/app/pkg/base.apk\n"),
            ]
            responses[install_command] = [
                response(install_command, "Performing Streamed Install\n", "", 1),
                response(install_command, "Success\n"),
            ]
            responses[("get-state",)] = [
                response([], "device\n"),
                response([], "", "adb.exe: device 'serial' not found", 1),
                response([], "device\n"),
            ]
            responses[("get-serialno",)] = [
                response([], "serial\n"),
                response([], "serial\n"),
            ]
            result, transport = self.verify(
                root,
                apk,
                contract,
                responses,
                binary,
                reconnect_timeout_seconds=1,
                sleep_fn=lambda _seconds: None,
            )
            self.assertTrue(result.success, result.failures)
            self.assertEqual(transport.calls.count(install_command), 2)

    def test_power_heartbeat_receipts_are_in_device_evidence_paths(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            apk, contract, responses, binary = base_fixture(
                root,
                [DeviceStep("wait", {"seconds": 0})],
            )
            result, _ = self.verify(root, apk, contract, responses, binary)
            self.assertTrue(result.success, result.failures)
            heartbeats = [
                Path(path)
                for path in result.evidence_paths
                if Path(path).name.startswith("power-heartbeat-")
            ]
            self.assertGreaterEqual(len(heartbeats), 3)
            self.assertTrue(all(path.is_file() for path in heartbeats))

    def test_wrong_transport_serial_blocks_before_settings(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            apk, contract, responses, binary = base_fixture(root, [DeviceStep("wait", {"seconds": 0})])
            responses[("get-serialno",)] = response(["get-serialno"], "other\n")
            result, transport = self.verify(root, apk, contract, responses, binary)
            self.assertFalse(result.success)
            self.assertFalse(result.device_identity_verified)
            self.assertNotIn(("shell", "settings", "get", "global", "stay_on_while_plugged_in"), transport.calls)
            self.assertTrue((root / "logs" / "device-verification.json").is_file())

    def test_offline_state_blocks_before_settings(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            apk, contract, responses, binary = base_fixture(root, [DeviceStep("wait", {"seconds": 0})])
            responses[("get-state",)] = response(["get-state"], "offline\n")
            result, transport = self.verify(root, apk, contract, responses, binary)
            self.assertFalse(result.success)
            self.assertIn("offline", result.failures[0])
            self.assertEqual(transport.calls, [("get-state",)])

    def test_locked_phone_blocks_without_install_and_restores(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            apk, contract, responses, binary = base_fixture(root, [DeviceStep("wait", {"seconds": 0})], locked=True)
            responses[("shell", "settings", "get", "global", "stay_on_while_plugged_in")] = [
                response([], "0\n"), response([], "0\n")
            ]
            responses[("shell", "settings", "get", "system", "screen_off_timeout")] = [
                response([], "60000\n"), response([], "60000\n")
            ]
            result, transport = self.verify(root, apk, contract, responses, binary)
            self.assertFalse(result.success)
            self.assertTrue(result.settings_restored)
            self.assertNotIn(("install", "-r", "-g", str(apk)), transport.calls)

    def test_partial_prepare_failure_restores_both_settings(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            apk, contract, responses, binary = base_fixture(root, [DeviceStep("wait", {"seconds": 0})])
            responses[("shell", "settings", "put", "system", "screen_off_timeout", "86400000")] = response([], "", "denied", 1)
            responses[("shell", "settings", "get", "system", "screen_off_timeout")] = [
                response([], "60000\n"), response([], "60000\n")
            ]
            result, transport = self.verify(root, apk, contract, responses, binary)
            self.assertFalse(result.success)
            self.assertTrue(result.settings_restored)
            self.assertIn(("shell", "settings", "put", "global", "stay_on_while_plugged_in", "0"), transport.calls)
            self.assertIn(("shell", "settings", "put", "system", "screen_off_timeout", "60000"), transport.calls)

    def test_restore_attempts_second_setting_when_first_restore_fails(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            apk, contract, responses, binary = base_fixture(root, [DeviceStep("wait", {"seconds": 0})])
            responses[("shell", "settings", "put", "global", "stay_on_while_plugged_in", "0")] = response([], "", "denied", 1)
            result, transport = self.verify(root, apk, contract, responses, binary)
            self.assertFalse(result.success)
            self.assertFalse(result.settings_restored)
            self.assertIn(("shell", "settings", "put", "system", "screen_off_timeout", "60000"), transport.calls)

    def test_verification_and_restore_failures_are_both_recorded(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            apk, contract, responses, binary = base_fixture(root, [DeviceStep("wait", {"seconds": 0})])
            responses[("install", "-r", "-g", str(apk))] = response([], "", "install failed", 1)
            responses[("shell", "settings", "put", "global", "stay_on_while_plugged_in", "0")] = response([], "", "restore denied", 1)
            result, _ = self.verify(root, apk, contract, responses, binary)
            self.assertFalse(result.success)
            self.assertTrue(any("Install exact verified APK" in failure for failure in result.failures))
            self.assertTrue(any("restoration failed" in failure for failure in result.failures))

    def test_install_text_containing_success_inside_failure_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            apk, contract, responses, binary = base_fixture(root, [DeviceStep("wait", {"seconds": 0})])
            responses[("install", "-r", "-g", str(apk))] = response([], "Failure [not Success]\n")
            result, _ = self.verify(root, apk, contract, responses, binary)
            self.assertFalse(result.success)
            self.assertTrue(any("exact Success" in failure for failure in result.failures))

    def test_package_dump_requires_exact_package_header(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            apk, contract, responses, binary = base_fixture(root, [DeviceStep("wait", {"seconds": 0})])
            responses[("shell", "dumpsys", "package", "pkg")] = response([], "Package [pkg.other]\nnotes=pkg\n")
            result, _ = self.verify(root, apk, contract, responses, binary)
            self.assertFalse(result.success)
            self.assertTrue(any("exact package" in failure for failure in result.failures))

    def test_installed_apk_hash_mismatch_blocks_stale_package(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            apk, contract, responses, binary = base_fixture(root, [DeviceStep("wait", {"seconds": 0})])
            responses[("shell", "sha256sum", "/data/app/pkg/base.apk")] = response([], "0" * 64 + "  /data/app/pkg/base.apk\n")
            result, _ = self.verify(root, apk, contract, responses, binary)
            self.assertFalse(result.success)
            self.assertTrue(any("Installed APK hash mismatch" in failure for failure in result.failures))

    def test_installed_apk_hash_falls_back_to_exact_bytes(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            apk, contract, responses, binary = base_fixture(root, [DeviceStep("wait", {"seconds": 0})])
            responses[("shell", "sha256sum", "/data/app/pkg/base.apk")] = response([], "", "not found", 127)
            binary[("exec-out", "cat", "/data/app/pkg/base.apk")] = apk.read_bytes()
            result, _ = self.verify(root, apk, contract, responses, binary)
            self.assertTrue(result.success, result.failures)
            self.assertEqual(result.installed_artifact_sha256, sha256_file(apk))

    def test_missing_installed_package_path_blocks(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            apk, contract, responses, binary = base_fixture(root, [DeviceStep("wait", {"seconds": 0})])
            responses[("shell", "pm", "path", "pkg")] = response([], "")
            result, _ = self.verify(root, apk, contract, responses, binary)
            self.assertFalse(result.success)
            self.assertTrue(any("path is missing" in failure for failure in result.failures))

    def test_activity_launch_error_blocks(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            step = DeviceStep("launch_activity", {"component": "pkg/.Main"})
            apk, contract, responses, binary = base_fixture(root, [step])
            responses[("shell", "am", "start", "-W", "-n", "pkg/.Main")] = response([], "Error: Activity class does not exist\n")
            result, _ = self.verify(root, apk, contract, responses, binary)
            self.assertFalse(result.success)
            self.assertTrue(any("launch reported failure" in failure for failure in result.failures))

    def test_empty_sealed_activity_component_blocks(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            apk, contract, responses, binary = base_fixture(root, [DeviceStep("launch_activity", {"component": ""})])
            result, _ = self.verify(root, apk, contract, responses, binary)
            self.assertFalse(result.success)
            self.assertTrue(any("component" in failure.casefold() for failure in result.failures))

    def test_monkey_launch_without_event_blocks(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            apk, contract, responses, binary = base_fixture(root, [DeviceStep("wait", {"seconds": 0})])
            responses[("shell", "monkey", "-p", "pkg", "-c", "android.intent.category.LAUNCHER", "1")] = response([], "Events injected: 0\n")
            result, _ = self.verify(root, apk, contract, responses, binary)
            self.assertFalse(result.success)

    def test_fatal_exception_overrides_process_alive(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            apk, contract, responses, binary = base_fixture(root, [DeviceStep("wait", {"seconds": 0})], logcat="FATAL EXCEPTION: main\nProcess: pkg, PID: 1\n")
            result, _ = self.verify(root, apk, contract, responses, binary)
            self.assertFalse(result.success)
            self.assertTrue(any("Machine failure override" in failure for failure in result.failures))

    def test_anr_overrides_process_alive(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            apk, contract, responses, binary = base_fixture(root, [DeviceStep("wait", {"seconds": 0})], logcat="ANR in pkg\nReason: Input dispatching timed out\n")
            result, _ = self.verify(root, apk, contract, responses, binary)
            self.assertFalse(result.success)

    def test_native_tombstone_overrides_process_alive(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            logcat = "Fatal signal 11 (SIGSEGV)\npid: 1234, tid: 1234, name: main  >>> pkg <<<\n"
            apk, contract, responses, binary = base_fixture(root, [DeviceStep("wait", {"seconds": 0})], logcat=logcat)
            result, _ = self.verify(root, apk, contract, responses, binary)
            self.assertFalse(result.success)

    def test_process_death_after_step_blocks(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            apk, contract, responses, binary = base_fixture(root, [DeviceStep("wait", {"seconds": 0})])
            responses[("shell", "pidof", "pkg")] = [response([], "1234\n"), response([], "", "", 1)]
            result, _ = self.verify(root, apk, contract, responses, binary)
            self.assertFalse(result.success)
            self.assertTrue(any("not alive after step-001" in failure for failure in result.failures))

    def test_valid_ui_xml_is_saved_and_hashed(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            apk, contract, responses, binary = base_fixture(root, [DeviceStep("assert_text", {"text": "Play"})])
            xml = '<hierarchy><node text="Play" resource-id="pkg:id/play" bounds="[0,0][10,10]" /></hierarchy>'
            responses[("shell", "uiautomator", "dump", "/sdcard/window.xml")] = response([], "UI hierchary dumped\n")
            responses[("shell", "cat", "/sdcard/window.xml")] = response([], xml)
            result, _ = self.verify(root, apk, contract, responses, binary)
            self.assertTrue(result.success, result.failures)
            self.assertTrue(Path(result.checks[0]["evidence_paths"][0]).is_file())
            self.assertEqual(len(result.checks[0]["evidence_sha256"]), 64)

    def test_invalid_ui_xml_blocks(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            apk, contract, responses, binary = base_fixture(root, [DeviceStep("assert_text", {"text": "Play"})])
            responses[("shell", "uiautomator", "dump", "/sdcard/window.xml")] = response([], "ok")
            responses[("shell", "cat", "/sdcard/window.xml")] = response([], "<hierarchy><node>")
            result, _ = self.verify(root, apk, contract, responses, binary)
            self.assertFalse(result.success)
            self.assertTrue(any("invalid XML" in failure for failure in result.failures))

    def test_binary_ui_xml_blocks(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            apk, contract, responses, binary = base_fixture(root, [DeviceStep("assert_text", {"text": "Play"})])
            responses[("shell", "uiautomator", "dump", "/sdcard/window.xml")] = response([], "ok")
            responses[("shell", "cat", "/sdcard/window.xml")] = response([], "<hierarchy>\x00</hierarchy>")
            result, _ = self.verify(root, apk, contract, responses, binary)
            self.assertFalse(result.success)
            self.assertTrue(any("binary or corrupt XML" in failure for failure in result.failures))

    def test_valid_screenshot_is_saved_and_hashed(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            apk, contract, responses, binary = base_fixture(root, [DeviceStep("screenshot", {})])
            binary[("exec-out", "screencap", "-p")] = valid_png()
            result, _ = self.verify(root, apk, contract, responses, binary)
            self.assertTrue(result.success, result.failures)
            self.assertIn("1x1", result.checks[0]["note"])

    def test_screenshot_bad_crc_blocks(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            apk, contract, responses, binary = base_fixture(root, [DeviceStep("screenshot", {})])
            data = bytearray(valid_png())
            data[-1] ^= 0xFF
            binary[("exec-out", "screencap", "-p")] = bytes(data)
            result, _ = self.verify(root, apk, contract, responses, binary)
            self.assertFalse(result.success)
            self.assertTrue(any("CRC" in failure for failure in result.failures))

    def test_screenshot_trailing_data_blocks(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            apk, contract, responses, binary = base_fixture(root, [DeviceStep("screenshot", {})])
            binary[("exec-out", "screencap", "-p")] = valid_png() + b"junk"
            result, _ = self.verify(root, apk, contract, responses, binary)
            self.assertFalse(result.success)

    def test_media_session_evidence_is_preserved(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            apk, contract, responses, binary = base_fixture(root, [DeviceStep("assert_media_session", {"contains": "pkg"})])
            responses[("shell", "dumpsys", "media_session")] = response([], "session package=pkg state=playing\n")
            result, _ = self.verify(root, apk, contract, responses, binary)
            self.assertTrue(result.success, result.failures)
            self.assertTrue(Path(result.checks[0]["evidence_paths"][0]).is_file())

    def test_manual_pass_is_durable_evidence(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            apk, contract, responses, binary = base_fixture(root, [DeviceStep("manual_observation", {"prompt": "Audio correct?"})])
            answers = iter(["PASS", "Playback and lyrics are synchronized"])
            result, _ = self.verify(root, apk, contract, responses, binary, interactive=True, input_fn=lambda _: next(answers))
            self.assertTrue(result.success, result.failures)
            self.assertTrue(Path(result.checks[0]["evidence_paths"][0]).is_file())

    def test_manual_fail_blocks_and_preserves_note(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            apk, contract, responses, binary = base_fixture(root, [DeviceStep("manual_observation", {"prompt": "Audio correct?"})])
            answers = iter(["FAIL", "Artwork missing"])
            result, _ = self.verify(root, apk, contract, responses, binary, interactive=True, input_fn=lambda _: next(answers))
            self.assertFalse(result.success)
            note_paths = list((root / "logs").glob("manual-observation-*.json"))
            self.assertEqual(len(note_paths), 1)
            self.assertIn("Artwork missing", note_paths[0].read_text())

    def test_restore_readback_mismatch_blocks(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            apk, contract, responses, binary = base_fixture(root, [DeviceStep("wait", {"seconds": 0})])
            responses[("shell", "settings", "get", "global", "stay_on_while_plugged_in")] = [
                response([], "0\n"), response([], "3\n"), response([], "7\n")
            ]
            result, _ = self.verify(root, apk, contract, responses, binary)
            self.assertFalse(result.success)
            self.assertFalse(result.settings_restored)
            self.assertTrue(any("verification mismatch" in failure for failure in result.failures))

    def test_missing_settings_are_restored_by_delete(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            apk, contract, responses, binary = base_fixture(root, [DeviceStep("wait", {"seconds": 0})])
            responses[("shell", "settings", "get", "global", "stay_on_while_plugged_in")] = [
                response([], "null\n"), response([], "3\n"), response([], "null\n")
            ]
            responses[("shell", "settings", "delete", "global", "stay_on_while_plugged_in")] = response([], "Deleted 1 rows\n")
            result, transport = self.verify(root, apk, contract, responses, binary)
            self.assertTrue(result.success, result.failures)
            self.assertIn(("shell", "settings", "delete", "global", "stay_on_while_plugged_in"), transport.calls)

    def test_disconnect_mid_verification_creates_failure_receipt(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            apk, contract, responses, binary = base_fixture(root, [DeviceStep("wait", {"seconds": 0})])
            responses[("logcat", "-d", "-v", "threadtime")] = response([], "", "device offline", 1)
            result, _ = self.verify(root, apk, contract, responses, binary)
            self.assertFalse(result.success)
            self.assertTrue((root / "logs" / "device-verification.json").is_file())
            self.assertTrue(any("device offline" in failure for failure in result.failures))

    def test_artifact_change_during_device_verification_blocks(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            apk, contract, responses, binary = base_fixture(root, [DeviceStep("wait", {"seconds": 0})])

            class MutatingTransport(FakeADBTransport):
                def run(self, args, *, timeout=60):
                    result = super().run(args, timeout=timeout)
                    if tuple(args) == ("install", "-r", "-g", str(apk)):
                        apk.write_bytes(apk.read_bytes() + b"changed")
                    return result

            transport = MutatingTransport(responses, binary)
            result = DeviceVerifier(transport, "serial", root / "logs").verify(apk, contract)
            self.assertFalse(result.success)
            self.assertFalse(result.artifact_stable)
            self.assertTrue(any("changed during device verification" in failure for failure in result.failures))


if __name__ == "__main__":
    unittest.main()
