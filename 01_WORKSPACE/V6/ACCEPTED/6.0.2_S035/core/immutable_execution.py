from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
import shutil
from typing import Any, Callable, Dict, List, Optional, Sequence

from engines.build_engine import BuildEngine
from engines.change_engine import ChangeEngine
from engines.verification_engine import VerificationEngine
from support.git_engine import GitEngine
from support.workspace_paths import LOGS_ROOT


class ExecutionTaskType(Enum):
    READ_SOURCE = "READ_SOURCE"
    GIT_CHECKPOINT = "GIT_CHECKPOINT"
    MODIFY_FILE = "MODIFY_FILE"
    CODE_REVIEW = "CODE_REVIEW"
    BUILD = "BUILD"
    VERIFY = "VERIFY"
    DEVICE_VERIFY = "DEVICE_VERIFY"


class ExecutionTaskStatus(Enum):
    PENDING = "PENDING"
    IN_PROGRESS = "IN_PROGRESS"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    BLOCKED = "BLOCKED"


@dataclass
class ExecutionTask:
    task_id: str
    task_type: ExecutionTaskType
    description: str
    targets: List[str] = field(default_factory=list)
    depends_on: List[str] = field(default_factory=list)
    status: ExecutionTaskStatus = ExecutionTaskStatus.PENDING
    evidence: List[str] = field(default_factory=list)
    error: str = ""
    requires_phone: bool = False
    payload: Dict[str, Any] = field(default_factory=dict)


@dataclass
class ExecutionQueue:
    goal: str
    tasks: List[ExecutionTask] = field(default_factory=list)
    status: str = "READY"
    cycle_count: int = 1
    rollback_performed: bool = False
    rollback_evidence: List[str] = field(default_factory=list)

    def get_task(self, task_id: str) -> ExecutionTask:
        for task in self.tasks:
            if task.task_id == task_id:
                return task
        raise KeyError(f"Unknown execution task: {task_id}")


