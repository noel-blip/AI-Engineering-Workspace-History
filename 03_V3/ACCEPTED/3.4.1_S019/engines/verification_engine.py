from dataclasses import dataclass, field
from hashlib import sha256
from pathlib import Path
import argparse
import json
import zipfile
from typing import Any, Dict, List, Optional, Sequence

from support.git_engine import GitEngine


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

    @staticmethod
    def _checkpoint_payload(queue: Any) -> Dict[str, Any]:
        for task in getattr(queue, "tasks", []):
            task_type = VerificationEngine._task_type(task).upper()
            status = VerificationEngine._task_status(task).upper()
            if task_type != "GIT_CHECKPOINT" or status != "COMPLETED":
                continue
            payload = getattr(task, "payload", {}) or {}
            checkpoint = payload.get("checkpoint", {})
            if isinstance(checkpoint, dict) and checkpoint.get("commit"):
                return checkpoint
        return {}

    @staticmethod
    def _latest_applied_changes(queue: Any) -> List[Dict[str, Any]]:
        latest: Dict[str, Dict[str, Any]] = {}
        order: List[str] = []

        for task in getattr(queue, "tasks", []):
            if VerificationEngine._task_status(task).upper() != "COMPLETED":
                continue
            payload = getattr(task, "payload", {}) or {}
            for key in ("applied_changes", "repair_changes"):
                values = payload.get(key, [])
                if isinstance(values, dict):
                    values = [values]
                for change in values:
                    if not isinstance(change, dict):
                        continue
                    path = str(
                        change.get("relative_path", "")
                    ).strip().replace("\\", "/")
                    if not path:
                        continue
                    if path not in latest:
                        order.append(path)
                    latest[path] = change

        return [latest[path] for path in order]

    @staticmethod
    def _completed_reviewed_sources(
        queue: Any,
    ) -> List[Dict[str, Any]]:
        reviewed: List[Dict[str, Any]] = []
        for task in getattr(queue, "tasks", []):
            if VerificationEngine._task_type(task).upper() != "CODE_REVIEW":
                continue
            if VerificationEngine._task_status(task).upper() != "COMPLETED":
                continue
            payload = getattr(task, "payload", {}) or {}
            values = payload.get("reviewed_sources", [])
            if isinstance(values, dict):
                values = [values]
            reviewed.extend(
                value
                for value in values
                if isinstance(value, dict)
            )
        return reviewed

    @staticmethod
    def _completed_code_review(queue: Any) -> Optional[Dict[str, Any]]:
        reviews: List[Dict[str, Any]] = []
        for task in getattr(queue, "tasks", []):
            if VerificationEngine._task_type(task).upper() != "CODE_REVIEW":
                continue
            if VerificationEngine._task_status(task).upper() != "COMPLETED":
                continue
            payload = getattr(task, "payload", {}) or {}
            result = payload.get("review_result", {})
            if isinstance(result, dict):
                reviews.append(result)
        return reviews[-1] if reviews else None

    @staticmethod
    def _generated_artifact_paths(
        project_root: str,
        queue: Any,
        repo_root: Path,
    ) -> set[str]:
        """Return build artifacts that are legitimate generated changes.

        Generated APK/AAB/JAR files are build evidence, not unintended source
        edits. They may still appear in Git status when a project does not
        ignore build outputs, so scope verification must explicitly permit
        only artifacts recorded by completed BUILD tasks.
        """

        selected_root = Path(project_root).resolve()
        allowed: set[str] = set()

        for task in getattr(queue, "tasks", []):
            if VerificationEngine._task_status(task).upper() != "COMPLETED":
                continue
            if VerificationEngine._task_type(task).upper() != "BUILD":
                continue

            payload = getattr(task, "payload", {}) or {}
            result = payload.get("build_result", {})
            if not isinstance(result, dict):
                continue

            artifacts = result.get("artifacts", [])
            if isinstance(artifacts, dict):
                artifacts = [artifacts]

            for artifact in artifacts:
                if not isinstance(artifact, dict):
                    continue

                value = str(artifact.get("path", "")).strip()
                if not value:
                    relative = str(
                        artifact.get("relative_path", "")
                    ).strip()
                    if relative:
                        value = str(selected_root / relative)
                if not value:
                    continue

                artifact_path = Path(value)
                if not artifact_path.is_absolute():
                    artifact_path = selected_root / artifact_path
                artifact_path = artifact_path.resolve()

                try:
                    allowed.add(
                        artifact_path.relative_to(repo_root).as_posix()
                    )
                except ValueError:
                    # Artifacts outside the checkpoint repository cannot
                    # affect repository scope and therefore need no allowance.
                    continue

        return allowed

    def _verify_scope(
        self,
        project_root: str,
        queue: Any,
        changes: Sequence[Dict[str, Any]],
    ) -> List[VerificationCheck]:
        checkpoint = self._checkpoint_payload(queue)
        if not checkpoint:
            return [
                VerificationCheck(
                    name="Git change-scope baseline",
                    passed=False,
                    evidence="No completed checkpoint payload was recorded.",
                )
            ]

        commit = str(checkpoint.get("commit", "")).strip()
        repo_root = Path(
            str(checkpoint.get("repo_root", ""))
        ).resolve()
        selected_root = Path(project_root).resolve()

        expected: set[str] = set()
        for change in changes:
            relative_path = str(
                change.get("relative_path", "")
            ).strip()
            if not relative_path:
                continue
            actual = (selected_root / relative_path).resolve()
            try:
                expected.add(actual.relative_to(repo_root).as_posix())
            except ValueError:
                return [
                    VerificationCheck(
                        name="Git change-scope mapping",
                        passed=False,
                        evidence=(
                            f"Approved target is outside checkpoint repository: "
                            f"{relative_path}"
                        ),
                    )
                ]

        try:
            changed = set(
                GitEngine().changed_paths_since_checkpoint(
                    project_root,
                    commit,
                )
            )
        except Exception as error:
            return [
                VerificationCheck(
                    name="Git change-scope inspection",
                    passed=False,
                    evidence=str(error),
                )
            ]

        allowed_generated = self._generated_artifact_paths(
            project_root,
            queue,
            repo_root,
        )
        missing = sorted(expected.difference(changed))
        unexpected = sorted(
            changed.difference(expected).difference(allowed_generated)
        )

        target_scope_check = (
            VerificationCheck(
                name="Approved target files changed",
                passed=not missing,
                evidence=(
                    ", ".join(sorted(expected))
                    if expected and not missing
                    else (
                        "No source change was required by the approved "
                        "verification-only lifecycle."
                        if not expected
                        else "Missing from checkpoint diff: "
                        + ", ".join(missing)
                    )
                ),
            )
        )

        return [
            VerificationCheck(
                name="Recorded generated artifacts allowed",
                passed=True,
                evidence=(
                    ", ".join(sorted(allowed_generated))
                    if allowed_generated
                    else "No generated repository artifacts required an allowance."
                ),
            ),
            target_scope_check,
            VerificationCheck(
                name="No unintended repository files changed",
                passed=not unexpected,
                evidence=(
                    "Only approved source changes and recorded generated "
                    "artifacts differ from the checkpoint."
                    if not unexpected
                    else "Unexpected changes: " + ", ".join(unexpected)
                ),
            ),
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

        latest_changes = self._latest_applied_changes(queue)
        reviewed_sources = self._completed_reviewed_sources(queue)

        for change in latest_changes:
            relative_path = str(
                change.get("relative_path", "")
            ).strip()
            if not relative_path:
                continue

            source_evidence_found = True
            required_text: List[str] = []
            new_text = change.get("new_text")
            if isinstance(new_text, str) and new_text:
                required_text.append(new_text)

            checks.extend(
                self.verify_source(
                    project_root,
                    relative_path,
                    expected_sha256=change.get("after_sha256"),
                    required_text=required_text,
                    expected_occurrences=int(
                        change.get("expected_occurrences", 1)
                    ),
                )
            )

        if not latest_changes:
            for source in reviewed_sources:
                relative_path = str(
                    source.get("relative_path", "")
                ).strip()
                if not relative_path:
                    continue
                source_evidence_found = True
                checks.extend(
                    self.verify_source(
                        project_root,
                        relative_path,
                        expected_sha256=source.get("sha256"),
                    )
                )

        review = self._completed_code_review(queue)
        checks.append(
            VerificationCheck(
                name="Semantic post-implementation code review",
                passed=bool(review and review.get("approved")),
                evidence=(
                    str(review.get("summary", "Approved"))
                    if review and review.get("approved")
                    else "No completed approved code review was recorded."
                ),
            )
        )

        for task in getattr(queue, "tasks", []):
            if self._task_status(task).upper() != "COMPLETED":
                continue

            if self._task_type(task).upper() != "BUILD":
                continue

            payload = getattr(task, "payload", {}) or {}
            build_result = payload.get("build_result", {})
            if not isinstance(build_result, dict):
                continue

            log_path = str(build_result.get("log_path", "")).strip()
            if log_path:
                build_evidence_found = True
                checks.extend(self.verify_build_log(log_path))

            artifacts = build_result.get("artifacts", [])
            if isinstance(artifacts, dict):
                artifacts = [artifacts]

            for artifact in artifacts:
                if not isinstance(artifact, dict):
                    continue
                artifact_path = str(artifact.get("path", "")).strip()
                if not artifact_path:
                    continue
                build_evidence_found = True
                checks.extend(
                    self.verify_artifact(
                        artifact_path,
                        expected_sha256=artifact.get("sha256"),
                    )
                )

        if not source_evidence_found:
            checks.append(
                VerificationCheck(
                    name="Reviewed source evidence",
                    passed=False,
                    evidence=(
                        "No structured applied change or approved current-"
                        "state source snapshot was recorded."
                    ),
                )
            )

        if not build_evidence_found:
            checks.append(
                VerificationCheck(
                    name="Build evidence",
                    passed=False,
                    evidence=(
                        "No structured build log or artifact evidence was recorded."
                    ),
                )
            )

        if latest_changes or reviewed_sources:
            checks.extend(
                self._verify_scope(project_root, queue, latest_changes)
            )

        payload = getattr(verification_task, "payload", {}) or {}
        requirements = payload.get("requirements", [])
        if isinstance(requirements, str):
            requirements = [requirements]
        requirements = [
            " ".join(str(item).strip().split())
            for item in requirements
            if str(item).strip()
        ]
        checks.append(
            VerificationCheck(
                name="Approved verification requirements recorded",
                passed=bool(requirements),
                evidence=(
                    f"{len(requirements)} requirement(s): "
                    + " | ".join(requirements)
                    if requirements
                    else "No verification requirements were preserved."
                ),
            )
        )

        phone_forbidden = bool(payload.get("phone_forbidden", False))
        if phone_forbidden:
            checks.append(
                VerificationCheck(
                    name="Device verification policy",
                    passed=True,
                    evidence=(
                        "Runtime/device checks were intentionally excluded by "
                        "the approved desktop-only goal."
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
