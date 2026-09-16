"""Real/fake ADB device verification with fail-closed identity, evidence, and restoration."""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import struct
import subprocess
import time
import xml.etree.ElementTree as ET
import zlib
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Mapping, Optional, Protocol, Sequence, Tuple, Union

from .errors import VerificationError
from .io_utils import atomic_write_bytes, atomic_write_json, sha256_bytes, sha256_file, utc_now
from .models import DeviceStep, SealedContract
from .process_runner import ProcessRunner


MAX_UI_XML_BYTES = 8 * 1024 * 1024
MAX_SCREENSHOT_BYTES = 64 * 1024 * 1024
MAX_ADB_BINARY_BYTES = 512 * 1024 * 1024


@dataclass(frozen=True)
class ADBResult:
    args: List[str]
    returncode: int
    stdout: str
    stderr: str

    @property
    def success(self) -> bool:
        return self.returncode == 0


class ADBTransport(Protocol):
    def run(self, args: Sequence[str], *, timeout: float = 60) -> ADBResult:
        ...

    def run_bytes(self, args: Sequence[str], *, timeout: float = 60) -> bytes:
        ...


@dataclass(frozen=True)
class ConnectedDevice:
    serial: str
    state: str
    details: str = ""


@dataclass(frozen=True)
class DeviceSelection:
    ready: bool
    serial: Optional[str]
    reason: str
    devices: List[Dict[str, str]]


