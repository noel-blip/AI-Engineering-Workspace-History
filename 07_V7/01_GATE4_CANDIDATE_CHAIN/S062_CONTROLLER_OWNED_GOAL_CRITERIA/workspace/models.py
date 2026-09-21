"""Serializable data models for one evidence-grounded engineering transaction."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field, is_dataclass
from enum import Enum
from typing import Any, Dict, List, Optional


class Phase(str, Enum):
    UNDERSTAND = "UNDERSTAND"
    DECIDE = "DECIDE"
    EXECUTE = "EXECUTE"
    BUILD_VERIFY = "BUILD_AND_VERIFY"
    EVALUATE = "EVALUATE"
    LEARN = "LEARN"
    COMPLETED = "COMPLETED"
    BLOCKED = "BLOCKED"
    FAILED = "FAILED"


class Verdict(str, Enum):
    PENDING = "PENDING"
    READY_FOR_OWNER_APPROVAL = "READY_FOR_OWNER_APPROVAL"
    WAITING_FOR_DEVICE_VERIFICATION = "WAITING_FOR_DEVICE_VERIFICATION"
    GOAL_ACHIEVED = "GOAL_ACHIEVED"
    BLOCKED_MISSING_EVIDENCE = "BLOCKED_MISSING_EVIDENCE"
    BLOCKED_OWNER_DECISION = "BLOCKED_OWNER_DECISION"
    BLOCKED_PROVIDER_UNAVAILABLE = "BLOCKED_PROVIDER_UNAVAILABLE"
    BLOCKED_PROVIDER_PROTOCOL = "BLOCKED_PROVIDER_PROTOCOL"
    BLOCKED_QUOTA = "BLOCKED_QUOTA"
    BLOCKED_CONTRACT_INVALID = "BLOCKED_CONTRACT_INVALID"
    FAILED_DESKTOP_VERIFICATION = "FAILED_DESKTOP_VERIFICATION"
    FAILED_DEVICE_VERIFICATION = "FAILED_DEVICE_VERIFICATION"
    FAILED_SCOPE_VIOLATION = "FAILED_SCOPE_VIOLATION"
    FAILED_AND_ROLLED_BACK = "FAILED_AND_ROLLED_BACK"
    INTERRUPTED_RESUMABLE = "INTERRUPTED_RESUMABLE"


@dataclass(frozen=True)
class ProjectProfile:
    project_id: str
    project_root: str
    project_type: str
    source_roots: List[str]
    document_paths: List[str]
    include_extensions: List[str]
    exclude_globs: List[str]
    build_wrapper: Optional[str] = None
    build_tasks: List[str] = field(default_factory=list)
    artifact_paths: List[str] = field(default_factory=list)
    package_name: Optional[str] = None
    launcher_activity: Optional[str] = None
    version_name: Optional[str] = None
    version_code: Optional[str] = None
    device_serial: Optional[str] = None
    android_sdk: Optional[str] = None
    java_home: Optional[str] = None
    git_branch: Optional[str] = None
    git_head: Optional[str] = None


@dataclass(frozen=True)
class TaskRequest:
    task_id: str
    project_id: str
    goal: str
    requested_roles: List[str]
    forbidden_scope: List[str]
    success_criteria: List[str]
    adopt_existing_paths: List[str] = field(default_factory=list)
    required_git_head: Optional[str] = None
    required_status_sha256: Optional[str] = None
    required_file_sha256: Dict[str, str] = field(default_factory=dict)
    require_device: bool = False
    allow_project_documentation: bool = False
    max_selected_files: int = 80
    max_selected_bytes: int = 16 * 1024 * 1024
    apply_verified_state: bool = True
    commit_verified_state: bool = True
    commit_message: Optional[str] = None
    require_independent_review: bool = True


@dataclass(frozen=True)
class EvidenceFile:
    key: str
    relative_path: str
    sha256: str
    size_bytes: int
    role: str
    reason: str
    encoding: Optional[str] = None
    newline: Optional[str] = None


@dataclass
class EvidenceManifest:
    task_id: str
    project_root: str
    inventory_count: int
    inventory_bytes: int
    selected: List[EvidenceFile] = field(default_factory=list)
    missing_roles: List[str] = field(default_factory=list)
    additions: List[Dict[str, str]] = field(default_factory=list)
    manifest_sha256: str = ""


@dataclass(frozen=True)
class Fact:
    fact_id: str
    file_key: str
    start_record: int
    end_record: int
    claim: str
    excerpt_sha256: str


@dataclass(frozen=True)
class LineEdit:
    start_line: int
    end_line: int
    expected_region_sha256: str
    replacement_text: str


@dataclass(frozen=True)
class ProposedChange:
    path: str
    action: str
    rationale_fact_ids: List[str]
    before_sha256: Optional[str]
    line_edits: List[LineEdit] = field(default_factory=list)
    create_text: Optional[str] = None
    replacement_text: Optional[str] = None


@dataclass(frozen=True)
class ContractTarget:
    path: str
    action: str
    before_sha256: Optional[str]
    candidate_relpath: Optional[str]
    after_sha256: Optional[str]
    rationale_fact_ids: List[str]


@dataclass(frozen=True)
class ArtifactSpec:
    relative_path: str
    package_name: Optional[str] = None
    version_name: Optional[str] = None
    version_code: Optional[str] = None
    require_apk_metadata: bool = False


@dataclass(frozen=True)
class DeviceStep:
    action: str
    args: Dict[str, Any] = field(default_factory=dict)
    required: bool = True


@dataclass
class SealedContract:
    protocol_version: str
    contract_id: str
    task_id: str
    project_id: str
    project_root: str
    baseline_head: str
    baseline_branch: str
    baseline_status_sha256: str
    baseline_index_sha256: Optional[str]
    evidence_manifest_sha256: str
    facts_sha256: str
    decision_sha256: str
    targets: List[ContractTarget]
    approved_paths: List[str]
    build_wrapper: Optional[str]
    build_tasks: List[str]
    artifacts: List[ArtifactSpec]
    desktop_checks: List[str]
    device_steps: List[DeviceStep]
    require_device: bool
    documentation_targets: List[str]
    rollback_policy: str
    goal_achieved_condition: List[str]
    contract_sha256: str = ""


@dataclass
class TaskState:
    protocol_version: str
    task_id: str
    project_id: str
    current_phase: str
    verdict: str
    completed_phases: List[str] = field(default_factory=list)
    phase_attempts: Dict[str, int] = field(default_factory=dict)
    completed_side_effects: List[str] = field(default_factory=list)
    task_root: str = ""
    baseline: Dict[str, Any] = field(default_factory=dict)
    evidence: Dict[str, Any] = field(default_factory=dict)
    decision: Dict[str, Any] = field(default_factory=dict)
    contract_path: Optional[str] = None
    contract_sha256: Optional[str] = None
    approval_path: Optional[str] = None
    execution: Dict[str, Any] = field(default_factory=dict)
    build: Dict[str, Any] = field(default_factory=dict)
    device: Dict[str, Any] = field(default_factory=dict)
    evaluation: Dict[str, Any] = field(default_factory=dict)
    failure: Optional[Dict[str, Any]] = None
    updated_utc: str = ""
    state_sha256: str = ""


def to_plain(value: Any) -> Any:
    if isinstance(value, Enum):
        return value.value
    if is_dataclass(value):
        return {k: to_plain(v) for k, v in asdict(value).items()}
    if isinstance(value, dict):
        return {str(k): to_plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [to_plain(v) for v in value]
    return value
