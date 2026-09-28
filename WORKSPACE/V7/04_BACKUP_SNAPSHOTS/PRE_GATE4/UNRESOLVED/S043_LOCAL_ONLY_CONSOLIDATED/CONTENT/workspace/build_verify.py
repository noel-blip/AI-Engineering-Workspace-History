"""Exact build execution and deterministic artifact/APK verification."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import zipfile
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Dict, List, Optional, Sequence

from .errors import ContractError, VerificationError
from .io_utils import atomic_write_json, safe_join, sha256_file
from .models import ArtifactSpec, SealedContract
from .process_runner import CommandResult, ProcessRunner

_TASK_RE = re.compile(r"^[A-Za-z0-9_.:-]+$")


@dataclass(frozen=True)
class ApkMetadata:
    package_name: str
    version_name: Optional[str]
    version_code: Optional[str]
    reader: str


@dataclass(frozen=True)
class ArtifactRecord:
    relative_path: str
    absolute_path: str
    size_bytes: int
    sha256: str
    archive_integrity: bool
    metadata: Optional[ApkMetadata]


@dataclass
class BuildVerificationResult:
    success: bool
    command: Optional[CommandResult]
    artifacts: List[ArtifactRecord]
    failures: List[str]


def gradle_argv(wrapper_path: Path, tasks: Sequence[str]) -> List[str]:
    if not tasks or any(not _TASK_RE.fullmatch(task) for task in tasks):
        raise ContractError(f"Unsafe or empty Gradle task list: {list(tasks)}")
    args = [str(wrapper_path), *tasks, "--no-daemon", "--stacktrace"]
    if os.name == "nt" and wrapper_path.suffix.casefold() in (".bat", ".cmd"):
        command_line = subprocess.list2cmdline(args)
        return ["cmd.exe", "/d", "/s", "/c", command_line]
    return args


class ApkMetadataReader:
    def __init__(self, runner: ProcessRunner, android_sdk: Optional[str] = None):
        self.runner = runner
        self.android_sdk = Path(android_sdk).resolve() if android_sdk else None

    def _sdk_roots(self) -> List[Path]:
        roots = []
        for value in (
            str(self.android_sdk) if self.android_sdk else None,
            os.environ.get("ANDROID_SDK_ROOT"),
            os.environ.get("ANDROID_HOME"),
        ):
            if value:
                path = Path(value).resolve()
                if path not in roots:
                    roots.append(path)
        return roots

    def _find_apkanalyzer(self) -> Optional[Path]:
        direct = shutil.which("apkanalyzer") or shutil.which("apkanalyzer.bat")
        if direct:
            return Path(direct)
        candidates = []
        for root in self._sdk_roots():
            candidates.extend(root.glob("cmdline-tools/*/bin/apkanalyzer*"))
            candidates.extend(root.glob("tools/bin/apkanalyzer*"))
        files = [path for path in candidates if path.is_file()]
        return sorted(files, reverse=True)[0] if files else None

    def _find_aapt(self) -> Optional[Path]:
        direct = shutil.which("aapt2") or shutil.which("aapt") or shutil.which("aapt2.exe") or shutil.which("aapt.exe")
        if direct:
            return Path(direct)
        candidates = []
        for root in self._sdk_roots():
            candidates.extend(root.glob("build-tools/*/aapt2*"))
            candidates.extend(root.glob("build-tools/*/aapt*"))
        files = [path for path in candidates if path.is_file()]
        return sorted(files, reverse=True)[0] if files else None

    def read(self, apk_path: Path, log_dir: Path) -> ApkMetadata:
        analyzer = self._find_apkanalyzer()
        if analyzer:
            values: Dict[str, Optional[str]] = {}
            for key, command in (
                ("package_name", [str(analyzer), "manifest", "application-id", str(apk_path)]),
                ("version_name", [str(analyzer), "manifest", "version-name", str(apk_path)]),
                ("version_code", [str(analyzer), "manifest", "version-code", str(apk_path)]),
            ):
                result = self.runner.run(command, cwd=apk_path.parent, log_path=log_dir / f"apkanalyzer-{key}.log", wall_timeout=60, idle_timeout=30)
                if not result.success:
                    break
                values[key] = result.stdout.strip() or None
            if values.get("package_name"):
                return ApkMetadata(
                    package_name=str(values["package_name"]),
                    version_name=values.get("version_name"),
                    version_code=values.get("version_code"),
                    reader=str(analyzer),
                )

        aapt = self._find_aapt()
        if aapt:
            result = self.runner.run([str(aapt), "dump", "badging", str(apk_path)], cwd=apk_path.parent, log_path=log_dir / "aapt-badging.log", wall_timeout=60, idle_timeout=30)
            if result.success:
                match = re.search(r"package:\s+name='([^']+)'\s+versionCode='([^']*)'\s+versionName='([^']*)'", result.stdout)
                if match:
                    return ApkMetadata(
                        package_name=match.group(1),
                        version_code=match.group(2) or None,
                        version_name=match.group(3) or None,
                        reader=str(aapt),
                    )
        raise VerificationError(
            "APK metadata reader is unavailable or failed. Install Android SDK cmdline-tools/build-tools; metadata is not guessed."
        )


class BuildVerifier:
    def __init__(
        self,
        runner: Optional[ProcessRunner] = None,
        android_sdk: Optional[str] = None,
        *,
        environment: Optional[Dict[str, str]] = None,
    ):
        self.runner = runner or ProcessRunner()
        self.metadata_reader = ApkMetadataReader(self.runner, android_sdk)
        self.environment = dict(environment or {})

    @staticmethod
    def _verify_archive(path: Path) -> None:
        try:
            with zipfile.ZipFile(path, "r") as archive:
                corrupt = archive.testzip()
                if corrupt:
                    raise VerificationError(f"Artifact archive contains corrupt member: {corrupt}")
                if path.suffix.casefold() == ".apk" and "AndroidManifest.xml" not in archive.namelist():
                    raise VerificationError("APK archive is missing AndroidManifest.xml.")
        except zipfile.BadZipFile as exc:
            raise VerificationError(f"Artifact is not a valid ZIP/APK archive: {path}") from exc

    def run(self, execution_root: Path, contract: SealedContract, log_dir: Path) -> BuildVerificationResult:
        failures: List[str] = []
        artifacts: List[ArtifactRecord] = []
        command_result: Optional[CommandResult] = None
        log_dir.mkdir(parents=True, exist_ok=True)

        if not contract.build_wrapper or not contract.build_tasks:
            failures.append("Exact build wrapper/tasks are absent; source-changing contracts cannot pass desktop verification.")
            return BuildVerificationResult(False, None, [], failures)
        wrapper = safe_join(execution_root, contract.build_wrapper)
        if not wrapper.is_file():
            failures.append(f"Build wrapper is missing: {contract.build_wrapper}")
            return BuildVerificationResult(False, None, [], failures)

        argv = gradle_argv(wrapper, contract.build_tasks)
        command_result = self.runner.run(
            argv,
            cwd=execution_root,
            env=self.environment,
            log_path=log_dir / "build.log",
        )
        if not command_result.success:
            failures.append(
                f"Build failed: returncode={command_result.returncode}, timeout={command_result.timeout_kind}"
            )
            return BuildVerificationResult(False, command_result, [], failures)

        for spec in contract.artifacts:
            path = safe_join(execution_root, spec.relative_path)
            if not path.is_file() or path.stat().st_size <= 0:
                failures.append(f"Expected artifact is missing or empty: {spec.relative_path}")
                continue
            try:
                self._verify_archive(path)
                metadata = None
                if spec.require_apk_metadata:
                    metadata = self.metadata_reader.read(path, log_dir)
                    if spec.package_name and metadata.package_name != spec.package_name:
                        raise VerificationError(
                            f"APK package mismatch: expected {spec.package_name}, got {metadata.package_name}"
                        )
                    if spec.version_name and metadata.version_name != spec.version_name:
                        raise VerificationError(
                            f"APK versionName mismatch: expected {spec.version_name}, got {metadata.version_name}"
                        )
                    if spec.version_code and metadata.version_code != str(spec.version_code):
                        raise VerificationError(
                            f"APK versionCode mismatch: expected {spec.version_code}, got {metadata.version_code}"
                        )
                artifacts.append(ArtifactRecord(
                    relative_path=spec.relative_path,
                    absolute_path=str(path),
                    size_bytes=path.stat().st_size,
                    sha256=sha256_file(path),
                    archive_integrity=True,
                    metadata=metadata,
                ))
            except VerificationError as exc:
                failures.append(str(exc))
        success = not failures and len(artifacts) == len(contract.artifacts)
        result = BuildVerificationResult(success, command_result, artifacts, failures)
        atomic_write_json(log_dir / "desktop-verification.json", {
            "success": result.success,
            "command": asdict(command_result) if command_result else None,
            "artifacts": [asdict(item) for item in artifacts],
            "failures": failures,
        })
        return result
