from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from workspace.build_verify import ApkMetadata, BuildVerifier, gradle_argv
from workspace.device_verify import ADBResult, DeviceVerifier, FakeADBTransport
from workspace.errors import ContractError, VerificationError
from workspace.models import ArtifactSpec, DeviceStep

from helpers import make_apk, make_contract, make_zip, write_python_build_wrapper
from workspace.io_utils import sha256_file


def response(args, stdout="", stderr="", returncode=0):
    return ADBResult(list(args), returncode, stdout, stderr)


class BuildVerifierTests(unittest.TestCase):
    def _script(self, root: Path, python_source: str) -> Path:
        return write_python_build_wrapper(root, python_source)

    def test_gradle_task_injection_rejected(self):
        with self.assertRaises(ContractError):
            gradle_argv(Path("gradlew"), ["assemble;rm"])

    def test_windows_batch_wrapper_uses_cmd_call_tokens(self):
        with patch("workspace.build_verify.os.name", "nt"):
            argv = gradle_argv(Path("gradlew.bat"), ["assembleArm64FossDebug"])
        self.assertEqual(argv[:5], ["cmd.exe", "/d", "/s", "/c", "call"])
        self.assertEqual(argv[5], "gradlew.bat")
        self.assertEqual(
            argv[6:],
            ["assembleArm64FossDebug", "--no-daemon", "--stacktrace"],
        )

    def test_build_failure_blocks(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            self._script(root, "raise SystemExit(7)")
            contract = make_contract(root, artifacts=[])
            result = BuildVerifier().run(root, contract, root / "logs")
            self.assertFalse(result.success)
            self.assertIn("Build failed", result.failures[0])

    def test_missing_artifact_stays_missing_and_blocks(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            self._script(root, "print('built')")
            contract = make_contract(root, artifacts=[ArtifactSpec("artifact.zip")])
            result = BuildVerifier().run(root, contract, root / "logs")
            self.assertFalse(result.success)
            self.assertFalse((root / "artifact.zip").exists())

    def test_valid_archive_passes(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            self._script(root, "import zipfile; z=zipfile.ZipFile('artifact.zip','w'); z.writestr('x','ok'); z.close()")
            contract = make_contract(root, artifacts=[ArtifactSpec("artifact.zip")])
            result = BuildVerifier().run(root, contract, root / "logs")
            self.assertTrue(result.success, result.failures)
            self.assertEqual(len(result.artifacts), 1)

    def test_apk_metadata_unavailable_blocks(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            self._script(root, "import zipfile; z=zipfile.ZipFile('app.apk','w'); z.writestr('AndroidManifest.xml','x'); z.close()")
            contract = make_contract(root, artifacts=[ArtifactSpec("app.apk", package_name="p", require_apk_metadata=True)])
            verifier = BuildVerifier(android_sdk=str(root / "missing-sdk"))
            verifier.metadata_reader._find_apkanalyzer = lambda: None
            verifier.metadata_reader._find_aapt = lambda: None
            result = verifier.run(root, contract, root / "logs")
            self.assertFalse(result.success)
            self.assertTrue(any("metadata reader" in item for item in result.failures))

    def test_wrong_package_blocks(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            self._script(root, "import zipfile; z=zipfile.ZipFile('app.apk','w'); z.writestr('AndroidManifest.xml','x'); z.close()")
            contract = make_contract(root, artifacts=[ArtifactSpec("app.apk", package_name="expected", require_apk_metadata=True)])
            verifier = BuildVerifier()
            verifier.metadata_reader.read = lambda *args: ApkMetadata("actual", "1", "1", "fixture")
            result = verifier.run(root, contract, root / "logs")
            self.assertFalse(result.success)
            self.assertTrue(any("package mismatch" in item for item in result.failures))


class DeviceVerifierTests(unittest.TestCase):
    def _base(self, root: Path, steps: list[DeviceStep], logcat: str = ""):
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
        add(["shell", "dumpsys", "window", "policy"], "showing=false\n")
        add(["shell", "settings", "put", "global", "stay_on_while_plugged_in", "3"])
        add(["shell", "settings", "put", "system", "screen_off_timeout", "86400000"])
        add(["shell", "input", "keyevent", "KEYCODE_WAKEUP"])
        add(["shell", "dumpsys", "power"], "mWakefulness=Awake\n")
        add(["logcat", "-c"])
        add(["install", "-r", "-g", str(apk)], "Success\n")
        add(["shell", "dumpsys", "package", "pkg"], "Package [pkg]\n")
        add(["shell", "pm", "path", "pkg"], "package:/data/app/pkg/base.apk\n")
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
        return apk, contract, responses

    def test_success_restores_exact_settings(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            steps = [DeviceStep("wait", {"seconds": 0})]
            apk, contract, responses = self._base(root, steps)
            transport = FakeADBTransport(responses)
            result = DeviceVerifier(transport, "serial", root / "logs").verify(apk, contract)
            self.assertTrue(result.success, result.failures)
            self.assertTrue(result.settings_restored)
            self.assertIn(("shell", "settings", "put", "global", "stay_on_while_plugged_in", "0"), transport.calls)

    def test_crash_overrides_step_pass(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            steps = [DeviceStep("wait", {"seconds": 0})]
            apk, contract, responses = self._base(root, steps, "FATAL EXCEPTION: main\nProcess: pkg\n")
            transport = FakeADBTransport(responses)
            result = DeviceVerifier(transport, "serial", root / "logs").verify(apk, contract)
            self.assertFalse(result.success)
            self.assertTrue(result.settings_restored)

    def test_manual_observation_noninteractive_executes_no_adb(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            apk, contract, responses = self._base(root, [DeviceStep("manual_observation", {"prompt": "listen"})])
            transport = FakeADBTransport(responses)
            with self.assertRaises(VerificationError):
                DeviceVerifier(transport, "serial", root / "logs", interactive=False).verify(apk, contract)
            self.assertEqual(transport.calls, [])

    def test_failure_still_restores_settings(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            apk, contract, responses = self._base(root, [DeviceStep("assert_activity", {"contains": "pkg"})])
            responses[("shell", "dumpsys", "window", "windows")] = response(["shell", "dumpsys", "window", "windows"], "other")
            transport = FakeADBTransport(responses)
            result = DeviceVerifier(transport, "serial", root / "logs").verify(apk, contract)
            self.assertFalse(result.success)
            self.assertTrue(result.settings_restored)


    def test_installed_version_mismatch_blocks(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            apk, contract, responses = self._base(root, [DeviceStep("wait", {"seconds": 0})])
            contract.artifacts = [ArtifactSpec("app.apk", package_name="pkg", version_name="2.0", version_code="2", require_apk_metadata=True)]
            responses[("shell", "dumpsys", "package", "pkg")] = response(
                ["shell", "dumpsys", "package", "pkg"], "Package [pkg]\nversionName=1.0\nversionCode=1 minSdk=26\n"
            )
            result = DeviceVerifier(FakeADBTransport(responses), "serial", root / "logs").verify(apk, contract)
            self.assertFalse(result.success)
            self.assertTrue(any("versionName mismatch" in item for item in result.failures))

    def test_process_death_after_launch_blocks(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            apk, contract, responses = self._base(root, [DeviceStep("wait", {"seconds": 0})])
            responses[("shell", "pidof", "pkg")] = response(["shell", "pidof", "pkg"], "", "", 1)
            result = DeviceVerifier(FakeADBTransport(responses), "serial", root / "logs").verify(apk, contract)
            self.assertFalse(result.success)
            self.assertTrue(result.settings_restored)

    def test_unconfigured_fake_command_fails(self):
        transport = FakeADBTransport({})
        with self.assertRaises(VerificationError):
            transport.run(["shell", "true"])


if __name__ == "__main__":
    unittest.main()
