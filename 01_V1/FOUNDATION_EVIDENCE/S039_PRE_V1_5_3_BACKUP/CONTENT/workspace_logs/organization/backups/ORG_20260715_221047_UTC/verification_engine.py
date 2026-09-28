from dataclasses import dataclass, field
from hashlib import sha256
from pathlib import Path
import argparse
import json
import zipfile
from typing import Any, Dict, List, Optional, Sequence


@dataclass
class VerificationCheck:
    name: str
    passed: bool
    evidence: str


@dataclass
class VerificationResult:
    success: bool
    checks: List[VerificationCheck] = field(default_factory=list)
    failures: List[str] = field(default_factory=list)

    @property
    def evidence(self) -> List[str]:
        return [
            f"{check.name}: {check.evidence}"
            for check in self.checks
            if check.passed
        ]


class VerificationEngine:
    """Performs deterministic desktop verification.

    v1.0 verifies:
    - applied source changes still exist and match recorded hashes
    - Gradle build logs report success
    - produced artifacts exist, retain their recorded hashes, and are valid
      ZIP/APK containers

    It does not perform device, ADB, UI, audio, or runtime verification.
    """

    ARCHIVE_EXTENSIONS = {
        ".apk",
        ".aab",
        ".aar",
        ".jar",
        ".zip",
    }

    def __init__(self, max_text_file_size: int = 4 * 1024 * 1024):
        self.max_text_file_size = max_text_file_size

    @staticmethod
    def _digest_file(path: Path) -> str:
        digest = sha256()

        with path.open("rb") as file:
            for chunk in iter(lambda: file.read(1024 * 1024), b""):
                digest.update(chunk)

        return digest.hexdigest().upper()

    @staticmethod
    def _task_type(task: Any) -> str:
        value = getattr(task, "task_type", "")
        return str(getattr(value, "value", value))

    @staticmethod
    def _task_status(task: Any) -> str:
        value = getattr(task, "status", "")
        return str(getattr(value, "value", value))

    @staticmethod
    def _resolve_project_path(
        project_root: Path,
        value: str,
    ) -> Path:
        path = Path(value)
        target = path.resolve() if path.is_absolute() else (
            project_root / path
        ).resolve()

        try:
            target.relative_to(project_root)
        except ValueError as error:
            raise ValueError(
                f"Verification target escapes project root: {value}"
            ) from error

        return target

    @staticmethod
    def _resolve_external_path(value: str) -> Path:
        return Path(value).resolve()

    def verify_source(
        self,
        project_root: str,
        relative_path: str,
        *,
        expected_sha256: Optional[str] = None,
        required_text: Optional[Sequence[str]] = None,
        expected_occurrences: int = 1,
    ) -> List[VerificationCheck]:
        root = Path(project_root).resolve()
        target = self._resolve_project_path(root, relative_path)
        checks: List[VerificationCheck] = []

        if not target.is_file():
            return [
                VerificationCheck(
                    name=f"Source exists: {relative_path}",
                    passed=False,
                    evidence=f"Missing file: {target}",
                )
            ]

        data = target.read_bytes()
        checks.append(
            VerificationCheck(
                name=f"Source exists: {relative_path}",
                passed=True,
                evidence=f"{len(data)} bytes",
            )
        )

        if expected_sha256:
            actual_hash = self._digest_file(target)
            expected = expected_sha256.strip().upper()
            checks.append(
                VerificationCheck(
                    name=f"Source hash: {relative_path}",
                    passed=actual_hash == expected,
                    evidence=(
                        actual_hash
                        if actual_hash == expected
                        else f"expected {expected}, found {actual_hash}"
                    ),
                )
            )

        if required_text:
            if len(data) > self.max_text_file_size:
                checks.append(
                    VerificationCheck(
                        name=f"Source content: {relative_path}",
                        passed=False,
                        evidence="File exceeds desktop text verification limit.",
                    )
                )
                return checks

            try:
                text = data.decode("utf-8")
            except UnicodeDecodeError:
                checks.append(
                    VerificationCheck(
                        name=f"Source content: {relative_path}",
                        passed=False,
                        evidence="File is not valid UTF-8 text.",
                    )
                )
                return checks

            for index, snippet in enumerate(required_text, start=1):
                occurrences = text.count(snippet)
                checks.append(
                    VerificationCheck(
                        name=(
                            f"Source content {index}: {relative_path}"
                        ),
                        passed=occurrences == expected_occurrences,
                        evidence=(
                            f"found {occurrences} exact occurrence(s)"
                        ),
                    )
                )

        return checks

    def verify_build_log(self, log_path: str) -> List[VerificationCheck]:
        path = self._resolve_external_path(log_path)

        if not path.is_file():
            return [
                VerificationCheck(
                    name="Build log exists",
                    passed=False,
                    evidence=f"Missing build log: {path}",
                )
            ]

        text = path.read_text(
            encoding="utf-8",
            errors="replace",
        )
        successful = (
            "BUILD SUCCESSFUL" in text
            and "BUILD FAILED" not in text
        )

        return [
            VerificationCheck(
                name="Build log exists",
                passed=True,
                evidence=str(path),
            ),
            VerificationCheck(
                name="Gradle build result",
                passed=successful,
                evidence=(
                    "BUILD SUCCESSFUL"
                    if successful
                    else "Build log does not contain a clean success result."
                ),
            ),
        ]

    def verify_artifact(
        self,
        artifact_path: str,
        *,
        expected_sha256: Optional[str] = None,
    ) -> List[VerificationCheck]:
        path = self._resolve_external_path(artifact_path)
        checks: List[VerificationCheck] = []

        if not path.is_file():
            return [
                VerificationCheck(
                    name="Artifact exists",
                    passed=False,
                    evidence=f"Missing artifact: {path}",
                )
            ]

        size = path.stat().st_size
        checks.append(
            VerificationCheck(
                name="Artifact exists",
                passed=size > 0,
                evidence=f"{path} | {size} bytes",
            )
        )

        actual_hash = self._digest_file(path)
        if expected_sha256:
            expected = expected_sha256.strip().upper()
            checks.append(
                VerificationCheck(
                    name="Artifact SHA-256",
                    passed=actual_hash == expected,
                    evidence=(
                        actual_hash
                        if actual_hash == expected
                        else f"expected {expected}, found {actual_hash}"
                    ),
                )
            )
        else:
            checks.append(
                VerificationCheck(
                    name="Artifact SHA-256",
                    passed=True,
                    evidence=actual_hash,
                )
            )

        if path.suffix.lower() in self.ARCHIVE_EXTENSIONS:
            try:
                with zipfile.ZipFile(path, "r") as archive:
                    names = archive.namelist()
                    bad_entry = archive.testzip()
            except (OSError, zipfile.BadZipFile) as error:
                checks.append(
                    VerificationCheck(
                        name="Artifact archive integrity",
                        passed=False,
                        evidence=str(error),
                    )
                )
                return checks

            checks.append(
                VerificationCheck(
                    name="Artifact archive integrity",
                    passed=bad_entry is None and bool(names),
                    evidence=(
                        f"{len(names)} entries"
                        if bad_entry is None
                        else f"Corrupt entry: {bad_entry}"
                    ),
                )
            )

            if path.suffix.lower() == ".apk":
                has_manifest = "AndroidManifest.xml" in names
                has_dex = any(
                    name.startswith("classes")
                    and name.endswith(".dex")
                    for name in names
                )
                checks.append(
                    VerificationCheck(
                        name="APK structure",
                        passed=has_manifest and has_dex,
                        evidence=(
                            f"manifest={has_manifest}, dex={has_dex}"
                        ),
                    )
                )

        return checks

    @staticmethod
    def _collect_failures(
        checks: Sequence[VerificationCheck],
    ) -> List[str]:
        return [
            f"{check.name}: {check.evidence}"
            for check in checks
            if not check.passed
        ]

    def verify_queue(
        self,
        project_root: str,
        queue: Any,
        verification_task: Any,
    ) -> VerificationResult:
        checks: List[VerificationCheck] = []
        source_evidence_found = False
        build_evidence_found = False

        for task in getattr(queue, "tasks", []):
            if self._task_status(task) != "COMPLETED":
                continue

            task_type = self._task_type(task)
            payload = getattr(task, "payload", {}) or {}

            if task_type == "MODIFY_FILE":
                applied_changes = payload.get(
                    "applied_changes",
                    [],
                )
                if isinstance(applied_changes, dict):
                    applied_changes = [applied_changes]

                for change in applied_changes:
                    if not isinstance(change, dict):
                        continue

                    relative_path = str(
                        change.get("relative_path", "")
                    ).strip()
                    if not relative_path:
                        continue

                    source_evidence_found = True
                    required_text = []

                    new_text = change.get("new_text")
                    if isinstance(new_text, str) and new_text:
                        required_text.append(new_text)

                    checks.extend(
                        self.verify_source(
                            project_root,
                            relative_path,
                            expected_sha256=change.get(
                                "after_sha256"
                            ),
                            required_text=required_text,
                            expected_occurrences=int(
                                change.get(
                                    "expected_occurrences",
                                    1,
                                )
                            ),
                        )
                    )

            if task_type == "BUILD":
                build_result = payload.get(
                    "build_result",
                    {},
                )
                if not isinstance(build_result, dict):
                    continue

                log_path = str(
                    build_result.get("log_path", "")
                ).strip()
                if log_path:
                    build_evidence_found = True
                    checks.extend(
                        self.verify_build_log(log_path)
                    )

                artifacts = build_result.get(
                    "artifacts",
                    [],
                )
                if isinstance(artifacts, dict):
                    artifacts = [artifacts]

                for artifact in artifacts:
                    if not isinstance(artifact, dict):
                        continue

                    artifact_path = str(
                        artifact.get("path", "")
                    ).strip()
                    if not artifact_path:
                        continue

                    build_evidence_found = True
                    checks.extend(
                        self.verify_artifact(
                            artifact_path,
                            expected_sha256=artifact.get(
                                "sha256"
                            ),
                        )
                    )

        if not source_evidence_found:
            checks.append(
                VerificationCheck(
                    name="Applied source evidence",
                    passed=False,
                    evidence=(
                        "No structured applied-change evidence was recorded."
                    ),
                )
            )

        if not build_evidence_found:
            checks.append(
                VerificationCheck(
                    name="Build evidence",
                    passed=False,
                    evidence=(
                        "No structured build log or artifact evidence "
                        "was recorded."
                    ),
                )
            )

        phone_forbidden = bool(
            getattr(
                verification_task,
                "payload",
                {},
            ).get("phone_forbidden", False)
        )
        description = str(
            getattr(
                verification_task,
                "description",
                "",
            )
        ).lower()

        if phone_forbidden and any(
            keyword in description
            for keyword in (
                "phone",
                "device",
                "adb",
                "logcat",
                "run app",
                "runtime",
            )
        ):
            checks.append(
                VerificationCheck(
                    name="Device verification policy",
                    passed=True,
                    evidence=(
                        "Runtime/device checks were intentionally skipped "
                        "because the approved goal required desktop-only "
                        "verification."
                    ),
                )
            )

        failures = self._collect_failures(checks)
        return VerificationResult(
            success=not failures,
            checks=checks,
            failures=failures,
        )

    @staticmethod
    def generate_report(result: VerificationResult) -> str:
        lines = [
            "=" * 70,
            "DESKTOP VERIFICATION RESULT",
            "=" * 70,
            f"Success: {result.success}",
            "",
        ]

        for check in result.checks:
            marker = "PASS" if check.passed else "FAIL"
            lines.append(
                f"[{marker}] {check.name}: {check.evidence}"
            )

        return "\n".join(lines)


def _main() -> int:
    parser = argparse.ArgumentParser(
        description="Deterministic desktop verification"
    )
    parser.add_argument("--project", required=True)
    parser.add_argument("--source", required=True)
    parser.add_argument("--source-sha256")
    parser.add_argument(
        "--contains",
        action="append",
        default=[],
    )
    parser.add_argument("--artifact", required=True)
    parser.add_argument("--artifact-sha256")
    parser.add_argument("--build-log", required=True)
    args = parser.parse_args()

    engine = VerificationEngine()
    checks = []
    checks.extend(
        engine.verify_source(
            args.project,
            args.source,
            expected_sha256=args.source_sha256,
            required_text=args.contains,
        )
    )
    checks.extend(
        engine.verify_build_log(args.build_log)
    )
    checks.extend(
        engine.verify_artifact(
            args.artifact,
            expected_sha256=args.artifact_sha256,
        )
    )

    failures = engine._collect_failures(checks)
    result = VerificationResult(
        success=not failures,
        checks=checks,
        failures=failures,
    )
    print(engine.generate_report(result))
    return 0 if result.success else 1


if __name__ == "__main__":
    raise SystemExit(_main())