class RealADBTransport:
    def __init__(self, adb_path: Path | str, serial: str, runner: Optional[ProcessRunner] = None, log_dir: Optional[Path] = None):
        path = Path(adb_path).resolve()
        if not path.is_file():
            raise VerificationError(f"ADB executable does not exist: {path}", device=True)
        if not serial.strip():
            raise VerificationError("ADB device serial must be non-empty.", device=True)
        self.adb_path = str(path)
        self.serial = serial.strip()
        self.runner = runner or ProcessRunner(wall_timeout=120, idle_timeout=60)
        self.log_dir = log_dir
        self.counter = 0

    def run(self, args: Sequence[str], *, timeout: float = 60) -> ADBResult:
        self.counter += 1
        log_path = self.log_dir / f"adb-{self.counter:03d}.log" if self.log_dir else None
        result = self.runner.run(
            [self.adb_path, "-s", self.serial, *args],
            cwd=Path.cwd(),
            wall_timeout=timeout,
            idle_timeout=min(timeout, 30),
            log_path=log_path,
        )
        return ADBResult(list(args), result.returncode, result.stdout, result.stderr)

    def run_bytes(self, args: Sequence[str], *, timeout: float = 60) -> bytes:
        try:
            result = subprocess.run(
                [self.adb_path, "-s", self.serial, *args],
                capture_output=True,
                timeout=timeout,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise VerificationError(f"ADB binary command timed out: {list(args)}", device=True) from exc
        if result.returncode != 0:
            raise VerificationError(
                f"ADB binary command failed: {list(args)} | {result.stderr.decode('utf-8', 'replace')}",
                device=True,
            )
        if len(result.stdout) > MAX_ADB_BINARY_BYTES:
            raise VerificationError(
                f"ADB binary output exceeded {MAX_ADB_BINARY_BYTES} bytes: {list(args)}",
                device=True,
            )
        return result.stdout


FixtureValue = Union[ADBResult, Sequence[ADBResult]]
ByteFixtureValue = Union[bytes, Sequence[bytes]]


class FakeADBTransport:
    """Fixture-driven fake. Any command not explicitly configured fails.

    A command may map to one response or to a sequence of responses. Sequences are
    consumed in order and make exact state-transition tests deterministic.
    """

    def __init__(self, responses: Mapping[Tuple[str, ...], FixtureValue], byte_responses: Optional[Mapping[Tuple[str, ...], ByteFixtureValue]] = None):
        self.responses: Dict[Tuple[str, ...], List[ADBResult]] = {}
        for key, value in responses.items():
            if isinstance(value, ADBResult):
                self.responses[key] = [value]
            else:
                self.responses[key] = list(value)
        self.byte_responses: Dict[Tuple[str, ...], List[bytes]] = {}
        for key, value in (byte_responses or {}).items():
            if isinstance(value, bytes):
                self.byte_responses[key] = [value]
            else:
                self.byte_responses[key] = list(value)
        self.calls: List[Tuple[str, ...]] = []
        self._response_indexes: Dict[Tuple[str, ...], int] = {}
        self._byte_indexes: Dict[Tuple[str, ...], int] = {}

    @staticmethod
    def _take(mapping, indexes, key, kind):
        if key not in mapping or not mapping[key]:
            raise VerificationError(f"FakeADB has no explicit {kind} fixture response for: {key}", device=True)
        index = indexes.get(key, 0)
        values = mapping[key]
        if len(values) == 1:
            return values[0]
        if index >= len(values):
            raise VerificationError(f"FakeADB exhausted {kind} fixture responses for: {key}", device=True)
        indexes[key] = index + 1
        return values[index]

    def run(self, args: Sequence[str], *, timeout: float = 60) -> ADBResult:
        key = tuple(args)
        self.calls.append(key)
        return self._take(self.responses, self._response_indexes, key, "text")

    def run_bytes(self, args: Sequence[str], *, timeout: float = 60) -> bytes:
        key = tuple(args)
        self.calls.append(key)
        return self._take(self.byte_responses, self._byte_indexes, key, "binary")


@dataclass
class CapturedDeviceState:
    serial: str
    stay_on_while_plugged_in: str
    screen_off_timeout: str
    screen_brightness: str
    screen_brightness_mode: str
    accelerometer_rotation: str
    user_rotation: str
    locked: bool


@dataclass
class DeviceVerificationResult:
    success: bool
    serial: str
    package_name: str
    artifact_sha256: str
    checks: List[Dict[str, object]] = field(default_factory=list)
    failures: List[str] = field(default_factory=list)
    evidence_paths: List[str] = field(default_factory=list)
    settings_restored: bool = False
    device_identity_verified: bool = False
    installed_artifact_sha256: Optional[str] = None
    artifact_stable: bool = True
    autonomous_verification: bool = False
    autonomous_criteria: List[str] = field(default_factory=list)
    product_evidence_path: Optional[str] = None


def find_adb(android_sdk: Optional[str] = None) -> Path:
    direct = shutil.which("adb") or shutil.which("adb.exe")
    if direct:
        path = Path(direct).resolve()
        if path.is_file():
            return path
    roots = [android_sdk, os.environ.get("ANDROID_SDK_ROOT"), os.environ.get("ANDROID_HOME")]
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        roots.append(str(Path(local_app_data) / "Android" / "Sdk"))
    executable_names = ("adb.exe", "adb") if os.name == "nt" else ("adb", "adb.exe")
    for root in roots:
        if not root:
            continue
        for executable_name in executable_names:
            candidate = Path(root) / "platform-tools" / executable_name
            if candidate.is_file():
                return candidate.resolve()
    raise VerificationError("ADB was not found in PATH or the configured Android SDK.", device=True)


def parse_adb_devices_output(output: str) -> List[ConnectedDevice]:
    devices: List[ConnectedDevice] = []
    lines = output.replace("\r\n", "\n").replace("\r", "\n").splitlines()
    for raw in lines:
        line = raw.strip()
        if not line or line.startswith("List of devices attached") or line.startswith("*"):
            continue
        parts = line.split(None, 1)
        if len(parts) < 2:
            continue
        serial, remainder = parts[0], parts[1].strip()
        if remainder.casefold().startswith("no permissions"):
            state = "no permissions"
            details = remainder[len("no permissions"):].strip()
        else:
            state_parts = remainder.split(None, 1)
            state = state_parts[0].casefold()
            details = state_parts[1] if len(state_parts) > 1 else ""
        devices.append(ConnectedDevice(serial=serial, state=state, details=details))
    return devices


def device_inventory(adb_path: Path) -> List[ConnectedDevice]:
    try:
        result = subprocess.run([str(adb_path), "devices", "-l"], capture_output=True, text=True, timeout=30, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise VerificationError(f"adb devices could not run: {exc}", device=True) from exc
    if result.returncode != 0:
        raise VerificationError(f"adb devices failed: {(result.stderr or result.stdout).strip()}", device=True)
    return parse_adb_devices_output(result.stdout)


def authorized_devices(adb_path: Path) -> List[str]:
    return [item.serial for item in device_inventory(adb_path) if item.state == "device"]


def select_device(devices: Sequence[ConnectedDevice], expected_serial: Optional[str] = None) -> DeviceSelection:
    summary = [asdict(item) for item in devices]
    if expected_serial:
        exact = next((item for item in devices if item.serial == expected_serial), None)
        if exact is None:
            return DeviceSelection(False, None, f"Expected device is not connected: {expected_serial}", summary)
        if exact.state != "device":
            return DeviceSelection(
                False,
                None,
                f"Expected device {expected_serial} is {exact.state}; authorize it and wait for adb state 'device'.",
                summary,
            )
        return DeviceSelection(True, exact.serial, "Expected authorized device is ready.", summary)

    ready = [item for item in devices if item.state == "device"]
    if len(ready) == 1:
        return DeviceSelection(True, ready[0].serial, "Exactly one authorized device is ready.", summary)
    if not ready:
        observed = ", ".join(f"{item.serial}:{item.state}" for item in devices) or "none"
        return DeviceSelection(False, None, f"No authorized device is ready; observed {observed}.", summary)
    return DeviceSelection(
        False,
        None,
        "Multiple authorized devices are connected; seal or configure the intended serial.",
        summary,
    )


def _setting_restore_args(namespace: str, key: str, value: str) -> List[str]:
    if value.strip().casefold() in ("null", "none", ""):
        return ["shell", "settings", "delete", namespace, key]
    return ["shell", "settings", "put", namespace, key, value.strip()]


def _normalize_setting(value: str) -> str:
    stripped = value.strip()
    return "null" if stripped.casefold() in ("", "none", "null") else stripped


def _parse_bounds(value: str) -> Tuple[int, int]:
    match = re.fullmatch(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]", value)
    if not match:
        raise VerificationError(f"Invalid UIAutomator bounds: {value}", device=True)
    left, top, right, bottom = map(int, match.groups())
    if right <= left or bottom <= top:
        raise VerificationError(f"Invalid UIAutomator bounds geometry: {value}", device=True)
    return (left + right) // 2, (top + bottom) // 2


def _validate_png(data: bytes) -> Tuple[int, int]:
    if len(data) > MAX_SCREENSHOT_BYTES:
        raise VerificationError(f"Screenshot exceeded {MAX_SCREENSHOT_BYTES} bytes.", device=True)
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise VerificationError("Screenshot output is not a PNG.", device=True)
    offset = 8
    seen_ihdr = False
    seen_iend = False
    width = height = 0
    while offset < len(data):
        if offset + 12 > len(data):
            raise VerificationError("Screenshot PNG is truncated.", device=True)
        length = struct.unpack(">I", data[offset:offset + 4])[0]
        chunk_type = data[offset + 4:offset + 8]
        end = offset + 12 + length
        if end > len(data):
            raise VerificationError("Screenshot PNG chunk is truncated.", device=True)
        chunk_data = data[offset + 8:offset + 8 + length]
        expected_crc = struct.unpack(">I", data[offset + 8 + length:end])[0]
        actual_crc = zlib.crc32(chunk_type)
        actual_crc = zlib.crc32(chunk_data, actual_crc) & 0xFFFFFFFF
        if actual_crc != expected_crc:
            raise VerificationError("Screenshot PNG CRC is invalid.", device=True)
        if not seen_ihdr:
            if chunk_type != b"IHDR" or length != 13:
                raise VerificationError("Screenshot PNG is missing a valid leading IHDR chunk.", device=True)
            width, height = struct.unpack(">II", chunk_data[:8])
            if width <= 0 or height <= 0:
                raise VerificationError("Screenshot PNG has invalid dimensions.", device=True)
            seen_ihdr = True
        if chunk_type == b"IEND":
            if length != 0:
                raise VerificationError("Screenshot PNG has an invalid IEND chunk.", device=True)
            seen_iend = True
            offset = end
            break
        offset = end
    if not seen_ihdr or not seen_iend or offset != len(data):
        raise VerificationError("Screenshot PNG is incomplete or has trailing data.", device=True)
    return width, height


class DeviceVerifier:
    FATAL_PATTERNS = (
        re.compile(r"FATAL EXCEPTION", re.I),
        re.compile(r"ANR in\s+", re.I),
        re.compile(r"Process\s+.+\s+has died", re.I),
        re.compile(r"Force finishing activity", re.I),
        re.compile(r"Fatal signal\s+\d+", re.I),
        re.compile(r"am_crash", re.I),
        re.compile(r"am_anr", re.I),
        re.compile(r"tombstoned", re.I),
        re.compile(r"Abort message:", re.I),
        re.compile(r">>>\s*.+\s*<<<", re.I),
    )

    def __init__(
        self,
        transport: ADBTransport,
        serial: str,
        log_dir: Path,
        *,
        interactive: bool = False,
        input_fn: Callable[[str], str] = input,
        print_fn: Callable[[str], None] = print,
        reconnect_timeout_seconds: float = 300,
        sleep_fn: Callable[[float], None] = time.sleep,
        echo_navigation_planner: Optional[Any] = None,
    ):
        self.adb = transport
        self.serial = serial
        self.log_dir = log_dir
        self.interactive = interactive
        self.input_fn = input_fn
        self.print_fn = print_fn
        self.reconnect_timeout_seconds = max(0.0, float(reconnect_timeout_seconds))
        self.sleep_fn = sleep_fn
        self.echo_navigation_planner = echo_navigation_planner
        self._heartbeat_index = 0
        self._heartbeat_paths: List[str] = []

    @staticmethod
    def _disconnect_text(text: str) -> bool:
        folded = str(text).casefold()
        markers = (
            "device not found",
            "device offline",
            "device unauthorized",
            "no devices/emulators found",
            "closed",
            "transport error",
        )
        if any(marker in folded for marker in markers):
            return True
        return bool(
            re.search(r"\bdevice(?:\s+'[^']+'|\s+\"[^\"]+\"|\s+\S+)?\s+not found\b", folded)
        )

    @classmethod
    def _transport_disconnected(cls, result: ADBResult) -> bool:
        return cls._disconnect_text(result.stdout + "\n" + result.stderr)

    def _wait_for_reconnect(self) -> bool:
        if self.reconnect_timeout_seconds <= 0:
            return False
        deadline = time.monotonic() + self.reconnect_timeout_seconds
        while time.monotonic() < deadline:
            state = self.adb.run(["get-state"], timeout=15)
            serial = self.adb.run(["get-serialno"], timeout=15) if state.success else None
            if (
                state.success
                and state.stdout.strip().casefold() == "device"
                and serial is not None
                and serial.success
                and serial.stdout.strip() == self.serial
            ):
                return True
            self.sleep_fn(min(5.0, max(0.0, deadline - time.monotonic())))
        return False

    def _run_required(self, args: Sequence[str], label: str, timeout: float = 60) -> ADBResult:
        result = self.adb.run(args, timeout=timeout)
        if not result.success and self._transport_disconnected(result):
            if self._wait_for_reconnect():
                result = self.adb.run(args, timeout=timeout)
        if not result.success:
            raise VerificationError(
                f"{label} failed: {(result.stderr or result.stdout).strip() or f'return code {result.returncode}'}",
                device=True,
            )
        return result

    def _run_bytes_required(
        self,
        args: Sequence[str],
        label: str,
        timeout: float = 60,
    ) -> bytes:
        try:
            return self.adb.run_bytes(args, timeout=timeout)
        except Exception as first:
            if self._disconnect_text(str(first)) and self._wait_for_reconnect():
                try:
                    return self.adb.run_bytes(args, timeout=timeout)
                except Exception as second:
                    raise VerificationError(
                        f"{label} failed after exact-device reconnect: {second}",
                        device=True,
                    ) from second
            if isinstance(first, VerificationError):
                raise
            raise VerificationError(f"{label} failed: {first}", device=True) from first

    def verify_identity(self) -> None:
        state = self._run_required(["get-state"], "Verify adb device state").stdout.strip().casefold()
        if state != "device":
            raise VerificationError(f"ADB device is not ready; state is {state or 'missing'}.", device=True)
        serial = self._run_required(["get-serialno"], "Verify adb device serial").stdout.strip()
        if serial != self.serial:
            raise VerificationError(
                f"ADB serial mismatch: expected {self.serial}, got {serial or 'missing'}.",
                device=True,
            )

    def _get_setting(self, namespace: str, key: str, label: str) -> str:
        return self._run_required(["shell", "settings", "get", namespace, key], label).stdout.strip()

    def _set_and_verify_setting(self, namespace: str, key: str, value: str, label: str) -> None:
        self._run_required(["shell", "settings", "put", namespace, key, value], label)
        observed = self._get_setting(namespace, key, f"Verify {label.casefold()}")
        if _normalize_setting(observed) != _normalize_setting(value):
            raise VerificationError(
                f"{label} did not take effect: expected {value}, got {observed or 'missing'}.",
                device=True,
            )

    def capture_state(self) -> CapturedDeviceState:
        stay = self._get_setting("global", "stay_on_while_plugged_in", "Capture stay-awake")
        timeout = self._get_setting("system", "screen_off_timeout", "Capture screen timeout")
        brightness = self._get_setting("system", "screen_brightness", "Capture screen brightness")
        brightness_mode = self._get_setting("system", "screen_brightness_mode", "Capture brightness mode")
        rotation = self._get_setting("system", "accelerometer_rotation", "Capture auto-rotation")
        user_rotation = self._get_setting("system", "user_rotation", "Capture user rotation")
        policy = self._run_required(["shell", "dumpsys", "window", "policy"], "Capture lock state").stdout
        locked = bool(re.search(r"(?:isStatusBarKeyguard|mShowingLockscreen|showing|mDreamingLockscreen)=?\s*(?:true|1)", policy, re.I))
        return CapturedDeviceState(
            self.serial,
            stay,
            timeout,
            brightness,
            brightness_mode,
            rotation,
            user_rotation,
            locked,
        )

    def _ensure_awake(self, label: str) -> None:
        power = self._run_required(
            ["shell", "dumpsys", "power"],
            f"Inspect display power at {label}",
        ).stdout
        awake = bool(
            re.search(r"mWakefulness=Awake", power, re.I)
            or re.search(r"Display Power:\s*state=ON", power, re.I)
            or re.search(r"mHoldingDisplaySuspendBlocker=true", power, re.I)
        )
        if not awake:
            self._run_required(["shell", "input", "keyevent", "KEYCODE_WAKEUP"], f"Wake screen at {label}")
            power = self._run_required(
                ["shell", "dumpsys", "power"],
                f"Reinspect display power at {label}",
            ).stdout
            awake = bool(
                re.search(r"mWakefulness=Awake", power, re.I)
                or re.search(r"Display Power:\s*state=ON", power, re.I)
                or re.search(r"mHoldingDisplaySuspendBlocker=true", power, re.I)
            )
        if not awake:
            raise VerificationError(f"Device display could not be kept awake at {label}.", device=True)
        self._heartbeat_index += 1
        path = self.log_dir / f"power-heartbeat-{self._heartbeat_index:03d}.txt"
        atomic_write_bytes(path, power.encode("utf-8"))
        self._heartbeat_paths.append(str(path))

    def prepare(self, state: CapturedDeviceState) -> None:
        if state.locked:
            raise VerificationError(
                "The phone is locked. Unlock it manually before device verification; the Workspace will not bypass a lock.",
                device=True,
            )
        self._set_and_verify_setting("global", "stay_on_while_plugged_in", "3", "Enable USB stay-awake")
        self._set_and_verify_setting("system", "screen_off_timeout", "86400000", "Extend screen timeout")
        self._run_required(["shell", "input", "keyevent", "KEYCODE_WAKEUP"], "Wake screen")
        self._ensure_awake("session-start")

    def restore(self, state: CapturedDeviceState) -> None:
        errors: List[str] = []
        values = (
            ("global", "stay_on_while_plugged_in", state.stay_on_while_plugged_in, "Restore stay-awake"),
            ("system", "screen_off_timeout", state.screen_off_timeout, "Restore screen timeout"),
            ("system", "screen_brightness", state.screen_brightness, "Restore screen brightness"),
            ("system", "screen_brightness_mode", state.screen_brightness_mode, "Restore brightness mode"),
            ("system", "accelerometer_rotation", state.accelerometer_rotation, "Restore auto-rotation"),
            ("system", "user_rotation", state.user_rotation, "Restore user rotation"),
        )
        for namespace, key, value, label in values:
            try:
                self._run_required(_setting_restore_args(namespace, key, value), label)
                observed = self._get_setting(namespace, key, f"Verify {label.casefold()}")
                if _normalize_setting(observed) != _normalize_setting(value):
                    raise VerificationError(
                        f"{label} verification mismatch: expected {_normalize_setting(value)}, got {_normalize_setting(observed)}.",
                        device=True,
                    )
            except Exception as exc:
                errors.append(str(exc))
        if errors:
            raise VerificationError("; ".join(errors), device=True)

    def _dump_ui(self, name: str) -> Tuple[str, Path]:
        self._run_required(["shell", "uiautomator", "dump", "/sdcard/window.xml"], "Dump UI hierarchy", timeout=90)
        xml = self._run_required(["shell", "cat", "/sdcard/window.xml"], "Read UI hierarchy").stdout
        raw = xml.encode("utf-8")
        if len(raw) > MAX_UI_XML_BYTES:
            raise VerificationError(f"UI hierarchy exceeded {MAX_UI_XML_BYTES} bytes.", device=True)
        if "\x00" in xml:
            raise VerificationError("UIAutomator returned binary or corrupt XML.", device=True)
        try:
            root = ET.fromstring(xml)
        except ET.ParseError as exc:
            raise VerificationError("UIAutomator returned invalid XML.", device=True) from exc
        if root.tag != "hierarchy" or not any(True for _ in root.iter("node")):
            raise VerificationError("UIAutomator XML is missing a hierarchy/node structure.", device=True)
        path = self.log_dir / f"{name}.xml"
        atomic_write_bytes(path, raw)
        return xml, path

    @staticmethod
    def _find_node(xml: str, *, text: Optional[str] = None, resource_id: Optional[str] = None, content_desc: Optional[str] = None):
        try:
            root = ET.fromstring(xml)
        except ET.ParseError as exc:
            raise VerificationError("UIAutomator returned invalid XML.", device=True) from exc
        for node in root.iter("node"):
            attrs = node.attrib
            if text is not None and attrs.get("text") != text:
                continue
            if resource_id is not None and attrs.get("resource-id") != resource_id:
                continue
            if content_desc is not None and attrs.get("content-desc") != content_desc:
                continue
            return node
        return None

    def _run_step(self, step: DeviceStep, index: int, package_name: str) -> Dict[str, object]:
        action = step.action
        args = step.args
        check: Dict[str, object] = {
            "index": index,
            "action": action,
            "args": args,
            "status": "PASS",
            "note": "",
            "evidence_paths": [],
        }
        if action == "wait":
            seconds = float(args.get("seconds", 1))
            if seconds < 0 or seconds > 600:
                raise VerificationError(f"Invalid wait duration: {seconds}", device=True)
            self.sleep_fn(seconds)
            check["note"] = "Wait completed"
        elif action == "press_back":
            self._run_required(["shell", "input", "keyevent", "KEYCODE_BACK"], "Press Back")
            check["note"] = "Back key sent"
        elif action == "tap":
            self._run_required(["shell", "input", "tap", str(int(args["x"])), str(int(args["y"]))], "Tap coordinate")
            check["note"] = "Coordinate tapped"
        elif action in ("tap_text", "tap_resource", "assert_text", "assert_resource"):
            xml, path = self._dump_ui(f"ui-step-{index:03d}")
            check["evidence_paths"] = [str(path)]
            check["evidence_sha256"] = sha256_file(path)
            node = self._find_node(
                xml,
                text=str(args["text"]) if "text" in args else None,
                resource_id=str(args["resource_id"]) if "resource_id" in args else None,
            )
            if node is None:
                raise VerificationError(f"UI node not found for device step {index}: {args}", device=True)
            if action.startswith("tap_"):
                x, y = _parse_bounds(node.attrib.get("bounds", ""))
                self._run_required(["shell", "input", "tap", str(x), str(y)], "Tap UI node")
                check["note"] = f"Tapped UI node at {x},{y}"
            else:
                check["note"] = "Required UI node is present"
        elif action == "swipe":
            self._run_required([
                "shell", "input", "swipe",
                str(int(args["x1"])), str(int(args["y1"])), str(int(args["x2"])), str(int(args["y2"])), str(int(args.get("duration_ms", 300))),
            ], "Swipe")
            check["note"] = "Swipe completed"
        elif action == "assert_activity":
            window = self._run_required(["shell", "dumpsys", "window", "windows"], "Inspect foreground window").stdout
            expected = str(args.get("contains") or package_name)
            if expected not in window:
                raise VerificationError(f"Foreground window does not contain {expected!r}.", device=True)
            path = self.log_dir / f"window-{index:03d}.txt"
            atomic_write_bytes(path, window.encode("utf-8"))
            check["evidence_paths"] = [str(path)]
            check["evidence_sha256"] = sha256_file(path)
            check["note"] = f"Foreground window contains {expected}"
        elif action == "assert_media_session":
            media = self._run_required(["shell", "dumpsys", "media_session"], "Inspect media session").stdout
            expected = str(args.get("contains") or package_name)
            if expected not in media:
                raise VerificationError(f"Media-session evidence does not contain {expected!r}.", device=True)
            path = self.log_dir / f"media-session-{index:03d}.txt"
            atomic_write_bytes(path, media.encode("utf-8"))
            check["evidence_paths"] = [str(path)]
            check["evidence_sha256"] = sha256_file(path)
            check["note"] = f"Media session contains {expected}"
        elif action == "screenshot":
            data = self._run_bytes_required(
                ["exec-out", "screencap", "-p"],
                "Capture screenshot",
                timeout=60,
            )
            width, height = _validate_png(data)
            path = self.log_dir / f"screenshot-{index:03d}.png"
            atomic_write_bytes(path, data)
            check["evidence_paths"] = [str(path)]
            check["evidence_sha256"] = sha256_file(path)
            check["note"] = f"{path} ({width}x{height})"
        elif action == "echo_autonomous_verification":
            from .echo_device_verify import EchoAutonomousVerifier

            criteria = [str(item) for item in args.get("criteria", []) if str(item).strip()]
            component = str(args.get("component", "")).strip()
            if not criteria:
                raise VerificationError(
                    "Echo autonomous verification requires exact owner criteria.",
                    device=True,
                )
            if not component:
                raise VerificationError(
                    "Echo autonomous verification requires an exact launcher component.",
                    device=True,
                )
            verifier = EchoAutonomousVerifier(
                self.adb,
                serial=self.serial,
                package_name=package_name,
                launcher_component=component,
                log_dir=self.log_dir / f"echo-autonomous-{index:03d}",
                heartbeat=self._ensure_awake,
                sleep_fn=self.sleep_fn,
                run_required=self._run_required,
                run_bytes_required=self._run_bytes_required,
                navigation_planner=self.echo_navigation_planner,
            )
            result = verifier.verify(criteria)
            result_path = self.log_dir / f"echo-autonomous-{index:03d}" / "echo" / "AUTONOMOUS_ECHO_VERIFICATION.json"
            check["evidence_paths"] = sorted(set(result.evidence_paths + [str(result_path)]))
            check["criteria"] = criteria
            check["autonomous"] = True
            check["note"] = (
                f"Autonomous Echo verification checked {result.observed_song_count}/"
                f"{result.local_song_count} local songs and {result.eac3_song_count} EAC3/JOC candidates."
            )
            check["result"] = {
                "success": result.success,
                "local_song_count": result.local_song_count,
                "observed_song_count": result.observed_song_count,
                "eac3_song_count": result.eac3_song_count,
                "collector_mode_restored": result.collector_mode_restored,
                "source_probe_restored": result.source_probe_restored,
                "source_inventoried_count": result.source_inventoried_count,
                "outcome_classification": result.outcome_classification,
                "source_or_applicability_blockers": result.source_or_applicability_blockers,
                "verifier_or_evidence_blockers": result.verifier_or_evidence_blockers,
                "app_defect_candidates": result.app_defect_candidates,
                "verifier_owned_state_restored": result.verifier_owned_state_restored,
            }
            if not result.success:
                raise VerificationError(
                    "Autonomous Echo verification did not certify "
                    f"({result.outcome_classification}): "
                    + "; ".join(result.failures),
                    device=True,
                    details={"failures": result.failures},
                )
        elif action == "manual_observation":
            if not self.interactive:
                raise VerificationError(
                    "A subjective observation is required, but device verification is non-interactive. No manual PASS is assumed.",
                    device=True,
                )
            prompt = str(args.get("prompt") or "Describe the observed result")
            status = self.input_fn(f"{prompt}\nType PASS or FAIL: ").strip().upper()
            note = self.input_fn("Observation note (required): ").strip()
            if status not in ("PASS", "FAIL") or not note:
                raise VerificationError("Manual observation requires PASS/FAIL and a non-empty note.", device=True)
            path = self.log_dir / f"manual-observation-{index:03d}.json"
            atomic_write_json(path, {
                "schema": "workspace-v7-manual-device-observation-1",
                "created_utc": utc_now(),
                "index": index,
                "prompt": prompt,
                "status": status,
                "note": note,
            })
            check["status"] = status
            check["note"] = note
            check["evidence_paths"] = [str(path)]
            check["evidence_sha256"] = sha256_file(path)
            if status == "FAIL":
                raise VerificationError(f"Owner reported device verification failure: {note}", device=True)
        else:
            raise VerificationError(f"Unsupported device action: {action}", device=True)
        return check

    def _fatal_markers(
        self,
        logcat: str,
        package_name: str,
        pids: Sequence[str] = (),
    ) -> List[str]:
        from .echo_device_verify import target_fatal_markers

        return target_fatal_markers(logcat, package_name, pids)

    @staticmethod
    def _verify_package_dump(package_dump: str, package_name: str, contract: SealedContract) -> None:
        exact_header = re.search(rf"(?m)^\s*Package \[{re.escape(package_name)}\]", package_dump)
        if not exact_header:
            raise VerificationError(f"Installed package evidence does not contain exact package {package_name}.", device=True)
        spec = next((item for item in contract.artifacts if item.package_name == package_name), None)
        if spec and spec.version_name:
            match = re.search(r"(?m)\bversionName=([^\s]+)", package_dump)
            if not match or match.group(1) != str(spec.version_name):
                raise VerificationError(
                    f"Installed versionName mismatch: expected {spec.version_name}, got {match.group(1) if match else 'missing'}.",
                    device=True,
                )
        if spec and spec.version_code:
            match = re.search(r"(?m)\bversionCode=(\d+)", package_dump)
            if not match or match.group(1) != str(spec.version_code):
                raise VerificationError(
                    f"Installed versionCode mismatch: expected {spec.version_code}, got {match.group(1) if match else 'missing'}.",
                    device=True,
                )

    @staticmethod
    def _install_reported_success(result: ADBResult) -> bool:
        lines = [line.strip() for line in (result.stdout + "\n" + result.stderr).splitlines() if line.strip()]
        return any(line == "Success" or line.startswith("Success ") for line in lines)

    def _probe_exact_installed_artifact(
        self,
        package_name: str,
        expected_sha256: str,
        contract: SealedContract,
    ) -> Optional[Tuple[str, str, str]]:
        path_result = self.adb.run(["shell", "pm", "path", package_name], timeout=60)
        if not path_result.success and self._transport_disconnected(path_result):
            if self._wait_for_reconnect():
                path_result = self.adb.run(["shell", "pm", "path", package_name], timeout=60)
        if not path_result.success:
            return None
        package_paths = [
            line.split(":", 1)[1].strip()
            for line in path_result.stdout.splitlines()
            if line.strip().startswith("package:")
        ]
        if not package_paths:
            return None
        base_path = next((path for path in package_paths if path.endswith("/base.apk")), package_paths[0])

        hash_result = self.adb.run(["shell", "sha256sum", base_path], timeout=120)
        if not hash_result.success and self._transport_disconnected(hash_result):
            if self._wait_for_reconnect():
                hash_result = self.adb.run(["shell", "sha256sum", base_path], timeout=120)
        installed_sha: Optional[str] = None
        if hash_result.success:
            match = re.search(r"\b([0-9a-fA-F]{64})\b", hash_result.stdout)
            if match:
                installed_sha = match.group(1).lower()
        if installed_sha is None:
            try:
                data = self._run_bytes_required(
                    ["exec-out", "cat", base_path],
                    "Read preinstalled APK bytes",
                    timeout=240,
                )
            except VerificationError:
                return None
            installed_sha = sha256_bytes(data)
        if installed_sha != expected_sha256:
            return None

        package_dump_result = self._run_required(
            ["shell", "dumpsys", "package", package_name],
            "Verify exact preinstalled package",
        )
        try:
            self._verify_package_dump(package_dump_result.stdout, package_name, contract)
        except VerificationError:
            return None
        return package_dump_result.stdout, base_path, installed_sha

    def _install_exact_apk(self, artifact_path: Path) -> ADBResult:
        args = ["install", "-r", "-g", str(artifact_path)]
        result = self.adb.run(args, timeout=180)
        if not result.success:
            disconnected = self._transport_disconnected(result)
            if not disconnected:
                state = self.adb.run(["get-state"], timeout=15)
                disconnected = (
                    not state.success
                    and self._transport_disconnected(state)
                ) or (
                    state.success
                    and state.stdout.strip().casefold() != "device"
                )
            if disconnected and self._wait_for_reconnect():
                result = self.adb.run(args, timeout=180)
        if not result.success:
            raise VerificationError(
                f"Install exact verified APK failed: {(result.stderr or result.stdout).strip() or f'return code {result.returncode}'}",
                device=True,
            )
        if not self._install_reported_success(result):
            raise VerificationError("ADB install did not report an exact Success result.", device=True)
        return result

    @staticmethod
    def _launch_reported_failure(result: ADBResult) -> Optional[str]:
        text = result.stdout + "\n" + result.stderr
        patterns = (
            r"(?mi)^\s*Error:",
            r"Activity class .* does not exist",
            r"SecurityException",
            r"Exception occurred while executing",
            r"No activities found to run",
        )
        for pattern in patterns:
            match = re.search(pattern, text, re.I)
            if match:
                return match.group(0)
        return None

    def _verify_installed_artifact(self, package_name: str, expected_sha256: str) -> Tuple[str, str]:
        paths = self._run_required(["shell", "pm", "path", package_name], "Locate installed package").stdout.splitlines()
        package_paths = [line.split(":", 1)[1].strip() for line in paths if line.strip().startswith("package:")]
        if not package_paths:
            raise VerificationError("Installed package path is missing.", device=True)
        base_path = next((path for path in package_paths if path.endswith("/base.apk")), package_paths[0])
        hash_result = self.adb.run(["shell", "sha256sum", base_path], timeout=120)
        installed_sha: Optional[str] = None
        if hash_result.success:
            match = re.search(r"\b([0-9a-fA-F]{64})\b", hash_result.stdout)
            if match:
                installed_sha = match.group(1).lower()
        if installed_sha is None:
            data = self._run_bytes_required(
                ["exec-out", "cat", base_path],
                "Read installed APK bytes",
                timeout=240,
            )
            installed_sha = sha256_bytes(data)
        if installed_sha != expected_sha256:
            raise VerificationError(
                f"Installed APK hash mismatch: expected {expected_sha256}, got {installed_sha}.",
                device=True,
            )
        return base_path, installed_sha

    def _capture_runtime_health(self, label: str, package_name: str, evidence_paths: List[str]) -> None:
        pid_result = self.adb.run(["shell", "pidof", package_name], timeout=60)
        pid = pid_result.stdout.strip() if pid_result.success else ""
        if not pid or not all(part.isdigit() for part in pid.split()):
            detail = (pid_result.stderr or pid_result.stdout).strip()
            suffix = f" ({detail})" if detail else ""
            raise VerificationError(
                f"Target process is not alive after {label}: {package_name}{suffix}", device=True
            )
        logcat = self._run_required(["logcat", "-d", "-v", "threadtime"], "Capture Logcat", timeout=90).stdout
        log_path = self.log_dir / f"logcat-{label}.txt"
        atomic_write_bytes(log_path, logcat.encode("utf-8"))
        evidence_paths.append(str(log_path))
        fatal = self._fatal_markers(logcat, package_name, pid.split())
        if fatal:
            raise VerificationError(
                "Machine failure override: " + fatal[0], device=True, details={"fatal_markers": fatal}
            )

    @staticmethod
    def _artifact_fingerprint(path: Path) -> Tuple[str, int, int]:
        stat = path.stat()
        return sha256_file(path), stat.st_size, stat.st_mtime_ns

    def verify(self, artifact_path: Path, contract: SealedContract) -> DeviceVerificationResult:
        if not contract.require_device:
            raise VerificationError("Device verifier was invoked for a contract that does not require device verification.", device=True)
        if not artifact_path.is_file():
            raise VerificationError("Desktop-verified APK is missing before device verification.", device=True)
        if any(step.action == "manual_observation" for step in contract.device_steps) and not self.interactive:
            raise VerificationError(
                "Non-interactive mode cannot satisfy the sealed manual observation. No ADB command was executed.",
                device=True,
            )
        package_name = next((item.package_name for item in contract.artifacts if item.package_name), None)
        if not package_name:
            raise VerificationError("Expected package name is missing from the sealed artifact contract.", device=True)

        self.log_dir.mkdir(parents=True, exist_ok=True)
        before_fingerprint = self._artifact_fingerprint(artifact_path)
        artifact_sha = before_fingerprint[0]
        state: Optional[CapturedDeviceState] = None
        identity_verified = False
        restored = True
        checks: List[Dict[str, object]] = []
        failures: List[str] = []
        evidence_paths: List[str] = []
        installed_sha: Optional[str] = None
        artifact_stable = True
        autonomous_verification = False
        autonomous_criteria: List[str] = []
        product_evidence_path: Optional[str] = None
        try:
            self.verify_identity()
            identity_verified = True
            state = self.capture_state()
            self.prepare(state)
            self._run_required(["logcat", "-c"], "Clear Logcat")
            preinstalled = self._probe_exact_installed_artifact(package_name, artifact_sha, contract)
            install_action = "SKIPPED_EXACT_MATCH"
            if preinstalled is not None:
                package_dump, base_path, installed_sha = preinstalled
            else:
                install_action = "INSTALLED_OR_REINSTALLED"
                self._install_exact_apk(artifact_path)
                package_dump = self._run_required(["shell", "dumpsys", "package", package_name], "Verify installed package").stdout
                self._verify_package_dump(package_dump, package_name, contract)
                base_path, installed_sha = self._verify_installed_artifact(package_name, artifact_sha)
            package_path = self.log_dir / "package.txt"
            atomic_write_bytes(package_path, package_dump.encode("utf-8"))
            evidence_paths.append(str(package_path))
            installed_receipt = self.log_dir / "installed-artifact.json"
            atomic_write_json(installed_receipt, {
                "schema": "workspace-v7-installed-artifact-1",
                "created_utc": utc_now(),
                "package_name": package_name,
                "base_apk_path": base_path,
                "expected_sha256": artifact_sha,
                "installed_sha256": installed_sha,
                "install_action": install_action,
            })
            evidence_paths.append(str(installed_receipt))

            launch_steps = [step for step in contract.device_steps if step.action == "launch_activity"]
            launcher = str(launch_steps[0].args.get("component", "")).strip() if launch_steps else None
            if launch_steps and not launcher:
                raise VerificationError("Sealed launch_activity step has an empty component.", device=True)
            if launcher:
                launch_result = self._run_required(["shell", "am", "start", "-W", "-n", launcher], "Launch target activity", timeout=90)
                launch_failure = self._launch_reported_failure(launch_result)
                if launch_failure:
                    raise VerificationError(f"Activity launch reported failure: {launch_failure}", device=True)
            else:
                launch_result = self._run_required(["shell", "monkey", "-p", package_name, "-c", "android.intent.category.LAUNCHER", "1"], "Launch package", timeout=90)
                launch_failure = self._launch_reported_failure(launch_result)
                if launch_failure or "events injected: 1" not in (launch_result.stdout + launch_result.stderr).casefold():
                    raise VerificationError(f"Package launcher failed: {launch_failure or 'missing Events injected: 1'}", device=True)
            self._capture_runtime_health("after-launch", package_name, evidence_paths)

            for index, step in enumerate(contract.device_steps, start=1):
                self._ensure_awake(f"before-step-{index:03d}")
                if step.action == "launch_activity":
                    checks.append({
                        "index": index,
                        "action": step.action,
                        "status": "PASS",
                        "note": "Activity launched and process health verified",
                        "evidence_paths": [],
                    })
                    self._ensure_awake(f"after-step-{index:03d}")
                    continue
                check = self._run_step(step, index, package_name)
                checks.append(check)
                evidence_paths.extend(str(path) for path in check.get("evidence_paths", []))
                if step.action == "echo_autonomous_verification":
                    autonomous_verification = bool(check.get("autonomous"))
                    autonomous_criteria = [str(item) for item in check.get("criteria", [])]
                    paths = [str(item) for item in check.get("evidence_paths", [])]
                    product_evidence_path = next(
                        (item for item in paths if item.endswith("AUTONOMOUS_ECHO_VERIFICATION.json")),
                        paths[0] if paths else None,
                    )
                self._ensure_awake(f"after-step-{index:03d}")
                self._capture_runtime_health(f"step-{index:03d}", package_name, evidence_paths)
        except Exception as exc:
            failures.append(str(exc))
        finally:
            if state is not None:
                try:
                    self.restore(state)
                    restored = True
                except Exception as exc:
                    restored = False
                    failures.append(f"Device settings restoration failed: {exc}")
            try:
                after_fingerprint = self._artifact_fingerprint(artifact_path)
                artifact_stable = before_fingerprint == after_fingerprint
                if not artifact_stable:
                    failures.append("Desktop-verified APK changed during device verification.")
            except Exception as exc:
                artifact_stable = False
                failures.append(f"Desktop-verified APK could not be re-verified after device testing: {exc}")

        evidence_paths.extend(self._heartbeat_paths)
        success = (
            identity_verified
            and restored
            and artifact_stable
            and not failures
            and len(checks) == len(contract.device_steps)
            and installed_sha == artifact_sha
        )
        result = DeviceVerificationResult(
            success=success,
            serial=self.serial,
            package_name=package_name,
            artifact_sha256=artifact_sha,
            checks=checks,
            failures=failures,
            evidence_paths=sorted(set(evidence_paths)),
            settings_restored=restored,
            device_identity_verified=identity_verified,
            installed_artifact_sha256=installed_sha,
            artifact_stable=artifact_stable,
            autonomous_verification=autonomous_verification,
            autonomous_criteria=autonomous_criteria,
            product_evidence_path=product_evidence_path,
        )
        atomic_write_json(self.log_dir / "device-verification.json", {
            "created_utc": utc_now(),
            **asdict(result),
        })
        return result