class ImmutableExecutionEngine:
    """One-cycle, all-or-nothing executor for pre-approved final files.

    There is no implementation model, patch generator, automatic repair, or
    evaluation cycle in this class. It can only apply the exact change objects
    already embedded in an immutable contract queue.
    """

    TRANSIENT_BUILD_MARKERS = (
        "gradle daemon disappeared",
        "daemon disappeared unexpectedly",
        "unable to start the daemon",
        "could not connect to the daemon",
        "timeout waiting to lock",
        "could not acquire lock",
        "connection reset",
    )

    def __init__(
        self,
        *,
        verification_engine: VerificationEngine,
        code_review_engine: Any,
        git_engine_factory: Callable[[], GitEngine] = GitEngine,
        change_engine_factory: Callable[[str], ChangeEngine] = ChangeEngine,
        build_engine_factory: Callable[[str], BuildEngine] = BuildEngine,
    ) -> None:
        self.verification_engine = verification_engine
        self.code_review_engine = code_review_engine
        self.git_engine_factory = git_engine_factory
        self.change_engine_factory = change_engine_factory
        self.build_engine_factory = build_engine_factory
        self.queue: Optional[ExecutionQueue] = None

    def _refresh(self, queue: ExecutionQueue) -> None:
        if any(task.status == ExecutionTaskStatus.BLOCKED for task in queue.tasks):
            queue.status = "BLOCKED"
        elif any(task.status == ExecutionTaskStatus.FAILED for task in queue.tasks):
            queue.status = "FAILED"
        elif queue.tasks and all(
            task.status == ExecutionTaskStatus.COMPLETED for task in queue.tasks
        ):
            queue.status = "COMPLETED"
        elif any(task.status == ExecutionTaskStatus.IN_PROGRESS for task in queue.tasks):
            queue.status = "IN_PROGRESS"
        else:
            queue.status = "READY"

    def _next_task(self, queue: ExecutionQueue) -> Optional[ExecutionTask]:
        completed = {
            task.task_id
            for task in queue.tasks
            if task.status == ExecutionTaskStatus.COMPLETED
        }
        for task in queue.tasks:
            if task.status != ExecutionTaskStatus.PENDING:
                continue
            if all(dependency in completed for dependency in task.depends_on):
                return task
        return None

    def _in_progress(self, queue: ExecutionQueue, task: ExecutionTask) -> None:
        task.status = ExecutionTaskStatus.IN_PROGRESS
        self._refresh(queue)

    def _completed(
        self,
        queue: ExecutionQueue,
        task: ExecutionTask,
        evidence: Sequence[str] = (),
    ) -> None:
        task.status = ExecutionTaskStatus.COMPLETED
        task.error = ""
        task.evidence.extend(str(item) for item in evidence)
        self._refresh(queue)

    def _failed(
        self,
        queue: ExecutionQueue,
        task: ExecutionTask,
        error: str,
    ) -> None:
        task.status = ExecutionTaskStatus.FAILED
        task.error = " ".join(str(error).split())
        self._refresh(queue)

    @staticmethod
    def _all_applied(queue: ExecutionQueue) -> List[Dict[str, Any]]:
        result: List[Dict[str, Any]] = []
        for task in queue.tasks:
            values = task.payload.get("applied_changes", [])
            if isinstance(values, dict):
                values = [values]
            result.extend(item for item in values if isinstance(item, dict))
        return result

    @staticmethod
    def _latest_applied(queue: ExecutionQueue) -> List[Dict[str, Any]]:
        latest: Dict[str, Dict[str, Any]] = {}
        order: List[str] = []
        for item in ImmutableExecutionEngine._all_applied(queue):
            path = str(item.get("relative_path", "")).replace("\\", "/")
            if not path:
                continue
            if path not in latest:
                order.append(path)
            latest[path] = item
        return [latest[path] for path in order]

    @staticmethod
    def _expected_artifacts(task: ExecutionTask) -> List[str]:
        raw = task.payload.get("expected_artifacts", [])
        if isinstance(raw, str):
            raw = [raw]
        result: List[str] = []
        for item in raw:
            value = str(item).strip().replace("\\", "/")
            if value and value not in result:
                result.append(value)
        return result

    @staticmethod
    def _gradle_tasks(task: ExecutionTask) -> List[str]:
        raw = task.payload.get("gradle_tasks", [])
        if isinstance(raw, str):
            raw = [raw]
        result: List[str] = []
        for item in raw:
            value = str(item).strip()
            if not value or any(char.isspace() for char in value):
                raise ValueError(f"Unsafe exact Gradle task: {item!r}")
            if value not in result:
                result.append(value)
        if not result:
            raise ValueError("Immutable build task list is empty.")
        return result

    def _snapshot_artifacts(
        self,
        build_engine: BuildEngine,
        relative_paths: Sequence[str],
    ) -> List[Dict[str, Any]]:
        root = Path(build_engine.find_build_root()).resolve()
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-%f-UTC")
        backup_root = LOGS_ROOT / "artifact_backups" / stamp
        records: List[Dict[str, Any]] = []
        for relative in relative_paths:
            target = (root / relative).resolve()
            try:
                target.relative_to(root)
            except ValueError as error:
                raise ValueError(
                    f"Expected artifact escapes build root: {relative}"
                ) from error
            existed = target.is_file()
            backup = ""
            if existed:
                destination = backup_root / relative
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(target, destination)
                backup = str(destination)
            records.append(
                {
                    "relative_path": relative,
                    "artifact_path": str(target),
                    "existed": existed,
                    "backup_path": backup,
                }
            )
        return records

    def _restore_artifacts(self, queue: ExecutionQueue) -> tuple[List[str], List[str]]:
        evidence: List[str] = []
        failures: List[str] = []
        records: List[Dict[str, Any]] = []
        for task in queue.tasks:
            if task.task_type == ExecutionTaskType.BUILD:
                raw = task.payload.get("artifact_backups", [])
                if isinstance(raw, dict):
                    raw = [raw]
                records.extend(item for item in raw if isinstance(item, dict))
        for record in reversed(records):
            target = Path(str(record.get("artifact_path", "")))
            try:
                if record.get("existed"):
                    backup = Path(str(record.get("backup_path", "")))
                    if not backup.is_file():
                        raise FileNotFoundError(f"Artifact backup is missing: {backup}")
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(backup, target)
                    evidence.append(f"Restored pre-build artifact: {target}")
                elif target.exists():
                    target.unlink()
                    evidence.append(f"Removed generated artifact: {target}")
            except Exception as error:
                failures.append(f"Artifact rollback failed for {target}: {error}")
        return evidence, failures

    def rollback(self, project_root: str, queue: ExecutionQueue) -> List[str]:
        if queue.rollback_performed:
            return list(queue.rollback_evidence)
        change_engine = self.change_engine_factory(project_root)
        evidence: List[str] = []
        failures: List[str] = []
        for change in reversed(self._all_applied(queue)):
            try:
                if change.get("operation") == "create_file":
                    change_engine.delete_created(
                        str(change["relative_path"]),
                        expected_sha256=str(change["after_sha256"]),
                    )
                    evidence.append(f"Removed created file: {change['relative_path']}")
                else:
                    change_engine.replace_exact(
                        str(change["relative_path"]),
                        str(change["new_text"]),
                        str(change["old_text"]),
                        expected_sha256=str(change["after_sha256"]),
                        expected_occurrences=1,
                    )
                    evidence.append(f"Restored source file: {change['relative_path']}")
            except Exception as error:
                failures.append(f"Rollback failed for {change.get('relative_path')}: {error}")
        artifact_evidence, artifact_failures = self._restore_artifacts(queue)
        evidence.extend(artifact_evidence)
        failures.extend(artifact_failures)
        queue.rollback_performed = True
        queue.rollback_evidence.extend([*evidence, *failures])
        queue.status = "FAILED" if failures else "ROLLED_BACK"
        return list(queue.rollback_evidence)

    def _fail_and_rollback(
        self,
        project_root: str,
        queue: ExecutionQueue,
        task: ExecutionTask,
        error: str,
    ) -> str:
        self._failed(queue, task, error)
        rollback = self.rollback(project_root, queue)
        if rollback:
            task.evidence.extend(rollback)
            if any(item.startswith("Rollback failed") for item in rollback):
                task.error += " Rollback was incomplete; inspect evidence."
            else:
                task.error += " The immutable transaction was rolled back."
        queue.status = "FAILED"
        return queue.status

    @classmethod
    def _transient_build_failure(cls, result: Any) -> bool:
        corpus = "\n".join(
            [
                *getattr(result, "error_lines", []),
                *getattr(result, "output_tail", []),
            ]
        ).lower()
        return any(marker in corpus for marker in cls.TRANSIENT_BUILD_MARKERS)

    def run_desktop_tasks(
        self,
        project_root: str,
        queue: ExecutionQueue,
        *,
        print_build_output: bool = False,
    ) -> str:
        self.queue = queue
        git = self.git_engine_factory()
        change_engine = self.change_engine_factory(project_root)
        build_engine = self.build_engine_factory(project_root)

        while True:
            task = self._next_task(queue)
            if task is None:
                self._refresh(queue)
                return queue.status
            if task.requires_phone or task.task_type == ExecutionTaskType.DEVICE_VERIFY:
                queue.status = "WAITING_FOR_DEVICE_VERIFICATION"
                return queue.status

            if task.task_type == ExecutionTaskType.READ_SOURCE:
                self._in_progress(queue, task)
                evidence: List[str] = []
                try:
                    for target in task.targets:
                        path = (Path(project_root).resolve() / target).resolve()
                        path.relative_to(Path(project_root).resolve())
                        if task.payload.get("allow_absent"):
                            if path.exists():
                                raise FileExistsError(
                                    f"Approved create target already exists: {target}"
                                )
                            evidence.append(f"{target} | absent as approved")
                        else:
                            details = change_engine.inspect(target)
                            expected = str(task.payload.get("expected_before_sha256", ""))
                            if expected and details["sha256"] != expected:
                                raise RuntimeError(
                                    f"Target hash drift for {target}: expected {expected}, "
                                    f"found {details['sha256']}."
                                )
                            evidence.append(
                                f"{target} | SHA-256 {details['sha256']} | {details['lines']} lines"
                            )
                except Exception as error:
                    self._failed(queue, task, str(error))
                    return queue.status
                self._completed(queue, task, evidence)
                continue

            if task.task_type == ExecutionTaskType.GIT_CHECKPOINT:
                self._in_progress(queue, task)
                try:
                    checkpoint = git.create_checkpoint(project_root, "immutable-contract")
                except Exception as error:
                    task.status = ExecutionTaskStatus.BLOCKED
                    task.error = str(error)
                    self._refresh(queue)
                    return queue.status
                task.payload["checkpoint"] = {
                    "name": checkpoint.name,
                    "commit": checkpoint.commit,
                    "repo_root": checkpoint.repo_root,
                    "included_dirty_state": checkpoint.included_dirty_state,
                }
                self._completed(
                    queue,
                    task,
                    [
                        f"Checkpoint {checkpoint.name}",
                        f"Commit {checkpoint.commit}",
                        f"Repository {checkpoint.repo_root}",
                    ],
                )
                continue

            if task.task_type == ExecutionTaskType.MODIFY_FILE:
                self._in_progress(queue, task)
                changes = task.payload.get("changes", [])
                if isinstance(changes, dict):
                    changes = [changes]
                if len(changes) != 1:
                    return self._fail_and_rollback(
                        project_root,
                        queue,
                        task,
                        "Each immutable MODIFY_FILE task must contain exactly one final-file operation.",
                    )
                change = changes[0]
                try:
                    operation = str(change.get("operation", ""))
                    if operation == "create_file":
                        change_engine.create_text(
                            str(change["relative_path"]),
                            str(change["new_text"]),
                            dry_run=True,
                        )
                        result = change_engine.create_text(
                            str(change["relative_path"]),
                            str(change["new_text"]),
                        )
                    elif operation == "replace_exact":
                        change_engine.replace_exact(
                            str(change["relative_path"]),
                            str(change["old_text"]),
                            str(change["new_text"]),
                            expected_sha256=str(change["expected_sha256"]),
                            expected_occurrences=1,
                            dry_run=True,
                        )
                        result = change_engine.replace_exact(
                            str(change["relative_path"]),
                            str(change["old_text"]),
                            str(change["new_text"]),
                            expected_sha256=str(change["expected_sha256"]),
                            expected_occurrences=1,
                        )
                    else:
                        raise ValueError(f"Unsupported immutable operation: {operation}")
                    expected_after = str(change["expected_after_sha256"])
                    if result.after_sha256 != expected_after:
                        raise RuntimeError(
                            f"Final hash mismatch for {change['relative_path']}: expected "
                            f"{expected_after}, found {result.after_sha256}."
                        )
                    applied = {
                        "relative_path": str(change["relative_path"]),
                        "operation": operation,
                        "old_text": str(change.get("old_text", "")),
                        "new_text": str(change["new_text"]),
                        "before_sha256": result.before_sha256,
                        "after_sha256": result.after_sha256,
                        "expected_occurrences": 1,
                    }
                    task.payload["applied_changes"] = [applied]
                except Exception as error:
                    return self._fail_and_rollback(
                        project_root, queue, task, str(error)
                    )
                self._completed(
                    queue,
                    task,
                    [
                        f"{applied['relative_path']} | {applied['before_sha256']} -> {applied['after_sha256']}"
                    ],
                )
                continue

            if task.task_type == ExecutionTaskType.CODE_REVIEW:
                self._in_progress(queue, task)
                try:
                    result = self.code_review_engine.review(
                        goal=queue.goal,
                        task_description=task.description,
                        applied_changes=self._latest_applied(queue),
                    )
                except Exception as error:
                    return self._fail_and_rollback(
                        project_root, queue, task, f"Code review failed: {error}"
                    )
                print("\n" + self.code_review_engine.generate_report(result))
                task.payload["review_result"] = {
                    "approved": bool(result.approved),
                    "status": result.status,
                    "summary": result.summary,
                    "model": result.model,
                    "attempts": result.attempts,
                    "log_path": result.log_path,
                    "findings": [
                        {
                            "severity": finding.severity,
                            "requirement": finding.requirement,
                            "evidence": finding.evidence,
                            "recommendation": finding.recommendation,
                        }
                        for finding in result.findings
                    ],
                }
                if not result.approved:
                    return self._fail_and_rollback(
                        project_root,
                        queue,
                        task,
                        result.summary
                        + " "
                        + " | ".join(
                            finding.recommendation for finding in result.findings
                        ),
                    )
                self._completed(
                    queue,
                    task,
                    [
                        f"Complete-context review: {result.status}",
                        f"Review model: {result.model}",
                        f"Review summary: {result.summary}",
                    ],
                )
                continue

            if task.task_type == ExecutionTaskType.BUILD:
                self._in_progress(queue, task)
                try:
                    gradle_tasks = self._gradle_tasks(task)
                    expected = self._expected_artifacts(task)
                    if not expected:
                        raise ValueError("Immutable build has no expected artifact path.")
                    task.payload["artifact_backups"] = self._snapshot_artifacts(
                        build_engine, expected
                    )
                    result = build_engine.run_gradle(
                        gradle_tasks,
                        print_output=print_build_output,
                    )
                    retry_used = False
                    if not result.success and self._transient_build_failure(result):
                        retry_used = True
                        result = build_engine.run_gradle(
                            gradle_tasks,
                            extra_args=["--no-daemon"],
                            print_output=print_build_output,
                        )
                    root = Path(build_engine.find_build_root()).resolve()
                    artifacts: List[Dict[str, Any]] = []
                    missing: List[str] = []
                    for relative in expected:
                        path = (root / relative).resolve()
                        inspected = build_engine.inspect_artifact(path, build_root=root)
                        if inspected is None:
                            missing.append(relative)
                            continue
                        artifacts.append(
                            {
                                "path": inspected.path,
                                "relative_path": inspected.relative_path,
                                "size_bytes": inspected.size_bytes,
                                "sha256": inspected.sha256,
                                "modified_utc": inspected.modified_utc,
                                "created_or_updated": inspected.created_or_updated,
                                "expected": True,
                                "verified": False,
                            }
                        )
                    task.payload["build_result"] = {
                        "success": bool(result.success and not missing),
                        "exit_code": result.exit_code,
                        "duration_seconds": result.duration_seconds,
                        "working_directory": result.working_directory,
                        "log_path": result.log_path,
                        "timed_out": result.timed_out,
                        "gradle_tasks": gradle_tasks,
                        "expected_artifacts": expected,
                        "artifacts": artifacts,
                        "retry_used": retry_used,
                        "error_lines": list(result.error_lines),
                    }
                    if not result.success:
                        raise RuntimeError(
                            "\n".join(result.error_lines)
                            or f"Build exited with code {result.exit_code}."
                        )
                    if missing:
                        raise RuntimeError(
                            "Build succeeded but expected artifact is missing: "
                            + ", ".join(missing)
                        )
                except Exception as error:
                    return self._fail_and_rollback(
                        project_root, queue, task, str(error)
                    )
                self._completed(
                    queue,
                    task,
                    [
                        f"Gradle tasks: {', '.join(gradle_tasks)}",
                        f"Build log: {result.log_path}",
                        *[
                            f"Artifact: {item['relative_path']} | SHA-256 {item['sha256']}"
                            for item in artifacts
                        ],
                    ],
                )
                continue

            if task.task_type == ExecutionTaskType.VERIFY:
                self._in_progress(queue, task)
                try:
                    result = self.verification_engine.verify_queue(
                        project_root, queue, task
                    )
                except Exception as error:
                    return self._fail_and_rollback(
                        project_root, queue, task, f"Verification failed: {error}"
                    )
                print("\n" + self.verification_engine.generate_report(result))
                task.payload["verification_result"] = {
                    "success": bool(result.success),
                    "checks": [
                        {
                            "name": check.name,
                            "passed": bool(check.passed),
                            "evidence": check.evidence,
                        }
                        for check in result.checks
                    ],
                    "failures": list(result.failures),
                }
                if not result.success:
                    return self._fail_and_rollback(
                        project_root,
                        queue,
                        task,
                        "\n".join(result.failures) or "Desktop verification failed.",
                    )
                for build_task in queue.tasks:
                    if build_task.task_type != ExecutionTaskType.BUILD:
                        continue
                    build = build_task.payload.get("build_result", {})
                    for artifact in build.get("artifacts", []) or []:
                        if isinstance(artifact, dict):
                            artifact["verified"] = True
                self._completed(queue, task, result.evidence)
                continue

            task.status = ExecutionTaskStatus.BLOCKED
            task.error = f"No immutable handler for {task.task_type.value}."
            self._refresh(queue)
            return queue.status
