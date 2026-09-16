from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
from typing import Any, Dict, List, Sequence, Tuple

from support.git_engine import GitEngine

from core.immutable_execution import (
    ExecutionQueue,
    ExecutionTask,
    ExecutionTaskStatus,
    ExecutionTaskType,
)


CONTRACT_VERSION = "1.0"
MAX_TARGETS = 12
MAX_EVIDENCE_FILES = 40
MAX_TEXT_BYTES = 2 * 1024 * 1024
MAX_REVIEW_CONTEXT_BYTES = 64 * 1024
_HASH_RE = re.compile(r"^[A-Fa-f0-9]{64}$")
_GIT_HASH_RE = re.compile(r"^[A-Fa-f0-9]{40,64}$")
_TASK_RE = re.compile(r"^[A-Za-z0-9_:.-]+$")
_ALLOWED_SOURCE_SUFFIXES = {
    ".kt", ".java", ".xml", ".kts", ".gradle", ".properties",
    ".json", ".md", ".txt", ".py", ".toml", ".yaml", ".yml",
}
_ALLOWED_ARTIFACT_SUFFIXES = {".apk", ".aab", ".aar", ".jar"}


class ExecutionContractError(RuntimeError):
    pass


def _digest_bytes(data: bytes) -> str:
    return sha256(data).hexdigest().upper()


def _digest_text(text: str) -> str:
    return _digest_bytes(text.encode("utf-8"))


def _safe_relative_path(raw: Any, *, artifact: bool = False) -> str:
    value = str(raw or "").strip().strip('"\'').replace("\\", "/")
    while value.startswith("./"):
        value = value[2:]
    if not value:
        raise ExecutionContractError("Contract path is empty.")
    path = Path(value)
    if path.is_absolute() or any(part in {"", ".", ".."} for part in path.parts):
        raise ExecutionContractError(f"Unsafe contract path: {raw!r}")
    suffix = path.suffix.casefold()
    allowed = _ALLOWED_ARTIFACT_SUFFIXES if artifact else _ALLOWED_SOURCE_SUFFIXES
    if suffix not in allowed:
        kind = "artifact" if artifact else "source"
        raise ExecutionContractError(f"Unsupported {kind} path: {value}")
    return "/".join(path.parts)


def _normalized_hash(raw: Any, *, field: str) -> str:
    value = str(raw or "").strip().upper()
    if not _HASH_RE.fullmatch(value):
        raise ExecutionContractError(f"{field} must be a 64-character SHA-256 value.")
    return value


def _nonempty_text(raw: Any, *, field: str, max_length: int = 20000) -> str:
    value = str(raw or "").strip()
    if not value:
        raise ExecutionContractError(f"{field} must not be empty.")
    if len(value) > max_length:
        raise ExecutionContractError(f"{field} exceeds {max_length} characters.")
    return value


def _list_of_text(raw: Any, *, field: str, maximum: int) -> Tuple[str, ...]:
    if raw is None:
        return tuple()
    if not isinstance(raw, list):
        raise ExecutionContractError(f"{field} must be a list.")
    values: List[str] = []
    for item in raw:
        value = " ".join(str(item or "").split())
        if not value:
            continue
        if value not in values:
            values.append(value)
    if len(values) > maximum:
        raise ExecutionContractError(f"{field} exceeds the safe maximum of {maximum}.")
    return tuple(values)


@dataclass(frozen=True)
class EvidenceFile:
    relative_path: str
    sha256: str
    role: str


@dataclass(frozen=True)
class FileOperation:
    operation: str  # create_file | replace_file
    relative_path: str
    new_text: str
    expected_before_sha256: str
    expected_after_sha256: str


@dataclass(frozen=True)
class PreparedContract:
    contract: "ExecutionContract"
    project_root: str
    queue: ExecutionQueue
    evidence_report: Dict[str, Any]
    canonical_goal: str


