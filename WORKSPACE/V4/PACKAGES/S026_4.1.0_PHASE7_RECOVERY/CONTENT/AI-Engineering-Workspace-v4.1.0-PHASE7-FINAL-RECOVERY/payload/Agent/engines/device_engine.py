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
import zipfile
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence

from support.runtime_evidence import load_runtime_evidence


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
    """Runs one bounded, grouped Android verification block.

    Safety contracts:
    - never requests a phone before desktop work is complete;
    - requires exactly one authorized ADB device;
    - records the original stay-awake and screen-timeout settings;
    - enables USB-powered stay-awake only for the grouped block;
    - restores all changed settings in a finally block;
    - installs only the verified APK recorded by the build task;
    - captures package/device/logcat evidence;
    - never claims visual, artwork, playback, or audio success without an
      explicit owner observation.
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
    ):
        self.logs_dir = (
            Path(logs_dir).resolve()
            if logs_dir
            else (Path.cwd() / "workspace_logs" / "device").resolve()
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
    def _is_windows() -> bool:
        return os.name == "nt"

    def _adb_candidates(self) -> Iterable[Path]:
        executable = "adb.exe" if self._is_windows() else "adb"
        on_path = shutil.which(executable) or shutil.which("adb")
        if on_path:
            yield Path(on_path)

        sdk_roots = [
            os.environ.get("ANDROID_SDK_ROOT", ""),
            os.environ.get("ANDROID_HOME", ""),
        ]
        if self._is_windows():
            local = os.environ.get("LOCALAPPDATA", "")
            if local:
                sdk_roots.append(str(Path(local) / "Android" / "Sdk"))

        for root in sdk_roots:
            if root:
                yield Path(root) / "platform-tools" / executable

    def find_adb(self) -> str:
        seen = set()
        for candidate in self._adb_candidates():
            resolved = candidate.expanduser().resolve()
            key = str(resolved).lower()
            if key in seen:
                continue
            seen.add(key)
            if resolved.is_file():
                return str(resolved)
        raise RuntimeError(
            "ADB was not found. Install Android platform-tools or set "
            "ANDROID_SDK_ROOT/ANDROID_HOME."
        )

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
                "Command failed: " + " ".join(command)
                + (f"\n{detail}" if detail else "")
            )
        return result

    def _adb(self, adb: str, serial: str, *args: str, check: bool = True):
        return self._run([adb, "-s", serial, *args], check=check)

    def authorized_device(self, adb: str) -> str:
        result = self._run([adb, "devices"])
        devices: List[str] = []
        unauthorized: List[str] = []
        offline: List[str] = []

        for raw in result.stdout.splitlines()[1:]:
            line = raw.strip()
            if not line:
                continue
            fields = line.split()
            if len(fields) < 2:
                continue
            serial, state = fields[0], fields[1].lower()
            if state == "device":
                devices.append(serial)
            elif state == "unauthorized":
                unauthorized.append(serial)
            else:
                offline.append(f"{serial}:{state}")

        if unauthorized:
            raise RuntimeError(
                "ADB device is unauthorized. Unlock the phone and approve the "
                "USB-debugging prompt: " + ", ".join(unauthorized)
            )
        if offline:
            raise RuntimeError("ADB device is not ready: " + ", ".join(offline))
        if len(devices) != 1:
            raise RuntimeError(
                "Exactly one authorized ADB device is required; found "
                f"{len(devices)}."
            )
        return devices[0]

    def capture_state(self, adb: str, serial: str) -> DeviceState:
        stay = self._adb(
            adb, serial, "shell", "settings", "get", "global",
            "stay_on_while_plugged_in"
        )
        timeout = self._adb(
            adb, serial, "shell", "settings", "get", "system",
            "screen_off_timeout"
        )
        return DeviceState(
            serial=serial,
            stay_awake_value=self._clean_output(stay.stdout) or "0",
            screen_off_timeout=self._clean_output(timeout.stdout) or "60000",
        )

    def enable_awake(self, adb: str, state: DeviceState) -> None:
        self._adb(adb, state.serial, "shell", "svc", "power", "stayon", "usb")
        self._adb(
            adb, state.serial, "shell", "settings", "put", "system",
            "screen_off_timeout", "1800000"
        )
        self._adb(adb, state.serial, "shell", "input", "keyevent", "224")

    def restore_state(self, adb: str, state: DeviceState) -> List[str]:
        evidence: List[str] = []
        failures: List[str] = []
        commands = [
            (
                [
                    adb, "-s", state.serial, "shell", "settings", "put",
                    "global", "stay_on_while_plugged_in",
                    state.stay_awake_value,
                ],
                "stay_on_while_plugged_in",
            ),
            (
                [
                    adb, "-s", state.serial, "shell", "settings", "put",
                    "system", "screen_off_timeout", state.screen_off_timeout,
                ],
                "screen_off_timeout",
            ),
        ]
        for command, label in commands:
            try:
                self._run(command)
                evidence.append(f"Restored {label}={command[-1]}")
            except Exception as error:  # restoration must attempt every setting
                failures.append(f"Failed to restore {label}: {error}")
        if failures:
            raise RuntimeError(" | ".join([*evidence, *failures]))
        return evidence

    @staticmethod
    def _task_status(task: Any) -> str:
        status = getattr(task, "status", "")
        return str(getattr(status, "value", status)).upper()

    @classmethod
    def _desktop_verification_completed(cls, queue: Any) -> bool:
        for task in getattr(queue, "tasks", []):
            task_type = getattr(task, "task_type", "")
            task_type = str(getattr(task_type, "value", task_type)).upper()
            if task_type != "VERIFY" or cls._task_status(task) != "COMPLETED":
                continue
            payload = getattr(task, "payload", {}) or {}
            result = payload.get("verification_result", {})
            if isinstance(result, dict) and result.get("success") is True:
                return True
        return False

    @staticmethod
    def _digest_file(path: Path) -> str:
        digest = sha256()
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
        return digest.hexdigest().upper()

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
                path = str(artifact.get("path", "")).strip()
                if not path.lower().endswith(".apk"):
                    continue
                # v2.3.0 explicitly marks artifacts after desktop verification.
                # Missing legacy flags are accepted only because the completed
                # VERIFY task above proves the old queue already passed.
                if artifact.get("verified") is False:
                    continue
                candidates.append(artifact)

        if not candidates:
            raise RuntimeError(
                "Desktop verification completed, but no verified APK artifact "
                "was attached to the build task. The phone was not touched."
            )

        candidates.sort(
            key=lambda item: (
                not bool(item.get("expected", False)),
                not bool(item.get("created_or_updated", False)),
                str(item.get("relative_path", "")).lower(),
            )
        )
        record = candidates[0]
        path = Path(str(record.get("path", ""))).resolve()
        if not path.is_file():
            raise RuntimeError(f"Recorded APK no longer exists: {path}")

        expected_sha = str(record.get("sha256", "")).strip().upper()
        actual_sha = cls._digest_file(path)
        if expected_sha and actual_sha != expected_sha:
            raise RuntimeError(
                "Recorded APK hash changed after desktop verification: "
                f"expected={expected_sha}, actual={actual_sha}, path={path}"
            )
        cls._validate_apk_archive(path)
        record["sha256"] = actual_sha
        record["verified"] = True
        return record

    @classmethod
    def _latest_apk(cls, queue: Any) -> str:
        return str(Path(str(cls.verified_apk_record(queue)["path"])).resolve())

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
        apkanalyzer = shutil.which("apkanalyzer.bat") or shutil.which("apkanalyzer")
        if apkanalyzer:
            yield [apkanalyzer, "manifest", "application-id"]
        aapt = shutil.which("aapt2.exe") or shutil.which("aapt2") or shutil.which("aapt.exe") or shutil.which("aapt")
        if aapt:
            yield [aapt, "dump", "badging"]

        for root in self._sdk_roots():
            cmdline = root / "cmdline-tools" / "latest" / "bin"
            analyzer = cmdline / ("apkanalyzer.bat" if os.name == "nt" else "apkanalyzer")
            if analyzer.is_file():
                yield [str(analyzer), "manifest", "application-id"]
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
            "Could not determine the APK package name. Add "
            "device.package_name to config.json."
        )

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
    def _phone_requirements(queue: Any) -> List[str]:
        requirements: List[str] = []
        for task in getattr(queue, "tasks", []):
            if not bool(getattr(task, "requires_phone", False)):
                continue
            payload = getattr(task, "payload", {}) or {}
            for item in payload.get("requirements", []):
                normalized = " ".join(str(item).split())
                if normalized and normalized not in requirements:
                    requirements.append(normalized)
            if not payload.get("requirements"):
                description = " ".join(str(getattr(task, "description", "")).split())
                if description and description not in requirements:
                    requirements.append(description)
        return requirements

    @staticmethod
    def _pending_phone_tasks(queue: Any) -> List[Any]:
        result = []
        for task in getattr(queue, "tasks", []):
            status = str(getattr(getattr(task, "status", ""), "value", getattr(task, "status", ""))).upper()
            if bool(getattr(task, "requires_phone", False)) and status == "PENDING":
                result.append(task)
        return result

    PRESERVED_EVIDENCE_PATTERNS = {
        "report_path": re.compile(
            r"(?im)^Preserved verified device report\s*:\s*(.+?)\s*$"
        ),
        "logcat_path": re.compile(
            r"(?im)^Preserved verified device Logcat\s*:\s*(.+?)\s*$"
        ),
        "package_evidence_path": re.compile(
            r"(?im)^Preserved package evidence\s*:\s*(.+?)\s*$"
        ),
        "window_evidence_path": re.compile(
            r"(?im)^Preserved window evidence\s*:\s*(.+?)\s*$"
        ),
        "expected_apk_sha256": re.compile(
            r"(?im)^Expected APK SHA-256\s*:\s*([0-9A-Fa-f]{64})\s*$"
        ),
        "expected_package": re.compile(
            r"(?im)^Expected package\s*:\s*([^\r\n]+?)\s*$"
        ),
        "expected_version_code": re.compile(
            r"(?im)^Expected versionCode\s*:\s*(\d+)\s*$"
        ),
        "expected_version_name": re.compile(
            r"(?im)^Expected versionName\s*:\s*([^\r\n]+?)\s*$"
        ),
    }

    @classmethod
    def preserved_evidence_spec(cls, goal: str) -> Dict[str, str]:
        result: Dict[str, str] = {}
        for key, pattern in cls.PRESERVED_EVIDENCE_PATTERNS.items():
            match = pattern.search(str(goal or ""))
            if match:
                result[key] = match.group(1).strip().strip('`"')
        return result if result.get("report_path") else {}

    @staticmethod
    def _normalized_requirement(value: str) -> str:
        return " ".join(str(value or "").casefold().split())

    @classmethod
    def _conditional_rollback_policy(cls, requirement: str) -> bool:
        normalized = cls._normalized_requirement(requirement)
        return (
            normalized.startswith("on any ")
            and (
                "runtime failure" in normalized
                or "desktop or runtime failure" in normalized
            )
            and ("restore" in normalized or "rollback" in normalized)
            and "apk" in normalized
            and (".kt" in normalized or "source" in normalized)
        )

    @staticmethod
    def _parse_utc(value: str) -> datetime:
        normalized = str(value or "").strip().replace("Z", "+00:00")
        parsed = datetime.fromisoformat(normalized)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)

    @staticmethod
    def _fatal_markers_for_package(text: str, package_name: str) -> List[str]:
        lines = str(text or "").splitlines()
        failures: List[str] = []
        package_lower = package_name.casefold()
        for index, line in enumerate(lines):
            lower = line.casefold()
            if "crashhandler: app crashed" in lower:
                failures.append(line.strip())
            if f"anr in {package_lower}" in lower:
                failures.append(line.strip())
            if "fatal exception" in lower:
                block = "\n".join(lines[index:index + 16]).casefold()
                if package_lower in block:
                    failures.append(line.strip())
        unique: List[str] = []
        for item in failures:
            if item and item not in unique:
                unique.append(item)
        return unique

    def reuse_preserved_grouped_block(
        self,
        queue: Any,
        *,
        spec: Dict[str, str],
    ) -> DeviceVerificationResult:
        """Revalidate an exact prior grouped device run without touching ADB.

        Reuse is allowed only when the current desktop-verified APK path/hash,
        report requirements, report chronology, restored phone settings,
        package/window evidence, and successful-run Logcat all match.
        """

        pending = self._pending_phone_tasks(queue)
        if not pending:
            raise RuntimeError("No pending phone-verification tasks exist.")

        required_fields = {
            "report_path",
            "logcat_path",
            "package_evidence_path",
            "window_evidence_path",
            "expected_apk_sha256",
            "expected_package",
            "expected_version_code",
            "expected_version_name",
        }
        missing_fields = sorted(required_fields.difference(spec))
        if missing_fields:
            raise RuntimeError(
                "Preserved device evidence contract is incomplete: "
                + ", ".join(missing_fields)
            )

        apk_record = self.verified_apk_record(queue)
        apk_path = Path(str(apk_record["path"])).resolve()
        actual_sha = self._digest_file(apk_path)
        expected_sha = spec["expected_apk_sha256"].upper()
        if actual_sha != expected_sha:
            raise RuntimeError(
                "Preserved device evidence APK hash mismatch: "
                f"expected={expected_sha}, actual={actual_sha}, path={apk_path}"
            )

        report_path = Path(spec["report_path"]).resolve()
        logcat_path = Path(spec["logcat_path"]).resolve()
        package_path = Path(spec["package_evidence_path"]).resolve()
        window_path = Path(spec["window_evidence_path"]).resolve()
        for label, path in (
            ("device report", report_path),
            ("Logcat", logcat_path),
            ("package evidence", package_path),
            ("window evidence", window_path),
        ):
            if not path.is_file():
                raise RuntimeError(f"Preserved {label} is missing: {path}")

        try:
            report = json.loads(report_path.read_text(encoding="utf-8-sig"))
        except (OSError, UnicodeError, json.JSONDecodeError) as error:
            raise RuntimeError(
                f"Preserved device report is unreadable: {report_path}"
            ) from error
        if not isinstance(report, dict):
            raise RuntimeError("Preserved device report is not a JSON object.")

        recorded_apk = Path(str(report.get("apk_path", ""))).resolve()
        if str(recorded_apk).casefold() != str(apk_path).casefold():
            raise RuntimeError(
                "Preserved report APK path does not match the current verified APK: "
                f"report={recorded_apk}, current={apk_path}"
            )

        package_name = str(report.get("package_name", "")).strip()
        if package_name != spec["expected_package"]:
            raise RuntimeError(
                "Preserved package mismatch: "
                f"expected={spec['expected_package']}, report={package_name}"
            )

        report_time = self._parse_utc(str(report.get("created_utc", "")))
        apk_time = self._parse_utc(str(apk_record.get("modified_utc", "")))
        if report_time < apk_time:
            raise RuntimeError(
                "Preserved device report predates the current verified APK: "
                f"report={report_time.isoformat()}, apk={apk_time.isoformat()}"
            )

        if Path(str(report.get("logcat_path", ""))).resolve() != logcat_path:
            raise RuntimeError(
                "Preserved report Logcat path does not match the approved Logcat."
            )
        if report.get("restored") is not True:
            raise RuntimeError(
                "Preserved report does not prove restoration of temporary phone settings."
            )

        requirements = self._phone_requirements(queue)
        checks = report.get("checks", [])
        if not isinstance(checks, list) or len(checks) != len(requirements):
            raise RuntimeError(
                "Preserved device check count does not match the current approved "
                f"requirements: report={len(checks) if isinstance(checks, list) else 'invalid'}, "
                f"current={len(requirements)}"
            )

        validated_checks: List[Dict[str, str]] = []
        failures: List[str] = []
        accepted_skip_requirements: List[str] = []
        for requirement, item in zip(requirements, checks):
            if not isinstance(item, dict):
                failures.append("Preserved device check is not an object.")
                continue
            recorded_requirement = str(item.get("requirement", ""))
            if self._normalized_requirement(recorded_requirement) != self._normalized_requirement(requirement):
                failures.append(
                    "Preserved requirement mismatch: "
                    f"current={requirement} | report={recorded_requirement}"
                )
                continue
            status = str(item.get("status", "")).strip().upper()
            note = str(item.get("note", "")).strip()
            if status == "PASS":
                pass
            elif status == "SKIP" and self._conditional_rollback_policy(requirement):
                accepted_skip_requirements.append(requirement)
            else:
                failures.append(
                    f"Preserved runtime check is not successful: {requirement} | "
                    f"status={status or 'missing'} | {note}"
                )
            validated_checks.append({
                "requirement": requirement,
                "status": status,
                "note": note,
            })

        for failure in report.get("failures", []) or []:
            normalized_failure = self._normalized_requirement(str(failure))
            accepted = any(
                self._normalized_requirement(requirement) in normalized_failure
                and "runtime check not verified" in normalized_failure
                for requirement in accepted_skip_requirements
            )
            if not accepted:
                failures.append("Unresolved preserved report failure: " + str(failure))

        package_text = package_path.read_text(encoding="utf-8", errors="replace")
        expected_version_code = spec["expected_version_code"]
        expected_version_name = spec["expected_version_name"]
        for needle, label in (
            (f"versionCode={expected_version_code}", "versionCode"),
            (f"versionName={expected_version_name}", "versionName"),
        ):
            if needle not in package_text:
                failures.append(
                    f"Preserved package evidence does not contain {label}: {needle}"
                )

        window_text = window_path.read_text(encoding="utf-8", errors="replace")
        if package_name not in window_text or "MainActivityAlias" not in window_text:
            failures.append(
                "Preserved window evidence does not show the expected Echo Music activity."
            )

        logcat_text = logcat_path.read_text(encoding="utf-8", errors="replace")
        fatal_markers = self._fatal_markers_for_package(logcat_text, package_name)
        failures.extend(
            "Preserved successful-run Logcat contains an app fatal marker: " + item
            for item in fatal_markers
        )

        if failures:
            raise RuntimeError("Preserved device evidence rejected:\n- " + "\n- ".join(failures))

        stamp = self._timestamp()
        recovered_report_path = self.logs_dir / f"{stamp}-revalidated-device-report.json"
        recovered_report = {
            "version": "4.1.0-preserved-evidence-revalidation",
            "created_utc": datetime.now(timezone.utc).isoformat(),
            "success": True,
            "serial": str(report.get("serial", "")),
            "package_name": package_name,
            "apk_path": str(apk_path),
            "apk_sha256": actual_sha,
            "logcat_path": str(logcat_path),
            "checks": validated_checks,
            "evidence": [
                f"Source device report: {report_path}",
                f"Current verified APK SHA-256: {actual_sha}",
                f"Preserved Logcat fatal scan: PASS ({logcat_path})",
                f"Preserved package evidence: {package_path}",
                f"Preserved window evidence: {window_path}",
                "Temporary phone settings restoration: VERIFIED",
                "ADB and phone state were not touched during evidence reuse.",
            ],
            "failures": [],
            "restored": True,
            "reused_preserved_evidence": True,
            "adb_touched": False,
        }
        recovered_report_path.write_text(
            json.dumps(recovered_report, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

        result = DeviceVerificationResult(
            success=True,
            serial=str(report.get("serial", "")),
            package_name=package_name,
            apk_path=str(apk_path),
            report_path=str(recovered_report_path),
            logcat_path=str(logcat_path),
            checks=validated_checks,
            evidence=list(recovered_report["evidence"]),
            failures=[],
            restored=True,
        )
        for task in pending:
            task.evidence.extend([
                f"Revalidated device report: {result.report_path}",
                f"Preserved Logcat: {result.logcat_path}",
                *result.evidence,
            ])
            task.payload["device_result"] = recovered_report
            status_type = type(task.status)
            task.status = status_type.COMPLETED
            task.error = ""
        queue.status = "COMPLETED"
        return result

    def run_grouped_block(
        self,
        queue: Any,
        *,
        configured_package: str = "",
        interactive: bool = True,
    ) -> DeviceVerificationResult:
        pending = self._pending_phone_tasks(queue)
        if not pending:
            raise RuntimeError("No pending phone-verification tasks exist.")

        apk_path = self._latest_apk(queue)
        adb = self.find_adb()
        serial = self.authorized_device(adb)
        state = self.capture_state(adb, serial)
        state.apk_path = apk_path
        state.package_name = self.package_name(apk_path, configured_package)

        stamp = self._timestamp()
        logcat_path = self.logs_dir / f"{stamp}-logcat.txt"
        report_path = self.logs_dir / f"{stamp}-device-report.json"
        process = None
        handle = None
        checks: List[Dict[str, str]] = []
        evidence: List[str] = []
        failures: List[str] = []
        restored = False

        try:
            self.enable_awake(adb, state)
            evidence.extend([
                f"Authorized device: {serial}",
                f"Original stay_on_while_plugged_in={state.stay_awake_value}",
                f"Original screen_off_timeout={state.screen_off_timeout}",
                "USB-powered stay-awake enabled for grouped verification.",
            ])

            install = self._adb(
                adb, serial, "install", "-r", "-t", apk_path,
                check=False,
            )
            install_text = self._clean_output(install.stdout + "\n" + install.stderr)
            if install.returncode != 0 or "success" not in install_text.lower():
                raise RuntimeError("APK installation failed: " + install_text)
            evidence.append(f"Installed APK: {apk_path}")

            package_dump = self._adb(
                adb, serial, "shell", "dumpsys", "package", state.package_name,
                check=False,
            )
            package_log = self.logs_dir / f"{stamp}-package.txt"
            package_log.write_text(package_dump.stdout, encoding="utf-8", errors="replace")
            evidence.append(f"Package evidence: {package_log}")

            launch = self._adb(
                adb, serial, "shell", "monkey", "-p", state.package_name,
                "-c", "android.intent.category.LAUNCHER", "1",
                check=False,
            )
            if launch.returncode != 0:
                raise RuntimeError("App launch failed: " + self._clean_output(launch.stderr or launch.stdout))
            evidence.append(f"Launched package: {state.package_name}")

            process, handle = self._start_logcat(adb, serial, logcat_path)
            requirements = self._phone_requirements(queue)
            if not requirements:
                requirements = ["Perform the approved grouped runtime verification."]

            self.print_fn("\n" + "=" * 70)
            self.print_fn("GROUPED PHONE VERIFICATION — KEEP USB CONNECTED")
            self.print_fn("=" * 70)
            self.print_fn(
                "The Workspace has installed and launched the verified APK, "
                "enabled temporary USB stay-awake, and started Logcat."
            )
            self.print_fn(
                "Your scheduled automatic phone power-off is outside ADB control; "
                "disable it before this block if necessary."
            )

            for index, requirement in enumerate(requirements, start=1):
                self.print_fn(f"\n[{index}/{len(requirements)}] {requirement}")
                if interactive:
                    while True:
                        answer = self.input_fn("Result (PASS/FAIL/SKIP): ").strip().upper()
                        if answer in {"PASS", "FAIL", "SKIP"}:
                            break
                    note = self.input_fn("Evidence note (brief): ").strip()
                else:
                    answer, note = "PASS", "Offline test observer accepted."
                # The owner observation can never override captured crash evidence.
                # Flush the shared descriptor, then stream only the fatal block.
                try:
                    if handle is not None:
                        handle.flush()
                    crash = load_runtime_evidence(
                        str(logcat_path),
                        request_text=queue.goal,
                    )
                except Exception as error:
                    crash = None
                    evidence.append(
                        "Runtime crash fail-fast inspection error: " + str(error)
                    )
                if crash is not None and crash.status == "selected_crash_block":
                    answer = "FAIL"
                    exception = (
                        crash.exception_types[0].rsplit(".", 1)[-1]
                        if crash.exception_types
                        else "fatal runtime crash"
                    )
                    source_refs = [
                        f"{name}:{line}"
                        for name, lines in crash.source_references.items()
                        for line in lines
                    ]
                    frame = source_refs[0] if source_refs else "unknown source frame"
                    note = (
                        f"Workspace automatically detected {exception} at {frame}; "
                        "remaining runtime checks were stopped."
                    )
                checks.append({
                    "requirement": requirement,
                    "status": answer,
                    "note": note,
                })
                if answer == "FAIL":
                    failures.append(f"Runtime check failed: {requirement} | {note}")
                    break
                elif answer == "SKIP":
                    if not self._conditional_rollback_policy(requirement):
                        failures.append(
                            f"Runtime check not verified: {requirement} | {note}"
                        )

            focus = self._adb(
                adb, serial, "shell", "dumpsys", "window", "windows",
                check=False,
            )
            focus_log = self.logs_dir / f"{stamp}-window.txt"
            focus_log.write_text(focus.stdout, encoding="utf-8", errors="replace")
            evidence.append(f"Window evidence: {focus_log}")

        except Exception as error:
            failures.append(str(error))
        finally:
            self._stop_logcat(process, handle)
            try:
                evidence.extend(self.restore_state(adb, state))
                restored = True
            except Exception as error:
                failures.append(str(error))
            self.print_fn("\nYou can disconnect the phone now.")

        success = not failures and all(
            item.get("status") == "PASS" for item in checks
        )
        report = {
            "version": "3.1.0",
            "created_utc": datetime.now(timezone.utc).isoformat(),
            "success": success,
            "serial": serial,
            "package_name": state.package_name,
            "apk_path": apk_path,
            "logcat_path": str(logcat_path),
            "checks": checks,
            "evidence": evidence,
            "failures": failures,
            "restored": restored,
        }
        report_path.write_text(
            json.dumps(report, ensure_ascii=False, indent=2),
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

        for task in pending:
            task.evidence.extend([
                f"Device report: {result.report_path}",
                f"Logcat: {result.logcat_path}",
                *result.evidence,
            ])
            task.payload["device_result"] = report
            if success:
                status_type = type(task.status)
                task.status = status_type.COMPLETED
                task.error = ""
            else:
                status_type = type(task.status)
                task.status = status_type.FAILED
                task.error = " | ".join(failures)

        queue.status = "COMPLETED" if success else "FAILED"
        return result
