"""Exact build execution and deterministic artifact/APK verification."""

from __future__ import annotations

import os
import re
import shutil
import stat
import zipfile
from dataclasses import asdict, dataclass
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Dict, List, Optional, Sequence

from .errors import ContractError, VerificationError
from .io_utils import atomic_write_json, normalize_relative_path, safe_join, sha256_file, utc_now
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
class ArtifactBaseline:
    relative_path: str
    existed_before_build: bool
    size_bytes: Optional[int]
    sha256: Optional[str]
    mtime_ns: Optional[int]


@dataclass(frozen=True)
class ArtifactRecord:
    relative_path: str
    absolute_path: str
    size_bytes: int
    sha256: str
    archive_integrity: bool
    metadata: Optional[ApkMetadata]
    produced_by_current_build: bool
    existed_before_build: bool
    prebuild_sha256: Optional[str]
    mtime_ns: int
    ctime_ns: int
    file_id: str


@dataclass
class BuildVerificationResult:
    success: bool
    command: Optional[CommandResult]
    artifacts: List[ArtifactRecord]
    failures: List[str]
    prebuild_artifacts: List[ArtifactBaseline]


def _windows_batch_argv(executable: Path, arguments: Sequence[str]) -> List[str]:
    argv = [str(executable), *[str(value) for value in arguments]]
    if os.name == "nt" and executable.suffix.casefold() in (".bat", ".cmd"):
        # Keep the batch path and each argument as separate CreateProcess tokens.
        # Packing the entire command into one `/c` argument makes Python escape
        # the inner quotes as `\"`, which cmd.exe then treats as literal text.
        # `call` prevents `/s` from stripping the executable-path quotes while
        # preserving ProcessRunner's shell=False and process-tree controls.
        return ["cmd.exe", "/d", "/s", "/c", "call", *argv]
    return argv


