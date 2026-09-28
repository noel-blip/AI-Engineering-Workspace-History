from dataclasses import dataclass, field
from enum import Enum
import json
from typing import Any, Dict, List, Optional

from build_engine import BuildEngine
from build_task_resolver import BuildTaskResolver
from change_engine import ChangeEngine
from git_engine import GitEngine
from implementation_engine import ImplementationEngine
from verification_engine import VerificationEngine


class ExecutionTaskType(Enum):
    READ_SOURCE = "READ_SOURCE"
    GIT_CHECKPOINT = "GIT_CHECKPOINT"
    MODIFY_FILE = "MODIFY_FILE"
    BUILD = "BUILD"
    VERIFY = "VERIFY"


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

    def get_task(self, task_id: str) -> ExecutionTask:
        for task in self.tasks:
            if task.task_id == task_id:
                return task
        raise KeyError(f"Unknown execution task: {task_id}")


class ExecutionEngine:
    """Creates queues and delegates safe desktop tasks to specialist engines."""

    BUILD_KEYWORDS = {
        "build",
        "compile",
        "assemble",
        "bundle",
        "gradle",
    }

    BUILD_PREFIXES = (
        "assemble",
        "bundle",
        "compile",
    )

    READ_KEYWORDS = {
        "read",
        "locate",
        "find",
        "inspect",
        "identify",
        "confirm",
    }

    VERIFY_KEYWORDS = {
        "verify",
        "validate",
        "test",
        "check",
        "confirm",
        "regression",
        "observe",
    }

    PHONE_KEYWORDS = {
        "adb",
        "device",
        "phone",
        "logcat",
        "runtime",
        "launch app",
        "run the application",
        "change the preference",
        "interact with",
        "screenshot",
        "ui dump",
    }

    def __init__(
        self,
        implementation_engine: Optional[ImplementationEngine] = None,
        build_task_resolver: Optional[BuildTaskResolver] = None,
        verification_engine: Optional[VerificationEngine] = None,
    ):
        self.queue: Optional[ExecutionQueue] = None
        self.implementation_engine = implementation_engine
        self.build_task_resolver = (
            build_task_resolver or BuildTaskResolver()
        )
        self.verification_engine = (
            verification_engine or VerificationEngine()
        )

    @staticmethod
    def _normalized_text(value: Any) -> str:
        if isinstance(value, dict):
            preferred = (
                value.get("description")
                or value.get("summary")
                or value.get("action")
            )
            if preferred:
                value = preferred
            else:
                value = json.dumps(value, ensure_ascii=False)

        return " ".join(str(value).strip().split())

    @classmethod
    def _classify(
        cls,
        text: str,
        default: ExecutionTaskType,
    ) -> ExecutionTaskType:
        normalized = (
            text.lower()
            .replace("/", " ")
            .replace("-", " ")
            .replace("_", " ")
        )
        words = set(normalized.split())

        has_explicit_build = bool(
            words.intersection(cls.BUILD_KEYWORDS)
            or any(
                word.startswith(cls.BUILD_PREFIXES)
                for word in words
            )
        )

        if has_explicit_build:
            return ExecutionTaskType.BUILD

        if words.intersection(cls.VERIFY_KEYWORDS):
            return ExecutionTaskType.VERIFY

        if words.intersection(cls.READ_KEYWORDS):
            return ExecutionTaskType.READ_SOURCE

        return default

    @classmethod
    def _requires_phone(cls, text: str) -> bool:
        normalized = text.lower()

        if any(
            phrase in normalized
            for phrase in (
                "without phone",
                "without a phone",
                "no phone",
                "desktop only",
            )
        ):
            return False

        return any(keyword in normalized for keyword in cls.PHONE_KEYWORDS)

    @staticmethod
    def _task_key(
        task_type: ExecutionTaskType,
        description: str,
        targets: List[str],
    ) -> tuple:
        return (
            task_type.value,
            description.lower(),
            tuple(targets),
        )

    def create_queue(self, plan: Any) -> ExecutionQueue:
        if plan is None:
            raise ValueError("Cannot create an execution queue without a plan.")

        goal = self._normalized_text(getattr(plan, "goal", ""))
        if not goal:
            raise ValueError("Implementation plan has no goal.")

        target_files = [
            self._normalized_text(path)
            for path in getattr(plan, "target_files", [])
            if self._normalized_text(path)
        ]
        raw_implementation_tasks = list(
            getattr(plan, "implementation_tasks", [])
        )
        raw_verification_steps = list(
            getattr(plan, "verification_plan", [])
        )
        implementation_tasks = [
            self._normalized_text(task)
            for task in raw_implementation_tasks
            if self._normalized_text(task)
        ]
        verification_steps = [
            self._normalized_text(step)
            for step in raw_verification_steps
            if self._normalized_text(step)
        ]

        queue = ExecutionQueue(goal=goal)
        seen = set()

        normalized_goal = goal.lower()
        goal_forbids_phone = any(
            phrase in normalized_goal
            for phrase in (
                "do not request or use the phone",
                "do not use the phone",
                "without phone",
                "without a phone",
                "no phone",
                "desktop-only",
                "desktop only",
            )
        )

        def add_task(
            task_type: ExecutionTaskType,
            description: str,
            targets: Optional[List[str]] = None,
            payload: Optional[Dict[str, Any]] = None,
        ) -> None:
            normalized_targets = list(targets or [])
            key = self._task_key(
                task_type,
                description,
                normalized_targets,
            )

            if key in seen:
                return

            seen.add(key)
            previous_task = queue.tasks[-1] if queue.tasks else None
            task_number = len(queue.tasks) + 1

            queue.tasks.append(
                ExecutionTask(
                    task_id=f"T{task_number:03d}",
                    task_type=task_type,
                    description=description,
                    targets=normalized_targets,
                    depends_on=(
                        [previous_task.task_id]
                        if previous_task is not None
                        else []
                    ),
                    requires_phone=(
                        False
                        if goal_forbids_phone
                        else self._requires_phone(description)
                    ),
                    payload={
                        **dict(payload or {}),
                        "phone_forbidden": goal_forbids_phone,
                    },
                )
            )

        for filepath in target_files:
            add_task(
                ExecutionTaskType.READ_SOURCE,
                f"Read and confirm the current source state of {filepath}.",
                [filepath],
            )

        if implementation_tasks:
            add_task(
                ExecutionTaskType.GIT_CHECKPOINT,
                "Create a verified Git checkpoint before source changes.",
                target_files,
            )

        for raw_task, task in zip(
            raw_implementation_tasks,
            implementation_tasks,
        ):
            task_type = self._classify(
                task,
                ExecutionTaskType.MODIFY_FILE,
            )

            if task_type == ExecutionTaskType.READ_SOURCE and target_files:
                continue

            payload = raw_task if isinstance(raw_task, dict) else {}
            add_task(task_type, task, target_files, payload)

        has_build_task = any(
            task.task_type == ExecutionTaskType.BUILD
            for task in queue.tasks
        )
        verification_contains_build = any(
            self._classify(
                step,
                ExecutionTaskType.VERIFY,
            ) == ExecutionTaskType.BUILD
            for step in verification_steps
        )
        goal_words = set(
            goal.lower()
            .replace("/", " ")
            .replace("-", " ")
            .replace("_", " ")
            .split()
        )
        goal_requests_build = bool(
            goal_words.intersection(self.BUILD_KEYWORDS)
            or any(
                word.startswith(self.BUILD_PREFIXES)
                for word in goal_words
            )
        )

        if (
            goal_requests_build
            and not has_build_task
            and not verification_contains_build
        ):
            add_task(
                ExecutionTaskType.BUILD,
                "Run the requested project build and capture the result.",
                target_files,
            )

        for raw_step, step in zip(
            raw_verification_steps,
            verification_steps,
        ):
            task_type = self._classify(
                step,
                ExecutionTaskType.VERIFY,
            )
            payload = raw_step if isinstance(raw_step, dict) else {}
            add_task(task_type, step, target_files, payload)

        if not queue.tasks:
            raise ValueError(
                "Implementation plan produced no execution tasks."
            )

        self.queue = queue
        return queue

    def next_task(
        self,
        queue: Optional[ExecutionQueue] = None,
    ) -> Optional[ExecutionTask]:
        active_queue = queue or self.queue
        if active_queue is None:
            return None

        completed = {
            task.task_id
            for task in active_queue.tasks
            if task.status == ExecutionTaskStatus.COMPLETED
        }

        for task in active_queue.tasks:
            if task.status != ExecutionTaskStatus.PENDING:
                continue

            if all(
                dependency in completed
                for dependency in task.depends_on
            ):
                return task

        return None

    def mark_in_progress(self, task_id: str) -> ExecutionTask:
        task = self._require_queue().get_task(task_id)
        task.status = ExecutionTaskStatus.IN_PROGRESS
        self._refresh_queue_status()
        return task

    def mark_completed(
        self,
        task_id: str,
        evidence: Optional[List[str]] = None,
    ) -> ExecutionTask:
        task = self._require_queue().get_task(task_id)
        task.status = ExecutionTaskStatus.COMPLETED
        task.evidence.extend(evidence or [])
        task.error = ""
        self._refresh_queue_status()
        return task

    def mark_failed(self, task_id: str, error: str) -> ExecutionTask:
        task = self._require_queue().get_task(task_id)
        task.status = ExecutionTaskStatus.FAILED
        task.error = self._normalized_text(error)
        self._refresh_queue_status()
        return task

    def _require_queue(self) -> ExecutionQueue:
        if self.queue is None:
            raise RuntimeError("No execution queue has been created.")
        return self.queue

    def _refresh_queue_status(self) -> None:
        queue = self._require_queue()

        if any(
            task.status == ExecutionTaskStatus.BLOCKED
            for task in queue.tasks
        ):
            queue.status = "BLOCKED"
        elif any(
            task.status == ExecutionTaskStatus.FAILED
            for task in queue.tasks
        ):
            queue.status = "FAILED"
        elif all(
            task.status == ExecutionTaskStatus.COMPLETED
            for task in queue.tasks
        ):
            queue.status = "COMPLETED"
        elif any(
            task.status == ExecutionTaskStatus.IN_PROGRESS
            for task in queue.tasks
        ):
            queue.status = "IN_PROGRESS"
        else:
            queue.status = "READY"


    def mark_blocked(self, task_id: str, error: str) -> ExecutionTask:
        task = self._require_queue().get_task(task_id)
        task.status = ExecutionTaskStatus.BLOCKED
        task.error = self._normalized_text(error)
        self._refresh_queue_status()
        return task

    @staticmethod
    def _change_specs(task: ExecutionTask) -> List[Dict[str, Any]]:
        changes = task.payload.get("changes", [])
        if isinstance(changes, dict):
            changes = [changes]
        return [
            change
            for change in changes
            if isinstance(change, dict)
        ]

    @staticmethod
    def _build_tasks(task: ExecutionTask) -> List[str]:
        tasks = task.payload.get("gradle_tasks", [])
        if isinstance(tasks, str):
            tasks = [tasks]
        return [
            str(value).strip()
            for value in tasks
            if str(value).strip()
        ]

    def run_desktop_tasks(
        self,
        project_root: str,
        queue: Optional[ExecutionQueue] = None,
        *,
        print_build_output: bool = False,
    ) -> str:
        """Run safe desktop tasks until another capability is required."""

        active_queue = queue or self._require_queue()
        self.queue = active_queue

        git_engine = GitEngine()
        change_engine = ChangeEngine(project_root)
        build_engine = BuildEngine(project_root)

        while True:
            task = self.next_task(active_queue)

            if task is None:
                self._refresh_queue_status()
                return active_queue.status

            if task.requires_phone:
                active_queue.status = "WAITING_FOR_ADB_ENGINE"
                return active_queue.status

            if task.task_type == ExecutionTaskType.READ_SOURCE:
                self.mark_in_progress(task.task_id)
                evidence = []

                try:
                    for target in task.targets:
                        details = change_engine.inspect(target)
                        evidence.append(
                            f"{details['relative_path']} | "
                            f"SHA-256 {details['sha256']} | "
                            f"{details['lines']} line(s)"
                        )
                except Exception as error:
                    self.mark_failed(task.task_id, str(error))
                    return active_queue.status

                self.mark_completed(task.task_id, evidence)
                continue

            if task.task_type == ExecutionTaskType.GIT_CHECKPOINT:
                self.mark_in_progress(task.task_id)

                try:
                    checkpoint = git_engine.create_checkpoint(
                        project_root,
                        "before-execution",
                    )
                except Exception as error:
                    self.mark_blocked(task.task_id, str(error))
                    active_queue.status = "BLOCKED"
                    return active_queue.status

                self.mark_completed(
                    task.task_id,
                    [
                        f"Checkpoint {checkpoint.name}",
                        f"Commit {checkpoint.commit}",
                    ],
                )
                continue

            if task.task_type == ExecutionTaskType.MODIFY_FILE:
                changes = self._change_specs(task)

                if not changes:
                    if self.implementation_engine is None:
                        active_queue.status = "WAITING_FOR_IMPLEMENTATION"
                        return active_queue.status

                    print(
                        f"\nGenerating structured patch for "
                        f"{task.task_id}..."
                    )

                    try:
                        patch = self.implementation_engine.generate_patch(
                            project_root,
                            active_queue.goal,
                            task,
                        )
                    except Exception as error:
                        self.mark_failed(task.task_id, str(error))
                        return active_queue.status

                    task.payload["changes"] = patch.changes
                    task.evidence.append(
                        f"Implementation model: {patch.model}"
                    )
                    task.evidence.append(
                        f"Patch generation attempts: {patch.attempts}"
                    )
                    changes = patch.changes

                self.mark_in_progress(task.task_id)

                try:
                    for change in changes:
                        change_engine.replace_exact(
                            str(change["relative_path"]),
                            str(change["old_text"]),
                            str(change["new_text"]),
                            expected_sha256=change.get("expected_sha256"),
                            expected_occurrences=int(
                                change.get("expected_occurrences", 1)
                            ),
                            dry_run=True,
                        )

                    evidence = []
                    applied_changes = []
                    for change in changes:
                        result = change_engine.replace_exact(
                            str(change["relative_path"]),
                            str(change["old_text"]),
                            str(change["new_text"]),
                            expected_sha256=change.get("expected_sha256"),
                            expected_occurrences=int(
                                change.get("expected_occurrences", 1)
                            ),
                        )
                        evidence.append(
                            f"{change['relative_path']} | "
                            f"{result.before_sha256} -> "
                            f"{result.after_sha256}"
                        )
                        applied_changes.append(
                            {
                                "relative_path": str(
                                    change["relative_path"]
                                ),
                                "old_text": str(change["old_text"]),
                                "new_text": str(change["new_text"]),
                                "expected_occurrences": int(
                                    change.get(
                                        "expected_occurrences",
                                        1,
                                    )
                                ),
                                "before_sha256": result.before_sha256,
                                "after_sha256": result.after_sha256,
                            }
                        )

                    task.payload["applied_changes"] = applied_changes
                except Exception as error:
                    self.mark_failed(task.task_id, str(error))
                    return active_queue.status

                self.mark_completed(task.task_id, evidence)
                continue

            if task.task_type == ExecutionTaskType.BUILD:
                gradle_tasks = self._build_tasks(task)
                resolution_evidence = []

                if not gradle_tasks:
                    try:
                        build_root = build_engine.find_build_root()
                        resolution = self.build_task_resolver.resolve(
                            project_root,
                            task_description=task.description,
                            goal=active_queue.goal,
                            build_root=str(build_root),
                        )
                    except Exception as error:
                        self.mark_failed(task.task_id, str(error))
                        return active_queue.status

                    if resolution is None:
                        active_queue.status = "WAITING_FOR_BUILD_SPEC"
                        return active_queue.status

                    gradle_tasks = resolution.tasks
                    task.payload["gradle_tasks"] = list(gradle_tasks)
                    resolution_evidence.extend(resolution.evidence)

                self.mark_in_progress(task.task_id)

                print(
                    "\nRunning Gradle task(s): "
                    + ", ".join(gradle_tasks)
                )
                print(
                    "Full Gradle output will be preserved in "
                    "workspace_logs\\builds."
                )

                try:
                    result = build_engine.run_gradle(
                        gradle_tasks,
                        extra_args=task.payload.get("extra_args", []),
                        print_output=print_build_output,
                    )
                except Exception as error:
                    self.mark_failed(task.task_id, str(error))
                    return active_queue.status

                artifact_records = [
                    {
                        "path": artifact.path,
                        "relative_path": artifact.relative_path,
                        "size_bytes": artifact.size_bytes,
                        "sha256": artifact.sha256,
                        "modified_utc": artifact.modified_utc,
                        "created_or_updated": (
                            artifact.created_or_updated
                        ),
                    }
                    for artifact in result.artifacts
                    if artifact.created_or_updated
                ]
                task.payload["build_result"] = {
                    "success": result.success,
                    "exit_code": result.exit_code,
                    "duration_seconds": result.duration_seconds,
                    "log_path": result.log_path,
                    "timed_out": result.timed_out,
                    "gradle_tasks": list(gradle_tasks),
                    "artifacts": artifact_records,
                }

                evidence = [
                    *resolution_evidence,
                    f"Gradle tasks: {', '.join(gradle_tasks)}",
                    f"Exit code: {result.exit_code}",
                    f"Build log: {result.log_path}",
                ]
                evidence.extend(
                    f"Artifact: {artifact['relative_path']} | "
                    f"SHA-256 {artifact['sha256']}"
                    for artifact in artifact_records
                )

                if result.success:
                    print(
                        f"✅ Build completed in "
                        f"{result.duration_seconds:.1f}s."
                    )
                    for artifact in artifact_records:
                        print(
                            "✅ Artifact: "
                            f"{artifact['relative_path']}"
                        )
                    self.mark_completed(task.task_id, evidence)
                    continue

                self.mark_failed(
                    task.task_id,
                    "\n".join(result.error_lines)
                    or f"Build exited with code {result.exit_code}.",
                )
                task.evidence.extend(evidence)
                return active_queue.status

            if task.task_type == ExecutionTaskType.VERIFY:
                if self.verification_engine is None:
                    active_queue.status = (
                        "WAITING_FOR_VERIFICATION_ENGINE"
                    )
                    return active_queue.status

                self.mark_in_progress(task.task_id)

                try:
                    result = (
                        self.verification_engine.verify_queue(
                            project_root,
                            active_queue,
                            task,
                        )
                    )
                except Exception as error:
                    self.mark_failed(task.task_id, str(error))
                    return active_queue.status

                print()
                print(
                    self.verification_engine.generate_report(
                        result
                    )
                )

                if result.success:
                    self.mark_completed(
                        task.task_id,
                        result.evidence,
                    )
                    continue

                self.mark_failed(
                    task.task_id,
                    "\n".join(result.failures)
                    or "Desktop verification failed.",
                )
                return active_queue.status

            self.mark_blocked(
                task.task_id,
                f"No handler exists for {task.task_type.value}.",
            )
            active_queue.status = "BLOCKED"
            return active_queue.status

    def generate_report(
        self,
        queue: Optional[ExecutionQueue] = None,
    ) -> str:
        active_queue = queue or self._require_queue()
        next_task = self.next_task(active_queue)

        report = [
            "=" * 70,
            "EXECUTION QUEUE",
            "=" * 70,
            "",
            f"Status     : {active_queue.status}",
            f"Task Count : {len(active_queue.tasks)}",
            f"Next Task  : {next_task.task_id if next_task else 'None'}",
            "",
        ]

        for task in active_queue.tasks:
            dependencies = ", ".join(task.depends_on) or "None"
            targets = ", ".join(task.targets) or "None"

            report.extend(
                [
                    (
                        f"{task.task_id} | {task.task_type.value} | "
                        f"{task.status.value}"
                    ),
                    f"Description : {task.description}",
                    f"Targets     : {targets}",
                    f"Depends On  : {dependencies}",
                    f"Phone Needed: {task.requires_phone}",
                    (
                        f"Evidence    : {' | '.join(task.evidence)}"
                        if task.evidence
                        else "Evidence    : None"
                    ),
                    (
                        f"Error       : {task.error}"
                        if task.error
                        else "Error       : None"
                    ),
                    "-" * 70,
                ]
            )

        return "\n".join(report)

    def print_report(
        self,
        queue: Optional[ExecutionQueue] = None,
    ) -> None:
        print(self.generate_report(queue))
