from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
import json
import os
import re
import shutil
import subprocess
import time
import zipfile
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence

from support.workspace_paths import LOGS_ROOT


DEVICE_PROTOCOL_VERSION = "6.2.0"


@dataclass
class DeviceState:
    serial: str
    stay_awake_value: str
    screen_off_timeout: str
    package_name: str = ""
    apk_path: str = ""


@dataclass
class DeviceVerificationResult:
    success: bool
    serial: str
    package_name: str
    apk_path: str
    report_path: str
    logcat_path: str
    checks: List[Dict[str, str]] = field(default_factory=list)
    evidence: List[str] = field(default_factory=list)
    failures: List[str] = field(default_factory=list)
    restored: bool = False


class DeviceEngine:
    """Perform one explicit, grouped Android runtime-verification block.

    This engine is deliberately narrow:
    - it starts only after deterministic desktop verification succeeded;
    - it installs only the exact APK hash recorded by the build task;
    - it requires one authorized ADB device;
    - every visual/behavioral criterion requires an explicit owner PASS/FAIL
      observation with a non-empty note;
    - non-interactive execution is rejected before ADB is touched;
    - captured app crashes override a manual PASS;
    - temporary phone power settings are restored in a finally block.

    It cannot reuse historical reports and it cannot infer visual success from
    logs. A fresh contract requiring device verification therefore requires a
    fresh, interactive grouped observation.
    """

    def __init__(
        self,
        *,
        logs_dir: Optional[str] = None,
        command_timeout: int = 120,
        runner: Optional[Callable[..., subprocess.CompletedProcess]] = None,
        popen_factory: Optional[Callable[..., subprocess.Popen]] = None,
        input_fn: Callable[[str], str] = input,
        print_fn: Callable[..., None] = print,
    ) -> None:
        self.logs_dir = (
            Path(logs_dir).resolve()
            if logs_dir
            else (LOGS_ROOT / "device").resolve()
        )
        self.logs_dir.mkdir(parents=True, exist_ok=True)
        self.command_timeout = max(10, int(command_timeout))
        self.runner = runner or subprocess.run
        self.popen_factory = popen_factory or subprocess.Popen
        self.input_fn = input_fn
        self.print_fn = print_fn

    @staticmethod
    def _timestamp() -> str:
        return datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-%f-UTC")

    @staticmethod
    def _clean_output(value: str) -> str:
        return str(value or "").strip().replace("\r", "")

    @staticmethod
    def _digest_file(path: Path) -> str:
        digest = sha256()
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
        return digest.hexdigest().upper()

    def _run(
        self,
        command: Sequence[str],
        *,
        timeout: Optional[int] = None,
        check: bool = True,
    ) -> subprocess.CompletedProcess:
        try:
            result = self.runner(
                list(command),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout or self.command_timeout,
                shell=False,
            )
        except FileNotFoundError as error:
            raise RuntimeError(f"Command was not found: {command[0]}") from error
        except subprocess.TimeoutExpired as error:
            raise RuntimeError(
                f"Command timed out after {timeout or self.command_timeout}s: "
                + " ".join(command)
            ) from error

        if check and result.returncode != 0:
            detail = self._clean_output(result.stderr or result.stdout)
            raise RuntimeError(
                "Command failed: "
                + " ".join(command)
                + (f"\n{detail}" if detail else "")
            )
        return result

    def _adb(self, adb: str, serial: str, *args: str, check: bool = True):
        return self._run([adb, "-s", serial, *args], check=check)

    @staticmethod
    def _is_windows() -> bool:
        return os.name == "nt"

    def _adb_candidates(self) -> Iterable[Path]:
        executable = "adb.exe" if self._is_windows() else "adb"
        on_path = shutil.which(executable) or shutil.which("adb")
        if on_path:
            yield Path(on_path)

        roots = [
            os.environ.get("ANDROID_SDK_ROOT", ""),
            os.environ.get("ANDROID_HOME", ""),
        ]
        if self._is_windows() and os.environ.get("LOCALAPPDATA"):
            roots.append(str(Path(os.environ["LOCALAPPDATA"]) / "Android" / "Sdk"))
        for root in roots:
            if root:
                yield Path(root) / "platform-tools" / executable

    def find_adb(self) -> str:
        seen = set()
        for candidate in self._adb_candidates():
            resolved = candidate.expanduser().resolve()
            key = os.path.normcase(str(resolved))
            if key in seen:
                continue
            seen.add(key)
            if resolved.is_file():
                return str(resolved)
        raise RuntimeError(
            "ADB was not found. Install Android platform-tools or set "
            "ANDROID_SDK_ROOT/ANDROID_HOME."
        )

    def authorized_device(self, adb: str) -> str:
        result = self._run([adb, "devices"])
        ready: List[str] = []
        problems: List[str] = []
        for raw in result.stdout.splitlines()[1:]:
            fields = raw.strip().split()
            if len(fields) < 2:
                continue
            serial, state = fields[0], fields[1].lower()
            if state == "device":
                ready.append(serial)
            else:
                problems.append(f"{serial}:{state}")
        if problems:
            raise RuntimeError(
                "ADB device is not ready. Unlock the phone and authorize USB debugging: "
                + ", ".join(problems)
            )
        if len(ready) != 1:
            raise RuntimeError(
                f"Exactly one authorized ADB device is required; found {len(ready)}."
            )
        return ready[0]

    def capture_state(self, adb: str, serial: str) -> DeviceState:
        stay = self._adb(
            adb,
            serial,
            "shell",
            "settings",
            "get",
            "global",
            "stay_on_while_plugged_in",
        )
        timeout = self._adb(
            adb,
            serial,
            "shell",
            "settings",
            "get",
            "system",
            "screen_off_timeout",
        )
        return DeviceState(
            serial=serial,
            stay_awake_value=self._clean_output(stay.stdout) or "0",
            screen_off_timeout=self._clean_output(timeout.stdout) or "60000",
        )

    def enable_awake(self, adb: str, state: DeviceState) -> None:
        self._adb(adb, state.serial, "shell", "svc", "power", "stayon", "usb")
        self._adb(
            adb,
            state.serial,
            "shell",
            "settings",
            "put",
            "system",
            "screen_off_timeout",
            "1800000",
        )
        self._adb(adb, state.serial, "shell", "input", "keyevent", "224")

    def restore_state(self, adb: str, state: DeviceState) -> List[str]:
        evidence: List[str] = []
        failures: List[str] = []
        commands = [
            (
                [
                    adb,
                    "-s",
                    state.serial,
                    "shell",
                    "settings",
                    "put",
                    "global",
                    "stay_on_while_plugged_in",
                    state.stay_awake_value,
                ],
                "stay_on_while_plugged_in",
            ),
            (
                [
                    adb,
                    "-s",
                    state.serial,
                    "shell",
                    "settings",
                    "put",
                    "system",
                    "screen_off_timeout",
                    state.screen_off_timeout,
                ],
                "screen_off_timeout",
            ),
        ]
        for command, label in commands:
            try:
                self._run(command)
                evidence.append(f"Restored {label}={command[-1]}")
            except Exception as error:  # every restoration command must be attempted
                failures.append(f"Failed to restore {label}: {error}")
        if failures:
            raise RuntimeError(" | ".join([*evidence, *failures]))
        return evidence

    @staticmethod
    def _task_status(task: Any) -> str:
        value = getattr(task, "status", "")
        return str(getattr(value, "value", value)).upper()

    @classmethod
    def _desktop_verification_completed(cls, queue: Any) -> bool:
        for task in getattr(queue, "tasks", []):
            kind = getattr(task, "task_type", "")
            kind = str(getattr(kind, "value", kind)).upper()
            payload = getattr(task, "payload", {}) or {}
            result = payload.get("verification_result", {})
            if (
                kind == "VERIFY"
                and cls._task_status(task) == "COMPLETED"
                and isinstance(result, dict)
                and result.get("success") is True
            ):
                return True
        return False

    @staticmethod
    def _validate_apk_archive(path: Path) -> None:
        try:
            with zipfile.ZipFile(path, "r") as archive:
                names = set(archive.namelist())
        except (OSError, zipfile.BadZipFile) as error:
            raise RuntimeError(f"Recorded APK is not a valid archive: {path}") from error
        has_manifest = "AndroidManifest.xml" in names
        has_dex = any(
            name == "classes.dex"
            or (name.startswith("classes") and name.endswith(".dex"))
            for name in names
        )
        if not has_manifest or not has_dex:
            raise RuntimeError(
                "Recorded APK failed structure verification: "
                f"manifest={has_manifest}, dex={has_dex}, path={path}"
            )

    @classmethod
    def verified_apk_record(cls, queue: Any) -> Dict[str, Any]:
        if not cls._desktop_verification_completed(queue):
            raise RuntimeError(
                "Device verification cannot start before a completed successful "
                "desktop verification task."
            )

        candidates: List[Dict[str, Any]] = []
        for task in getattr(queue, "tasks", []):
            payload = getattr(task, "payload", {}) or {}
            build = payload.get("build_result", {})
            artifacts = build.get("artifacts", []) if isinstance(build, dict) else []
            if isinstance(artifacts, dict):
                artifacts = [artifacts]
            for artifact in artifacts:
                if not isinstance(artifact, dict):
                    continue
                if not str(artifact.get("path", "")).lower().endswith(".apk"):
                    continue
                if artifact.get("verified") is not True:
                    continue
                candidates.append(dict(artifact))

        if not candidates:
            raise RuntimeError(
                "Desktop verification passed, but no explicitly verified APK "
                "artifact was attached to the build task. The phone was not touched."
            )

        candidates.sort(
            key=lambda item: (
                not bool(item.get("expected", False)),
                str(item.get("relative_path", "")).casefold(),
            )
        )
        record = candidates[0]
        path = Path(str(record.get("path", ""))).resolve()
        if not path.is_file():
            raise RuntimeError(f"Recorded APK no longer exists: {path}")

        expected_sha = str(record.get("sha256", "")).strip().upper()
        if not re.fullmatch(r"[A-F0-9]{64}", expected_sha):
            raise RuntimeError("Verified APK record is missing a valid SHA-256 value.")
        actual_sha = cls._digest_file(path)
        if actual_sha != expected_sha:
            raise RuntimeError(
                "Recorded APK hash changed after desktop verification: "
                f"expected={expected_sha}, actual={actual_sha}, path={path}"
            )
        cls._validate_apk_archive(path)
        record["path"] = str(path)
        record["sha256"] = actual_sha
        return record

    @staticmethod
    def _sdk_roots() -> Iterable[Path]:
        for value in (
            os.environ.get("ANDROID_SDK_ROOT", ""),
            os.environ.get("ANDROID_HOME", ""),
        ):
            if value:
                yield Path(value)
        if os.name == "nt" and os.environ.get("LOCALAPPDATA"):
            yield Path(os.environ["LOCALAPPDATA"]) / "Android" / "Sdk"

    def _package_tools(self) -> Iterable[List[str]]:
        analyzer = shutil.which("apkanalyzer.bat") or shutil.which("apkanalyzer")
        if analyzer:
            yield [analyzer, "manifest", "application-id"]
        aapt = (
            shutil.which("aapt2.exe")
            or shutil.which("aapt2")
            or shutil.which("aapt.exe")
            or shutil.which("aapt")
        )
        if aapt:
            yield [aapt, "dump", "badging"]

        for root in self._sdk_roots():
            cmdline = root / "cmdline-tools" / "latest" / "bin"
            candidate = cmdline / ("apkanalyzer.bat" if os.name == "nt" else "apkanalyzer")
            if candidate.is_file():
                yield [str(candidate), "manifest", "application-id"]
            build_tools = root / "build-tools"
            if build_tools.is_dir():
                for version in sorted(build_tools.iterdir(), reverse=True):
                    for name in (
                        "aapt2.exe" if os.name == "nt" else "aapt2",
                        "aapt.exe" if os.name == "nt" else "aapt",
                    ):
                        candidate = version / name
                        if candidate.is_file():
                            yield [str(candidate), "dump", "badging"]

    def package_name(self, apk_path: str, configured: str = "") -> str:
        configured = str(configured or "").strip()
        if configured:
            if not re.fullmatch(r"[A-Za-z0-9_.]+", configured):
                raise RuntimeError("Configured Android package name is invalid.")
            return configured

        seen = set()
        for prefix in self._package_tools():
            key = tuple(prefix)
            if key in seen:
                continue
            seen.add(key)
            result = self._run([*prefix, apk_path], check=False)
            if result.returncode != 0:
                continue
            text = self._clean_output(result.stdout)
            if prefix[1:3] == ["manifest", "application-id"]:
                first = text.splitlines()[0].strip() if text else ""
                if re.fullmatch(r"[A-Za-z0-9_.]+", first):
                    return first
            match = re.search(r"package:\s+name='([^']+)'", text)
            if match:
                return match.group(1)
        raise RuntimeError(
            "Could not determine the APK package name. Set device.package_name "
            "in config.json."
        )

    @staticmethod
    def _pending_phone_tasks(queue: Any) -> List[Any]:
        return [
            task
            for task in getattr(queue, "tasks", [])
            if bool(getattr(task, "requires_phone", False))
            and DeviceEngine._task_status(task) == "PENDING"
        ]

    @staticmethod
    def _phone_requirements(queue: Any) -> List[str]:
        requirements: List[str] = []
        for task in getattr(queue, "tasks", []):
            if not bool(getattr(task, "requires_phone", False)):
                continue
            payload = getattr(task, "payload", {}) or {}
            raw = payload.get("requirements", [])
            if isinstance(raw, str):
                raw = [raw]
            for item in raw:
                value = " ".join(str(item).split())
                if value and value not in requirements:
                    requirements.append(value)
        return requirements

    def _start_logcat(self, adb: str, serial: str, path: Path):
        self._adb(adb, serial, "logcat", "-c", check=False)
        handle = path.open("w", encoding="utf-8", errors="replace")
        process = self.popen_factory(
            [adb, "-s", serial, "logcat", "-v", "threadtime"],
            stdout=handle,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            shell=False,
        )
        return process, handle

    @staticmethod
    def _stop_logcat(process: Any, handle: Any) -> None:
        try:
            if process is not None and process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except Exception:
                    process.kill()
        finally:
            if handle is not None:
                handle.close()

    @staticmethod
    def _fatal_markers_for_package(text: str, package_name: str) -> List[str]:
        """Return concrete fatal/ANR markers attributable to the package."""
        lines = str(text or "").splitlines()
        package = package_name.casefold()
        markers: List[str] = []
        for index, line in enumerate(lines):
            lower = line.casefold()
            block = "\n".join(lines[index : index + 24]).casefold()
            is_fatal = (
                "fatal exception" in lower
                or "crashhandler: app crashed" in lower
                or f"anr in {package}" in lower
            )
            if is_fatal and (package in block or f"anr in {package}" in lower):
                clean = line.strip()
                if clean and clean not in markers:
                    markers.append(clean)
        return markers

    @staticmethod
    def _mark_tasks(queue: Any, *, success: bool, result: Dict[str, Any], error: str = "") -> None:
        for task in DeviceEngine._pending_phone_tasks(queue):
            task.payload["device_result"] = result
            task.evidence.extend(
                [
                    f"Device report: {result.get('report_path', '')}",
                    f"Logcat: {result.get('logcat_path', '')}",
                    *[str(item) for item in result.get("evidence", [])],
                ]
            )
            status_type = type(task.status)
            task.status = status_type.COMPLETED if success else status_type.FAILED
            task.error = "" if success else str(error or "Device verification failed.")
        queue.status = "COMPLETED" if success else "FAILED"

    def _prompt_observation(self, requirement: str) -> Dict[str, str]:
        while True:
            answer = self.input_fn("Result (PASS/FAIL): ").strip().upper()
            if answer in {"PASS", "FAIL"}:
                break
            self.print_fn("Enter exactly PASS or FAIL. SKIP is not accepted by an immutable contract.")
        while True:
            note = " ".join(self.input_fn("Evidence note (what you observed): ").split())
            if note:
                break
            self.print_fn("A non-empty observation note is required.")
        return {"requirement": requirement, "status": answer, "note": note}

    def run_grouped_block(
        self,
        queue: Any,
        *,
        configured_package: str = "",
        interactive: bool = True,
    ) -> DeviceVerificationResult:
        # Critical fail-closed rule: an unattended process cannot visually
        # observe the phone. Reject before locating ADB or touching the device.
        if not interactive:
            raise RuntimeError(
                "DEVICE_INTERACTION_REQUIRED: device verification cannot auto-pass "
                "in non-interactive mode. No ADB command was executed."
            )

        pending = self._pending_phone_tasks(queue)
        if not pending:
            raise RuntimeError("No pending phone-verification task exists.")
        requirements = self._phone_requirements(queue)
        if not requirements:
            raise RuntimeError("The immutable contract contains no device criteria.")

        apk_record = self.verified_apk_record(queue)
        apk_path = str(apk_record["path"])
        apk_sha = str(apk_record["sha256"])

        adb = self.find_adb()
        serial = self.authorized_device(adb)
        state = self.capture_state(adb, serial)
        state.apk_path = apk_path
        state.package_name = self.package_name(apk_path, configured_package)

        stamp = self._timestamp()
        logcat_path = self.logs_dir / f"{stamp}-logcat.txt"
        package_path = self.logs_dir / f"{stamp}-package.txt"
        window_path = self.logs_dir / f"{stamp}-window.txt"
        report_path = self.logs_dir / f"{stamp}-device-report.json"

        process = None
        handle = None
        checks: List[Dict[str, str]] = []
        evidence: List[str] = []
        failures: List[str] = []
        restored = False

        try:
            self.enable_awake(adb, state)
            evidence.extend(
                [
                    f"Authorized device: {serial}",
                    f"Original stay_on_while_plugged_in={state.stay_awake_value}",
                    f"Original screen_off_timeout={state.screen_off_timeout}",
                    "USB-powered stay-awake enabled only for this grouped block.",
                    f"Verified APK SHA-256 before install: {apk_sha}",
                ]
            )

            install = self._adb(adb, serial, "install", "-r", "-t", apk_path, check=False)
            install_text = self._clean_output((install.stdout or "") + "\n" + (install.stderr or ""))
            if install.returncode != 0 or "success" not in install_text.casefold():
                raise RuntimeError("APK installation failed: " + install_text)
            evidence.append(f"Installed exact verified APK: {apk_path}")

            package_dump = self._adb(
                adb,
                serial,
                "shell",
                "dumpsys",
                "package",
                state.package_name,
                check=False,
            )
            package_text = (package_dump.stdout or "") + (package_dump.stderr or "")
            package_path.write_text(package_text, encoding="utf-8", errors="replace")
            if package_dump.returncode != 0 or state.package_name not in package_text:
                raise RuntimeError(
                    "Installed-package evidence did not confirm the expected package: "
                    + state.package_name
                )
            evidence.append(f"Package evidence: {package_path}")

            # Capture launch-time crashes as well as crashes during owner testing.
            process, handle = self._start_logcat(adb, serial, logcat_path)
            launch = self._adb(
                adb,
                serial,
                "shell",
                "monkey",
                "-p",
                state.package_name,
                "-c",
                "android.intent.category.LAUNCHER",
                "1",
                check=False,
            )
            if launch.returncode != 0:
                raise RuntimeError(
                    "App launch failed: "
                    + self._clean_output(launch.stderr or launch.stdout)
                )
            evidence.append(f"Launched package: {state.package_name}")

            self.print_fn("\n" + "=" * 70)
            self.print_fn("GROUPED PHONE VERIFICATION — KEEP USB CONNECTED")
            self.print_fn("=" * 70)
            self.print_fn(
                "Desktop verification passed. The exact APK is installed, Logcat is active, "
                "and temporary USB stay-awake is enabled."
            )
            self.print_fn(
                "The Workspace cannot see the screen. You must explicitly record what you observe."
            )

            for index, requirement in enumerate(requirements, start=1):
                self.print_fn(f"\n[{index}/{len(requirements)}] {requirement}")
                check = self._prompt_observation(requirement)
                checks.append(check)

                if handle is not None:
                    handle.flush()
                time.sleep(0.15)
                log_text = (
                    logcat_path.read_text(encoding="utf-8", errors="replace")
                    if logcat_path.is_file()
                    else ""
                )
                fatal = self._fatal_markers_for_package(log_text, state.package_name)
                if fatal:
                    check["status"] = "FAIL"
                    check["note"] = (
                        "Captured app fatal marker overrides manual observation: " + fatal[0]
                    )
                if check["status"] == "FAIL":
                    failures.append(
                        f"Runtime criterion failed: {requirement} | {check['note']}"
                    )
                    break

            window = self._adb(
                adb,
                serial,
                "shell",
                "dumpsys",
                "window",
                "windows",
                check=False,
            )
            window_text = (window.stdout or "") + (window.stderr or "")
            window_path.write_text(window_text, encoding="utf-8", errors="replace")
            evidence.append(f"Window evidence: {window_path}")
            if window.returncode != 0 or state.package_name not in window_text:
                failures.append(
                    "Final window evidence does not show the verified package in the window state."
                )

        except Exception as error:
            failures.append(f"{type(error).__name__}: {error}")
        finally:
            self._stop_logcat(process, handle)
            try:
                final_log = (
                    logcat_path.read_text(encoding="utf-8", errors="replace")
                    if logcat_path.is_file()
                    else ""
                )
                for marker in self._fatal_markers_for_package(final_log, state.package_name):
                    message = "Captured app fatal marker: " + marker
                    if message not in failures:
                        failures.append(message)
            except Exception as error:
                failures.append(f"Final Logcat inspection failed: {error}")
            try:
                evidence.extend(self.restore_state(adb, state))
                restored = True
            except Exception as error:
                failures.append(str(error))
            self.print_fn("\nPhone settings restoration attempted. You may disconnect the phone.")

        success = (
            restored
            and not failures
            and len(checks) == len(requirements)
            and all(item.get("status") == "PASS" and item.get("note") for item in checks)
        )
        report = {
            "protocol_version": DEVICE_PROTOCOL_VERSION,
            "created_utc": datetime.now(timezone.utc).isoformat(),
            "success": success,
            "serial": serial,
            "package_name": state.package_name,
            "apk_path": apk_path,
            "apk_sha256": apk_sha,
            "report_path": str(report_path),
            "logcat_path": str(logcat_path),
            "package_evidence_path": str(package_path),
            "window_evidence_path": str(window_path),
            "checks": checks,
            "evidence": evidence,
            "failures": failures,
            "restored": restored,
            "interactive_owner_observation": True,
            "historical_evidence_reused": False,
        }
        report_path.write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

        result = DeviceVerificationResult(
            success=success,
            serial=serial,
            package_name=state.package_name,
            apk_path=apk_path,
            report_path=str(report_path),
            logcat_path=str(logcat_path),
            checks=checks,
            evidence=evidence,
            failures=failures,
            restored=restored,
        )
        self._mark_tasks(
            queue,
            success=success,
            result=report,
            error=" | ".join(failures),
        )
        return result
