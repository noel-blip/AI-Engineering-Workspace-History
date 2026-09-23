from dataclasses import dataclass, field
from enum import Enum
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path
import re
from types import SimpleNamespace
from typing import Any, Callable, Dict, List, Optional, Sequence

from engines.build_engine import BuildEngine
from engines.change_engine import ChangeEngine
from engines.code_review_engine import CodeReviewEngine
from engines.implementation_engine import ImplementationEngine
from engines.verification_engine import VerificationEngine
from support.build_task_resolver import BuildTaskResolver
from support.git_engine import GitEngine
from support.owner_contract import owner_contract_target_operations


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


class ExecutionEngine:
    """Create and execute a bounded, evidence-preserving desktop queue.

    v1.5 hardening contracts:
    - natural-language verification statements never become Gradle tasks
    - one canonical build and one canonical verification task per cycle
    - actual applied code receives semantic post-implementation review
    - failed source/build/verification work is rolled back exactly
    - evaluation may append a bounded repair cycle within approved targets
    """

    READ_PREFIXES = (
        "read ",
        "locate ",
        "find ",
        "inspect ",
        "identify ",
    )

    VERIFY_PREFIXES = (
        "verify ",
        "validate ",
        "check ",
        "confirm ",
        "record ",
        "ensure ",
        "test ",
        "observe ",
    )

    PHONE_KEYWORDS = {
        "adb",
        "device",
        "phone",
        "logcat",
        "runtime",
        "launch app",
        "run the application",
        "interact with",
        "screenshot",
        "ui dump",
    }

    PHONE_FORBIDDEN_PHRASES = (
        "do not request or use the phone",
        "do not use a phone",
        "do not use the phone",
        "without phone",
        "without a phone",
        "no phone",
        "desktop-only",
        "desktop only",
    )

    EXPECTED_ARTIFACT_PATTERN = re.compile(
        r"(?i)Expected\s+(?:APK|artifact)\s*:\s*"
        r"[`\"]?([^\r\n`\"]+?\.(?:apk|aab|aar|jar))"
    )

    RUNTIME_BEHAVIOR_KEYWORDS = {
        "artwork",
        "audio",
        "collector mode",
        "crash",
        "dolby",
        "eac3",
        "launch",
        "live",
        "navigation",
        "online home",
        "playback",
        "restart",
        "screen",
        "toggle",
        "ui",
    }

    DESKTOP_OR_CLOSURE_MARKERS = {
        "desktop",
        "gradle",
        "build",
        "apk",
        "sha-256",
        "archive integrity",
        "manifest/dex",
        "repository diff",
        "repository scope",
        "source scope",
        "documentation",
        "learning",
        "commit",
        "git closure",
        "rollback information",
        "evaluation records",
        "project documents",
    }

    EXPLICIT_PHONE_MARKERS = {
        "adb",
        "device block",
        "device verification",
        "phone block",
        "phone verification",
        "on the phone",
        "logcat",
    }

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
        implementation_engine: Optional[ImplementationEngine] = None,
        build_task_resolver: Optional[BuildTaskResolver] = None,
        verification_engine: Optional[VerificationEngine] = None,
        code_review_engine: Optional[CodeReviewEngine] = None,
        *,
        git_engine_factory: Callable[[], GitEngine] = GitEngine,
        change_engine_factory: Callable[[str], ChangeEngine] = ChangeEngine,
        build_engine_factory: Callable[[str], BuildEngine] = BuildEngine,
        max_code_review_repairs: int = 1,
    ):
        self.queue: Optional[ExecutionQueue] = None
        self.implementation_engine = implementation_engine
        self.build_task_resolver = (
            build_task_resolver or BuildTaskResolver()
        )
        self.verification_engine = (
            verification_engine or VerificationEngine()
        )
        self.code_review_engine = code_review_engine
        self.git_engine_factory = git_engine_factory
        self.change_engine_factory = change_engine_factory
        self.build_engine_factory = build_engine_factory
        self.max_code_review_repairs = max(0, max_code_review_repairs)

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

        return " ".join(str(value or "").strip().split())

    @staticmethod
    def _unique_text(values: Sequence[str]) -> List[str]:
        result: List[str] = []
        seen = set()
        for value in values:
            normalized = " ".join(str(value).strip().split())
            if not normalized:
                continue
            key = normalized.lower()
            if key in seen:
                continue
            seen.add(key)
            result.append(normalized)
        return result

    @classmethod
    def _looks_like_read(cls, text: str) -> bool:
        lower = text.strip().lower()
        return lower.startswith(cls.READ_PREFIXES)

    @classmethod
    def _looks_like_verification(cls, text: str) -> bool:
        lower = text.strip().lower()
        return lower.startswith(cls.VERIFY_PREFIXES)

    @classmethod
    def _requires_phone(cls, text: str) -> bool:
        normalized = text.lower()

        if any(
            phrase in normalized
            for phrase in cls.PHONE_FORBIDDEN_PHRASES
        ):
            return False

        return any(keyword in normalized for keyword in cls.PHONE_KEYWORDS)

    @classmethod
    def _goal_forbids_phone(cls, goal: str) -> bool:
        lower = goal.lower()
        return any(
            phrase in lower
            for phrase in cls.PHONE_FORBIDDEN_PHRASES
        )

    @classmethod
    def _goal_requests_grouped_runtime(cls, goal: str) -> bool:
        lower = goal.lower()
        markers = (
            "grouped runtime",
            "grouped phone",
            "device verification",
            "runtime testing",
            "adb verification",
            "phone verification",
        )
        return any(marker in lower for marker in markers)

    @classmethod
    def _runtime_behavior_requirement(cls, text: str) -> bool:
        lower = text.lower()
        explicit_phone = any(
            marker in lower for marker in cls.EXPLICIT_PHONE_MARKERS
        )
        desktop_or_closure = any(
            marker in lower for marker in cls.DESKTOP_OR_CLOSURE_MARKERS
        )
        if desktop_or_closure and not explicit_phone:
            return False
        return explicit_phone or any(
            keyword in lower for keyword in cls.RUNTIME_BEHAVIOR_KEYWORDS
        )

    @staticmethod
    def _task_key(
        task_type: ExecutionTaskType,
        description: str,
        targets: Sequence[str],
    ) -> tuple:
        return (
            task_type.value,
            " ".join(description.lower().split()),
            tuple(str(target).replace("\\", "/") for target in targets),
        )

    def create_queue(self, plan: Any) -> ExecutionQueue:
        if plan is None:
            raise ValueError("Cannot create an execution queue without a plan.")

        raw_goal = str(getattr(plan, "goal", "") or "").strip()
        goal = self._normalized_text(raw_goal)
        if not goal:
            raise ValueError("Implementation plan has no goal.")

        target_files = self._unique_text(
            [
                self._normalized_text(path)
                for path in getattr(plan, "target_files", [])
            ]
        )
        raw_implementation_tasks = list(
            getattr(plan, "implementation_tasks", [])
        )
        raw_verification_steps = list(
            getattr(plan, "verification_plan", [])
        )
        verification_only = bool(
            getattr(plan, "verification_only", False)
        )

        implementation_entries = [
            (
                raw,
                self._normalized_text(raw),
            )
            for raw in raw_implementation_tasks
            if self._normalized_text(raw)
        ]
        verification_entries = [
            (
                raw,
                self._normalized_text(raw),
            )
            for raw in raw_verification_steps
            if self._normalized_text(raw)
        ]

        modify_entries: List[tuple[Any, str]] = []
        build_descriptions: List[str] = []
        build_tasks: List[str] = []
        verification_requirements: List[str] = []

        for raw, description in implementation_entries:
            explicit_tasks = (
                self.build_task_resolver.extract_approved_tasks(description)
            )
            if explicit_tasks:
                build_descriptions.append(description)
                build_tasks.extend(explicit_tasks)
                continue

            if self._looks_like_read(description):
                continue

            if self._looks_like_verification(description):
                verification_requirements.append(description)
                continue

            modify_entries.append((raw, description))

        # Verification steps may legitimately contain the approved build
        # command (for example: "Desktop: review the diff, run
        # gradlew.bat assembleArm64FossDebug, verify the APK..."). Earlier
        # releases preserved that sentence only as a verification requirement,
        # so the queue reached VERIFY without ever creating a BUILD task.
        # Extract explicit Gradle wrapper tasks from verification entries while
        # still preserving the full verification requirement.
        for _, description in verification_entries:
            explicit_tasks = (
                self.build_task_resolver.extract_approved_tasks(description)
            )
            if explicit_tasks:
                build_descriptions.append(description)
                build_tasks.extend(explicit_tasks)

        verification_requirements.extend(
            description
            for _, description in verification_entries
        )
        verification_requirements = self._unique_text(
            verification_requirements
        )

        # Preserve the original line boundaries while resolving the build
        # command. The normalized goal is intentionally one line for reports,
        # but feeding that flattened text to the wrapper parser previously
        # allowed a later lifecycle heading (BUILD & VERIFY) to become a
        # second Gradle task.
        goal_tasks = self.build_task_resolver.extract_approved_tasks(raw_goal)
        if not build_tasks and goal_tasks:
            build_tasks.extend(goal_tasks)
            build_descriptions.append(
                "Run the explicit Gradle task requested by the approved goal."
            )

        build_tasks = self._unique_text(build_tasks)
        build_descriptions = self._unique_text(build_descriptions)

        goal_requests_build = any(
            token in goal.lower()
            for token in (
                "gradlew",
                "build:",
                "build project",
                "run the build",
                "compile project",
            )
        )

        # Preserve the exact multiline owner request for downstream
        # implementation, review, verification, evaluation, and learning.
        # The normalized copy above is only for local classification.
        queue = ExecutionQueue(goal=raw_goal)
        seen = set()
        phone_forbidden = self._goal_forbids_phone(goal)

        def add_task(
            task_type: ExecutionTaskType,
            description: str,
            targets: Optional[List[str]] = None,
            payload: Optional[Dict[str, Any]] = None,
            *,
            requires_phone_text: Optional[str] = None,
        ) -> ExecutionTask:
            normalized_targets = list(targets or [])
            key = self._task_key(
                task_type,
                description,
                normalized_targets,
            )
            if key in seen:
                return queue.tasks[-1]

            seen.add(key)
            previous_task = queue.tasks[-1] if queue.tasks else None
            task = ExecutionTask(
                task_id=f"T{len(queue.tasks) + 1:03d}",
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
                    if phone_forbidden
                    else self._requires_phone(
                        requires_phone_text or description
                    )
                ),
                payload={
                    **dict(payload or {}),
                    "phone_forbidden": phone_forbidden,
                    "cycle": queue.cycle_count,
                },
            )
            queue.tasks.append(task)
            return task

        try:
            owner_operations = owner_contract_target_operations(raw_goal)
        except Exception:
            owner_operations = {}

        for filepath in target_files:
            operation = owner_operations.get(
                filepath.replace("\\", "/"), "modify"
            )
            add_task(
                ExecutionTaskType.READ_SOURCE,
                (
                    f"Confirm approved new target is absent: {filepath}."
                    if operation == "add"
                    else f"Read and confirm the current source state of {filepath}."
                ),
                [filepath],
                {"allow_absent": operation == "add", "operation": operation},
            )

        if modify_entries or verification_only:
            add_task(
                ExecutionTaskType.GIT_CHECKPOINT,
                "Create a verified Git checkpoint before source changes.",
                target_files,
            )

        for raw, description in modify_entries:
            payload = raw if isinstance(raw, dict) else {}
            entry_targets = target_files
            if isinstance(payload, dict) and payload.get("targets"):
                entry_targets = self._unique_text(
                    [self._normalized_text(value) for value in payload.get("targets", [])]
                )
                unauthorized = [
                    value for value in entry_targets if value not in target_files
                ]
                if unauthorized:
                    raise ValueError(
                        "Implementation task widened the approved target scope: "
                        + ", ".join(unauthorized)
                    )
            add_task(
                ExecutionTaskType.MODIFY_FILE,
                description,
                entry_targets,
                dict(payload),
            )

        if modify_entries or verification_only:
            add_task(
                ExecutionTaskType.CODE_REVIEW,
                (
                    "Review the actual applied source changes against every "
                    "approved behavior, API, privacy, and scope constraint."
                    if modify_entries
                    else (
                        "Review the current source state against every "
                        "approved behavior, API, privacy, and scope constraint."
                    )
                ),
                target_files,
                {
                    "max_repairs": (
                        0 if verification_only else self.max_code_review_repairs
                    ),
                    "existing_state_review": verification_only,
                },
            )

        if build_tasks or goal_requests_build:
            description = (
                "Run approved Gradle task(s): " + ", ".join(build_tasks)
                if build_tasks
                else "Resolve and run the explicitly approved project build."
            )
            add_task(
                ExecutionTaskType.BUILD,
                description,
                target_files,
                {
                    "gradle_tasks": build_tasks,
                    "source_descriptions": build_descriptions,
                    "expected_artifacts": self._expected_artifact_paths(raw_goal),
                },
            )

        if verification_requirements or modify_entries or build_tasks:
            requirements = verification_requirements or [
                "Verify the applied source changes and recorded build evidence."
            ]
            grouped_runtime = (
                not phone_forbidden
                and self._goal_requests_grouped_runtime(goal)
            )
            phone_requirements = [
                item for item in requirements
                if not phone_forbidden
                and (
                    self._requires_phone(item)
                    or (grouped_runtime and self._runtime_behavior_requirement(item))
                )
            ]
            desktop_requirements = [
                item for item in requirements
                if item not in phone_requirements
            ]

            if desktop_requirements or modify_entries or build_tasks:
                add_task(
                    ExecutionTaskType.VERIFY,
                    (
                        "Verify all approved desktop success criteria in one "
                        "evidence pass."
                    ),
                    target_files,
                    {
                        "requirements": desktop_requirements or [
                            "Verify the applied source changes and recorded build evidence."
                        ]
                    },
                    requires_phone_text="desktop-only",
                )

            if phone_requirements and not phone_forbidden:
                add_task(
                    ExecutionTaskType.DEVICE_VERIFY,
                    "Run all approved device/runtime checks in one grouped phone block.",
                    target_files,
                    {"requirements": phone_requirements},
                    requires_phone_text="phone adb runtime device verification",
                )

        if not queue.tasks:
            raise ValueError(
                "Implementation plan produced no executable desktop tasks."
            )

        self.queue = queue
        return queue

    def append_repair_cycle(
        self,
        queue: ExecutionQueue,
        remaining_work: Sequence[str],
    ) -> ExecutionQueue:
        """Append one bounded repair cycle inside the approved target scope."""

        if queue.status != "COMPLETED":
            raise RuntimeError(
                "A repair cycle can only follow a completed verified cycle."
            )

        findings = self._unique_text(list(remaining_work))
        if not findings:
            raise ValueError("Repair cycle requires explicit remaining work.")

        targets = self._unique_text(
            [
                target
                for task in queue.tasks
                if task.task_type in {
                    ExecutionTaskType.MODIFY_FILE,
                    ExecutionTaskType.CODE_REVIEW,
                }
                for target in task.targets
            ]
        )
        if not targets:
            raise RuntimeError("Repair cycle has no approved source targets.")

        prior_build_tasks: List[str] = []
        for task in queue.tasks:
            if task.task_type == ExecutionTaskType.BUILD:
                prior_build_tasks.extend(self._build_tasks(task))
        prior_build_tasks = self._unique_text(prior_build_tasks)

        queue.cycle_count += 1
        queue.status = "READY"
        previous = queue.tasks[-1]

        def append(
            task_type: ExecutionTaskType,
            description: str,
            payload: Optional[Dict[str, Any]] = None,
        ) -> ExecutionTask:
            nonlocal previous
            task = ExecutionTask(
                task_id=f"T{len(queue.tasks) + 1:03d}",
                task_type=task_type,
                description=description,
                targets=list(targets),
                depends_on=[previous.task_id],
                requires_phone=False,
                payload={
                    **dict(payload or {}),
                    "phone_forbidden": self._goal_forbids_phone(queue.goal),
                    "cycle": queue.cycle_count,
                    "repair_cycle": True,
                },
            )
            queue.tasks.append(task)
            previous = task
            return task

        append(
            ExecutionTaskType.MODIFY_FILE,
            "Address verified Evaluation findings: " + " | ".join(findings),
            {"evaluation_findings": findings},
        )
        append(
            ExecutionTaskType.CODE_REVIEW,
            "Review the repair patch against the original approved goal.",
            {"max_repairs": self.max_code_review_repairs},
        )
        append(
            ExecutionTaskType.BUILD,
            (
                "Re-run approved Gradle task(s): "
                + ", ".join(prior_build_tasks)
            ),
            {"gradle_tasks": prior_build_tasks},
        )
        append(
            ExecutionTaskType.VERIFY,
            "Re-verify all approved desktop success criteria after repair.",
            {"requirements": findings},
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

    def mark_blocked(self, task_id: str, error: str) -> ExecutionTask:
        task = self._require_queue().get_task(task_id)
        task.status = ExecutionTaskStatus.BLOCKED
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
        elif queue.tasks and all(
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

    @staticmethod
    def _change_specs(task: ExecutionTask) -> List[Dict[str, Any]]:
        changes = task.payload.get("changes", [])
        if isinstance(changes, dict):
            changes = [changes]
        return [change for change in changes if isinstance(change, dict)]

    @classmethod
    def _expected_artifact_paths(cls, goal: str) -> List[str]:
        """Extract only explicitly named build artifacts from owner input."""

        result: List[str] = []
        seen = set()
        for match in cls.EXPECTED_ARTIFACT_PATTERN.finditer(goal or ""):
            value = match.group(1).strip().replace("\\", "/")
            while value.startswith("./"):
                value = value[2:]
            if not value:
                continue
            key = value.lower()
            if key in seen:
                continue
            seen.add(key)
            result.append(value)
        return result

    @staticmethod
    def _artifact_record(artifact: Any, *, expected: bool = False) -> Dict[str, Any]:
        return {
            "path": artifact.path,
            "relative_path": artifact.relative_path,
            "size_bytes": artifact.size_bytes,
            "sha256": artifact.sha256,
            "modified_utc": artifact.modified_utc,
            "created_or_updated": artifact.created_or_updated,
            "expected": bool(expected),
            "verified": False,
        }

    def _select_build_artifacts(
        self,
        build_engine: BuildEngine,
        result: Any,
        expected_paths: Sequence[str],
    ) -> tuple[List[Dict[str, Any]], List[str]]:
        """Record exact expected artifacts even when Gradle is UP-TO-DATE."""

        working_directory = str(
            getattr(result, "working_directory", "") or ""
        ).strip()
        if working_directory:
            build_root = Path(working_directory).resolve()
        else:
            engine_root = str(
                getattr(build_engine, "project_root", "") or ""
            ).strip()
            if engine_root:
                build_root = Path(engine_root).resolve()
            elif hasattr(build_engine, "find_build_root"):
                build_root = build_engine.find_build_root().resolve()
            else:
                build_root = Path.cwd().resolve()
        discovered = {
            str(Path(artifact.path).resolve()).lower(): artifact
            for artifact in result.artifacts
        }
        expected_absolute = []
        missing: List[str] = []

        for raw in expected_paths:
            candidate = Path(str(raw))
            if not candidate.is_absolute():
                candidate = build_root / candidate
            candidate = candidate.resolve()
            expected_absolute.append(candidate)
            key = str(candidate).lower()
            if key not in discovered:
                inspected = build_engine.inspect_artifact(
                    candidate,
                    build_root=build_root,
                )
                if inspected is not None:
                    discovered[key] = inspected
            if key not in discovered:
                missing.append(str(raw))

        records: List[Dict[str, Any]] = []
        recorded = set()
        expected_keys = {str(path).lower() for path in expected_absolute}

        for key, artifact in discovered.items():
            is_expected = key in expected_keys
            if not is_expected and not artifact.created_or_updated:
                continue
            if key in recorded:
                continue
            recorded.add(key)
            records.append(
                self._artifact_record(artifact, expected=is_expected)
            )

        records.sort(
            key=lambda item: (
                not bool(item.get("expected", False)),
                not bool(item.get("created_or_updated", False)),
                str(item.get("relative_path", "")).lower(),
            )
        )
        return records, missing

    @staticmethod
    def _mark_build_artifacts_verified(queue: ExecutionQueue) -> None:
        for task in queue.tasks:
            if task.task_type != ExecutionTaskType.BUILD:
                continue
            build = task.payload.get("build_result", {})
            if not isinstance(build, dict):
                continue
            artifacts = build.get("artifacts", [])
            if isinstance(artifacts, dict):
                artifacts = [artifacts]
            for artifact in artifacts:
                if isinstance(artifact, dict):
                    artifact["verified"] = True

    @staticmethod
    def _build_tasks(task: ExecutionTask) -> List[str]:
        tasks = task.payload.get("gradle_tasks", [])
        if isinstance(tasks, str):
            tasks = [tasks]
        result: List[str] = []
        seen = set()
        for value in tasks:
            task_name = str(value).strip()
            if not task_name:
                continue
            key = task_name.lower()
            if key in seen:
                continue
            seen.add(key)
            result.append(task_name)
        return result

    @staticmethod
    def _all_applied_changes(
        queue: ExecutionQueue,
    ) -> List[Dict[str, Any]]:
        changes: List[Dict[str, Any]] = []
        for task in queue.tasks:
            if task.status == ExecutionTaskStatus.PENDING:
                continue
            payload = task.payload or {}
            for key in ("applied_changes", "repair_changes"):
                values = payload.get(key, [])
                if isinstance(values, dict):
                    values = [values]
                changes.extend(
                    value for value in values if isinstance(value, dict)
                )
        return changes

    @staticmethod
    def _latest_changes_by_path(
        changes: Sequence[Dict[str, Any]],
    ) -> List[Dict[str, Any]]:
        latest: Dict[str, Dict[str, Any]] = {}
        order: List[str] = []
        for change in changes:
            path = str(change.get("relative_path", "")).replace("\\", "/")
            if not path:
                continue
            if path not in latest:
                order.append(path)
            latest[path] = change
        return [latest[path] for path in order]

    @staticmethod
    def _apply_change_specs(
        change_engine: ChangeEngine,
        changes: Sequence[Dict[str, Any]],
    ) -> tuple[List[str], List[Dict[str, Any]]]:
        for change in changes:
            operation = str(change.get("operation", "replace_exact"))
            if operation == "create_file":
                change_engine.create_text(
                    str(change["relative_path"]),
                    str(change["new_text"]),
                    dry_run=True,
                )
            else:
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

        evidence: List[str] = []
        applied: List[Dict[str, Any]] = []
        try:
            for change in changes:
                operation = str(change.get("operation", "replace_exact"))
                if operation == "create_file":
                    result = change_engine.create_text(
                        str(change["relative_path"]),
                        str(change["new_text"]),
                    )
                else:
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
                    f"{result.before_sha256} -> {result.after_sha256}"
                )
                applied.append(
                    {
                        "relative_path": str(change["relative_path"]),
                        "operation": operation,
                        "old_text": str(change.get("old_text", "")),
                        "new_text": str(change["new_text"]),
                        "expected_occurrences": int(
                            change.get("expected_occurrences", 1)
                        ),
                        "before_sha256": result.before_sha256,
                        "after_sha256": result.after_sha256,
                    }
                )
        except Exception:
            for change in reversed(applied):
                try:
                    if change.get("operation") == "create_file":
                        change_engine.delete_created(
                            change["relative_path"],
                            expected_sha256=change["after_sha256"],
                        )
                    else:
                        change_engine.replace_exact(
                            change["relative_path"],
                            change["new_text"],
                            change["old_text"],
                            expected_sha256=change["after_sha256"],
                            expected_occurrences=change["expected_occurrences"],
                        )
                except Exception:
                    pass
            raise

        return evidence, applied

    @staticmethod
    def _normalized_expected_artifacts(values: Any) -> List[str]:
        if isinstance(values, str):
            values = [values]
        return [
            str(value).strip().replace("\\", "/")
            for value in (values or [])
            if str(value).strip()
        ]

    def _snapshot_expected_artifacts(
        self,
        build_engine: BuildEngine,
        expected_artifacts: Sequence[str],
    ) -> List[Dict[str, Any]]:
        build_root = Path(build_engine.find_build_root()).resolve()
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-%f-UTC")
        backup_root = (
            Path(__file__).resolve().parents[1]
            / "workspace_logs"
            / "artifact_backups"
            / stamp
        )
        records: List[Dict[str, Any]] = []
        for relative in self._normalized_expected_artifacts(expected_artifacts):
            artifact = (build_root / Path(relative)).resolve()
            try:
                artifact.relative_to(build_root)
            except ValueError as error:
                raise ValueError(
                    f"Expected artifact escapes the build root: {relative}"
                ) from error
            existed = artifact.is_file()
            backup_path = ""
            if existed:
                destination = backup_root / Path(relative)
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(artifact, destination)
                backup_path = str(destination)
            records.append(
                {
                    "relative_path": relative,
                    "artifact_path": str(artifact),
                    "existed": existed,
                    "backup_path": backup_path,
                }
            )
        return records

    @staticmethod
    def _artifact_backup_records(queue: ExecutionQueue) -> List[Dict[str, Any]]:
        records: List[Dict[str, Any]] = []
        seen = set()
        for task in reversed(queue.tasks):
            if task.task_type != ExecutionTaskType.BUILD:
                continue
            for item in reversed(task.payload.get("artifact_backups", []) or []):
                artifact_path = str(item.get("artifact_path", ""))
                if not artifact_path or artifact_path in seen:
                    continue
                seen.add(artifact_path)
                records.append(dict(item))
        return records

    def _restore_artifact_backups(
        self,
        queue: ExecutionQueue,
    ) -> tuple[List[str], List[str]]:
        evidence: List[str] = []
        failures: List[str] = []
        for record in self._artifact_backup_records(queue):
            artifact = Path(str(record.get("artifact_path", "")))
            try:
                if bool(record.get("existed")):
                    backup = Path(str(record.get("backup_path", "")))
                    if not backup.is_file():
                        raise FileNotFoundError(
                            f"artifact backup is missing: {backup}"
                        )
                    artifact.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(backup, artifact)
                    evidence.append(
                        "Restored pre-build artifact: " + str(artifact)
                    )
                elif artifact.exists():
                    artifact.unlink()
                    evidence.append(
                        "Removed failed generated artifact: " + str(artifact)
                    )
                else:
                    evidence.append(
                        "Generated artifact already absent: " + str(artifact)
                    )
            except Exception as error:
                failures.append(
                    f"Artifact rollback failed for {artifact}: {error}"
                )
        return evidence, failures

    def _rollback_all_changes(
        self,
        project_root: str,
        queue: ExecutionQueue,
    ) -> List[str]:
        if queue.rollback_performed:
            return list(queue.rollback_evidence)

        change_engine = self.change_engine_factory(project_root)
        applied = self._all_applied_changes(queue)
        evidence: List[str] = []
        failures: List[str] = []

        for change in reversed(applied):
            try:
                if change.get("operation") == "create_file":
                    change_engine.delete_created(
                        change["relative_path"],
                        expected_sha256=change["after_sha256"],
                    )
                    evidence.append(
                        f"Removed created file: {change['relative_path']}"
                    )
                    continue
                current = change_engine.inspect(change["relative_path"])
                if current["sha256"] == change["before_sha256"]:
                    evidence.append(
                        f"Already restored: {change['relative_path']}"
                    )
                    continue
                result = change_engine.replace_exact(
                    change["relative_path"],
                    change["new_text"],
                    change["old_text"],
                    expected_sha256=change["after_sha256"],
                    expected_occurrences=change["expected_occurrences"],
                )
                evidence.append(
                    f"Rolled back {change['relative_path']} | "
                    f"{result.before_sha256} -> {result.after_sha256}"
                )
            except Exception as error:
                failures.append(
                    f"Rollback failed for {change.get('relative_path')}: {error}"
                )

        artifact_evidence, artifact_failures = self._restore_artifact_backups(
            queue
        )
        evidence.extend(artifact_evidence)
        failures.extend(artifact_failures)

        queue.rollback_performed = bool(
            applied or self._artifact_backup_records(queue)
        )
        queue.rollback_evidence = [*evidence, *failures]
        return list(queue.rollback_evidence)

    def rollback_after_runtime_failure(
        self,
        project_root: str,
        queue: ExecutionQueue,
    ) -> List[str]:
        """Restore the exact pre-execution source and pre-build artifacts.

        DeviceEngine owns ADB state restoration and runtime evidence capture.
        This method completes the transaction after a failed grouped runtime
        gate so the repository and APK no longer represent a failed candidate.
        """

        evidence = self._rollback_all_changes(project_root, queue)
        failed_device_tasks = [
            task
            for task in queue.tasks
            if task.task_type == ExecutionTaskType.DEVICE_VERIFY
            and task.status == ExecutionTaskStatus.FAILED
        ]
        for task in failed_device_tasks:
            task.evidence.extend(
                item for item in evidence if item not in task.evidence
            )
            if evidence:
                if any(
                    item.startswith("Rollback failed")
                    or item.startswith("Artifact rollback failed")
                    for item in evidence
                ):
                    task.error += (
                        " Runtime rollback was incomplete; inspect rollback evidence."
                    )
                else:
                    task.error += (
                        " Failed runtime candidate source and APK were rolled back safely."
                    )
        queue.status = "FAILED"
        return evidence

    def _fail_with_rollback(
        self,
        task: ExecutionTask,
        error: str,
        project_root: str,
        queue: ExecutionQueue,
    ) -> str:
        self.mark_failed(task.task_id, error)
        rollback = self._rollback_all_changes(project_root, queue)
        if rollback:
            task.evidence.extend(rollback)
            if any(item.startswith("Rollback failed") for item in rollback):
                task.error += " Rollback was incomplete; inspect evidence."
            else:
                task.error += " Applied source changes were rolled back safely."
        self._refresh_queue_status()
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
        queue: Optional[ExecutionQueue] = None,
        *,
        print_build_output: bool = False,
    ) -> str:
        """Run safe desktop tasks until completion or justified stop."""

        active_queue = queue or self._require_queue()
        self.queue = active_queue

        git_engine = self.git_engine_factory()
        change_engine = self.change_engine_factory(project_root)
        build_engine = self.build_engine_factory(project_root)

        while True:
            task = self.next_task(active_queue)

            if task is None:
                self._refresh_queue_status()
                return active_queue.status

            if task.requires_phone or task.task_type == ExecutionTaskType.DEVICE_VERIFY:
                active_queue.status = "WAITING_FOR_DEVICE_VERIFICATION"
                return active_queue.status

            if task.task_type == ExecutionTaskType.READ_SOURCE:
                self.mark_in_progress(task.task_id)
                evidence: List[str] = []
                try:
                    for target in task.targets:
                        if task.payload.get("allow_absent"):
                            candidate = (Path(project_root).resolve() / target).resolve()
                            try:
                                candidate.relative_to(Path(project_root).resolve())
                            except ValueError as error:
                                raise ValueError(
                                    f"Read target escapes project root: {target}"
                                ) from error
                            if candidate.exists():
                                raise FileExistsError(
                                    f"Approved ADD target already exists: {target}"
                                )
                            evidence.append(
                                f"{target} | approved new target is absent"
                            )
                            continue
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
                    return active_queue.status

                task.payload["checkpoint"] = {
                    "name": checkpoint.name,
                    "commit": checkpoint.commit,
                    "repo_root": checkpoint.repo_root,
                    "included_dirty_state": checkpoint.included_dirty_state,
                }
                self.mark_completed(
                    task.task_id,
                    [
                        f"Checkpoint {checkpoint.name}",
                        f"Commit {checkpoint.commit}",
                        f"Repository {checkpoint.repo_root}",
                    ],
                )
                continue

            if task.task_type == ExecutionTaskType.MODIFY_FILE:
                changes = self._change_specs(task)

                if not changes:
                    if self.implementation_engine is None:
                        active_queue.status = "WAITING_FOR_IMPLEMENTATION"
                        return active_queue.status

                    print(f"\nGenerating structured patch for {task.task_id}...")
                    try:
                        patch = self.implementation_engine.generate_patch(
                            project_root,
                            active_queue.goal,
                            task,
                        )
                    except Exception as error:
                        return self._fail_with_rollback(
                            task,
                            str(error),
                            project_root,
                            active_queue,
                        )

                    task.payload["changes"] = patch.changes
                    task.evidence.extend(
                        [
                            f"Implementation model: {patch.model}",
                            f"Patch generation attempts: {patch.attempts}",
                        ]
                    )
                    changes = patch.changes
                    if not changes and patch.no_change_reason:
                        self.mark_completed(
                            task.task_id,
                            [
                                f"Implementation compiler: {patch.model}",
                                patch.no_change_reason,
                            ],
                        )
                        continue

                self.mark_in_progress(task.task_id)
                try:
                    evidence, applied = self._apply_change_specs(
                        change_engine,
                        changes,
                    )
                    task.payload["applied_changes"] = applied
                except Exception as error:
                    return self._fail_with_rollback(
                        task,
                        str(error),
                        project_root,
                        active_queue,
                    )

                self.mark_completed(task.task_id, evidence)
                continue

            if task.task_type == ExecutionTaskType.CODE_REVIEW:
                if self.code_review_engine is None:
                    self.mark_blocked(
                        task.task_id,
                        "No post-implementation Code Review Engine is configured.",
                    )
                    return active_queue.status

                self.mark_in_progress(task.task_id)
                review_changes = self._latest_changes_by_path(
                    self._all_applied_changes(active_queue)
                )

                if (
                    task.payload.get("existing_state_review")
                    and not review_changes
                ):
                    source_states: List[Dict[str, Any]] = []
                    reviewed_sources: List[Dict[str, Any]] = []
                    try:
                        for target in task.targets:
                            details = change_engine.inspect(target)
                            source_path = details["path"]
                            content = (
                                __import__("pathlib")
                                .Path(source_path)
                                .read_text(encoding="utf-8")
                            )
                            source_states.append(
                                {
                                    "relative_path": target,
                                    "content": content,
                                }
                            )
                            reviewed_sources.append(
                                {
                                    "relative_path": target,
                                    "sha256": details["sha256"],
                                    "bytes": details["bytes"],
                                    "lines": details["lines"],
                                }
                            )
                    except Exception as error:
                        return self._fail_with_rollback(
                            task,
                            f"Current-state review failed: {error}",
                            project_root,
                            active_queue,
                        )

                    task.payload["reviewed_sources"] = reviewed_sources
                    result = (
                        self.code_review_engine.review_existing_state(
                            goal=active_queue.goal,
                            task_description=task.description,
                            source_states=source_states,
                        )
                    )
                else:
                    result = self.code_review_engine.review(
                        goal=active_queue.goal,
                        task_description=task.description,
                        applied_changes=review_changes,
                    )
                print()
                print(self.code_review_engine.generate_report(result))

                repair_attempts = 0
                while (
                    not result.approved
                    and not task.payload.get("existing_state_review")
                    and repair_attempts < int(
                        task.payload.get(
                            "max_repairs",
                            self.max_code_review_repairs,
                        )
                    )
                    and self.implementation_engine is not None
                ):
                    repair_attempts += 1
                    feedback = " | ".join(
                        finding.recommendation
                        for finding in result.findings
                    )
                    synthetic = SimpleNamespace(
                        task_id=f"{task.task_id}-repair-{repair_attempts}",
                        targets=list(task.targets),
                        description=(
                            "Repair the current applied source so it satisfies "
                            "the original approved goal. Review findings: "
                            + feedback
                        ),
                        payload={"review_feedback": feedback},
                    )
                    try:
                        patch = self.implementation_engine.generate_patch(
                            project_root,
                            active_queue.goal,
                            synthetic,
                        )
                        if not patch.changes:
                            raise RuntimeError(
                                patch.no_change_reason
                                or "Code-review repair produced no source change."
                            )
                        evidence, applied = self._apply_change_specs(
                            change_engine,
                            patch.changes,
                        )
                    except Exception as error:
                        return self._fail_with_rollback(
                            task,
                            f"Code-review repair failed: {error}",
                            project_root,
                            active_queue,
                        )

                    task.payload.setdefault("repair_changes", []).extend(applied)
                    task.evidence.extend(
                        [
                            f"Review repair model: {patch.model}",
                            f"Review repair attempt: {repair_attempts}",
                            *evidence,
                        ]
                    )
                    review_changes = self._latest_changes_by_path(
                        self._all_applied_changes(active_queue)
                    )
                    result = self.code_review_engine.review(
                        goal=active_queue.goal,
                        task_description=synthetic.description,
                        applied_changes=review_changes,
                    )
                    print()
                    print(self.code_review_engine.generate_report(result))

                task.payload["review_result"] = {
                    "approved": result.approved,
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
                    return self._fail_with_rollback(
                        task,
                        result.summary
                        + " "
                        + " | ".join(
                            finding.recommendation
                            for finding in result.findings
                        ),
                        project_root,
                        active_queue,
                    )

                self.mark_completed(
                    task.task_id,
                    [
                        f"Semantic code review: {result.status}",
                        f"Review model: {result.model}",
                        f"Review summary: {result.summary}",
                    ],
                )
                continue

            if task.task_type == ExecutionTaskType.BUILD:
                gradle_tasks = self._build_tasks(task)
                resolution_evidence: List[str] = []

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
                        return self._fail_with_rollback(
                            task,
                            str(error),
                            project_root,
                            active_queue,
                        )

                    if resolution is None:
                        active_queue.status = "WAITING_FOR_BUILD_SPEC"
                        return active_queue.status

                    gradle_tasks = resolution.tasks
                    task.payload["gradle_tasks"] = list(gradle_tasks)
                    resolution_evidence.extend(resolution.evidence)

                # Canonicalize again at execution time so a stale queue or
                # imported payload cannot widen a specific approved task with
                # an accidental generic lifecycle token.
                original_gradle_tasks = list(gradle_tasks)
                gradle_tasks = self.build_task_resolver.canonicalize_task_set(
                    gradle_tasks
                )
                if gradle_tasks != original_gradle_tasks:
                    resolution_evidence.append(
                        "Canonical Gradle task set: "
                        + ", ".join(gradle_tasks)
                        + " (discarded accidental generic task token(s))."
                    )
                    task.payload["gradle_tasks"] = list(gradle_tasks)

                # Final safety check prevents prose tokens from reaching Gradle.
                invalid = [
                    value
                    for value in gradle_tasks
                    if self.build_task_resolver._safe_task(value) is None
                ]
                if invalid:
                    return self._fail_with_rollback(
                        task,
                        "Unsafe or non-Gradle task(s) rejected: "
                        + ", ".join(invalid),
                        project_root,
                        active_queue,
                    )

                expected_artifacts = self._normalized_expected_artifacts(
                    task.payload.get(
                        "expected_artifacts",
                        self._expected_artifact_paths(active_queue.goal),
                    )
                )
                task.payload["expected_artifacts"] = list(expected_artifacts)
                if "artifact_backups" not in task.payload:
                    try:
                        task.payload["artifact_backups"] = (
                            self._snapshot_expected_artifacts(
                                build_engine,
                                expected_artifacts,
                            )
                        )
                    except Exception as error:
                        return self._fail_with_rollback(
                            task,
                            f"Pre-build artifact snapshot failed: {error}",
                            project_root,
                            active_queue,
                        )

                self.mark_in_progress(task.task_id)
                print(
                    "\nRunning Gradle task(s): " + ", ".join(gradle_tasks)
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
                    return self._fail_with_rollback(
                        task,
                        str(error),
                        project_root,
                        active_queue,
                    )

                retry_used = False
                if not result.success and self._transient_build_failure(result):
                    retry_used = True
                    print(
                        "⚠ Transient Gradle infrastructure failure detected; "
                        "retrying once with --no-daemon."
                    )
                    result = build_engine.run_gradle(
                        gradle_tasks,
                        extra_args=[
                            *task.payload.get("extra_args", []),
                            "--no-daemon",
                        ],
                        print_output=print_build_output,
                    )

                expected_artifacts = task.payload.get(
                    "expected_artifacts",
                    self._expected_artifact_paths(active_queue.goal),
                )
                if isinstance(expected_artifacts, str):
                    expected_artifacts = [expected_artifacts]
                expected_artifacts = [
                    str(value).strip()
                    for value in expected_artifacts
                    if str(value).strip()
                ]
                task.payload["expected_artifacts"] = list(expected_artifacts)

                artifact_records, missing_expected = self._select_build_artifacts(
                    build_engine,
                    result,
                    expected_artifacts,
                )
                task.payload["build_result"] = {
                    "success": result.success and not missing_expected,
                    "exit_code": result.exit_code,
                    "duration_seconds": result.duration_seconds,
                    "working_directory": str(
                        getattr(result, "working_directory", "")
                        or getattr(build_engine, "project_root", "")
                        or project_root
                    ),
                    "log_path": result.log_path,
                    "timed_out": result.timed_out,
                    "gradle_tasks": list(gradle_tasks),
                    "expected_artifacts": list(expected_artifacts),
                    "artifacts": artifact_records,
                    "retry_used": retry_used,
                    "error_lines": list(result.error_lines),
                }

                evidence = [
                    *resolution_evidence,
                    f"Gradle tasks: {', '.join(gradle_tasks)}",
                    f"Exit code: {result.exit_code}",
                    f"Build log: {result.log_path}",
                    f"Transient retry used: {retry_used}",
                ]
                evidence.extend(
                    f"Artifact: {artifact['relative_path']} | "
                    f"SHA-256 {artifact['sha256']} | "
                    f"expected={artifact.get('expected', False)} | "
                    f"updated={artifact.get('created_or_updated', False)}"
                    for artifact in artifact_records
                )

                if result.success and missing_expected:
                    task.evidence.extend(evidence)
                    return self._fail_with_rollback(
                        task,
                        "Build succeeded but the explicitly expected artifact "
                        "was not found: " + ", ".join(missing_expected),
                        project_root,
                        active_queue,
                    )

                if result.success:
                    print(
                        f"✅ Build completed in {result.duration_seconds:.1f}s."
                    )
                    for artifact in artifact_records:
                        print(f"✅ Artifact: {artifact['relative_path']}")
                    self.mark_completed(task.task_id, evidence)
                    continue

                task.evidence.extend(evidence)
                return self._fail_with_rollback(
                    task,
                    "\n".join(result.error_lines)
                    or f"Build exited with code {result.exit_code}.",
                    project_root,
                    active_queue,
                )

            if task.task_type == ExecutionTaskType.VERIFY:
                if self.verification_engine is None:
                    active_queue.status = "WAITING_FOR_VERIFICATION_ENGINE"
                    return active_queue.status

                self.mark_in_progress(task.task_id)
                try:
                    result = self.verification_engine.verify_queue(
                        project_root,
                        active_queue,
                        task,
                    )
                except Exception as error:
                    return self._fail_with_rollback(
                        task,
                        str(error),
                        project_root,
                        active_queue,
                    )

                print()
                print(self.verification_engine.generate_report(result))
                task.payload["verification_result"] = {
                    "success": result.success,
                    "checks": [
                        {
                            "name": check.name,
                            "passed": check.passed,
                            "evidence": check.evidence,
                        }
                        for check in result.checks
                    ],
                    "failures": list(result.failures),
                }

                if result.success:
                    self._mark_build_artifacts_verified(active_queue)
                    self.mark_completed(task.task_id, result.evidence)
                    continue

                return self._fail_with_rollback(
                    task,
                    "\n".join(result.failures)
                    or "Desktop verification failed.",
                    project_root,
                    active_queue,
                )

            self.mark_blocked(
                task.task_id,
                f"No handler exists for {task.task_type.value}.",
            )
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
            f"Cycle      : {active_queue.cycle_count}",
            f"Task Count : {len(active_queue.tasks)}",
            f"Next Task  : {next_task.task_id if next_task else 'None'}",
            f"Rolled Back: {active_queue.rollback_performed}",
            "",
        ]

        if active_queue.rollback_evidence:
            report.extend(
                [
                    "ROLLBACK EVIDENCE",
                    "-" * 70,
                    *[f"- {item}" for item in active_queue.rollback_evidence],
                    "",
                ]
            )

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