def gradle_argv(wrapper_path: Path, tasks: Sequence[str]) -> List[str]:
    if not tasks or any(not _TASK_RE.fullmatch(task) for task in tasks):
        raise ContractError(f"Unsafe or empty Gradle task list: {list(tasks)}")
    return _windows_batch_argv(wrapper_path, [*tasks, "--no-daemon", "--stacktrace"])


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

    @staticmethod
    def _version_sort_key(path: Path) -> tuple:
        parts = re.split(r"([0-9]+)", str(path.parent.parent))
        return tuple((0, int(part)) if part.isdigit() else (1, part.casefold()) for part in parts)

    def _find_apkanalyzer(self) -> Optional[Path]:
        direct = shutil.which("apkanalyzer") or shutil.which("apkanalyzer.bat")
        if direct:
            return Path(direct)
        candidates = []
        for root in self._sdk_roots():
            candidates.extend(root.glob("cmdline-tools/*/bin/apkanalyzer*"))
            candidates.extend(root.glob("tools/bin/apkanalyzer*"))
        files = [path for path in candidates if path.is_file()]
        return sorted(files, key=self._version_sort_key, reverse=True)[0] if files else None

    def _find_aapt(self) -> Optional[Path]:
        direct = shutil.which("aapt2") or shutil.which("aapt") or shutil.which("aapt2.exe") or shutil.which("aapt.exe")
        if direct:
            return Path(direct)
        candidates = []
        for root in self._sdk_roots():
            candidates.extend(root.glob("build-tools/*/aapt2*"))
            candidates.extend(root.glob("build-tools/*/aapt*"))
        files = [path for path in candidates if path.is_file()]
        return sorted(files, key=self._version_sort_key, reverse=True)[0] if files else None

    def _run_tool(self, executable: Path, arguments: Sequence[str], *, apk_path: Path, log_path: Path) -> Optional[CommandResult]:
        try:
            return self.runner.run(
                _windows_batch_argv(executable, arguments),
                cwd=apk_path.parent,
                log_path=log_path,
                wall_timeout=60,
                idle_timeout=30,
            )
        except OSError as exc:
            atomic_write_json(log_path.with_suffix(log_path.suffix + ".launch-error.json"), {
                "schema": "workspace-v7-apk-metadata-launch-error-1",
                "created_utc": utc_now(),
                "executable": str(executable),
                "arguments": list(arguments),
                "error_type": type(exc).__name__,
                "message": str(exc),
            })
            return None

    def read(self, apk_path: Path, log_dir: Path) -> ApkMetadata:
        diagnostics: List[str] = []
        analyzer = self._find_apkanalyzer()
        if analyzer:
            values: Dict[str, Optional[str]] = {}
            analyzer_ok = True
            for key, arguments in (
                ("package_name", ["manifest", "application-id", str(apk_path)]),
                ("version_name", ["manifest", "version-name", str(apk_path)]),
                ("version_code", ["manifest", "version-code", str(apk_path)]),
            ):
                result = self._run_tool(
                    analyzer,
                    arguments,
                    apk_path=apk_path,
                    log_path=log_dir / f"apkanalyzer-{key}.log",
                )
                if result is None:
                    diagnostics.append(f"apkanalyzer {key} launch failed")
                    analyzer_ok = False
                    break
                if not result.success:
                    diagnostics.append(
                        f"apkanalyzer {key} failed: returncode={result.returncode}, timeout={result.timeout_kind}"
                    )
                    analyzer_ok = False
                    break
                values[key] = result.stdout.strip() or None
            if analyzer_ok and values.get("package_name"):
                return ApkMetadata(
                    package_name=str(values["package_name"]),
                    version_name=values.get("version_name"),
                    version_code=values.get("version_code"),
                    reader=str(analyzer),
                )
            if analyzer_ok:
                diagnostics.append("apkanalyzer returned an empty package name")

        aapt = self._find_aapt()
        if aapt:
            result = self._run_tool(
                aapt,
                ["dump", "badging", str(apk_path)],
                apk_path=apk_path,
                log_path=log_dir / "aapt-badging.log",
            )
            if result is None:
                diagnostics.append("aapt launch failed")
            elif result.success:
                package_line = next((line for line in result.stdout.splitlines() if line.startswith("package:")), "")
                attributes = dict(re.findall(r"([A-Za-z0-9_]+)='([^']*)'", package_line))
                if attributes.get("name"):
                    return ApkMetadata(
                        package_name=attributes["name"],
                        version_code=attributes.get("versionCode") or None,
                        version_name=attributes.get("versionName") or None,
                        reader=str(aapt),
                    )
                diagnostics.append("aapt output omitted package metadata")
            else:
                diagnostics.append(
                    f"aapt failed: returncode={result.returncode}, timeout={result.timeout_kind}"
                )

        detail = "; ".join(diagnostics) if diagnostics else "no metadata tool was found"
        raise VerificationError(
            "APK metadata reader is unavailable or failed. Install Android SDK cmdline-tools/build-tools; "
            f"metadata is not guessed. Details: {detail}"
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
    def _fingerprint(path: Path) -> Dict[str, object]:
        if path.is_symlink():
            raise VerificationError(f"Artifact must not be a symbolic link: {path}")
        try:
            information = path.stat()
        except OSError as exc:
            raise VerificationError(f"Artifact cannot be stat-ed: {path}: {exc}") from exc
        if not stat.S_ISREG(information.st_mode):
            raise VerificationError(f"Artifact is not a regular file: {path}")
        try:
            digest = sha256_file(path)
        except OSError as exc:
            raise VerificationError(f"Artifact cannot be read completely: {path}: {exc}") from exc
        return {
            "size_bytes": int(information.st_size),
            "sha256": digest,
            "mtime_ns": int(information.st_mtime_ns),
            "ctime_ns": int(information.st_ctime_ns),
            "device": int(information.st_dev),
            "inode": int(information.st_ino),
        }

    @staticmethod
    def _validate_member_name(name: str) -> str:
        if not name or "\x00" in name or "\\" in name:
            raise VerificationError(f"Unsafe archive member path: {name!r}")
        candidate = name[:-1] if name.endswith("/") else name
        if not candidate:
            return name
        if candidate.startswith("/") or PureWindowsPath(candidate).is_absolute():
            raise VerificationError(f"Unsafe archive member path: {name!r}")
        normalized = PurePosixPath(candidate)
        if any(part in ("", ".", "..") for part in normalized.parts):
            raise VerificationError(f"Unsafe archive member path: {name!r}")
        return normalized.as_posix() + ("/" if name.endswith("/") else "")

    @classmethod
    def _verify_archive(cls, path: Path, *, require_apk: bool = False) -> None:
        try:
            with zipfile.ZipFile(path, "r") as archive:
                seen: set[str] = set()
                file_members = 0
                for info in archive.infolist():
                    normalized = cls._validate_member_name(info.filename)
                    if normalized in seen:
                        raise VerificationError(f"Artifact archive contains duplicate member: {info.filename}")
                    seen.add(normalized)
                    unix_mode = (info.external_attr >> 16) & 0xFFFF
                    if unix_mode and stat.S_ISLNK(unix_mode):
                        raise VerificationError(f"Artifact archive contains symbolic-link member: {info.filename}")
                    if not info.is_dir():
                        file_members += 1
                if file_members == 0:
                    raise VerificationError("Artifact archive contains no files.")
                corrupt = archive.testzip()
                if corrupt:
                    raise VerificationError(f"Artifact archive contains corrupt member: {corrupt}")
                if require_apk and "AndroidManifest.xml" not in seen:
                    raise VerificationError("APK archive is missing AndroidManifest.xml.")
        except (zipfile.BadZipFile, zipfile.LargeZipFile, EOFError, OSError) as exc:
            raise VerificationError(f"Artifact is not a valid readable ZIP/APK archive: {path}: {exc}") from exc

    @staticmethod
    def _validate_specs(contract: SealedContract) -> List[str]:
        failures: List[str] = []
        seen: set[str] = set()
        target_paths = {normalize_relative_path(target.path).casefold() for target in contract.targets}
        wrapper = normalize_relative_path(contract.build_wrapper).casefold() if contract.build_wrapper else None
        for spec in contract.artifacts:
            try:
                normalized = normalize_relative_path(spec.relative_path)
            except Exception as exc:
                failures.append(f"Invalid artifact path {spec.relative_path!r}: {exc}")
                continue
            key = normalized.casefold()
            if key in seen:
                failures.append(f"Duplicate artifact path is forbidden: {normalized}")
            seen.add(key)
            if key in target_paths:
                failures.append(f"Artifact path must not overlap a source target: {normalized}")
            if wrapper and key == wrapper:
                failures.append(f"Artifact path must not overlap the build wrapper: {normalized}")
            if PurePosixPath(normalized).parts[0].casefold() == ".git":
                failures.append(f"Artifact path must not target Git metadata: {normalized}")
            has_identity = any((spec.package_name, spec.version_name, spec.version_code))
            if has_identity and not spec.require_apk_metadata:
                failures.append(
                    f"Artifact identity was sealed without mandatory APK metadata verification: {normalized}"
                )
            if spec.require_apk_metadata and Path(normalized).suffix.casefold() != ".apk":
                failures.append(f"APK metadata verification requires an .apk artifact path: {normalized}")
        return failures

    @classmethod
    def _prepare_artifacts(
        cls,
        execution_root: Path,
        contract: SealedContract,
        log_dir: Path,
    ) -> List[ArtifactBaseline]:
        baselines: List[ArtifactBaseline] = []
        for spec in contract.artifacts:
            normalized = normalize_relative_path(spec.relative_path)
            path = safe_join(execution_root, normalized)
            if path.is_symlink():
                raise VerificationError(f"Pre-existing artifact path is a symbolic link: {normalized}")
            if path.exists():
                if not path.is_file():
                    raise VerificationError(f"Pre-existing artifact path is not a regular file: {normalized}")
                fingerprint = cls._fingerprint(path)
                baselines.append(ArtifactBaseline(
                    relative_path=normalized,
                    existed_before_build=True,
                    size_bytes=int(fingerprint["size_bytes"]),
                    sha256=str(fingerprint["sha256"]),
                    mtime_ns=int(fingerprint["mtime_ns"]),
                ))
                path.unlink()
            else:
                baselines.append(ArtifactBaseline(
                    relative_path=normalized,
                    existed_before_build=False,
                    size_bytes=None,
                    sha256=None,
                    mtime_ns=None,
                ))
        atomic_write_json(log_dir / "prebuild-artifacts.json", {
            "schema": "workspace-v7-prebuild-artifacts-1",
            "created_utc": utc_now(),
            "artifacts": [asdict(item) for item in baselines],
            "policy": "Every sealed output is removed before the build so a stale file cannot satisfy verification.",
        })
        return baselines

    @staticmethod
    def _write_result(log_dir: Path, result: BuildVerificationResult) -> None:
        atomic_write_json(log_dir / "desktop-verification.json", {
            "schema": "workspace-v7-desktop-verification-2",
            "created_utc": utc_now(),
            "success": result.success,
            "command": asdict(result.command) if result.command else None,
            "prebuild_artifacts": [asdict(item) for item in result.prebuild_artifacts],
            "artifacts": [asdict(item) for item in result.artifacts],
            "failures": result.failures,
        })

    def run(self, execution_root: Path, contract: SealedContract, log_dir: Path) -> BuildVerificationResult:
        failures: List[str] = []
        artifacts: List[ArtifactRecord] = []
        baselines: List[ArtifactBaseline] = []
        command_result: Optional[CommandResult] = None
        execution_root = Path(execution_root).resolve()
        log_dir.mkdir(parents=True, exist_ok=True)

        def finish() -> BuildVerificationResult:
            result = BuildVerificationResult(
                success=not failures and len(artifacts) == len(contract.artifacts),
                command=command_result,
                artifacts=artifacts,
                failures=failures,
                prebuild_artifacts=baselines,
            )
            self._write_result(log_dir, result)
            return result

        if not contract.build_wrapper or not contract.build_tasks:
            failures.append("Exact build wrapper/tasks are absent; source-changing contracts cannot pass desktop verification.")
            return finish()

        failures.extend(self._validate_specs(contract))
        if failures:
            return finish()

        try:
            wrapper = safe_join(execution_root, contract.build_wrapper)
        except Exception as exc:
            failures.append(f"Build wrapper path is invalid: {exc}")
            return finish()
        if wrapper.is_symlink():
            failures.append(f"Build wrapper must not be a symbolic link: {contract.build_wrapper}")
            return finish()
        if not wrapper.is_file():
            failures.append(f"Build wrapper is missing: {contract.build_wrapper}")
            return finish()

        try:
            baselines = self._prepare_artifacts(execution_root, contract, log_dir)
        except VerificationError as exc:
            failures.append(str(exc))
            return finish()

        try:
            argv = gradle_argv(wrapper, contract.build_tasks)
        except ContractError as exc:
            failures.append(str(exc))
            return finish()

        try:
            command_result = self.runner.run(
                argv,
                cwd=execution_root,
                env=self.environment,
                log_path=log_dir / "build.log",
            )
        except (OSError, ValueError) as exc:
            failures.append(f"Build process could not be launched safely: {type(exc).__name__}: {exc}")
            return finish()
        if not command_result.success:
            failures.append(
                f"Build failed: returncode={command_result.returncode}, timeout={command_result.timeout_kind}"
            )
            return finish()

        baseline_by_path = {item.relative_path: item for item in baselines}
        for spec in contract.artifacts:
            normalized = normalize_relative_path(spec.relative_path)
            path = safe_join(execution_root, normalized)
            baseline = baseline_by_path[normalized]
            if path.is_symlink():
                failures.append(f"Artifact must not be a symbolic link: {normalized}")
                continue
            if not path.is_file():
                failures.append(f"Expected artifact is missing: {normalized}")
                continue
            try:
                initial = self._fingerprint(path)
                if int(initial["size_bytes"]) <= 0:
                    raise VerificationError(f"Expected artifact is empty: {normalized}")
                require_apk = path.suffix.casefold() == ".apk" or spec.require_apk_metadata
                self._verify_archive(path, require_apk=require_apk)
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
                final = self._fingerprint(path)
                if final != initial:
                    raise VerificationError(
                        f"Artifact changed while it was being verified: {normalized}"
                    )
                artifacts.append(ArtifactRecord(
                    relative_path=normalized,
                    absolute_path=str(path),
                    size_bytes=int(final["size_bytes"]),
                    sha256=str(final["sha256"]),
                    archive_integrity=True,
                    metadata=metadata,
                    produced_by_current_build=True,
                    existed_before_build=baseline.existed_before_build,
                    prebuild_sha256=baseline.sha256,
                    mtime_ns=int(final["mtime_ns"]),
                    ctime_ns=int(final["ctime_ns"]),
                    file_id=f"{final['device']}:{final['inode']}",
                ))
            except VerificationError as exc:
                failures.append(str(exc))
        return finish()