@dataclass(frozen=True)
class ExecutionContract:
    contract_version: str
    contract_id: str
    owner_approval: bool
    goal: str
    risk: str
    expected_git_head: str
    evidence_files: Tuple[EvidenceFile, ...]
    operations: Tuple[FileOperation, ...]
    build_tasks: Tuple[str, ...]
    expected_artifacts: Tuple[str, ...]
    desktop_verification: Tuple[str, ...]
    device_verification: Tuple[str, ...]
    success_condition: str
    semantic_review_required: bool

    @staticmethod
    def from_dict(raw: Dict[str, Any]) -> "ExecutionContract":
        if not isinstance(raw, dict):
            raise ExecutionContractError("Execution contract must be a JSON object.")
        version = str(raw.get("contract_version", "")).strip()
        if version != CONTRACT_VERSION:
            raise ExecutionContractError(
                f"Unsupported contract_version {version!r}; expected {CONTRACT_VERSION!r}."
            )
        if raw.get("owner_approval") is not True:
            raise ExecutionContractError("owner_approval must be true.")
        contract_id = _nonempty_text(raw.get("contract_id"), field="contract_id", max_length=120)
        goal = _nonempty_text(raw.get("goal"), field="goal", max_length=12000)
        risk = str(raw.get("risk", "MEDIUM")).strip().upper()
        if risk not in {"LOW", "MEDIUM", "HIGH"}:
            raise ExecutionContractError("risk must be LOW, MEDIUM, or HIGH.")
        expected_git_head = str(raw.get("expected_git_head", "")).strip().upper()
        if not _GIT_HASH_RE.fullmatch(expected_git_head):
            raise ExecutionContractError(
                "expected_git_head must be the exact 40- to 64-character Git commit hash."
            )

        raw_evidence = raw.get("evidence_files", [])
        if not isinstance(raw_evidence, list) or not raw_evidence:
            raise ExecutionContractError("evidence_files must be a non-empty list.")
        if len(raw_evidence) > MAX_EVIDENCE_FILES:
            raise ExecutionContractError(
                f"evidence_files exceeds the safe maximum of {MAX_EVIDENCE_FILES}."
            )
        evidence: List[EvidenceFile] = []
        evidence_seen = set()
        for index, item in enumerate(raw_evidence, start=1):
            if not isinstance(item, dict):
                raise ExecutionContractError(f"evidence_files[{index}] must be an object.")
            path = _safe_relative_path(item.get("relative_path"))
            key = path.casefold()
            if key in evidence_seen:
                raise ExecutionContractError(f"Duplicate evidence path: {path}")
            evidence_seen.add(key)
            evidence.append(
                EvidenceFile(
                    relative_path=path,
                    sha256=_normalized_hash(item.get("sha256"), field=f"evidence_files[{index}].sha256"),
                    role=_nonempty_text(item.get("role", "supporting_source"), field=f"evidence_files[{index}].role", max_length=120),
                )
            )

        raw_operations = raw.get("operations")
        if not isinstance(raw_operations, list) or not raw_operations:
            raise ExecutionContractError("operations must be a non-empty list.")
        if len(raw_operations) > MAX_TARGETS:
            raise ExecutionContractError(
                f"operations exceeds the safe maximum of {MAX_TARGETS}."
            )
        operations: List[FileOperation] = []
        target_seen = set()
        for index, item in enumerate(raw_operations, start=1):
            if not isinstance(item, dict):
                raise ExecutionContractError(f"operations[{index}] must be an object.")
            operation = str(item.get("operation", "")).strip().casefold()
            if operation not in {"create_file", "replace_file"}:
                raise ExecutionContractError(
                    f"operations[{index}].operation must be create_file or replace_file."
                )
            path = _safe_relative_path(item.get("relative_path"))
            key = path.casefold()
            if key in target_seen:
                raise ExecutionContractError(
                    "Each target may appear only once. Consolidate all edits into one final file: "
                    + path
                )
            target_seen.add(key)
            new_text = item.get("new_text")
            if not isinstance(new_text, str) or not new_text:
                raise ExecutionContractError(f"operations[{index}].new_text must be non-empty text.")
            encoded = new_text.encode("utf-8")
            if len(encoded) > MAX_TEXT_BYTES:
                raise ExecutionContractError(
                    f"operations[{index}].new_text exceeds {MAX_TEXT_BYTES} bytes."
                )
            expected_after = _normalized_hash(
                item.get("expected_after_sha256"),
                field=f"operations[{index}].expected_after_sha256",
            )
            actual_after = _digest_bytes(encoded)
            if actual_after != expected_after:
                raise ExecutionContractError(
                    f"operations[{index}] final-content SHA-256 mismatch for {path}: "
                    f"declared {expected_after}, calculated {actual_after}."
                )
            expected_before = "ABSENT"
            if operation == "replace_file":
                expected_before = _normalized_hash(
                    item.get("expected_before_sha256"),
                    field=f"operations[{index}].expected_before_sha256",
                )
            elif item.get("expected_before_sha256") not in (None, "", "ABSENT"):
                raise ExecutionContractError(
                    f"operations[{index}].expected_before_sha256 must be ABSENT or omitted for create_file."
                )
            operations.append(
                FileOperation(
                    operation=operation,
                    relative_path=path,
                    new_text=new_text,
                    expected_before_sha256=expected_before,
                    expected_after_sha256=expected_after,
                )
            )

        build_raw = raw.get("build", {})
        if not isinstance(build_raw, dict):
            raise ExecutionContractError("build must be an object.")
        tasks = _list_of_text(build_raw.get("tasks"), field="build.tasks", maximum=6)
        if not tasks:
            raise ExecutionContractError("build.tasks must contain at least one exact task.")
        for task in tasks:
            if not _TASK_RE.fullmatch(task):
                raise ExecutionContractError(f"Unsafe build task: {task}")
        artifacts_raw = build_raw.get("expected_artifacts")
        if not isinstance(artifacts_raw, list) or not artifacts_raw:
            raise ExecutionContractError("build.expected_artifacts must be a non-empty list.")
        artifacts: List[str] = []
        for item in artifacts_raw:
            path = _safe_relative_path(item, artifact=True)
            if path not in artifacts:
                artifacts.append(path)

        desktop = _list_of_text(
            raw.get("desktop_verification"), field="desktop_verification", maximum=30
        )
        device = _list_of_text(
            raw.get("device_verification"), field="device_verification", maximum=30
        )
        if not desktop:
            raise ExecutionContractError("desktop_verification must not be empty.")
        success = _nonempty_text(
            raw.get("success_condition"), field="success_condition", max_length=5000
        )
        semantic_review_required = bool(raw.get("semantic_review_required", True))
        if not semantic_review_required:
            raise ExecutionContractError(
                "semantic_review_required must be true; immutable execution never skips complete-context review."
            )

        return ExecutionContract(
            contract_version=version,
            contract_id=contract_id,
            owner_approval=True,
            goal=goal,
            risk=risk,
            expected_git_head=expected_git_head,
            evidence_files=tuple(evidence),
            operations=tuple(operations),
            build_tasks=tasks,
            expected_artifacts=tuple(artifacts),
            desktop_verification=desktop,
            device_verification=device,
            success_condition=success,
            semantic_review_required=semantic_review_required,
        )

    @staticmethod
    def load(path: str) -> "ExecutionContract":
        contract_path = Path(path).expanduser().resolve()
        if not contract_path.is_file():
            raise ExecutionContractError(f"Contract file does not exist: {contract_path}")
        try:
            raw = json.loads(contract_path.read_text(encoding="utf-8-sig"))
        except json.JSONDecodeError as error:
            raise ExecutionContractError(
                f"Contract JSON is invalid at line {error.lineno}, column {error.colno}: {error.msg}"
            ) from error
        return ExecutionContract.from_dict(raw)

    @property
    def target_paths(self) -> Tuple[str, ...]:
        return tuple(operation.relative_path for operation in self.operations)

    @property
    def contract_sha256(self) -> str:
        canonical = json.dumps(self.to_dict(), sort_keys=True, ensure_ascii=False, separators=(",", ":"))
        return _digest_text(canonical)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "contract_version": self.contract_version,
            "contract_id": self.contract_id,
            "owner_approval": self.owner_approval,
            "goal": self.goal,
            "risk": self.risk,
            "expected_git_head": self.expected_git_head,
            "evidence_files": [item.__dict__ for item in self.evidence_files],
            "operations": [item.__dict__ for item in self.operations],
            "build": {
                "tasks": list(self.build_tasks),
                "expected_artifacts": list(self.expected_artifacts),
            },
            "desktop_verification": list(self.desktop_verification),
            "device_verification": list(self.device_verification),
            "success_condition": self.success_condition,
            "semantic_review_required": self.semantic_review_required,
        }

    @staticmethod
    def _resolve(root: Path, relative: str) -> Path:
        candidate = (root / relative).resolve()
        try:
            candidate.relative_to(root)
        except ValueError as error:
            raise ExecutionContractError(f"Contract path escapes project root: {relative}") from error
        if candidate.is_symlink():
            raise ExecutionContractError(f"Contract path is a symbolic link: {relative}")
        return candidate

    def prepare(self, project_root: str) -> PreparedContract:
        root = Path(project_root).expanduser().resolve()
        if not root.is_dir():
            raise ExecutionContractError(f"Project root does not exist: {root}")

        git = GitEngine()
        git_state = git.inspect(str(root))
        if git_state.head.upper() != self.expected_git_head:
            raise ExecutionContractError(
                "Git HEAD drift: expected " + self.expected_git_head
                + ", found " + git_state.head.upper() + "."
            )
        staged_targets = git.staged_paths(str(root), list(self.target_paths))
        if staged_targets:
            raise ExecutionContractError(
                "Target files are already staged and cannot enter an immutable transaction: "
                + ", ".join(staged_targets)
            )

        evidence_report: Dict[str, Any] = {
            "contract_id": self.contract_id,
            "contract_sha256": self.contract_sha256,
            "project_root": str(root),
            "verified_utc": datetime.now(timezone.utc).isoformat(),
            "git": {
                "repo_root": git_state.repo_root,
                "branch": git_state.branch,
                "head": git_state.head.upper(),
                "preexisting_dirty_paths": list(git_state.status_lines),
                "staged_targets": staged_targets,
            },
            "evidence": [],
            "targets": [],
        }

        target_keys = {path.casefold() for path in self.target_paths}
        total_review_bytes = 0
        for item in self.evidence_files:
            if item.relative_path.casefold() in target_keys:
                raise ExecutionContractError(
                    "A path cannot be both supporting evidence and a mutable target: "
                    + item.relative_path
                )
            path = self._resolve(root, item.relative_path)
            if not path.is_file():
                raise ExecutionContractError(f"Required evidence file is missing: {item.relative_path}")
            data = path.read_bytes()
            if b"\x00" in data:
                raise ExecutionContractError(f"Evidence file appears binary: {item.relative_path}")
            actual = _digest_bytes(data)
            if actual != item.sha256:
                raise ExecutionContractError(
                    f"Evidence hash drift for {item.relative_path}: expected {item.sha256}, found {actual}."
                )
            total_review_bytes += len(data)
            if total_review_bytes > MAX_REVIEW_CONTEXT_BYTES:
                raise ExecutionContractError(
                    "Complete review context exceeds the safe limit of "
                    f"{MAX_REVIEW_CONTEXT_BYTES} bytes. Keep only directly relevant, "
                    "fully hashed source evidence in this contract."
                )
            evidence_report["evidence"].append(
                {
                    "relative_path": item.relative_path,
                    "role": item.role,
                    "sha256": actual,
                    "size_bytes": len(data),
                }
            )

        tasks: List[ExecutionTask] = []

        def add_task(
            task_type: ExecutionTaskType,
            description: str,
            targets: Sequence[str] = (),
            payload: Dict[str, Any] | None = None,
            *,
            requires_phone: bool = False,
        ) -> ExecutionTask:
            previous = tasks[-1].task_id if tasks else None
            task = ExecutionTask(
                task_id=f"T{len(tasks) + 1:03d}",
                task_type=task_type,
                description=description,
                targets=list(targets),
                depends_on=[previous] if previous else [],
                status=ExecutionTaskStatus.PENDING,
                requires_phone=requires_phone,
                payload={
                    **dict(payload or {}),
                    "contract_id": self.contract_id,
                    "contract_sha256": self.contract_sha256,
                    "cycle": 1,
                    "phone_forbidden": not bool(self.device_verification),
                },
            )
            tasks.append(task)
            return task

        prepared_changes: List[Tuple[FileOperation, Dict[str, Any]]] = []
        for operation in self.operations:
            path = self._resolve(root, operation.relative_path)
            if operation.operation == "create_file":
                total_review_bytes += len(operation.new_text.encode("utf-8"))
                if total_review_bytes > MAX_REVIEW_CONTEXT_BYTES:
                    raise ExecutionContractError(
                        "Complete target plus evidence review context exceeds the safe limit of "
                        f"{MAX_REVIEW_CONTEXT_BYTES} bytes."
                    )
                if path.exists():
                    raise ExecutionContractError(
                        f"CREATE target already exists: {operation.relative_path}"
                    )
                change = {
                    "relative_path": operation.relative_path,
                    "operation": "create_file",
                    "new_text": operation.new_text,
                    "expected_after_sha256": operation.expected_after_sha256,
                }
                before = "ABSENT"
            else:
                if not path.is_file():
                    raise ExecutionContractError(
                        f"REPLACE target is missing: {operation.relative_path}"
                    )
                data = path.read_bytes()
                if b"\x00" in data:
                    raise ExecutionContractError(
                        f"REPLACE target appears binary: {operation.relative_path}"
                    )
                actual_before = _digest_bytes(data)
                total_review_bytes += len(data) + len(operation.new_text.encode("utf-8"))
                if total_review_bytes > MAX_REVIEW_CONTEXT_BYTES:
                    raise ExecutionContractError(
                        "Complete target plus evidence review context exceeds the safe limit of "
                        f"{MAX_REVIEW_CONTEXT_BYTES} bytes."
                    )
                if actual_before != operation.expected_before_sha256:
                    raise ExecutionContractError(
                        f"Target hash drift for {operation.relative_path}: expected "
                        f"{operation.expected_before_sha256}, found {actual_before}."
                    )
                try:
                    old_text = data.decode("utf-8")
                except UnicodeDecodeError as error:
                    raise ExecutionContractError(
                        f"REPLACE target is not UTF-8: {operation.relative_path}"
                    ) from error
                if old_text == operation.new_text:
                    raise ExecutionContractError(
                        f"REPLACE target already equals final contract content: {operation.relative_path}"
                    )
                change = {
                    "relative_path": operation.relative_path,
                    "operation": "replace_exact",
                    "old_text": old_text,
                    "new_text": operation.new_text,
                    "expected_sha256": operation.expected_before_sha256,
                    "expected_occurrences": 1,
                    "expected_after_sha256": operation.expected_after_sha256,
                }
                before = actual_before
            evidence_report["targets"].append(
                {
                    "relative_path": operation.relative_path,
                    "operation": operation.operation,
                    "before_sha256": before,
                    "after_sha256": operation.expected_after_sha256,
                }
            )
            prepared_changes.append((operation, change))
            add_task(
                ExecutionTaskType.READ_SOURCE,
                (
                    f"Confirm approved new target is absent: {operation.relative_path}."
                    if operation.operation == "create_file"
                    else f"Read and hash the exact current target: {operation.relative_path}."
                ),
                [operation.relative_path],
                {
                    "allow_absent": operation.operation == "create_file",
                    "operation": "add" if operation.operation == "create_file" else "modify",
                    "expected_before_sha256": operation.expected_before_sha256,
                },
            )

        add_task(
            ExecutionTaskType.GIT_CHECKPOINT,
            "Create one verified Git checkpoint before the immutable contract transaction.",
            self.target_paths,
        )

        for operation, change in prepared_changes:
            add_task(
                ExecutionTaskType.MODIFY_FILE,
                (
                    f"Apply immutable contract final content to {operation.relative_path}; "
                    "no model generation and no repair mutation are permitted."
                ),
                [operation.relative_path],
                {"changes": [change], "max_repairs": 0, "immutable_contract": True},
            )

        add_task(
            ExecutionTaskType.CODE_REVIEW,
            "Review every complete target and every fully hashed supporting source against the immutable goal; findings may block but may not auto-repair.",
            self.target_paths,
            {"max_repairs": 0, "existing_state_review": False, "immutable_contract": True},
        )

        add_task(
            ExecutionTaskType.BUILD,
            "Run approved Gradle task(s): " + ", ".join(self.build_tasks),
            self.target_paths,
            {
                "gradle_tasks": list(self.build_tasks),
                "source_descriptions": ["Immutable execution contract build."],
                "expected_artifacts": list(self.expected_artifacts),
            },
        )

        add_task(
            ExecutionTaskType.VERIFY,
            "Verify every approved desktop criterion in one evidence pass.",
            self.target_paths,
            {"requirements": list(self.desktop_verification)},
        )

        if self.device_verification:
            add_task(
                ExecutionTaskType.DEVICE_VERIFY,
                "Run all approved runtime checks in one grouped phone block.",
                self.target_paths,
                {"requirements": list(self.device_verification)},
                requires_phone=True,
            )

        canonical_goal = self._canonical_goal()
        queue = ExecutionQueue(goal=canonical_goal, tasks=tasks, status="READY", cycle_count=1)
        return PreparedContract(
            contract=self,
            project_root=str(root),
            queue=queue,
            evidence_report=evidence_report,
            canonical_goal=canonical_goal,
        )

    def _canonical_goal(self) -> str:
        lines = [
            f"IMMUTABLE EXECUTION CONTRACT: {self.contract_id}",
            f"CONTRACT SHA-256: {self.contract_sha256}",
            f"RISK: {self.risk}",
            f"EXPECTED GIT HEAD: {self.expected_git_head}",
            "GOAL:",
            self.goal,
            "EXPECTED ARTIFACTS:",
        ]
        for artifact in self.expected_artifacts:
            label = "Expected APK" if artifact.casefold().endswith(".apk") else "Expected artifact"
            lines.append(f"{label}: {artifact}")
        lines.extend(["SUCCESS CONDITION:", self.success_condition])
        if self.device_verification:
            lines.append("Grouped device verification is required.")
        lines.append("No source mutation outside the immutable target set is authorized.")
        lines.append("No model-generated implementation or automatic repair mutation is authorized.")
        return "\n".join(lines)
