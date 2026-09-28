"""Real/fake ADB device verification with exact state restoration and machine-failure override."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import time
import xml.etree.ElementTree as ET
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Callable, Dict, List, Mapping, Optional, Protocol, Sequence, Tuple

from .errors import VerificationError
from .io_utils import atomic_write_bytes, atomic_write_json, sha256_file, utc_now
from .models import DeviceStep, SealedContract
from .process_runner import CommandResult, ProcessRunner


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


class RealADBTransport:
    def __init__(self, adb_path: Path | str, serial: str, runner: Optional[ProcessRunner] = None, log_dir: Optional[Path] = None):
        self.adb_path = str(Path(adb_path).resolve())
        self.serial = serial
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
        result = subprocess.run(
            [self.adb_path, "-s", self.serial, *args],
            capture_output=True,
            timeout=timeout,
            check=False,
        )
        if result.returncode != 0:
            raise VerificationError(
                f"ADB binary command failed: {list(args)} | {result.stderr.decode('utf-8', 'replace')}",
                device=True,
            )
        return result.stdout


class FakeADBTransport:
    """Fixture-driven fake. Any command not explicitly configured fails."""

    def __init__(self, responses: Mapping[Tuple[str, ...], ADBResult], byte_responses: Optional[Mapping[Tuple[str, ...], bytes]] = None):
        self.responses = dict(responses)
        self.byte_responses = dict(byte_responses or {})
        self.calls: List[Tuple[str, ...]] = []

    def run(self, args: Sequence[str], *, timeout: float = 60) -> ADBResult:
        key = tuple(args)
        self.calls.append(key)
        if key not in self.responses:
            raise VerificationError(f"FakeADB has no explicit fixture response for: {key}", device=True)
        return self.responses[key]

    def run_bytes(self, args: Sequence[str], *, timeout: float = 60) -> bytes:
        key = tuple(args)
        self.calls.append(key)
        if key not in self.byte_responses:
            raise VerificationError(f"FakeADB has no explicit binary fixture response for: {key}", device=True)
        return self.byte_responses[key]


@dataclass
class CapturedDeviceState:
    serial: str
    stay_on_while_plugged_in: str
    screen_off_timeout: str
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


def find_adb(android_sdk: Optional[str] = None) -> Path:
    direct = shutil.which("adb") or shutil.which("adb.exe")
    if direct:
        return Path(direct).resolve()
    roots = [android_sdk, os.environ.get("ANDROID_SDK_ROOT"), os.environ.get("ANDROID_HOME")]
    for root in roots:
        if not root:
            continue
        candidate = Path(root) / "platform-tools" / ("adb.exe" if os.name == "nt" else "adb")
        if candidate.is_file():
            return candidate.resolve()
    raise VerificationError("ADB was not found in PATH or the configured Android SDK.", device=True)


def authorized_devices(adb_path: Path) -> List[str]:
    result = subprocess.run([str(adb_path), "devices"], capture_output=True, text=True, timeout=30, check=False)
    if result.returncode != 0:
        raise VerificationError(f"adb devices failed: {result.stderr}", device=True)
    devices = []
    for line in result.stdout.splitlines()[1:]:
        parts = line.split()
        if len(parts) >= 2 and parts[1] == "device":
            devices.append(parts[0])
    return devices


def _setting_restore_args(namespace: str, key: str, value: str) -> List[str]:
    if value.strip().casefold() in ("null", "none", ""):
        return ["shell", "settings", "delete", namespace, key]
    return ["shell", "settings", "put", namespace, key, value.strip()]


def _parse_bounds(value: str) -> Tuple[int, int]:
    match = re.fullmatch(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]", value)
    if not match:
        raise VerificationError(f"Invalid UIAutomator bounds: {value}", device=True)
    left, top, right, bottom = map(int, match.groups())
    return (left + right) // 2, (top + bottom) // 2


class DeviceVerifier:
    FATAL_PATTERNS = (
        re.compile(r"FATAL EXCEPTION", re.I),
        re.compile(r"ANR in\s+", re.I),
        re.compile(r"Process\s+.+\s+has died", re.I),
        re.compile(r"Force finishing activity", re.I),
        re.compile(r"Fatal signal\s+\d+", re.I),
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
    ):
        self.adb = transport
        self.serial = serial
        self.log_dir = log_dir
        self.interactive = interactive
        self.input_fn = input_fn
        self.print_fn = print_fn

    def _run_required(self, args: Sequence[str], label: str, timeout: float = 60) -> ADBResult:
        result = self.adb.run(args, timeout=timeout)
        if not result.success:
            raise VerificationError(
                f"{label} failed: {(result.stderr or result.stdout).strip()}", device=True
            )
        return result

    def capture_state(self) -> CapturedDeviceState:
        stay = self._run_required(
            ["shell", "settings", "get", "global", "stay_on_while_plugged_in"], "Capture stay-awake"
        ).stdout.strip()
        timeout = self._run_required(
            ["shell", "settings", "get", "system", "screen_off_timeout"], "Capture screen timeout"
        ).stdout.strip()
        policy = self._run_required(["shell", "dumpsys", "window", "policy"], "Capture lock state").stdout
        locked = bool(re.search(r"(isStatusBarKeyguard|mShowingLockscreen|showing)=?\s*(true|1)", policy, re.I))
        return CapturedDeviceState(self.serial, stay, timeout, locked)

    def prepare(self, state: CapturedDeviceState) -> None:
        if state.locked:
            raise VerificationError(
                "The phone is locked. Unlock it manually before device verification; the Workspace will not bypass a lock.",
                device=True,
            )
        self._run_required(["shell", "settings", "put", "global", "stay_on_while_plugged_in", "3"], "Enable USB stay-awake")
        self._run_required(["shell", "settings", "put", "system", "screen_off_timeout", "1800000"], "Extend screen timeout")
        self._run_required(["shell", "input", "keyevent", "KEYCODE_WAKEUP"], "Wake screen")

    def restore(self, state: CapturedDeviceState) -> None:
        self._run_required(_setting_restore_args("global", "stay_on_while_plugged_in", state.stay_on_while_plugged_in), "Restore stay-awake")
        self._run_required(_setting_restore_args("system", "screen_off_timeout", state.screen_off_timeout), "Restore screen timeout")

    def _dump_ui(self, name: str) -> str:
        self._run_required(["shell", "uiautomator", "dump", "/sdcard/window.xml"], "Dump UI hierarchy", timeout=90)
        xml = self._run_required(["shell", "cat", "/sdcard/window.xml"], "Read UI hierarchy").stdout
        path = self.log_dir / f"{name}.xml"
        path.write_text(xml, encoding="utf-8", errors="replace")
        return xml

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
        check: Dict[str, object] = {"index": index, "action": action, "args": args, "status": "PASS", "note": ""}
        if action == "wait":
            time.sleep(float(args.get("seconds", 1)))
            check["note"] = "Wait completed"
        elif action == "press_back":
            self._run_required(["shell", "input", "keyevent", "KEYCODE_BACK"], "Press Back")
            check["note"] = "Back key sent"
        elif action == "tap":
            self._run_required(["shell", "input", "tap", str(int(args["x"])), str(int(args["y"]))], "Tap coordinate")
            check["note"] = "Coordinate tapped"
        elif action in ("tap_text", "tap_resource", "assert_text", "assert_resource"):
            xml = self._dump_ui(f"ui-step-{index:03d}")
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
            check["note"] = f"Foreground window contains {expected}"
        elif action == "assert_media_session":
            media = self._run_required(["shell", "dumpsys", "media_session"], "Inspect media session").stdout
            expected = str(args.get("contains") or package_name)
            if expected not in media:
                raise VerificationError(f"Media-session evidence does not contain {expected!r}.", device=True)
            (self.log_dir / f"media-session-{index:03d}.txt").write_text(media, encoding="utf-8", errors="replace")
            check["note"] = f"Media session contains {expected}"
        elif action == "screenshot":
            data = self.adb.run_bytes(["exec-out", "screencap", "-p"], timeout=60)
            if not data.startswith(b"\x89PNG"):
                raise VerificationError("Screenshot output is not a PNG.", device=True)
            path = self.log_dir / f"screenshot-{index:03d}.png"
            atomic_write_bytes(path, data)
            check["note"] = str(path)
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
            check["status"] = status
            check["note"] = note
            if status == "FAIL":
                raise VerificationError(f"Owner reported device verification failure: {note}", device=True)
        else:
            raise VerificationError(f"Unsupported device action: {action}", device=True)
        return check

    def _fatal_markers(self, logcat: str, package_name: str) -> List[str]:
        relevant = []
        package_lower = package_name.casefold()
        lines = logcat.splitlines()
        for index, line in enumerate(lines):
            window = "\n".join(lines[max(0, index - 4): min(len(lines), index + 8)])
            if package_lower not in window.casefold():
                continue
            if any(pattern.search(line) for pattern in self.FATAL_PATTERNS):
                relevant.append(line.strip())
        return relevant

    @staticmethod
    def _verify_package_dump(package_dump: str, package_name: str, contract: SealedContract) -> None:
        if package_name not in package_dump:
            raise VerificationError(f"Installed package evidence does not contain {package_name}.", device=True)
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

    def _capture_runtime_health(self, label: str, package_name: str, evidence_paths: List[str]) -> None:
        logcat = self._run_required(["logcat", "-d", "-v", "threadtime"], "Capture Logcat", timeout=90).stdout
        log_path = self.log_dir / f"logcat-{label}.txt"
        log_path.write_text(logcat, encoding="utf-8", errors="replace")
        evidence_paths.append(str(log_path))
        fatal = self._fatal_markers(logcat, package_name)
        if fatal:
            raise VerificationError(
                "Machine failure override: " + fatal[0], device=True, details={"fatal_markers": fatal}
            )
        pid = self._run_required(["shell", "pidof", package_name], "Verify target process is alive").stdout.strip()
        if not pid or not all(part.isdigit() for part in pid.split()):
            raise VerificationError(
                f"Target process is not alive after {label}: {package_name}", device=True
            )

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
        state = self.capture_state()
        restored = False
        checks: List[Dict[str, object]] = []
        failures: List[str] = []
        evidence_paths: List[str] = []
        artifact_sha = sha256_file(artifact_path)
        try:
            self.prepare(state)
            self._run_required(["logcat", "-c"], "Clear Logcat")
            install = self._run_required(["install", "-r", "-g", str(artifact_path)], "Install exact verified APK", timeout=180)
            if "success" not in (install.stdout + install.stderr).casefold():
                raise VerificationError("ADB install did not report Success.", device=True)
            package_dump = self._run_required(["shell", "dumpsys", "package", package_name], "Verify installed package").stdout
            package_path = self.log_dir / "package.txt"
            package_path.write_text(package_dump, encoding="utf-8", errors="replace")
            evidence_paths.append(str(package_path))
            self._verify_package_dump(package_dump, package_name, contract)
            launcher = None
            for step in contract.device_steps:
                if step.action == "launch_activity":
                    launcher = str(step.args.get("component", ""))
                    break
            if launcher:
                launch_result = self._run_required(["shell", "am", "start", "-W", "-n", launcher], "Launch target activity", timeout=90)
                if "error:" in (launch_result.stdout + launch_result.stderr).casefold():
                    raise VerificationError("Activity launch reported an error.", device=True)
            else:
                launch_result = self._run_required(["shell", "monkey", "-p", package_name, "-c", "android.intent.category.LAUNCHER", "1"], "Launch package", timeout=90)
                if "events injected: 1" not in (launch_result.stdout + launch_result.stderr).casefold():
                    raise VerificationError("Package launcher did not report one injected event.", device=True)
            self._capture_runtime_health("after-launch", package_name, evidence_paths)

            for index, step in enumerate(contract.device_steps, start=1):
                if step.action == "launch_activity":
                    checks.append({"index": index, "action": step.action, "status": "PASS", "note": "Activity launched and process health verified"})
                    continue
                checks.append(self._run_step(step, index, package_name))
                self._capture_runtime_health(f"step-{index:03d}", package_name, evidence_paths)
        except Exception as exc:
            failures.append(str(exc))
        finally:
            try:
                self.restore(state)
                restored = True
            except Exception as exc:
                failures.append(f"Device settings restoration failed: {exc}")

        success = restored and not failures and len(checks) == len(contract.device_steps)
        result = DeviceVerificationResult(
            success=success,
            serial=self.serial,
            package_name=package_name,
            artifact_sha256=artifact_sha,
            checks=checks,
            failures=failures,
            evidence_paths=evidence_paths,
            settings_restored=restored,
        )
        atomic_write_json(self.log_dir / "device-verification.json", {
            "created_utc": utc_now(),
            **asdict(result),
        })
        return result
