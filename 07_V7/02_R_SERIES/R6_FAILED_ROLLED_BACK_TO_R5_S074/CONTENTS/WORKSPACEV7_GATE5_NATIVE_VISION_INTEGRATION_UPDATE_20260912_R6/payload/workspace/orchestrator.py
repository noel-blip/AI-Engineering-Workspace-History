"""Evidence-first six-phase transaction controller.

The controller never lets a provider mutate the owner repository. Providers return structured
proposals; deterministic code materializes, seals, executes, verifies, closes, and records them.
"""

from __future__ import annotations

import difflib
import json
import os
import shutil
import traceback
from dataclasses import asdict
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence

from .build_verify import BuildVerifier
from .configuration import build_provider_router, load_project_profile, load_task_request, load_workspace_config
from .constants import CONTRACT_PROTOCOL_VERSION, WORKSPACE_PROTOCOL_VERSION
from .constants import (
    SUPPORTED_ECHO_AUTONOMOUS_DEVICE_CRITERIA,
    DEFAULT_FACT_CHUNK_BYTES,
    DEFAULT_FACT_CHUNK_RECORDS,
    DEFAULT_GUARDED_SELECTION_MAX_ITEMS,
    DEFAULT_SELECTION_MAX_ITEMS,
)
from .contracts import (
    approval_phrase,
    load_contract,
    load_contract_for_rejection,
    materialize_candidate,
    save_contract,
    seal_contract,
    verify_approval,
    write_approval,
)
from .device_verify import DeviceVerifier, RealADBTransport, device_inventory, find_adb, select_device
from .errors import (
    ContractError,
    EvidenceError,
    ProviderProtocolError,
    VerificationError,
    WorkspaceError,
)
from .evaluator import evaluate_task
from .evidence import EvidenceCollector
from .evidence_bundle import create_evidence_bundle, verify_evidence_bundle
from .io_utils import (
    atomic_write_json,
    atomic_write_text,
    canonical_json_bytes,
    decode_text,
    load_json,
    normalize_relative_path,
    safe_join,
    sha256_bytes,
    sha256_file,
    utc_now,
)
from .models import (
    ArtifactSpec,
    DeviceStep,
    EvidenceFile,
    EvidenceManifest,
    Fact,
    Phase,
    ProjectProfile,
    SealedContract,
    TaskRequest,
    TaskState,
    Verdict,
)
from .process_runner import ProcessRunner
from .providers import ProviderRouter
from .protocol import (
    decision_response_contract,
    fact_response_contract,
    implementation_response_contract,
    controller_adopt_payload,
    SELECT_CONTRACT,
    selection_response_contract,
    decision_prompt_payload,
    decision_system_prompt,
    fact_prompt_payload,
    fact_system_prompt,
    implementation_prompt_payload,
    implementation_system_prompt,
    parse_proposed_changes,
    seal_implementation_line_edits,
    exact_diagnostic_removal_lines,
    exact_guarded_baseline_review,
    review_prompt_payload,
    review_response_contract,
    partition_review_targets,
    review_system_prompt,
    normalize_review_fact_ids,
    validate_review_response,
    review_speculative_markers,
    select_decision_facts,
    required_decision_target_paths,
    required_decision_fact_ids,
    is_guarded_baseline_reconciliation,
    selection_prompt_payload,
    selection_system_prompt,
)
from .repository import (
    GitRepository,
    apply_candidate_targets,
    apply_verified_targets_to_owner,
    create_closure_rollback_journal,
    create_isolated_snapshot,
    recognize_completed_closure,
    rollback_owner_closure,
    validate_changed_scope,
    verify_contract_baseline,
)
from .state_store import StateStore
from .live_progress import event as live_event

_GATE4_OWNER_CHECKLIST_RETRY_SIGNATURES = {
    "3ff87d1bb2d687f5a8100db96a10dad4f1d153088ddde1fed0065b68c345737b": "documented-owner-checklist-retry-v1",
    "7095139b328684257ef9022eec74c0e79f1d0ad3b077c08ebcc56b2424400044": "durable-owner-checklist-retry-v2",
}
_GATE4_OWNER_CHECKLIST_RETRY_BYTES = 15550
_GATE4_OWNER_CHECKLIST_RETRY_MAX_BYTES = 14336

_EXECUTION_SNAPSHOT_EVIDENCE_ONLY_GRADLE_JAR_GLOBS = {"*.jar", "**/*.jar"}


def _execution_snapshot_exclude_globs(profile: ProjectProfile) -> List[str]:
    """Return build-sandbox exclusions without dropping the Gradle wrapper runtime."""

    patterns = list(dict.fromkeys([
        *profile.exclude_globs,
        "**/build/**",
        ".gradle/**",
        "**/.gradle/**",
    ]))
    wrapper_name = Path(profile.build_wrapper.replace("\\", "/")).name.casefold() if profile.build_wrapper else ""
    if wrapper_name in {"gradlew", "gradlew.bat"}:
        patterns = [
            pattern
            for pattern in patterns
            if pattern.replace("\\", "/").casefold()
            not in _EXECUTION_SNAPSHOT_EVIDENCE_ONLY_GRADLE_JAR_GLOBS
        ]
    return patterns


_GATE4_FALSE_ADOPT_REVIEW_SIGNATURE = {
    "failure_sha256": "5bfb17b313d27bdfa2d7b77889ff7edc225ffb77c18d2c8ca65a1447ce41019e",
    "decision_sha256": "b87c7e29512f50ba6d540d2e78c50b8f2bf08567f626b63d229a82be6c26f2c9",
    "review_sha256": "dee7105f6f039bb86b1407c5f141ba04b1c11ce399a1037a7b7013a8df09dee5",
    "review_provider_sha256": "addd6a41637c40b9968c28f5d80d3e3d2b76126a02afe2a8261ab315d2aa5df3",
    "review_request_sha256": "3d534ab52e4fa4245fb133749f987971004a528cae5866dcbf29c64b078e86d9",
    "review_response_sha256": "36596a69528bb410f39e2c55257146daf6fc6c850f4e4aecccdde889cef97f7e",
    "candidate_mainactivity_sha256": "3fa562336c8bc0fb6a6a0952fdb9b9a67fc13e131f759283083b8efb91d76818",
    "fact_id": "82fac14678daeedc6ef5",
    "paths": [
        "app/src/main/kotlin/com/music/echo/App.kt",
        "app/src/main/kotlin/com/music/echo/utils/EmbeddedArtworkFetcher.kt",
    ],
}

_GATE4_SPECULATIVE_ADOPT_REVIEW_SIGNATURE = {
    "candidate_mainactivity_sha256": "3fa562336c8bc0fb6a6a0952fdb9b9a67fc13e131f759283083b8efb91d76818",
    "finding": {
        "code": "UNSAFE_STATE_CHANGE",
        "description": (
            "The adoption of EmbeddedArtworkFetcher introduces a new component to the ImageLoader "
            "that handles embedded artwork extraction. This change could potentially introduce unsafe "
            "state changes or unexpected behavior if not properly tested."
        ),
        "fact_id": "82fac14678daeedc6ef5",
        "path": "app/src/main/kotlin/com/music/echo/utils/EmbeddedArtworkFetcher.kt",
    },
    "authorization_basis": "OWNER_EXPLICIT_EXACT_CURRENT_BYTES",
    "recovery_basis": "exact-speculative-owner-adopt-review-signature",
}

_GATE4_REPEATED_SPECULATIVE_REVIEW_PROTOCOL_SIGNATURE = {
    "task_id": "echo-baseline-reconciliation-20260801-production-facts",
    "candidate_mainactivity_sha256": "3fa562336c8bc0fb6a6a0952fdb9b9a67fc13e131f759283083b8efb91d76818",
    "path": "app/src/main/kotlin/com/music/echo/utils/EmbeddedArtworkFetcher.kt",
    "final_code": "UNSAFE_STATE_CHANGE",
    "fact_id": "82fac14678daeedc6ef5",
    "final_markers": ["may"],
    "understand_attempt": 1,
    "decide_attempt": 11,
    "checkpointed_chunks": 49,
    "fact_count": 207,
    "facts_sha256": "764d9ed17fdc66358de4cc9564d1f24098dab4b6a055349f8ee9c97c2dc68687",
    "manifest_sha256": "38b80ea1bcc2243026f29f58f3bec17c8d635d34dcdd17d5645722a5bcee62ad",
    "authorization_basis": "OWNER_EXPLICIT_EXACT_CURRENT_BYTES",
    "recovery_basis": "exact-repeated-speculative-review-protocol-signature",
}

# Actions that a model-authored decision may request.
#
# ``echo_autonomous_verification`` is deliberately absent: it is a
# controller-stamped, project-specific obligation created only after the
# model response has been validated. Exposing it in the model response schema
# needlessly changes the sealed decision request and allows a model to author
# an internal verifier action.
_SUPPORTED_DEVICE_ACTIONS = {
    "launch_activity",
    "wait",
    "press_back",
    "tap",
    "tap_text",
    "tap_resource",
    "assert_text",
    "assert_resource",
    "swipe",
    "assert_activity",
    "assert_media_session",
    "screenshot",
    "manual_observation",
}


class WorkspaceOrchestrator:
    def __init__(
        self,
        config_path: Path | str,
        *,
        runner: Optional[ProcessRunner] = None,
        interactive_device: bool = False,
        router: Optional[ProviderRouter] = None,
    ):
        self.config_path = Path(config_path).resolve()
        self.config = load_workspace_config(self.config_path)
        configured_runtime = Path(str(self.config.get("runtime_root") or "runtime"))
        if not configured_runtime.is_absolute():
            configured_runtime = self.config_path.parent / configured_runtime
        self.runtime_root = configured_runtime.resolve()
        self.runtime_root.mkdir(parents=True, exist_ok=True)
        self.runner = runner or ProcessRunner()
        self.router = router or build_provider_router(self.config, self.runner)
        self.interactive_device = interactive_device

    def _task_root(self, task_id: str) -> Path:
        clean = normalize_relative_path(task_id)
        if "/" in clean:
            raise ContractError("task_id must be one path-safe component.")
        return self.runtime_root / "tasks" / clean

    @staticmethod
    def _state_store(task_root: Path) -> StateStore:
        return StateStore(task_root / "state.json")

    @staticmethod
    def _save_inputs(task_root: Path, profile: ProjectProfile, request: TaskRequest) -> None:
        atomic_write_json(task_root / "inputs" / "project-profile.json", profile)
        atomic_write_json(task_root / "inputs" / "task-request.json", request)

    @staticmethod
    def _load_inputs(task_root: Path) -> tuple[ProjectProfile, TaskRequest]:
        profile = load_project_profile(task_root / "inputs" / "project-profile.json")
        request = load_task_request(task_root / "inputs" / "task-request.json")
        return profile, request

    @staticmethod
    def _sealed_run_context_payload(record: Mapping[str, Any]) -> Dict[str, Any]:
        payload = dict(record)
        payload["context_sha256"] = ""
        return payload

    def _write_run_context(self, task_root: Path, profile_path: Path, request_path: Path) -> None:
        record = {
            "schema": "workspace-v7-run-context-1",
            "workspace_protocol": WORKSPACE_PROTOCOL_VERSION,
            "config_path": str(self.config_path),
            "config_sha256": sha256_file(self.config_path),
            "profile_sha256": sha256_file(profile_path),
            "request_sha256": sha256_file(request_path),
            "task_id": load_json(request_path)["task_id"],
            "project_id": load_json(request_path)["project_id"],
            "created_utc": utc_now(),
            "context_sha256": "",
        }
        record["context_sha256"] = sha256_bytes(canonical_json_bytes(record))
        atomic_write_json(task_root / "run-context.json", record)

    def _verify_run_context(self, task_root: Path) -> Dict[str, Any]:
        path = task_root / "run-context.json"
        record = load_json(path)
        if not isinstance(record, dict) or record.get("schema") != "workspace-v7-run-context-1":
            raise EvidenceError("Task run-context schema is invalid.")
        claimed = str(record.get("context_sha256", ""))
        calculated = sha256_bytes(canonical_json_bytes(self._sealed_run_context_payload(record)))
        if not claimed or claimed != calculated:
            raise EvidenceError("Task run-context integrity hash mismatch.")
        expected = {
            "config_sha256": sha256_file(self.config_path),
            "profile_sha256": sha256_file(task_root / "inputs" / "project-profile.json"),
            "request_sha256": sha256_file(task_root / "inputs" / "task-request.json"),
        }
        failures = {
            key: {"expected": record.get(key), "actual": value}
            for key, value in expected.items()
            if record.get(key) != value
        }
        if failures:
            raise EvidenceError("Task configuration or sealed input files changed after creation.", details=failures)
        if Path(str(record.get("config_path", ""))).resolve() != self.config_path:
            raise EvidenceError("Task run-context points to a different Workspace configuration.")
        return record

    def _enforce_request_policy(self, request: TaskRequest) -> None:
        if request.apply_verified_state and self.config.get("apply_verified_state") is False:
            raise ContractError("Workspace configuration forbids owner-repository closure for this run.")
        if request.commit_verified_state and self.config.get("commit_verified_state") is False:
            raise ContractError("Workspace configuration forbids target-only commits for this run.")

    @staticmethod
    def _failure_envelope(exc: BaseException, phase: str) -> Dict[str, Any]:
        if isinstance(exc, WorkspaceError):
            verdict = exc.verdict
            code = exc.code
            details = exc.details or {}
        else:
            verdict = Verdict.FAILED_AND_ROLLED_BACK.value
            code = type(exc).__name__
            details = {}
        return {
            "phase": phase,
            "verdict": verdict,
            "code": code,
            "message": str(exc),
            "details": details,
            "traceback": traceback.format_exc(),
            "created_utc": utc_now(),
        }

    def _record_failure(self, state: TaskState, store: StateStore, exc: BaseException) -> None:
        envelope = self._failure_envelope(exc, state.current_phase)
        live_event(
            state.current_phase,
            "blocked safely",
            f"{envelope['code']}: {envelope['message']}",
            data={"verdict": envelope["verdict"], "code": envelope["code"], "details": envelope["details"]},
        )
        state.failure = envelope
        state.verdict = envelope["verdict"]
        store.save(state)
        atomic_write_json(Path(state.task_root) / "failure.json", envelope)

    def inspect_project(self, profile_path: Path | str) -> Dict[str, Any]:
        profile = load_project_profile(profile_path)
        root = Path(profile.project_root).resolve()
        repo = GitRepository(root)
        git = repo.inspect()
        build_wrapper_exists = bool(profile.build_wrapper and safe_join(root, profile.build_wrapper).is_file())
        artifacts = []
        for relative in profile.artifact_paths:
            path = safe_join(root, relative)
            artifacts.append({
                "path": relative,
                "exists": path.is_file(),
                "size_bytes": path.stat().st_size if path.is_file() else 0,
                "sha256": sha256_file(path) if path.is_file() else None,
            })
        result = {
            "workspace_protocol": WORKSPACE_PROTOCOL_VERSION,
            "project_id": profile.project_id,
            "project_root": str(root),
            "project_type": profile.project_type,
            "git": asdict(git),
            "build_wrapper": profile.build_wrapper,
            "build_wrapper_exists": build_wrapper_exists,
            "artifacts": artifacts,
            "read_only": True,
            "created_utc": utc_now(),
        }
        return result

    def start(self, profile_path: Path | str, request_path: Path | str) -> TaskState:
        profile = load_project_profile(profile_path)
        request = load_task_request(request_path)
        self._enforce_request_policy(request)
        if profile.project_id != request.project_id:
            raise ContractError("Task project_id does not match the project profile.")
        task_root = self._task_root(request.task_id)
        if task_root.exists():
            raise ContractError(f"Task already exists; use resume-task: {request.task_id}")
        task_root.mkdir(parents=True)
        self._save_inputs(task_root, profile, request)
        store = self._state_store(task_root)
        state = store.create(request.task_id, request.project_id, task_root)
        self._write_run_context(
            task_root,
            task_root / "inputs" / "project-profile.json",
            task_root / "inputs" / "task-request.json",
        )
        return self._advance(state, store, profile, request)

    def resume(self, task_id: str) -> TaskState:
        task_root = self._task_root(task_id)
        store = self._state_store(task_root)
        state = store.load()
        if state is None:
            raise ContractError(f"Task state does not exist: {task_id}")
        self._verify_run_context(task_root)
        profile, request = self._load_inputs(task_root)
        self._enforce_request_policy(request)
        if state.current_phase == Phase.COMPLETED.value:
            try:
                self._verify_completed_task(state, profile, request)
                return state
            except BaseException as exc:
                if Phase.LEARN.value in state.completed_phases:
                    state.completed_phases.remove(Phase.LEARN.value)
                state.current_phase = Phase.LEARN.value
                self._record_failure(state, store, exc)
                return state
        state.failure = None
        state.verdict = Verdict.PENDING.value
        store.save(state)
        return self._advance(state, store, profile, request)

    def approve(self, task_id: str, typed_phrase: str) -> TaskState:
        task_root = self._task_root(task_id)
        store = self._state_store(task_root)
        state = store.load()
        if state is None or not state.contract_path:
            raise ContractError("No sealed contract is available for approval.")
        self._verify_run_context(task_root)
        contract = load_contract(state.contract_path)
        approval_path = task_root / "approval" / "owner-approval.json"
        if approval_path.is_file():
            verify_approval(approval_path, contract)
            state.approval_path = str(approval_path)
            return state
        write_approval(approval_path, contract, typed_phrase)
        state.approval_path = str(approval_path)
        state.verdict = Verdict.PENDING.value
        store.save(state)
        return state

    def _recover_after_prior_contract_rejection(
        self,
        *,
        task_root: Path,
        store: StateStore,
        state: TaskState,
        profile: ProjectProfile,
        request: TaskRequest,
        expected_contract_sha256: str,
        reason: str,
    ) -> TaskState:
        """Finish an exact rejection that already archived the contract but left stale DECIDE output.

        This path exists for the real Gate-4 failure where contract rejection succeeded, then the
        immediately resumed DECIDE phase re-read the old decision.json and blocked. The archived
        contract and receipt are treated as the cryptographic authority; Echo Music and UNDERSTAND
        evidence are reverified before stale DECIDE artifacts are archived and removed.
        """

        expected = str(expected_contract_sha256).strip().lower()
        if not expected:
            raise ContractError("Contract recovery requires the exact rejected contract hash.")
        if state.contract_path or state.contract_sha256:
            raise ContractError("Prior-rejection recovery is only valid after the active contract was cleared.")
        approval_path = task_root / "approval" / "owner-approval.json"
        if state.approval_path or approval_path.exists():
            raise ContractError("An approved task cannot enter prior-rejection recovery.")
        if state.completed_side_effects:
            raise ContractError(
                "Prior-rejection recovery is forbidden after any durable side effect.",
                details={"completed_side_effects": list(state.completed_side_effects)},
            )
        if state.current_phase != Phase.DECIDE.value:
            raise ContractError(
                f"Prior-rejection recovery requires DECIDE, got {state.current_phase}."
            )
        if Phase.UNDERSTAND.value not in state.completed_phases or Phase.DECIDE.value in state.completed_phases:
            raise ContractError("Prior-rejection recovery requires completed UNDERSTAND and incomplete DECIDE.")
        if not str(reason).strip():
            raise ContractError("Prior-rejection recovery requires a non-blank evidence-backed reason.")

        current_path = task_root / "contract_rejection_current.json"
        current = load_json(current_path)
        if not isinstance(current, dict):
            raise ContractError("Current contract-rejection receipt is not one JSON object.")
        if str(current.get("contract_sha256", "")).lower() != expected:
            raise ContractError(
                "Current rejection receipt does not match the exact requested contract hash.",
                details={"expected": expected, "actual": current.get("contract_sha256")},
            )
        if current.get("task_id") != state.task_id or current.get("task_id") != request.task_id:
            raise ContractError("Current rejection receipt task identity mismatch.")
        if current.get("project_id") != state.project_id or current.get("project_id") != request.project_id:
            raise ContractError("Current rejection receipt project identity mismatch.")

        archive = Path(str(current.get("archive_path", ""))).resolve()
        rejection_root = (task_root / "contract_rejections").resolve()
        try:
            archive.relative_to(rejection_root)
        except ValueError as exc:
            raise ContractError("Current rejection archive points outside the durable task.") from exc
        receipt_path = archive / "REJECTION_RECEIPT.json"
        archived_contract_path = archive / "contract" / "sealed-contract.json"
        if not archive.is_dir() or not receipt_path.is_file() or not archived_contract_path.is_file():
            raise ContractError("Exact rejection archive is incomplete or missing.")
        receipt = load_json(receipt_path)
        if not isinstance(receipt, dict) or str(receipt.get("contract_sha256", "")).lower() != expected:
            raise ContractError("Archived rejection receipt does not match the exact contract hash.")
        if receipt.get("task_id") != state.task_id or receipt.get("project_id") != state.project_id:
            raise ContractError("Archived rejection receipt identity mismatch.")
        archived_contract = load_contract_for_rejection(archived_contract_path)
        if archived_contract.contract_sha256.lower() != expected:
            raise ContractError("Archived sealed contract hash mismatch during recovery.")
        if archived_contract.task_id != state.task_id or archived_contract.project_id != state.project_id:
            raise ContractError("Archived sealed contract identity mismatch during recovery.")
        if Path(archived_contract.project_root).resolve() != Path(profile.project_root).resolve():
            raise ContractError("Archived sealed contract project root mismatch during recovery.")

        owner_root = Path(profile.project_root).resolve()
        owner_state = GitRepository(owner_root).inspect()
        self._verify_resume_baseline(state, owner_state)
        for field in ("head", "status_sha256", "index_sha256"):
            receipt_key = f"owner_git_{field}" if field == "head" else f"owner_{field}"
            receipt_value = receipt.get(receipt_key)
            actual_value = getattr(owner_state, field)
            if receipt_value and receipt_value != actual_value:
                raise ContractError(
                    "Owner Git state changed after exact contract rejection.",
                    details={"field": field, "expected": receipt_value, "actual": actual_value},
                )
        target_hash_failures = {}
        for target in archived_contract.targets:
            if target.before_sha256 is None:
                continue
            current_target = safe_join(owner_root, target.path)
            current_hash = sha256_file(current_target) if current_target.is_file() else None
            if current_hash != target.before_sha256:
                target_hash_failures[target.path] = {
                    "expected": target.before_sha256,
                    "actual": current_hash,
                }
        if target_hash_failures:
            raise ContractError(
                "Echo Music target bytes changed after contract rejection.",
                details={"target_hash_failures": target_hash_failures},
            )

        stale_items = [
            Path("contract"),
            Path("candidate"),
            Path("decision"),
            Path("provider_calls") / "decision",
            Path("provider_calls") / "implementation",
            Path("provider_calls") / "review",
            Path("provider_calls") / "review-controller-retry",
            Path("failure.json"),
        ]
        existing_items = [relative for relative in stale_items if (task_root / relative).exists()]
        if not existing_items and state.failure is None and state.verdict == Verdict.PENDING.value:
            live_event(
                "CONTRACT",
                "rejection recovery already clean",
                f"same task is ready at DECIDE; contract={expected}",
            )
            return state

        recovery_root = task_root / "post_rejection_recoveries"
        recovery_root.mkdir(parents=True, exist_ok=True)
        sequence = len([item for item in recovery_root.iterdir() if item.is_dir() and item.name.startswith("recovery-")]) + 1
        recovery_archive = recovery_root / f"recovery-{sequence:03d}-{expected[:12]}"
        stage = recovery_root / f".stage-{sequence:03d}-{expected[:12]}"
        if stage.exists() or recovery_archive.exists():
            raise ContractError("Prior-rejection recovery archive path already exists.")
        stage.mkdir(parents=True)
        copied = []
        for relative in existing_items:
            source = task_root / relative
            destination = stage / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            if source.is_dir():
                shutil.copytree(source, destination)
            else:
                shutil.copy2(source, destination)
            copied.append(relative.as_posix())
        recovery_receipt = {
            "schema": "workspace-v7-post-rejection-recovery-1",
            "task_id": state.task_id,
            "project_id": state.project_id,
            "rejected_contract_sha256": expected,
            "source_rejection_archive": str(archive),
            "reason": str(reason).strip(),
            "created_utc": utc_now(),
            "owner_git_head": owner_state.head,
            "owner_status_sha256": owner_state.status_sha256,
            "owner_index_sha256": owner_state.index_sha256,
            "preserved_understand_checkpoint_count": int(state.evidence.get("checkpointed_chunks", 0)),
            "preserved_fact_count": int(state.evidence.get("fact_count", 0)),
            "archived_stale_items": copied,
        }
        atomic_write_json(stage / "RECOVERY_RECEIPT.json", recovery_receipt)
        stage.rename(recovery_archive)

        removed: List[Path] = []
        try:
            for relative in existing_items:
                source = task_root / relative
                if source.is_dir():
                    shutil.rmtree(source)
                elif source.exists():
                    source.unlink()
                removed.append(relative)
            state.current_phase = Phase.DECIDE.value
            state.verdict = Verdict.PENDING.value
            state.contract_path = None
            state.contract_sha256 = None
            state.approval_path = None
            state.decision = {}
            state.execution = {}
            state.build = {}
            state.device = {}
            state.evaluation = {}
            state.failure = None
            store.save(state)
        except BaseException:
            for relative in removed:
                archived = recovery_archive / relative
                destination = task_root / relative
                if not archived.exists():
                    continue
                destination.parent.mkdir(parents=True, exist_ok=True)
                if archived.is_dir():
                    shutil.copytree(archived, destination, dirs_exist_ok=True)
                else:
                    shutil.copy2(archived, destination)
            raise

        atomic_write_json(task_root / "post_rejection_recovery_current.json", {
            **recovery_receipt,
            "archive_path": str(recovery_archive),
            "state_sha256_after_recovery": state.state_sha256,
            "next_phase": state.current_phase,
        })
        live_event(
            "CONTRACT",
            "stale DECIDE transaction quarantined",
            f"same task ready for a fresh decision; checkpoints={state.evidence.get('checkpointed_chunks', 0)}; facts={state.evidence.get('fact_count', 0)}",
            data={"recovery_archive": str(recovery_archive), "next_phase": state.current_phase},
        )
        return state

    def _archive_failed_controller_goal_decide(
        self,
        *,
        task_root: Path,
        store: StateStore,
        state: TaskState,
        profile: ProjectProfile,
        request: TaskRequest,
        reason: str,
    ) -> TaskState:
        """Archive the exact current failed DECIDE attempt before a controller-owned retry.

        The real owner run produced a valid streamed decision whose model-authored copy of the
        immutable finish checklist was incomplete. The single repair retry then exceeded the
        sealed request boundary because the old error text repeated every missing criterion.
        This recovery accepts only that exact evidence shape and preserves UNDERSTAND.
        """

        approval_path = task_root / "approval" / "owner-approval.json"
        if state.contract_path or state.contract_sha256:
            raise ContractError("Failed-DECIDE recovery is forbidden while an active contract exists.")
        if state.approval_path or approval_path.exists():
            raise ContractError("Failed-DECIDE recovery is forbidden after owner approval.")
        if state.completed_side_effects:
            raise ContractError(
                "Failed-DECIDE recovery is forbidden after any durable side effect.",
                details={"completed_side_effects": list(state.completed_side_effects)},
            )
        if state.current_phase != Phase.DECIDE.value:
            raise ContractError(
                f"Failed-DECIDE recovery requires DECIDE, got {state.current_phase}."
            )
        if Phase.UNDERSTAND.value not in state.completed_phases or Phase.DECIDE.value in state.completed_phases:
            raise ContractError("Failed-DECIDE recovery requires completed UNDERSTAND and incomplete DECIDE.")
        if not isinstance(state.failure, Mapping) or state.failure.get("code") != "PROVIDER_PROTOCOL":
            raise ContractError("Failed-DECIDE recovery requires the exact provider-protocol blocker.")
        if not str(reason).strip():
            raise ContractError("Failed-DECIDE recovery requires a non-blank evidence-backed reason.")

        decision_calls = task_root / "provider_calls" / "decision"
        first_error_path = decision_calls / "protocol-error.json"
        retry_boundary_path = decision_calls / "retry-2" / "request-boundary-error.json"
        failure_path = task_root / "failure.json"
        if not failure_path.is_file():
            raise ContractError("Failed-DECIDE recovery requires the durable failure receipt.")
        durable_failure = load_json(failure_path)
        if not isinstance(durable_failure, Mapping) or canonical_json_bytes(durable_failure) != canonical_json_bytes(state.failure):
            raise ContractError("Failed-DECIDE recovery state and durable failure receipt do not match exactly.")

        state_boundary = state.failure.get("details", {})
        if not isinstance(state_boundary, Mapping):
            state_boundary = {}
        state_attempt_present = "attempt" in state_boundary
        state_attempt = int(state_boundary.get("attempt", 0) or 0)
        state_boundary_status = state_boundary.get("status")
        state_request_sha256 = str(state_boundary.get("request_sha256", "")).casefold()
        state_signature_id = _GATE4_OWNER_CHECKLIST_RETRY_SIGNATURES.get(state_request_sha256)
        state_boundary_identity_matches = (
            state_boundary_status in (None, "BLOCKED_PROVIDER_PROTOCOL")
            and state_boundary.get("kind") == "request_too_large"
            and state_signature_id is not None
            and int(state_boundary.get("request_bytes", 0) or 0)
                == _GATE4_OWNER_CHECKLIST_RETRY_BYTES
            and int(state_boundary.get("max_request_bytes", 0) or 0)
                == _GATE4_OWNER_CHECKLIST_RETRY_MAX_BYTES
        )
        exact_state_signature = state_boundary_identity_matches and state_attempt_present and state_attempt == 2
        # G4_FOUR_PIECE_FIX created this durable blocker before provider boundary receipts
        # carried an explicit attempt field. Its old provider wrote the exact request seal,
        # byte count, maximum, status, and kind but omitted only `attempt`. Accept that one
        # legacy shape because failure.json must still equal state.failure byte-for-byte and
        # every approval, side-effect, Git, and guarded-target check below must also pass.
        exact_legacy_state_signature = (
            state_boundary_identity_matches
            and not state_attempt_present
            and state.failure.get("message") == "Provider request exceeds the configured byte boundary."
        )

        first_error = load_json(first_error_path) if first_error_path.is_file() else None
        retry_boundary = load_json(retry_boundary_path) if retry_boundary_path.is_file() else None
        first_message = str(first_error.get("message", "")) if isinstance(first_error, Mapping) else ""
        file_evidence_matches = (
            isinstance(first_error, Mapping)
            and "goal_achieved_condition" in first_message
            and "controller-required" in first_message
            and isinstance(retry_boundary, Mapping)
            and retry_boundary.get("kind") == "request_too_large"
            and int(retry_boundary.get("attempt", 0) or 0) == 2
            and str(retry_boundary.get("request_sha256", "")).casefold()
                in _GATE4_OWNER_CHECKLIST_RETRY_SIGNATURES
            and int(retry_boundary.get("request_bytes", 0) or 0)
                == _GATE4_OWNER_CHECKLIST_RETRY_BYTES
            and int(retry_boundary.get("max_request_bytes", 0) or 0)
                == _GATE4_OWNER_CHECKLIST_RETRY_MAX_BYTES
        )
        if not file_evidence_matches and not exact_state_signature and not exact_legacy_state_signature:
            raise ContractError(
                "Failed-DECIDE recovery does not match the exact owner-checklist retry failure.",
                details={
                    "first_protocol_error_exists": first_error_path.is_file(),
                    "retry_boundary_error_exists": retry_boundary_path.is_file(),
                    "state_attempt_present": state_attempt_present,
                    "state_attempt": state_attempt if state_attempt_present else None,
                    "state_boundary": dict(state_boundary),
                    "required_request_sha256_any": sorted(_GATE4_OWNER_CHECKLIST_RETRY_SIGNATURES),
                    "required_request_bytes": _GATE4_OWNER_CHECKLIST_RETRY_BYTES,
                    "required_max_request_bytes": _GATE4_OWNER_CHECKLIST_RETRY_MAX_BYTES,
                },
            )

        # A retry with attempt=2 can only be constructed after an attempt-1 deterministic
        # protocol rejection. The exact request seal above identifies the real owner-checklist
        # retry even when the old per-attempt files were not retained by the earlier release.
        recovery_basis = (
            "per-attempt-files-and-state-signature"
            if file_evidence_matches and exact_state_signature
            else "per-attempt-files-and-legacy-state-signature"
            if file_evidence_matches and exact_legacy_state_signature
            else "per-attempt-files"
            if file_evidence_matches
            else "exact-state-boundary-signature"
            if exact_state_signature
            else "exact-legacy-state-boundary-signature"
        )
        retry_boundary_record = dict(retry_boundary) if isinstance(retry_boundary, Mapping) else dict(state_boundary)

        owner_root = Path(profile.project_root).resolve()
        owner_state = GitRepository(owner_root).inspect()
        self._verify_resume_baseline(state, owner_state)
        if request.required_git_head and request.required_git_head.casefold() != owner_state.head.casefold():
            raise EvidenceError("Task Git HEAD guard changed before failed-DECIDE recovery.")
        if (
            request.required_status_sha256
            and request.required_status_sha256.casefold() != owner_state.status_sha256.casefold()
        ):
            raise EvidenceError("Task working-tree status changed before failed-DECIDE recovery.")
        target_hash_failures: Dict[str, Dict[str, Optional[str]]] = {}
        for relative, expected in sorted(request.required_file_sha256.items()):
            current = safe_join(owner_root, relative)
            actual = sha256_file(current) if current.is_file() else None
            if actual is None or actual.casefold() != str(expected).casefold():
                target_hash_failures[relative] = {
                    "expected": str(expected).casefold(),
                    "actual": actual,
                }
        if target_hash_failures:
            raise EvidenceError(
                "Guarded app bytes changed before failed-DECIDE recovery.",
                details={"target_hash_failures": target_hash_failures},
            )

        archive_root = task_root / "decision_retry_archives"
        archive_root.mkdir(parents=True, exist_ok=True)
        sequence = len([item for item in archive_root.iterdir() if item.is_dir() and item.name.startswith("retry-")]) + 1
        boundary_sha = str(retry_boundary_record.get("request_sha256", ""))
        suffix = boundary_sha[:12] if boundary_sha else f"attempt-{state.phase_attempts.get(Phase.DECIDE.value, 0)}"
        archive = archive_root / f"retry-{sequence:03d}-{suffix}"
        if archive.exists():
            raise ContractError(f"Failed-DECIDE archive already exists: {archive}")
        stage = archive_root / f".stage-{sequence:03d}-{suffix}"
        if stage.exists():
            shutil.rmtree(stage)
        stage.mkdir(parents=True)
        active_items = [
            Path("decision"),
            Path("provider_calls") / "decision",
            Path("failure.json"),
        ]
        copied: List[str] = []
        for relative in active_items:
            source = task_root / relative
            if not source.exists():
                continue
            destination = stage / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            if source.is_dir():
                shutil.copytree(source, destination)
            else:
                shutil.copy2(source, destination)
            copied.append(relative.as_posix())

        archive_files = []
        for path in sorted(stage.rglob("*"), key=lambda item: item.as_posix().casefold()):
            if path.is_file():
                archive_files.append({
                    "path": path.relative_to(stage).as_posix(),
                    "size_bytes": path.stat().st_size,
                    "sha256": sha256_file(path),
                })
        receipt = {
            "schema": "workspace-v7-controller-goal-decide-retry-1",
            "task_id": state.task_id,
            "project_id": state.project_id,
            "reason": str(reason).strip(),
            "created_utc": utc_now(),
            "owner_git_head": owner_state.head,
            "owner_status_sha256": owner_state.status_sha256,
            "owner_index_sha256": owner_state.index_sha256,
            "recovery_basis": recovery_basis,
            "retry_signature_id": (
                _GATE4_OWNER_CHECKLIST_RETRY_SIGNATURES.get(boundary_sha.casefold())
                if boundary_sha
                else None
            ),
            "legacy_attempt_field_missing": bool(exact_legacy_state_signature),
            "first_protocol_error_present": first_error_path.is_file(),
            "retry_boundary_error_present": retry_boundary_path.is_file(),
            "first_protocol_error_sha256": sha256_file(first_error_path) if first_error_path.is_file() else None,
            "retry_boundary_error_sha256": sha256_file(retry_boundary_path) if retry_boundary_path.is_file() else None,
            "durable_failure_sha256": sha256_file(failure_path),
            "retry_request_sha256": boundary_sha or None,
            "retry_request_bytes": int(retry_boundary_record.get("request_bytes", 0) or 0),
            "retry_request_max_bytes": int(retry_boundary_record.get("max_request_bytes", 0) or 0),
            "preserved_understand_checkpoint_count": int(state.evidence.get("checkpointed_chunks", 0)),
            "preserved_fact_count": int(state.evidence.get("fact_count", 0)),
            "copied_active_items": copied,
            "archive_files": archive_files,
        }
        atomic_write_json(stage / "DECIDE_RETRY_RECEIPT.json", receipt)
        stage.rename(archive)

        removed: List[Path] = []
        try:
            for relative in active_items:
                source = task_root / relative
                if not source.exists():
                    continue
                if source.is_dir():
                    shutil.rmtree(source)
                else:
                    source.unlink()
                removed.append(relative)
            state.current_phase = Phase.DECIDE.value
            state.verdict = Verdict.PENDING.value
            state.decision = {}
            state.failure = None
            store.save(state)
        except BaseException:
            for relative in removed:
                archived = archive / relative
                destination = task_root / relative
                if not archived.exists():
                    continue
                destination.parent.mkdir(parents=True, exist_ok=True)
                if archived.is_dir():
                    shutil.copytree(archived, destination, dirs_exist_ok=True)
                else:
                    shutil.copy2(archived, destination)
            raise

        atomic_write_json(task_root / "decision_retry_current.json", {
            **receipt,
            "archive_path": str(archive),
            "state_sha256_after_recovery": state.state_sha256,
            "next_phase": state.current_phase,
        })
        live_event(
            "DECIDE",
            "failed planning attempt archived",
            (
                "The incomplete model checklist and oversized repair retry were preserved as evidence; "
                f"same task can redraw the plan with {state.evidence.get('checkpointed_chunks', 0)} checkpoints "
                f"and {state.evidence.get('fact_count', 0)} facts."
            ),
            data={
                "archive_path": str(archive),
                "next_phase": state.current_phase,
                "checkpointed_chunks": state.evidence.get("checkpointed_chunks", 0),
                "fact_count": state.evidence.get("fact_count", 0),
            },
        )
        return state

    def _archive_repeated_speculative_review_protocol(
        self,
        *,
        task_root: Path,
        store: StateStore,
        state: TaskState,
        profile: ProjectProfile,
        request: TaskRequest,
        reason: str,
    ) -> TaskState:
        """Archive only the exact repeated speculative-review protocol stop from the owner run.

        The 2026-08-03 owner evidence proved two consecutive independent-review responses that
        described possibilities on owner-authorized ADOPT context instead of concrete defects.
        This recovery validates both provider transactions, the exact final durable blocker, the
        candidate, task continuity, Git identity, and all four source hashes before clearing only
        the unapproved DECIDE transaction.
        """

        signature = _GATE4_REPEATED_SPECULATIVE_REVIEW_PROTOCOL_SIGNATURE
        approval_path = task_root / "approval" / "owner-approval.json"
        if state.task_id != signature["task_id"] or request.task_id != signature["task_id"]:
            raise ContractError("Repeated-review recovery is closed to the exact baseline task.")
        if state.contract_path or state.contract_sha256:
            raise ContractError("Repeated-review recovery is forbidden while an active contract exists.")
        if state.approval_path or approval_path.exists():
            raise ContractError("Repeated-review recovery is forbidden after owner approval.")
        if state.completed_side_effects:
            raise ContractError(
                "Repeated-review recovery is forbidden after any durable side effect.",
                details={"completed_side_effects": list(state.completed_side_effects)},
            )
        if state.current_phase != Phase.DECIDE.value:
            raise ContractError(f"Repeated-review recovery requires DECIDE, got {state.current_phase}.")
        if Phase.UNDERSTAND.value not in state.completed_phases or Phase.DECIDE.value in state.completed_phases:
            raise ContractError("Repeated-review recovery requires completed UNDERSTAND and incomplete DECIDE.")
        if state.verdict != Verdict.BLOCKED_PROVIDER_PROTOCOL.value:
            raise ContractError(
                "Repeated-review recovery requires the exact provider-protocol verdict.",
                details={"verdict": state.verdict},
            )
        if not isinstance(state.failure, Mapping):
            raise ContractError("Repeated-review recovery requires a durable failure object.")
        expected_details = {
            "code": signature["final_code"],
            "kind": "speculative_review_finding",
            "markers": list(signature["final_markers"]),
            "path": signature["path"],
        }
        if (
            state.failure.get("code") != "PROVIDER_PROTOCOL"
            or state.failure.get("phase") != Phase.DECIDE.value
            or state.failure.get("verdict") != Verdict.BLOCKED_PROVIDER_PROTOCOL.value
            or state.failure.get("message")
            != "Independent review reported a hypothetical risk instead of a concrete observed defect."
            or state.failure.get("details") != expected_details
        ):
            raise ContractError(
                "Repeated-review recovery does not match the exact durable speculative-review blocker.",
                details={"failure": dict(state.failure)},
            )
        if int(state.phase_attempts.get(Phase.UNDERSTAND.value, 0)) != int(signature["understand_attempt"]):
            raise ContractError("Repeated-review recovery UNDERSTAND attempt identity changed.")
        if int(state.phase_attempts.get(Phase.DECIDE.value, 0)) != int(signature["decide_attempt"]):
            raise ContractError("Repeated-review recovery DECIDE attempt identity changed.")
        evidence_guards = {
            "checkpointed_chunks": signature["checkpointed_chunks"],
            "fact_count": signature["fact_count"],
            "facts_sha256": signature["facts_sha256"],
            "manifest_sha256": signature["manifest_sha256"],
        }
        for key, expected in evidence_guards.items():
            if str(state.evidence.get(key)) != str(expected):
                raise ContractError(
                    "Repeated-review recovery evidence continuity changed.",
                    details={"key": key, "expected": expected, "actual": state.evidence.get(key)},
                )
        if not str(reason).strip():
            raise ContractError("Repeated-review recovery requires a non-blank evidence-backed reason.")

        failure_path = task_root / "failure.json"
        decision_path = task_root / "decision" / "decision.json"
        candidate_main_path = task_root / "candidate" / "files" / signature["path"].replace(
            "utils/EmbeddedArtworkFetcher.kt", "MainActivity.kt"
        )
        first_call = task_root / "provider_calls" / "review" / "provider-1-ollama-analysis-review"
        retry_call = task_root / "provider_calls" / "review-controller-retry" / "provider-1-ollama-analysis-review"
        first_request_path = first_call / "request.raw.json"
        first_response_path = first_call / "response-content.txt"
        first_error_path = task_root / "provider_calls" / "review" / "controller-protocol-error.json"
        retry_request_path = retry_call / "request.raw.json"
        retry_response_path = retry_call / "response-content.txt"
        required_files = [
            failure_path,
            decision_path,
            candidate_main_path,
            first_request_path,
            first_response_path,
            first_error_path,
            retry_request_path,
            retry_response_path,
        ]
        missing = [str(path.relative_to(task_root)) for path in required_files if not path.is_file()]
        if missing:
            raise ContractError(
                "Repeated-review recovery evidence is incomplete.",
                details={"missing": missing},
            )
        if (task_root / "decision" / "review.json").exists() or (task_root / "decision" / "review-provider.json").exists():
            raise ContractError("Repeated-review recovery requires no validated review receipt.")
        durable_failure = load_json(failure_path)
        if not isinstance(durable_failure, Mapping) or canonical_json_bytes(durable_failure) != canonical_json_bytes(state.failure):
            raise ContractError("Repeated-review recovery state and failure.json do not match exactly.")
        candidate_hash = sha256_file(candidate_main_path)
        if candidate_hash.casefold() != str(signature["candidate_mainactivity_sha256"]).casefold():
            raise ContractError(
                "Repeated-review recovery candidate differs from the exact one-line MainActivity repair.",
                details={
                    "expected": signature["candidate_mainactivity_sha256"],
                    "actual": candidate_hash,
                },
            )

        def load_request_user(path: Path) -> Dict[str, Any]:
            envelope = load_json(path)
            messages = envelope.get("messages", []) if isinstance(envelope, Mapping) else []
            if not isinstance(messages, list) or len(messages) != 2 or not isinstance(messages[1], Mapping):
                raise ContractError(f"Repeated-review request envelope is invalid: {path.name}")
            try:
                payload = json.loads(str(messages[1].get("content", "")))
            except json.JSONDecodeError as exc:
                raise ContractError(f"Repeated-review user payload is not exact JSON: {path.name}") from exc
            if not isinstance(payload, dict):
                raise ContractError(f"Repeated-review user payload is not one object: {path.name}")
            return payload

        def load_speculative_response(path: Path, *, require_final: bool) -> Dict[str, Any]:
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, UnicodeError, json.JSONDecodeError) as exc:
                raise ContractError(f"Repeated-review response is not exact JSON: {path}") from exc
            if not isinstance(payload, dict) or set(payload) != {"approved", "findings", "fact_ids"}:
                raise ContractError("Repeated-review response root shape changed.")
            findings = payload.get("findings")
            fact_ids = payload.get("fact_ids")
            if payload.get("approved") is not False or not isinstance(findings, list) or len(findings) != 1:
                raise ContractError("Repeated-review response is not one blocking finding.")
            finding = findings[0]
            if not isinstance(finding, Mapping) or set(finding) != {"code", "path", "description", "fact_id"}:
                raise ContractError("Repeated-review finding shape changed.")
            path_value = normalize_relative_path(str(finding.get("path", "")))
            fact_id = str(finding.get("fact_id", ""))
            markers = review_speculative_markers(str(finding.get("description", "")))
            if path_value not in {normalize_relative_path(item) for item in request.adopt_existing_paths}:
                raise ContractError("Repeated-review finding is not on owner-authorized ADOPT context.")
            if fact_id != signature["fact_id"] or fact_ids != [fact_id] or not markers:
                raise ContractError(
                    "Repeated-review finding identity changed.",
                    details={"path": path_value, "fact_id": fact_id, "markers": markers},
                )
            if require_final and (
                path_value != signature["path"]
                or str(finding.get("code", "")) != signature["final_code"]
                or markers != list(signature["final_markers"])
            ):
                raise ContractError(
                    "Repeated-review final response differs from the durable blocker.",
                    details={"finding": dict(finding), "markers": markers},
                )
            return {"payload": payload, "finding": dict(finding), "markers": markers}

        first_user = load_request_user(first_request_path)
        retry_user = load_request_user(retry_request_path)
        first_response = load_speculative_response(first_response_path, require_final=False)
        retry_response = load_speculative_response(retry_response_path, require_final=True)
        first_error = load_json(first_error_path)
        first_error_details = first_error.get("details", {}) if isinstance(first_error, Mapping) else {}
        if (
            first_error.get("schema") != "workspace-v7-review-controller-protocol-error-1"
            or first_error_details.get("kind") != "speculative_review_finding"
            or normalize_relative_path(str(first_error_details.get("path", "")))
            != normalize_relative_path(str(first_response["finding"].get("path", "")))
            or str(first_error_details.get("code", "")) != str(first_response["finding"].get("code", ""))
            or list(first_error_details.get("markers", [])) != list(first_response["markers"])
        ):
            raise ContractError("Repeated-review first protocol receipt does not match its response.")

        if first_user.get("owner_goal") != request.goal or retry_user.get("owner_goal") != request.goal:
            raise ContractError("Repeated-review owner goal differs from the durable task request.")
        if list(first_user.get("owner_adopt_existing_paths", [])) != list(request.adopt_existing_paths):
            raise ContractError("Repeated-review first ADOPT authorization differs from the durable request.")
        if list(retry_user.get("owner_adopt_existing_paths", [])) != list(request.adopt_existing_paths):
            raise ContractError("Repeated-review retry ADOPT authorization differs from the durable request.")
        first_without_correction = dict(first_user)
        retry_without_correction = dict(retry_user)
        first_without_correction.pop("controller_protocol_correction", None)
        correction = str(retry_without_correction.pop("controller_protocol_correction", ""))
        if canonical_json_bytes(first_without_correction) != canonical_json_bytes(retry_without_correction):
            raise ContractError("Repeated-review retry changed the review evidence packet.")
        if (
            "hypothetical" not in correction.casefold()
            or "could, may, might, possibly, potentially" not in correction.casefold()
            or len(correction) > 512
        ):
            raise ContractError("Repeated-review correction instruction differs from the bounded protocol repair.")

        final_targets = first_user.get("final_targets")
        if not isinstance(final_targets, list):
            raise ContractError("Repeated-review final target list is missing.")
        target_actions = {
            normalize_relative_path(str(item.get("path", ""))): str(item.get("action", "")).upper()
            for item in final_targets
            if isinstance(item, Mapping)
        }
        owner_adopt = {normalize_relative_path(item) for item in request.adopt_existing_paths}
        expected_actions = {
            normalize_relative_path(path): ("ADOPT" if normalize_relative_path(path) in owner_adopt else "MODIFY")
            for path in required_decision_target_paths(request)
        }
        if target_actions != expected_actions:
            raise ContractError(
                "Repeated-review target/action matrix differs from the exact four-piece plan.",
                details={"expected": expected_actions, "actual": target_actions},
            )
        authorization = first_user.get("controller_authorization")
        if not isinstance(authorization, list):
            raise ContractError("Repeated-review controller authorization matrix is missing.")
        authorization_by_path = {
            normalize_relative_path(str(item.get("path", ""))): item
            for item in authorization
            if isinstance(item, Mapping)
        }
        for path in owner_adopt:
            record = authorization_by_path.get(path)
            expected_hash = str(request.required_file_sha256.get(path, ""))
            if (
                not isinstance(record, Mapping)
                or str(record.get("action", "")).upper() != "ADOPT"
                or record.get("authorization_basis") != signature["authorization_basis"]
                or str(record.get("before_sha256", "")).casefold() != expected_hash.casefold()
                or str(record.get("after_sha256", "")).casefold() != expected_hash.casefold()
            ):
                raise ContractError(
                    "Repeated-review ADOPT authorization record differs from exact owner bytes.",
                    details={"path": path, "record": dict(record) if isinstance(record, Mapping) else None},
                )

        owner_root = Path(profile.project_root).resolve()
        owner_state = GitRepository(owner_root).inspect()
        self._verify_resume_baseline(state, owner_state)
        if request.required_git_head and request.required_git_head.casefold() != owner_state.head.casefold():
            raise EvidenceError("Task Git HEAD guard changed before repeated-review recovery.")
        if request.required_status_sha256 and request.required_status_sha256.casefold() != owner_state.status_sha256.casefold():
            raise EvidenceError("Task working-tree status changed before repeated-review recovery.")
        target_hash_failures: Dict[str, Dict[str, Optional[str]]] = {}
        for relative, expected in sorted(request.required_file_sha256.items()):
            current = safe_join(owner_root, relative)
            actual = sha256_file(current) if current.is_file() else None
            if actual is None or actual.casefold() != str(expected).casefold():
                target_hash_failures[relative] = {"expected": str(expected).casefold(), "actual": actual}
        if target_hash_failures:
            raise EvidenceError(
                "Guarded app bytes changed before repeated-review recovery.",
                details={"target_hash_failures": target_hash_failures},
            )

        exact_hashes = {
            "failure_sha256": sha256_file(failure_path),
            "decision_sha256": sha256_file(decision_path),
            "candidate_mainactivity_sha256": candidate_hash,
            "first_request_sha256": sha256_file(first_request_path),
            "first_response_sha256": sha256_file(first_response_path),
            "first_protocol_error_sha256": sha256_file(first_error_path),
            "retry_request_sha256": sha256_file(retry_request_path),
            "retry_response_sha256": sha256_file(retry_response_path),
        }
        archive_root = task_root / "review_retry_archives"
        archive_root.mkdir(parents=True, exist_ok=True)
        sequence = len([item for item in archive_root.iterdir() if item.is_dir() and item.name.startswith("review-")]) + 1
        suffix = exact_hashes["failure_sha256"][:12]
        archive = archive_root / f"review-{sequence:03d}-{suffix}"
        if archive.exists():
            raise ContractError(f"Repeated-review archive already exists: {archive}")
        stage = archive_root / f".stage-{sequence:03d}-{suffix}"
        if stage.exists():
            shutil.rmtree(stage)
        stage.mkdir(parents=True)
        active_items = [
            Path("decision"),
            Path("candidate"),
            Path("provider_calls") / "decision",
            Path("provider_calls") / "implementation",
            Path("provider_calls") / "review",
            Path("provider_calls") / "review-controller-retry",
            Path("failure.json"),
        ]
        copied: List[str] = []
        for relative in active_items:
            source = task_root / relative
            if not source.exists():
                continue
            destination = stage / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            if source.is_dir():
                shutil.copytree(source, destination)
            else:
                shutil.copy2(source, destination)
            copied.append(relative.as_posix())
        archive_files = []
        for path in sorted(stage.rglob("*"), key=lambda item: item.as_posix().casefold()):
            if path.is_file():
                archive_files.append({
                    "path": path.relative_to(stage).as_posix(),
                    "size_bytes": path.stat().st_size,
                    "sha256": sha256_file(path),
                })
        receipt = {
            "schema": "workspace-v7-repeated-speculative-review-retry-1",
            "task_id": state.task_id,
            "project_id": state.project_id,
            "reason": str(reason).strip(),
            "created_utc": utc_now(),
            "owner_git_head": owner_state.head,
            "owner_status_sha256": owner_state.status_sha256,
            "owner_index_sha256": owner_state.index_sha256,
            "recovery_basis": signature["recovery_basis"],
            "recovery_mode": "repeated-speculative-owner-adopt-review",
            "exact_hashes": exact_hashes,
            "first_finding": first_response["finding"],
            "retry_finding": retry_response["finding"],
            "preserved_understand_checkpoint_count": int(state.evidence.get("checkpointed_chunks", 0)),
            "preserved_fact_count": int(state.evidence.get("fact_count", 0)),
            "copied_active_items": copied,
            "archive_files": archive_files,
        }
        atomic_write_json(stage / "REPEATED_SPECULATIVE_REVIEW_RETRY_RECEIPT.json", receipt)
        stage.rename(archive)

        removed: List[Path] = []
        try:
            for relative in active_items:
                source = task_root / relative
                if not source.exists():
                    continue
                if source.is_dir():
                    shutil.rmtree(source)
                else:
                    source.unlink()
                removed.append(relative)
            state.current_phase = Phase.DECIDE.value
            state.verdict = Verdict.PENDING.value
            state.contract_path = None
            state.contract_sha256 = None
            state.approval_path = None
            state.decision = {}
            state.execution = {}
            state.build = {}
            state.device = {}
            state.evaluation = {}
            state.failure = None
            store.save(state)
        except BaseException:
            for relative in removed:
                archived = archive / relative
                destination = task_root / relative
                if not archived.exists():
                    continue
                destination.parent.mkdir(parents=True, exist_ok=True)
                if archived.is_dir():
                    shutil.copytree(archived, destination, dirs_exist_ok=True)
                else:
                    shutil.copy2(archived, destination)
            raise

        atomic_write_json(task_root / "review_retry_current.json", {
            **receipt,
            "archive_path": str(archive),
            "state_sha256_after_recovery": state.state_sha256,
            "next_phase": state.current_phase,
        })
        live_event(
            "REVIEW",
            "repeated speculative review archived",
            (
                "Both invalid hypothetical inspector responses were preserved as evidence; "
                f"same task can redraw a candidate-only review surface with "
                f"{state.evidence.get('checkpointed_chunks', 0)} checkpoints and "
                f"{state.evidence.get('fact_count', 0)} facts."
            ),
            data={
                "archive_path": str(archive),
                "next_phase": state.current_phase,
                "checkpointed_chunks": state.evidence.get("checkpointed_chunks", 0),
                "fact_count": state.evidence.get("fact_count", 0),
            },
        )
        return state

    def _archive_false_adopt_authorization_review(
        self,
        *,
        task_root: Path,
        store: StateStore,
        state: TaskState,
        profile: ProjectProfile,
        request: TaskRequest,
        reason: str,
    ) -> TaskState:
        """Archive only an exact evidence-backed invalid independent-review transaction.

        Supported shapes are closed to the two 2026-08-03 owner runs: the false claim that
        owner-authorized ADOPT targets were unauthorized, and the exact hypothetical
        EmbeddedArtworkFetcher unsafe-state claim. Every Git, target-byte, task, approval,
        side-effect, request-authorization, candidate, and durable-failure guard remains active.
        """

        approval_path = task_root / "approval" / "owner-approval.json"
        if state.contract_path or state.contract_sha256:
            raise ContractError("False-review recovery is forbidden while an active contract exists.")
        if state.approval_path or approval_path.exists():
            raise ContractError("False-review recovery is forbidden after owner approval.")
        if state.completed_side_effects:
            raise ContractError(
                "False-review recovery is forbidden after any durable side effect.",
                details={"completed_side_effects": list(state.completed_side_effects)},
            )
        if state.current_phase != Phase.DECIDE.value:
            raise ContractError(f"False-review recovery requires DECIDE, got {state.current_phase}.")
        if Phase.UNDERSTAND.value not in state.completed_phases or Phase.DECIDE.value in state.completed_phases:
            raise ContractError("False-review recovery requires completed UNDERSTAND and incomplete DECIDE.")
        if not isinstance(state.failure, Mapping) or state.failure.get("code") != "DESKTOP_VERIFICATION":
            raise ContractError("False-review recovery requires the exact desktop-review blocker.")
        if state.failure.get("message") != "Independent review blocked the candidate.":
            raise ContractError("False-review recovery message does not match the sealed review blocker.")
        if not str(reason).strip():
            raise ContractError("False-review recovery requires a non-blank evidence-backed reason.")

        failure_path = task_root / "failure.json"
        decision_path = task_root / "decision" / "decision.json"
        review_path = task_root / "decision" / "review.json"
        review_meta_path = task_root / "decision" / "review-provider.json"
        review_call_root = task_root / "provider_calls" / "review" / "provider-1-ollama-analysis-review"
        review_request_path = review_call_root / "request.raw.json"
        review_response_path = review_call_root / "response-content.txt"
        candidate_main_path = (
            task_root
            / "candidate"
            / "files"
            / "app"
            / "src"
            / "main"
            / "kotlin"
            / "com"
            / "music"
            / "echo"
            / "MainActivity.kt"
        )
        required_files = [
            failure_path,
            decision_path,
            review_path,
            review_meta_path,
            review_request_path,
            review_response_path,
            candidate_main_path,
        ]
        missing = [str(path.relative_to(task_root)) for path in required_files if not path.is_file()]
        if missing:
            raise ContractError(
                "False-review recovery evidence is incomplete.",
                details={"missing": missing},
            )

        durable_failure = load_json(failure_path)
        if not isinstance(durable_failure, Mapping) or canonical_json_bytes(durable_failure) != canonical_json_bytes(state.failure):
            raise ContractError("False-review recovery state and durable failure receipt do not match exactly.")
        exact_hashes = {
            "failure_sha256": sha256_file(failure_path),
            "decision_sha256": sha256_file(decision_path),
            "review_sha256": sha256_file(review_path),
            "review_provider_sha256": sha256_file(review_meta_path),
            "review_request_sha256": sha256_file(review_request_path),
            "review_response_sha256": sha256_file(review_response_path),
            "candidate_mainactivity_sha256": sha256_file(candidate_main_path),
        }

        legacy_findings = [
            {
                "description": "The unified_diff for app/src/main/kotlin/com/music/echo/App.kt includes an addition of 'EmbeddedArtworkFetcher.Factory()' which is not explicitly authorized in the owner_goal.",
                "fact_id": _GATE4_FALSE_ADOPT_REVIEW_SIGNATURE["fact_id"],
            },
            {
                "description": "The unified_diff for app/src/main/kotlin/com/music/echo/utils/EmbeddedArtworkFetcher.kt shows a new file being added, which is not explicitly authorized in the owner_goal.",
                "fact_id": _GATE4_FALSE_ADOPT_REVIEW_SIGNATURE["fact_id"],
            },
        ]
        legacy_review = {"approved": False, "fact_ids": [], "findings": legacy_findings}
        speculative_finding = dict(_GATE4_SPECULATIVE_ADOPT_REVIEW_SIGNATURE["finding"])
        speculative_review = {
            "approved": False,
            "fact_ids": [speculative_finding["fact_id"]],
            "findings": [speculative_finding],
        }
        review = load_json(review_path)
        if review == legacy_review:
            recovery_mode = "false-owner-adopt-authorization"
            expected_failure_findings = legacy_findings
            blocked_adopt_paths = list(_GATE4_FALSE_ADOPT_REVIEW_SIGNATURE["paths"])
            recovery_basis = "exact-false-owner-adopt-authorization-review-signature"
            mismatched_hashes = {
                key: {"expected": _GATE4_FALSE_ADOPT_REVIEW_SIGNATURE[key], "actual": actual}
                for key, actual in exact_hashes.items()
                if actual.casefold() != str(_GATE4_FALSE_ADOPT_REVIEW_SIGNATURE[key]).casefold()
            }
            if mismatched_hashes:
                raise ContractError(
                    "False-review recovery does not match the exact owner evidence seals.",
                    details={"mismatched_hashes": mismatched_hashes},
                )
        elif review == speculative_review:
            recovery_mode = "speculative-owner-adopt-risk"
            expected_failure_findings = [speculative_finding]
            blocked_adopt_paths = [speculative_finding["path"]]
            recovery_basis = str(_GATE4_SPECULATIVE_ADOPT_REVIEW_SIGNATURE["recovery_basis"])
            expected_candidate = str(_GATE4_SPECULATIVE_ADOPT_REVIEW_SIGNATURE["candidate_mainactivity_sha256"])
            if exact_hashes["candidate_mainactivity_sha256"].casefold() != expected_candidate.casefold():
                raise ContractError(
                    "Speculative-review recovery candidate differs from the exact one-line MainActivity repair.",
                    details={
                        "expected": expected_candidate,
                        "actual": exact_hashes["candidate_mainactivity_sha256"],
                    },
                )
            try:
                parsed_response = json.loads(review_response_path.read_text(encoding="utf-8"))
            except (OSError, UnicodeError, json.JSONDecodeError) as exc:
                raise ContractError("Speculative-review recovery response content is not exact JSON.") from exc
            if parsed_response != speculative_review:
                raise ContractError("Speculative-review recovery response content differs from review.json.")
        else:
            raise ContractError(
                "False-review recovery does not support the current independent-review finding shape.",
                details={"review": review},
            )

        if state.failure.get("details", {}).get("findings") != expected_failure_findings:
            raise ContractError("False-review recovery failure findings differ from the review receipt.")

        review_request = load_json(review_request_path)
        messages = review_request.get("messages", []) if isinstance(review_request, Mapping) else []
        if not isinstance(messages, list) or len(messages) != 2 or not isinstance(messages[1], Mapping):
            raise ContractError("False-review recovery request envelope is invalid.")
        try:
            review_user = json.loads(str(messages[1].get("content", "")))
        except json.JSONDecodeError as exc:
            raise ContractError("False-review recovery user payload is not exact JSON.") from exc
        if review_user.get("owner_goal") != request.goal:
            raise ContractError("False-review recovery owner goal differs from the durable task request.")
        if list(review_user.get("owner_adopt_existing_paths", [])) != list(request.adopt_existing_paths):
            raise ContractError("False-review recovery ADOPT authorization differs from the durable task request.")
        final_targets = review_user.get("final_targets")
        if not isinstance(final_targets, list):
            raise ContractError("False-review recovery final target list is missing.")
        target_actions = {
            normalize_relative_path(str(item.get("path", ""))): str(item.get("action", "")).upper()
            for item in final_targets
            if isinstance(item, Mapping)
        }
        expected_actions = {
            normalize_relative_path(path): (
                "ADOPT" if normalize_relative_path(path) in {
                    normalize_relative_path(item) for item in request.adopt_existing_paths
                } else "MODIFY"
            )
            for path in required_decision_target_paths(request)
        }
        if target_actions != expected_actions:
            raise ContractError(
                "False-review recovery target/action matrix differs from the exact four-piece plan.",
                details={"expected": expected_actions, "actual": target_actions},
            )
        owner_adopt = {normalize_relative_path(item) for item in request.adopt_existing_paths}
        for path in blocked_adopt_paths:
            normalized = normalize_relative_path(path)
            if normalized not in owner_adopt:
                raise ContractError(f"False-review recovery path is not owner-authorized ADOPT: {normalized}")
            if target_actions.get(normalized) != "ADOPT":
                raise ContractError(f"False-review recovery path was not sealed as ADOPT: {normalized}")

        if recovery_mode == "speculative-owner-adopt-risk":
            authorization = review_user.get("controller_authorization")
            if not isinstance(authorization, list):
                raise ContractError("Speculative-review recovery controller authorization matrix is missing.")
            authorization_by_path = {
                normalize_relative_path(str(item.get("path", ""))): item
                for item in authorization
                if isinstance(item, Mapping)
            }
            fetcher_path = normalize_relative_path(speculative_finding["path"])
            fetcher_authorization = authorization_by_path.get(fetcher_path)
            expected_fetcher_hash = str(request.required_file_sha256.get(fetcher_path, ""))
            if not isinstance(fetcher_authorization, Mapping):
                raise ContractError("Speculative-review recovery lacks the fetcher authorization record.")
            if (
                str(fetcher_authorization.get("action", "")).upper() != "ADOPT"
                or fetcher_authorization.get("authorization_basis")
                != _GATE4_SPECULATIVE_ADOPT_REVIEW_SIGNATURE["authorization_basis"]
                or str(fetcher_authorization.get("before_sha256", "")).casefold() != expected_fetcher_hash.casefold()
                or str(fetcher_authorization.get("after_sha256", "")).casefold() != expected_fetcher_hash.casefold()
            ):
                raise ContractError(
                    "Speculative-review recovery authorization record differs from the exact owner-authorized current bytes.",
                    details={"authorization": dict(fetcher_authorization)},
                )

        owner_root = Path(profile.project_root).resolve()
        owner_state = GitRepository(owner_root).inspect()
        self._verify_resume_baseline(state, owner_state)
        if request.required_git_head and request.required_git_head.casefold() != owner_state.head.casefold():
            raise EvidenceError("Task Git HEAD guard changed before false-review recovery.")
        if request.required_status_sha256 and request.required_status_sha256.casefold() != owner_state.status_sha256.casefold():
            raise EvidenceError("Task working-tree status changed before false-review recovery.")
        target_hash_failures: Dict[str, Dict[str, Optional[str]]] = {}
        for relative, expected in sorted(request.required_file_sha256.items()):
            current = safe_join(owner_root, relative)
            actual = sha256_file(current) if current.is_file() else None
            if actual is None or actual.casefold() != str(expected).casefold():
                target_hash_failures[relative] = {"expected": str(expected).casefold(), "actual": actual}
        if target_hash_failures:
            raise EvidenceError(
                "Guarded app bytes changed before false-review recovery.",
                details={"target_hash_failures": target_hash_failures},
            )

        archive_root = task_root / "review_retry_archives"
        archive_root.mkdir(parents=True, exist_ok=True)
        sequence = len([item for item in archive_root.iterdir() if item.is_dir() and item.name.startswith("review-")]) + 1
        suffix = exact_hashes["review_sha256"][:12]
        archive = archive_root / f"review-{sequence:03d}-{suffix}"
        if archive.exists():
            raise ContractError(f"False-review archive already exists: {archive}")
        stage = archive_root / f".stage-{sequence:03d}-{suffix}"
        if stage.exists():
            shutil.rmtree(stage)
        stage.mkdir(parents=True)
        active_items = [
            Path("decision"),
            Path("candidate"),
            Path("provider_calls") / "decision",
            Path("provider_calls") / "implementation",
            Path("provider_calls") / "review",
            Path("provider_calls") / "review-controller-retry",
            Path("failure.json"),
        ]
        copied: List[str] = []
        for relative in active_items:
            source = task_root / relative
            if not source.exists():
                continue
            destination = stage / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            if source.is_dir():
                shutil.copytree(source, destination)
            else:
                shutil.copy2(source, destination)
            copied.append(relative.as_posix())

        archive_files = []
        for path in sorted(stage.rglob("*"), key=lambda item: item.as_posix().casefold()):
            if path.is_file():
                archive_files.append({
                    "path": path.relative_to(stage).as_posix(),
                    "size_bytes": path.stat().st_size,
                    "sha256": sha256_file(path),
                })
        receipt = {
            "schema": "workspace-v7-invalid-independent-review-retry-2",
            "task_id": state.task_id,
            "project_id": state.project_id,
            "reason": str(reason).strip(),
            "created_utc": utc_now(),
            "owner_git_head": owner_state.head,
            "owner_status_sha256": owner_state.status_sha256,
            "owner_index_sha256": owner_state.index_sha256,
            "recovery_basis": recovery_basis,
            "recovery_mode": recovery_mode,
            "exact_hashes": exact_hashes,
            "blocked_adopt_paths": list(blocked_adopt_paths),
            "preserved_understand_checkpoint_count": int(state.evidence.get("checkpointed_chunks", 0)),
            "preserved_fact_count": int(state.evidence.get("fact_count", 0)),
            "copied_active_items": copied,
            "archive_files": archive_files,
        }
        atomic_write_json(stage / "FALSE_REVIEW_RETRY_RECEIPT.json", receipt)
        stage.rename(archive)

        removed: List[Path] = []
        try:
            for relative in active_items:
                source = task_root / relative
                if not source.exists():
                    continue
                if source.is_dir():
                    shutil.rmtree(source)
                else:
                    source.unlink()
                removed.append(relative)
            state.current_phase = Phase.DECIDE.value
            state.verdict = Verdict.PENDING.value
            state.contract_path = None
            state.contract_sha256 = None
            state.approval_path = None
            state.decision = {}
            state.execution = {}
            state.build = {}
            state.device = {}
            state.evaluation = {}
            state.failure = None
            store.save(state)
        except BaseException:
            for relative in removed:
                archived = archive / relative
                destination = task_root / relative
                if not archived.exists():
                    continue
                destination.parent.mkdir(parents=True, exist_ok=True)
                if archived.is_dir():
                    shutil.copytree(archived, destination, dirs_exist_ok=True)
                else:
                    shutil.copy2(archived, destination)
            raise

        atomic_write_json(task_root / "review_retry_current.json", {
            **receipt,
            "archive_path": str(archive),
            "state_sha256_after_recovery": state.state_sha256,
            "next_phase": state.current_phase,
        })
        live_event(
            "REVIEW",
            (
                "false authorization review archived"
                if recovery_mode == "false-owner-adopt-authorization"
                else "speculative review archived"
            ),
            (
                (
                    "The inspector's false ADOPT-authorization block was preserved as evidence; "
                    if recovery_mode == "false-owner-adopt-authorization"
                    else "The inspector's hypothetical risk finding was preserved as evidence; "
                )
                + f"same task can redraw the plan with {state.evidence.get('checkpointed_chunks', 0)} checkpoints "
                + f"and {state.evidence.get('fact_count', 0)} facts."
            ),
            data={
                "archive_path": str(archive),
                "next_phase": state.current_phase,
                "checkpointed_chunks": state.evidence.get("checkpointed_chunks", 0),
                "fact_count": state.evidence.get("fact_count", 0),
            },
        )
        return state

    def prepare_required_target_plan(self, task_id: str, reason: str) -> TaskState:
        """Reject only a current unapproved contract that omits owner-mandated baseline targets.

        This recovery command discovers the current seal from durable state, verifies that no
        approval or side effect exists, and refuses to reject a complete contract. It exists so
        an owner does not need to copy a technical hash merely to quarantine a demonstrably
        incomplete source-target plan.
        """

        task_root = self._task_root(task_id)
        store = self._state_store(task_root)
        state = store.load()
        if state is None:
            raise ContractError(f"Task state does not exist: {task_id}")
        self._verify_run_context(task_root)
        profile, request = self._load_inputs(task_root)
        self._enforce_request_policy(request)
        if not state.contract_path:
            if state.failure is not None:
                failure_code = state.failure.get("code") if isinstance(state.failure, Mapping) else None
                if failure_code == "PROVIDER_PROTOCOL":
                    failure_details = state.failure.get("details", {}) if isinstance(state.failure, Mapping) else {}
                    if (
                        isinstance(failure_details, Mapping)
                        and failure_details.get("kind") == "speculative_review_finding"
                        and normalize_relative_path(str(failure_details.get("path", "")))
                        == _GATE4_REPEATED_SPECULATIVE_REVIEW_PROTOCOL_SIGNATURE["path"]
                    ):
                        return self._archive_repeated_speculative_review_protocol(
                            task_root=task_root,
                            store=store,
                            state=state,
                            profile=profile,
                            request=request,
                            reason=reason,
                        )
                    return self._archive_failed_controller_goal_decide(
                        task_root=task_root,
                        store=store,
                        state=state,
                        profile=profile,
                        request=request,
                        reason=reason,
                    )
                if failure_code == "DESKTOP_VERIFICATION":
                    return self._archive_false_adopt_authorization_review(
                        task_root=task_root,
                        store=store,
                        state=state,
                        profile=profile,
                        request=request,
                        reason=reason,
                    )
                raise ContractError(
                    "Required-target recovery does not support the current failed DECIDE shape.",
                    details={"failure_code": failure_code},
                )
            live_event(
                "CONTRACT",
                "required target recovery already clean",
                "No active sealed plan or failed DECIDE transaction exists; DECIDE can resume from preserved evidence.",
                data={"task_id": task_id, "current_phase": state.current_phase},
            )
            return state
        contract = load_contract_for_rejection(state.contract_path)
        required = set(required_decision_target_paths(request))
        actual = {normalize_relative_path(target.path) for target in contract.targets}
        missing = sorted(required.difference(actual), key=str.casefold)
        document_paths = {normalize_relative_path(path) for path in profile.document_paths}
        unexpected_source = sorted(
            actual.difference(required).difference(document_paths), key=str.casefold
        )
        action_defects: Dict[str, Dict[str, str]] = {}
        adopt = {normalize_relative_path(path) for path in request.adopt_existing_paths}
        for target in contract.targets:
            path = normalize_relative_path(target.path)
            if path not in required:
                continue
            expected_action = "ADOPT" if path in adopt else "MODIFY"
            if target.action != expected_action:
                action_defects[path] = {"expected": expected_action, "actual": target.action}
        if not missing and not unexpected_source and not action_defects:
            live_event(
                "CONTRACT",
                "required target plan already complete",
                f"All {len(required)} owner-mandated source pieces are present in the current seal.",
                data={"required_target_paths": sorted(required), "contract_sha256": contract.contract_sha256},
            )
            return state
        if not str(reason).strip():
            raise ContractError("Required-target recovery requires a non-blank evidence-backed reason.")
        detailed_reason = (
            f"{str(reason).strip()} Missing required targets={missing}; "
            f"unexpected source targets={unexpected_source}; action defects={action_defects}."
        )
        live_event(
            "CONTRACT",
            "incomplete plan identified",
            f"The current seal is missing {len(missing)} required source piece(s).",
            data={
                "missing_required_target_paths": missing,
                "unexpected_source_targets": unexpected_source,
                "action_defects": action_defects,
                "contract_sha256": contract.contract_sha256,
            },
        )
        return self.reject_contract(task_id, contract.contract_sha256, detailed_reason)

    def reject_contract(
        self,
        task_id: str,
        expected_contract_sha256: str,
        reason: str,
    ) -> TaskState:
        """Reject one exact unapproved contract and reopen only DECIDE.

        UNDERSTAND evidence and fact checkpoints remain intact. Every active DECIDE artifact
        is archived and removed so a rejected decision, provider response, implementation
        checkpoint, candidate, or review can never be reused. Echo Music is verified unchanged
        before any runtime state transition.
        """

        task_root = self._task_root(task_id)
        store = self._state_store(task_root)
        state = store.load()
        if state is None:
            raise ContractError(f"Task state does not exist: {task_id}")
        self._verify_run_context(task_root)
        profile, request = self._load_inputs(task_root)
        self._enforce_request_policy(request)
        if not state.contract_path:
            return self._recover_after_prior_contract_rejection(
                task_root=task_root,
                store=store,
                state=state,
                profile=profile,
                request=request,
                expected_contract_sha256=expected_contract_sha256,
                reason=reason,
            )
        approval_path = task_root / "approval" / "owner-approval.json"
        if state.approval_path or approval_path.exists():
            raise ContractError("An approved contract cannot be rejected by the pre-execution command.")
        if state.verdict != Verdict.READY_FOR_OWNER_APPROVAL.value:
            raise ContractError(
                f"Contract rejection requires READY_FOR_OWNER_APPROVAL, got {state.verdict}."
            )
        if state.current_phase != Phase.EXECUTE.value:
            raise ContractError(
                f"Contract rejection requires the pre-EXECUTE boundary, got {state.current_phase}."
            )
        if state.completed_side_effects:
            raise ContractError(
                "Contract rejection is forbidden after any durable side effect.",
                details={"completed_side_effects": list(state.completed_side_effects)},
            )
        contract = load_contract_for_rejection(state.contract_path)
        expected = str(expected_contract_sha256).strip().lower()
        if not expected or contract.contract_sha256.lower() != expected:
            raise ContractError(
                "Contract rejection hash does not match the exact sealed contract.",
                details={
                    "expected": expected or None,
                    "actual": contract.contract_sha256,
                },
            )
        if state.contract_sha256 and str(state.contract_sha256).lower() != contract.contract_sha256.lower():
            raise ContractError(
                "Task state contract hash does not match the sealed contract selected for rejection.",
                details={
                    "state_contract_sha256": state.contract_sha256,
                    "sealed_contract_sha256": contract.contract_sha256,
                },
            )
        if contract.task_id != state.task_id or contract.task_id != request.task_id:
            raise ContractError("Rejected contract identity does not match the durable task.")
        if contract.project_id != state.project_id or contract.project_id != request.project_id:
            raise ContractError("Rejected contract project identity does not match the durable task.")
        if Path(contract.project_root).resolve() != Path(profile.project_root).resolve():
            raise ContractError("Rejected contract project root does not match the configured owner repository.")
        if not str(reason).strip():
            raise ContractError("Contract rejection requires a non-blank evidence-backed reason.")

        live_event(
            "CONTRACT",
            "rejecting exact unsafe seal",
            f"task={task_id}; sha256={contract.contract_sha256}",
            data={"task_id": task_id, "contract_sha256": contract.contract_sha256},
        )
        owner_root = Path(profile.project_root).resolve()
        owner_state = GitRepository(owner_root).inspect()
        verify_contract_baseline(contract, owner_state)
        target_hash_failures = {}
        for target in contract.targets:
            if target.before_sha256 is None:
                continue
            current_path = safe_join(owner_root, target.path)
            current_hash = sha256_file(current_path) if current_path.is_file() else None
            if current_hash != target.before_sha256:
                target_hash_failures[target.path] = {
                    "expected": target.before_sha256,
                    "actual": current_hash,
                }
        if target_hash_failures:
            raise ContractError(
                "Echo Music target bytes changed before contract rejection.",
                details={"target_hash_failures": target_hash_failures},
            )

        rejection_root = task_root / "contract_rejections"
        rejection_root.mkdir(parents=True, exist_ok=True)
        existing = sorted(
            [item for item in rejection_root.iterdir() if item.is_dir() and item.name.startswith("rejected-")]
        )
        sequence = len(existing) + 1
        archive = rejection_root / f"rejected-{sequence:03d}-{contract.contract_sha256[:12]}"
        if archive.exists():
            raise ContractError(f"Contract rejection archive already exists: {archive}")

        # The rejection boundary invalidates the complete DECIDE transaction, not only the
        # final contract. Archive and remove every DECIDE artifact so stale provider output
        # cannot be silently revalidated or reused on the next resume.
        active_items = [
            Path("contract"),
            Path("candidate"),
            Path("decision"),
            Path("provider_calls") / "decision",
            Path("provider_calls") / "implementation",
            Path("provider_calls") / "review",
            Path("provider_calls") / "review-controller-retry",
            Path("failure.json"),
        ]
        stage = rejection_root / f".stage-{sequence:03d}-{contract.contract_sha256[:12]}"
        if stage.exists():
            shutil.rmtree(stage)
        stage.mkdir(parents=True)
        copied = []
        for relative in active_items:
            source = task_root / relative
            if not source.exists():
                continue
            destination = stage / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            if source.is_dir():
                shutil.copytree(source, destination)
            else:
                shutil.copy2(source, destination)
            copied.append(relative.as_posix())

        archive_manifest = []
        for path in sorted(stage.rglob("*"), key=lambda item: item.as_posix().casefold()):
            if path.is_file():
                archive_manifest.append({
                    "path": path.relative_to(stage).as_posix(),
                    "size_bytes": path.stat().st_size,
                    "sha256": sha256_file(path),
                })
        receipt = {
            "schema": "workspace-v7-contract-rejection-1",
            "task_id": task_id,
            "project_id": request.project_id,
            "contract_id": contract.contract_id,
            "contract_sha256": contract.contract_sha256,
            "reason": str(reason).strip(),
            "created_utc": utc_now(),
            "owner_git_head": owner_state.head,
            "owner_status_sha256": owner_state.status_sha256,
            "owner_index_sha256": owner_state.index_sha256,
            "preserved_understand_checkpoint_count": int(state.evidence.get("checkpointed_chunks", 0)),
            "preserved_fact_count": int(state.evidence.get("fact_count", 0)),
            "copied_active_items": copied,
            "archive_files": archive_manifest,
        }
        atomic_write_json(stage / "REJECTION_RECEIPT.json", receipt)
        stage.rename(archive)

        removed: List[Path] = []
        try:
            for relative in active_items:
                source = task_root / relative
                if not source.exists():
                    continue
                if source.is_dir():
                    shutil.rmtree(source)
                else:
                    source.unlink()
                removed.append(relative)

            if Phase.DECIDE.value in state.completed_phases:
                state.completed_phases.remove(Phase.DECIDE.value)
            state.current_phase = Phase.DECIDE.value
            state.verdict = Verdict.PENDING.value
            state.contract_path = None
            state.contract_sha256 = None
            state.approval_path = None
            state.decision = {}
            state.failure = None
            store.save(state)
        except BaseException:
            for relative in removed:
                archived = archive / relative
                destination = task_root / relative
                if not archived.exists():
                    continue
                destination.parent.mkdir(parents=True, exist_ok=True)
                if archived.is_dir():
                    shutil.copytree(archived, destination, dirs_exist_ok=True)
                else:
                    shutil.copy2(archived, destination)
            raise

        atomic_write_json(task_root / "contract_rejection_current.json", {
            **receipt,
            "archive_path": str(archive),
            "state_sha256_after_reopen": state.state_sha256,
            "next_phase": state.current_phase,
        })
        live_event(
            "CONTRACT",
            "unsafe transaction archived",
            f"same task reopened at DECIDE; UNDERSTAND checkpoints={state.evidence.get('checkpointed_chunks', 0)}; facts={state.evidence.get('fact_count', 0)}",
            data={"archive_path": str(archive), "next_phase": state.current_phase},
        )
        return state

    def status(self, task_id: str) -> Dict[str, Any]:
        task_root = self._task_root(task_id)
        state = self._state_store(task_root).load()
        if state is None:
            raise ContractError(f"Task state does not exist: {task_id}")
        self._verify_run_context(task_root)
        result = asdict(state)
        if state.contract_path and Path(state.contract_path).is_file():
            contract = load_contract(state.contract_path)
            result["approval_phrase"] = approval_phrase(contract)
        receipt = self.runtime_root / "evidence_bundles" / f"{task_id}.receipt.json"
        if receipt.is_file():
            result["evidence_bundle"] = load_json(receipt)
        return result

    def _advance(
        self,
        state: TaskState,
        store: StateStore,
        profile: ProjectProfile,
        request: TaskRequest,
    ) -> TaskState:
        try:
            while True:
                self._verify_run_context(Path(state.task_root))
                phase = state.current_phase
                if not (phase == Phase.EXECUTE.value and not state.approval_path):
                    live_event(
                        phase,
                        "phase active",
                        f"task={state.task_id}; attempt={int(state.phase_attempts.get(phase, 0)) + 1}",
                        data={"task_id": state.task_id, "phase": phase, "completed_phases": list(state.completed_phases)},
                    )
                if phase == Phase.UNDERSTAND.value:
                    self._understand(state, store, profile, request)
                elif phase == Phase.DECIDE.value:
                    self._decide(state, store, profile, request)
                elif phase == Phase.EXECUTE.value:
                    if not state.approval_path:
                        state.verdict = Verdict.READY_FOR_OWNER_APPROVAL.value
                        store.save(state)
                        live_event(
                            "OWNER GATE",
                            "contract ready for inspection",
                            f"Echo Music remains untouched; contract={state.contract_sha256}",
                            data={"contract_path": state.contract_path, "contract_sha256": state.contract_sha256},
                        )
                        return state
                    self._execute(state, store, profile, request)
                elif phase == Phase.BUILD_VERIFY.value:
                    completed = self._build_and_verify(state, store, profile, request)
                    if not completed:
                        return state
                elif phase == Phase.EVALUATE.value:
                    self._evaluate_preclosure(state, store, profile, request)
                elif phase == Phase.LEARN.value:
                    self._learn_and_close(state, store, profile, request)
                elif phase in (Phase.COMPLETED.value, Phase.BLOCKED.value, Phase.FAILED.value):
                    return state
                else:
                    raise ContractError(f"Unknown current phase: {phase}")
        except KeyboardInterrupt as exc:
            state.verdict = Verdict.INTERRUPTED_RESUMABLE.value
            state.failure = self._failure_envelope(exc, state.current_phase)
            store.save(state)
            return state
        except BaseException as exc:
            self._record_failure(state, store, exc)
            return state

    @staticmethod
    def _restore_manifest(path: Path, collector: EvidenceCollector, request: TaskRequest) -> EvidenceManifest:
        raw = load_json(path)
        if not isinstance(raw, dict):
            raise EvidenceError("Saved evidence manifest is not one JSON object.")
        stored_sha = str(raw.get("manifest_sha256", ""))
        unsigned = dict(raw)
        unsigned.pop("manifest_sha256", None)
        calculated = sha256_bytes(canonical_json_bytes(unsigned))
        if not stored_sha or stored_sha != calculated:
            raise EvidenceError("Saved evidence manifest hash mismatch.")
        selected = [EvidenceFile(**item) for item in raw.get("selected", [])]
        manifest = EvidenceManifest(
            task_id=str(raw.get("task_id", "")),
            project_root=str(raw.get("project_root", "")),
            inventory_count=int(raw.get("inventory_count", 0)),
            inventory_bytes=int(raw.get("inventory_bytes", 0)),
            selected=selected,
            missing_roles=list(raw.get("missing_roles", [])),
            additions=list(raw.get("additions", [])),
            manifest_sha256=stored_sha,
        )
        if manifest.task_id != request.task_id or Path(manifest.project_root).resolve() != collector.project_root:
            raise EvidenceError("Saved evidence manifest belongs to a different task or project.")
        for item in manifest.selected:
            current = collector.inventory.get(item.key)
            if current is None or current.relative_path != item.relative_path or current.sha256 != item.sha256:
                raise EvidenceError(f"Saved evidence selection no longer matches inventory: {item.relative_path}")
        collector._copy_selected(manifest)
        return manifest

    @staticmethod
    def _verify_manifest_file(path: Path, expected_manifest_sha256: str) -> Dict[str, Any]:
        raw = load_json(path)
        if not isinstance(raw, dict):
            raise EvidenceError("Saved evidence manifest is not one JSON object.")
        claimed = str(raw.get("manifest_sha256", ""))
        unsigned = dict(raw)
        unsigned.pop("manifest_sha256", None)
        calculated = sha256_bytes(canonical_json_bytes(unsigned))
        if not claimed or claimed != calculated:
            raise EvidenceError("Saved evidence manifest hash mismatch.")
        if claimed != expected_manifest_sha256:
            raise EvidenceError(
                "Evidence manifest no longer matches the sealed contract.",
                details={"expected": expected_manifest_sha256, "actual": claimed},
            )
        return raw

    def _verify_contract_chain(
        self,
        state: TaskState,
        profile: ProjectProfile,
        request: TaskRequest,
        contract: SealedContract,
        *,
        require_approval: bool,
    ) -> None:
        task_root = Path(state.task_root).resolve()
        if contract.task_id != state.task_id or contract.task_id != request.task_id:
            raise ContractError("Sealed contract task identity mismatch.")
        if contract.project_id != state.project_id or contract.project_id != profile.project_id:
            raise ContractError("Sealed contract project identity mismatch.")
        if Path(contract.project_root).resolve() != Path(profile.project_root).resolve():
            raise ContractError("Sealed contract project root mismatch.")
        if not state.contract_path or Path(state.contract_path).resolve() != task_root / "contract" / "sealed-contract.json":
            raise ContractError("Task state points to an unexpected contract path.")
        if state.contract_sha256 != contract.contract_sha256:
            raise ContractError("Task state contract hash does not match the sealed contract.")
        manifest_path = Path(str(state.evidence.get("manifest_path", ""))).resolve()
        expected_manifest_path = task_root / "evidence" / "selection_manifest.json"
        if manifest_path != expected_manifest_path:
            raise EvidenceError("Task state points to an unexpected evidence manifest path.")
        self._verify_manifest_file(manifest_path, contract.evidence_manifest_sha256)
        facts_path = Path(str(state.evidence.get("facts_path", ""))).resolve()
        expected_facts_path = task_root / "evidence" / "facts.json"
        if facts_path != expected_facts_path or not facts_path.is_file():
            raise EvidenceError("Task facts file is missing or points outside the task root.")
        actual_facts_sha = sha256_file(facts_path)
        if actual_facts_sha != contract.facts_sha256:
            raise EvidenceError(
                "Extracted facts no longer match the sealed contract.",
                details={"expected": contract.facts_sha256, "actual": actual_facts_sha},
            )
        decision_path = task_root / "decision" / "decision.json"
        if not decision_path.is_file() or sha256_file(decision_path) != contract.decision_sha256:
            raise EvidenceError("Engineering decision no longer matches the sealed contract.")
        candidate_root = task_root / "candidate"
        for target in contract.targets:
            if target.candidate_relpath is None:
                continue
            path = safe_join(candidate_root, target.candidate_relpath)
            if not path.is_file() or sha256_file(path) != target.after_sha256:
                raise ContractError(f"Candidate bytes no longer match the sealed contract: {target.path}")
        if require_approval:
            expected_approval = task_root / "approval" / "owner-approval.json"
            if not state.approval_path or Path(state.approval_path).resolve() != expected_approval:
                raise ContractError("Task state points to an unexpected approval path.")
            verify_approval(expected_approval, contract)

    @staticmethod
    def _verify_resume_baseline(state: TaskState, owner_state: Any) -> None:
        if not state.baseline:
            return
        for key in ("head", "status_sha256", "index_sha256"):
            if state.baseline.get(key) != getattr(owner_state, key):
                raise EvidenceError(
                    "Owner repository changed after task acquisition; resumable work is blocked.",
                    details={"field": key, "expected": state.baseline.get(key), "actual": getattr(owner_state, key)},
                )

    def _understand(self, state: TaskState, store: StateStore, profile: ProjectProfile, request: TaskRequest) -> None:
        store.increment_attempt(state, Phase.UNDERSTAND.value)
        task_root = Path(state.task_root)
        owner_repo = GitRepository(profile.project_root)
        owner_state = owner_repo.inspect()
        if request.required_git_head and request.required_git_head.casefold() != owner_state.head.casefold():
            raise EvidenceError(
                f"Task Git HEAD guard mismatch: expected {request.required_git_head}, got {owner_state.head}"
            )
        if (
            request.required_status_sha256
            and request.required_status_sha256.casefold() != owner_state.status_sha256.casefold()
        ):
            raise EvidenceError(
                "Task working-tree status guard mismatch.",
                details={
                    "expected": request.required_status_sha256,
                    "actual": owner_state.status_sha256,
                },
            )
        file_guard_failures = []
        owner_root = Path(profile.project_root).resolve()
        for relative, expected in sorted(request.required_file_sha256.items()):
            path = safe_join(owner_root, relative)
            actual = sha256_file(path) if path.is_file() else None
            if actual is None or actual.casefold() != str(expected).casefold():
                file_guard_failures.append({
                    "path": relative,
                    "expected": str(expected).casefold(),
                    "actual": actual,
                })
        if file_guard_failures:
            raise EvidenceError(
                "Task file-hash baseline guard mismatch.",
                details={"files": file_guard_failures},
            )
        if profile.git_head and profile.git_head != owner_state.head:
            raise EvidenceError(f"Configured Git HEAD mismatch: expected {profile.git_head}, got {owner_state.head}")
        if profile.git_branch and profile.git_branch != owner_state.branch:
            raise EvidenceError(f"Configured Git branch mismatch: expected {profile.git_branch}, got {owner_state.branch}")
        if state.baseline:
            self._verify_resume_baseline(state, owner_state)
        else:
            state.baseline = asdict(owner_state)
            atomic_write_json(task_root / "baseline" / "owner-git-state.json", owner_state)
            store.save(state)

        collector = EvidenceCollector(profile, request, task_root)
        collector.build_inventory()
        manifest_path = task_root / "evidence" / "selection_manifest.json"
        if manifest_path.is_file():
            manifest = self._restore_manifest(manifest_path, collector, request)
        else:
            candidates = collector.candidate_index()
            guarded_selection = bool(request.adopt_existing_paths or request.required_file_sha256)
            selection = self.router.call_json(
                purpose="selection",
                system_prompt=selection_system_prompt(),
                user_payload=selection_prompt_payload(request, candidates),
                response_contract=selection_response_contract(
                    [item.key for item in candidates],
                    max_items=(DEFAULT_GUARDED_SELECTION_MAX_ITEMS if guarded_selection else DEFAULT_SELECTION_MAX_ITEMS),
                    min_items=(0 if guarded_selection else 1),
                ),
                call_dir=task_root / "provider_calls" / "understand-selection",
            ).payload
            keys = [str(item) for item in selection.get("selected_keys", [])]
            if not keys and not guarded_selection:
                raise ProviderProtocolError("Evidence selector returned no source keys.")
            manifest = collector.complete_selection(keys)

        state.evidence = {
            "manifest_path": str(manifest_path),
            "manifest_sha256": manifest.manifest_sha256,
            "selected_files": len(manifest.selected),
            "selected_bytes": sum(item.size_bytes for item in manifest.selected),
            "facts_path": str(task_root / "evidence" / "facts.json"),
            "fact_count": 0,
            "checkpointed_chunks": 0,
        }
        store.save(state)

        facts: List[Fact] = []
        checkpoint_count = 0
        for item in manifest.selected:
            chunks = collector.chunks_for(
                item,
                chunk_bytes=DEFAULT_FACT_CHUNK_BYTES,
                max_records=DEFAULT_FACT_CHUNK_RECORDS,
            )
            atomic_write_json(task_root / "evidence" / "chunks" / f"{item.key}.json", {
                "file": asdict(item),
                "chunks": [asdict(chunk) for chunk in chunks],
            })
            for chunk in chunks:
                checkpoint_path = task_root / "evidence" / "fact_checkpoints" / item.key / f"chunk-{chunk.chunk_index:04d}.json"
                chunk_sha = sha256_bytes(canonical_json_bytes(asdict(chunk)))
                if checkpoint_path.is_file():
                    checkpoint = load_json(checkpoint_path)
                    if checkpoint.get("chunk_sha256") != chunk_sha:
                        raise EvidenceError(f"Fact checkpoint no longer matches source chunk: {item.relative_path}#{chunk.chunk_index}")
                    provider_facts = checkpoint.get("provider_facts", [])
                    print(
                        f"[UNDERSTAND] reused checkpoint: {item.relative_path} "
                        f"chunk {chunk.chunk_index}/{len(chunks)}",
                        flush=True,
                    )
                else:
                    print(
                        f"[UNDERSTAND] model facts started: {item.relative_path} "
                        f"chunk {chunk.chunk_index}/{len(chunks)}; completed_chunks={checkpoint_count}",
                        flush=True,
                    )
                    response = self.router.call_json(
                        purpose="facts",
                        system_prompt=fact_system_prompt(),
                        user_payload=fact_prompt_payload(request, chunk),
                        response_contract=fact_response_contract(chunk.first_record, chunk.last_record),
                        call_dir=task_root / "provider_calls" / "facts" / item.key / f"chunk-{chunk.chunk_index:04d}",
                    )
                    provider_facts = response.payload.get("facts", [])
                    # Validate before making the checkpoint durable.
                    collector.validate_facts(item, [chunk], provider_facts)
                    atomic_write_json(checkpoint_path, {
                        "file_key": item.key,
                        "chunk_index": chunk.chunk_index,
                        "chunk_sha256": chunk_sha,
                        "provider": {"provider_id": response.provider_id, "actual_model": response.actual_model},
                        "provider_facts": provider_facts,
                    })
                    print(
                        f"[UNDERSTAND] checkpoint saved: {item.relative_path} "
                        f"chunk {chunk.chunk_index}/{len(chunks)}; returned_facts={len(provider_facts)}",
                        flush=True,
                    )
                facts.extend(collector.validate_facts(item, [chunk], provider_facts))
                checkpoint_count += 1
                state.evidence["checkpointed_chunks"] = checkpoint_count
                state.evidence["fact_count"] = len({fact.fact_id for fact in facts})
                store.save(state)

        deduplicated = {fact.fact_id: fact for fact in facts}
        facts = [deduplicated[key] for key in sorted(deduplicated)]
        if not facts:
            raise EvidenceError("No evidence facts were extracted; decision is blocked rather than guessed.")
        facts_path = task_root / "evidence" / "facts.json"
        atomic_write_json(facts_path, [asdict(fact) for fact in facts])
        state.evidence.update({
            "facts_path": str(facts_path),
            "facts_sha256": sha256_file(facts_path),
            "fact_count": len(facts),
            "checkpointed_chunks": checkpoint_count,
        })
        live_event(
            "UNDERSTAND",
            "evidence map complete",
            f"files={len(manifest.selected)}; chunks={checkpoint_count}; facts={len(facts)}; no source mutation",
            data={"selected_files": len(manifest.selected), "checkpointed_chunks": checkpoint_count, "fact_count": len(facts)},
        )
        store.mark_phase_complete(state, Phase.UNDERSTAND.value, Phase.DECIDE.value)

    @staticmethod
    def _load_facts(path: Path) -> List[Fact]:
        raw = load_json(path)
        return [Fact(**item) for item in raw]

    @staticmethod
    def _controller_desktop_checks(
        request: TaskRequest,
        profile: ProjectProfile,
        decision_checks: Sequence[str],
    ) -> List[str]:
        """Derive exact desktop obligations for guarded baseline reconciliation.

        A local planner may suggest checks, but it cannot convert a pre-existing APK into build
        proof. For the guarded Echo baseline, the controller owns stale-artifact removal, the exact
        build command, artifact identity verification, target-only scope validation, and rollback
        obligations. Other task types retain their bounded model-authored checks.
        """

        checks = [str(item).strip() for item in decision_checks if str(item).strip()]
        if not is_guarded_baseline_reconciliation(request):
            return checks
        wrapper = str(profile.build_wrapper or "").strip()
        tasks = [str(item).strip() for item in profile.build_tasks if str(item).strip()]
        artifacts = [str(item).replace("\\", "/") for item in profile.artifact_paths]
        if not wrapper or not tasks or not artifacts:
            raise ProviderProtocolError(
                "Guarded baseline reconciliation requires an exact build wrapper, build task, and artifact path."
            )
        exact_command = " ".join([wrapper, *tasks])
        artifact_text = ", ".join(artifacts)
        metadata_parts = []
        if profile.package_name:
            metadata_parts.append(f"package={profile.package_name}")
        if profile.version_name:
            metadata_parts.append(f"versionName={profile.version_name}")
        if profile.version_code:
            metadata_parts.append(f"versionCode={profile.version_code}")
        metadata = ", ".join(metadata_parts) if metadata_parts else "configured artifact metadata"
        return [
            f"Remove every pre-existing configured artifact before the build and prove {artifact_text} is absent so stale output cannot satisfy success.",
            f"Run the exact configured build command `{exact_command}` from the isolated verified snapshot and require a zero exit code.",
            f"Require newly created artifact(s) at {artifact_text}; verify archive integrity, SHA-256, size, freshness, and {metadata}.",
            "Verify the isolated candidate contains only the four sealed source targets and that every before/after hash matches the contract; no unrelated file may enter the build.",
            "Preserve the owner repository unchanged until owner approval and restore exact target bytes, index, branch, and working-tree state on any later closure failure.",
        ]

    @staticmethod
    def _validate_decision(
        decision: Mapping[str, Any],
        profile: ProjectProfile,
        request: TaskRequest,
        facts: Sequence[Fact],
        required_target_paths: Sequence[str] = (),
        required_fact_ids: Sequence[str] = (),
    ) -> Dict[str, Any]:
        status = str(decision.get("status", ""))
        if status not in {"READY_FOR_IMPLEMENTATION", "BLOCKED_MISSING_EVIDENCE"}:
            raise ProviderProtocolError(f"Decision returned unsupported status: {status!r}")
        valid_fact_ids = {item.fact_id for item in facts}
        raw_fact_ids = decision.get("fact_ids", [])
        if not isinstance(raw_fact_ids, list):
            raise ProviderProtocolError("Decision fact_ids must be an array.")
        cited = {str(item) for item in raw_fact_ids}
        if not cited or not cited.issubset(valid_fact_ids):
            raise ProviderProtocolError("Decision cites empty or unknown evidence fact IDs.")
        missing_required_facts = sorted(set(required_fact_ids).difference(cited))
        if missing_required_facts:
            raise ProviderProtocolError(
                "Decision omitted controller-required target-local evidence facts.",
                details={"missing_required_fact_ids": missing_required_facts},
            )
        raw_blockers = decision.get("blockers", [])
        if not isinstance(raw_blockers, list) or any(not isinstance(item, str) or not item.strip() for item in raw_blockers):
            raise ProviderProtocolError("Decision blockers must be an array of non-blank strings.")
        blockers = [item.strip() for item in raw_blockers]
        if status == "BLOCKED_MISSING_EVIDENCE":
            if not blockers:
                raise ProviderProtocolError("BLOCKED_MISSING_EVIDENCE requires at least one exact blocker.")
            raise EvidenceError(
                "Engineering decision is not ready for implementation.",
                details={"status": status, "blockers": blockers, "fact_ids": sorted(cited)},
            )
        if blockers:
            raise ProviderProtocolError("READY_FOR_IMPLEMENTATION requires blockers to be empty.")
        target_paths = [normalize_relative_path(str(item)) for item in decision.get("target_paths", [])]
        if not target_paths or len(set(target_paths)) != len(target_paths):
            raise ProviderProtocolError("Decision target paths are empty or duplicated.")
        mandatory_targets = {normalize_relative_path(item) for item in required_target_paths}
        missing_required_targets = sorted(mandatory_targets.difference(target_paths), key=str.casefold)
        if missing_required_targets:
            raise ProviderProtocolError(
                "Decision omitted owner-mandated baseline targets.",
                details={"missing_required_target_paths": missing_required_targets},
            )
        required_adopt = {normalize_relative_path(item) for item in request.adopt_existing_paths}
        missing_adopt = sorted(required_adopt.difference(target_paths), key=str.casefold)
        if missing_adopt:
            raise ProviderProtocolError(f"Decision omitted owner-authorized existing targets: {missing_adopt}")
        if required_adopt:
            owner_root = Path(profile.project_root).resolve()
            owner_repo = GitRepository(owner_root)
            owner_changed = set(owner_repo.changed_paths())
            clean_adopt = sorted(required_adopt.difference(owner_changed), key=str.casefold)
            missing_files = sorted(
                [path for path in required_adopt if not safe_join(owner_root, path).is_file()],
                key=str.casefold,
            )
            if clean_adopt or missing_files:
                raise ProviderProtocolError(
                    "ADOPT is restricted to existing dirty or untracked owner files.",
                    details={"clean_adopt_paths": clean_adopt, "missing_adopt_paths": missing_files},
                )
            mode_only = sorted(
                [path for path in required_adopt if owner_repo.has_mode_change(path)],
                key=str.casefold,
            )
            if mode_only:
                raise ProviderProtocolError(
                    "ADOPT does not support mode-only Git changes; byte-identical mode drift must be reconciled separately.",
                    details={"mode_changed_paths": mode_only},
                )
        forbidden = [item.casefold().replace("\\", "/") for item in request.forbidden_scope]
        for path in target_paths:
            if any(marker and marker in path.casefold() for marker in forbidden):
                raise ProviderProtocolError(f"Decision entered forbidden scope: {path}")
        proposed_approved = [normalize_relative_path(str(item)) for item in decision.get("approved_paths", [])]
        if not proposed_approved:
            raise ProviderProtocolError("Decision omitted approved path roots.")
        for path in target_paths:
            if not any(path == root or path.startswith(root.rstrip("/") + "/") for root in proposed_approved):
                raise ProviderProtocolError(f"Decision target is outside its own approved roots: {path}")
        # Seal exact targets, never broad model-proposed directories.
        approved = list(target_paths)
        docs = [normalize_relative_path(str(item)) for item in decision.get("documentation_targets", [])]
        if docs and not request.allow_project_documentation:
            raise ProviderProtocolError("Decision proposed documentation changes without owner permission.")
        target_set = set(target_paths)
        document_set = {normalize_relative_path(item) for item in profile.document_paths}
        unknown_docs = sorted(set(docs).difference(document_set), key=str.casefold)
        if unknown_docs:
            raise ProviderProtocolError(
                "Documentation targets are not an exact explicitly approved subset of configured project documents.",
                details={
                    "unknown_document_targets": unknown_docs,
                    "documentation_targets_outside_targets": [],
                    "implicit_document_targets": [],
                },
            )

        # A documentation entry cannot authorize a write by itself. Only documents that are
        # also exact implementation targets are operative. A configured document suggested
        # outside target_paths is therefore discarded rather than widening scope or blocking
        # an otherwise complete source-only plan. The raw provider response remains preserved.
        discarded_docs = sorted(set(docs).difference(target_set), key=str.casefold)
        docs = [item for item in docs if item in target_set]
        implicit_docs = sorted(target_set.intersection(document_set).difference(docs), key=str.casefold)
        if implicit_docs:
            raise ProviderProtocolError(
                "Documentation targets are not an exact explicitly approved subset of configured project documents.",
                details={
                    "unknown_document_targets": [],
                    "documentation_targets_outside_targets": discarded_docs,
                    "implicit_document_targets": implicit_docs,
                },
            )
        device_steps = decision.get("device_steps", [])
        if not isinstance(device_steps, list):
            raise ProviderProtocolError("device_steps must be an array.")
        for raw in device_steps:
            if not isinstance(raw, dict) or str(raw.get("action", "")) not in _SUPPORTED_DEVICE_ACTIONS:
                raise ProviderProtocolError(f"Unsupported device verification step: {raw}")
        if request.require_device and not device_steps and not profile.launcher_activity:
            raise ProviderProtocolError("Task requires device verification but decision contains no device steps.")
        model_desktop = [str(item) for item in decision.get("desktop_checks", []) if str(item).strip()]
        if not model_desktop:
            raise ProviderProtocolError("Decision omitted desktop checks.")
        desktop = WorkspaceOrchestrator._controller_desktop_checks(request, profile, model_desktop)
        goal = [str(item) for item in decision.get("goal_achieved_condition", []) if str(item).strip()]
        if not goal:
            raise ProviderProtocolError("Decision omitted exact GOAL_ACHIEVED conditions.")
        if request.success_criteria:
            owner_criteria = set(request.success_criteria)
            goal_set = set(goal)
            unknown_goal_items = [item for item in goal if item not in owner_criteria]
            missing_goal_items = [item for item in request.success_criteria if item not in goal_set]
            if unknown_goal_items or missing_goal_items or len(goal) != len(request.success_criteria):
                raise ProviderProtocolError(
                    "Decision must carry the exact complete owner GOAL_ACHIEVED criteria set.",
                    details={
                        "unknown_goal_items": unknown_goal_items,
                        "missing_goal_items": missing_goal_items,
                        "expected_count": len(request.success_criteria),
                        "actual_count": len(goal),
                    },
                )
        result = dict(decision)
        result.pop("controller_documentation_normalization", None)
        result["target_paths"] = target_paths
        result["approved_paths"] = approved
        result["documentation_targets"] = docs
        if discarded_docs:
            result["controller_documentation_normalization"] = {
                "schema": "workspace-v7-decision-documentation-normalization-1",
                "discarded_non_target_documentation_targets": discarded_docs,
                "reason": "A documentation entry cannot authorize a write unless it is also an exact target path.",
            }
        result["desktop_checks"] = desktop
        result["goal_achieved_condition"] = goal
        return result

    @staticmethod
    def _owner_device_criteria(request: TaskRequest) -> List[str]:
        markers = (
            "device verification",
            "on-device",
            "phone verification",
            "adb verification",
            "runtime verification",
        )
        return [
            criterion
            for criterion in request.success_criteria
            if any(marker in criterion.casefold() for marker in markers)
        ]

    @classmethod
    def _controller_device_steps(
        cls,
        request: TaskRequest,
        profile: ProjectProfile,
        decision_steps: Sequence[Mapping[str, Any]],
    ) -> List[DeviceStep]:
        """Stamp controller-owned device obligations without delegating proof to the owner.

        Exact Echo runtime criteria are handled by the registered deterministic Echo
        verifier. Coding/text models receive the verifier's structured findings; they are
        never asked to infer raw pixels, and an owner-typed PASS cannot substitute for
        evidence. Projects without a registered autonomous verifier fail closed.
        """

        steps: List[DeviceStep] = []
        if request.require_device and profile.launcher_activity:
            steps.append(DeviceStep(
                "launch_activity",
                {"component": profile.launcher_activity},
                True,
            ))

        owner_device_criteria = cls._owner_device_criteria(request)
        if owner_device_criteria:
            if request.project_id != "echo-music":
                raise ProviderProtocolError(
                    "Owner-sealed runtime criteria require a registered autonomous project verifier; "
                    f"none is registered for {request.project_id!r}."
                )
            unsupported_criteria = [
                criterion
                for criterion in owner_device_criteria
                if criterion not in SUPPORTED_ECHO_AUTONOMOUS_DEVICE_CRITERIA
            ]
            if unsupported_criteria:
                raise ProviderProtocolError(
                    "Echo owner runtime criteria are not supported by the registered autonomous verifier: "
                    + "; ".join(unsupported_criteria)
                )
            if not profile.launcher_activity:
                raise ProviderProtocolError(
                    "Echo autonomous verification requires an exact configured launcher activity."
                )
            steps.append(DeviceStep(
                "echo_autonomous_verification",
                {
                    "project_id": request.project_id,
                    "component": profile.launcher_activity,
                    "criteria": list(owner_device_criteria),
                    "verification_mode": "deterministic-ui-image-log-media",
                },
                True,
            ))
            return steps

        for item in decision_steps:
            action = str(item.get("action", ""))
            if action == "launch_activity" and any(step.action == "launch_activity" for step in steps):
                continue
            steps.append(DeviceStep(
                action=action,
                args=dict(item.get("args") or {}),
                required=bool(item.get("required", True)),
            ))
        return steps

    @staticmethod
    def _target_payload(owner_root: Path, selected_root: Path, path: str) -> Dict[str, Any]:
        owner_path = safe_join(owner_root, path)
        if not owner_path.exists():
            return {"path": path, "exists": False, "before_sha256": None, "text": None}
        if not owner_path.is_file():
            raise EvidenceError(f"Decision target is not a regular file: {path}")
        data = owner_path.read_bytes()
        if len(data) > 512 * 1024:
            raise EvidenceError(
                f"Target is too large for tool-less whole-file implementation: {path}",
                details={"size_bytes": len(data), "limit_bytes": 512 * 1024},
            )
        text, encoding = decode_text(data)
        if encoding not in ("utf-8", "utf-8-sig"):
            raise EvidenceError(f"Target encoding is not safe for provider replacement: {path} ({encoding})")
        return {
            "path": path,
            "exists": True,
            "before_sha256": sha256_bytes(data),
            "encoding": encoding,
            "text": text,
        }

    @staticmethod
    def _target_review_record(owner_root: Path, candidate_root: Path, target: Any) -> Dict[str, Any]:
        if target.action == "ADOPT":
            owner_repo = GitRepository(owner_root)
            before = owner_repo.read_head_file(target.path) or b""
            after = safe_join(owner_root, target.path).read_bytes()
            fromfile = f"a/{target.path}" if before else "/dev/null"
        else:
            before = b""
            if target.action != "CREATE":
                before = safe_join(owner_root, target.path).read_bytes()
            after = b""
            if target.action != "DELETE":
                after = safe_join(candidate_root, target.candidate_relpath).read_bytes()
            fromfile = f"a/{target.path}"
        before_text = before.decode("utf-8-sig", "replace").splitlines(keepends=True)
        after_text = after.decode("utf-8-sig", "replace").splitlines(keepends=True)
        diff = "".join(difflib.unified_diff(
            before_text,
            after_text,
            fromfile=fromfile,
            tofile=f"b/{target.path}",
            n=5,
        ))
        return {
            "path": target.path,
            "action": target.action,
            "before_sha256": target.before_sha256,
            "after_sha256": target.after_sha256,
            "rationale_fact_ids": target.rationale_fact_ids,
            "unified_diff": diff,
        }


    def _decide(self, state: TaskState, store: StateStore, profile: ProjectProfile, request: TaskRequest) -> None:
        store.increment_attempt(state, Phase.DECIDE.value)
        task_root = Path(state.task_root)
        manifest = load_json(state.evidence["manifest_path"])
        facts = self._load_facts(Path(state.evidence["facts_path"]))
        decision_path = task_root / "decision" / "decision.json"
        decision_meta_path = task_root / "decision" / "decision-provider.json"
        decision_facts = select_decision_facts(request, profile, manifest, facts)
        decision_facts_path = task_root / "evidence" / "decision_facts.json"
        atomic_write_json(decision_facts_path, [asdict(fact) for fact in decision_facts])
        live_event(
            "DECIDE",
            "bounded evidence loaded",
            f"reusing {state.evidence.get('checkpointed_chunks', 0)} checkpoints and {state.evidence.get('fact_count', 0)} facts; decision projection={len(decision_facts)} facts",
            data={
                "checkpointed_chunks": state.evidence.get("checkpointed_chunks", 0),
                "decision_fact_count": len(decision_facts),
                "all_fact_count": state.evidence.get("fact_count", 0),
            },
        )
        selected_paths = [
            normalize_relative_path(str(item.get("relative_path", "")))
            for item in manifest.get("selected", [])
            if isinstance(item, Mapping) and str(item.get("relative_path", "")).strip()
        ]
        document_paths = {normalize_relative_path(path) for path in profile.document_paths}
        build_wrapper_path = (
            normalize_relative_path(profile.build_wrapper) if profile.build_wrapper else None
        )
        required_targets = required_decision_target_paths(request)
        required_facts = required_decision_fact_ids(
            request, manifest, decision_facts, required_targets
        )
        selected_path_set = set(selected_paths)
        missing_required_evidence = sorted(
            set(required_targets).difference(selected_path_set), key=str.casefold
        )
        if missing_required_evidence:
            raise EvidenceError(
                "Owner-mandated baseline target was not acquired as evidence.",
                details={"missing_required_target_paths": missing_required_evidence},
            )
        if is_guarded_baseline_reconciliation(request):
            allowed_target_paths = [
                path for path in selected_paths
                if path in set(required_targets)
                or (request.allow_project_documentation and path in document_paths)
            ]
        else:
            allowed_target_paths = [
                path for path in selected_paths
                if path != build_wrapper_path
                and (path not in document_paths or request.allow_project_documentation)
            ]
        response_contract = decision_response_contract(
            [fact.fact_id for fact in decision_facts],
            allowed_target_paths,
            sorted(document_paths) if request.allow_project_documentation else [],
            sorted(_SUPPORTED_DEVICE_ACTIONS),
            request.success_criteria,
            required_targets,
            required_facts,
        )
        if decision_path.is_file() and decision_meta_path.is_file():
            live_event("DECIDE", "revalidating saved decision", "no model call will be repeated unless the saved transaction was rejected")
            decision = self._validate_decision(
                load_json(decision_path), profile, request, facts, required_targets, required_facts
            )
            decision_provider = load_json(decision_meta_path)
        else:
            live_event("DECIDE", "engineering decision requested", "local analysis model is selecting exact target paths and verification obligations")
            decision_response = self.router.call_json(
                purpose="decision",
                system_prompt=decision_system_prompt(),
                user_payload=decision_prompt_payload(
                    request, profile, manifest, decision_facts, required_targets, required_facts
                ),
                response_contract=response_contract,
                call_dir=task_root / "provider_calls" / "decision",
            )
            decision = self._validate_decision(
                decision_response.payload, profile, request, facts, required_targets, required_facts
            )
            decision_provider = {
                "provider_id": decision_response.provider_id,
                "model": decision_response.actual_model,
                "decision_fact_count": len(decision_facts),
                "decision_facts_path": str(decision_facts_path),
                "decision_facts_sha256": sha256_file(decision_facts_path),
                "controller_required_target_paths": list(required_targets),
                "controller_required_fact_ids": list(required_facts),
            }
            atomic_write_json(decision_path, decision)
            atomic_write_json(decision_meta_path, decision_provider)
        documentation_normalization = decision.get("controller_documentation_normalization")
        if isinstance(documentation_normalization, Mapping):
            discarded = [
                str(item)
                for item in documentation_normalization.get(
                    "discarded_non_target_documentation_targets", []
                )
            ]
            if discarded:
                live_event(
                    "DECIDE",
                    "non-target documentation suggestion discarded",
                    f"{', '.join(discarded)} was not an implementation target; no project document will be changed",
                    data={"discarded_documentation_targets": discarded},
                )
        live_event(
            "DECIDE",
            "target plan validated",
            f"targets={len(decision['target_paths'])}; paths={', '.join(decision['target_paths'])}",
            data={
                "target_paths": list(decision["target_paths"]),
                "required_target_paths": list(required_targets),
                "adopt_paths": list(request.adopt_existing_paths),
                "modify_paths": [path for path in required_targets if path not in set(request.adopt_existing_paths)],
                "fact_ids": list(decision["fact_ids"]),
            },
        )
        selected_paths = {str(item.get("relative_path", "")) for item in manifest.get("selected", [])}
        unsupported_targets = []
        owner_root_for_selection = Path(profile.project_root).resolve()
        for target_path in decision["target_paths"]:
            existing = safe_join(owner_root_for_selection, target_path)
            if existing.exists() and target_path not in selected_paths:
                unsupported_targets.append(target_path)
        if unsupported_targets:
            raise EvidenceError(
                "Decision targeted existing files that were not acquired as evidence.",
                details={"unsupported_targets": unsupported_targets},
            )
        decision_sha = sha256_file(decision_path)

        valid_fact_ids = {item.fact_id for item in facts}
        cited_facts = [item for item in facts if item.fact_id in set(decision["fact_ids"])]
        review_valid_fact_ids = {item.fact_id for item in cited_facts}
        selected_path_by_key = {
            str(item.get("key", "")): normalize_relative_path(str(item.get("relative_path", "")))
            for item in manifest.get("selected", [])
            if isinstance(item, Mapping)
            and str(item.get("key", "")).strip()
            and str(item.get("relative_path", "")).strip()
        }
        owner_root = Path(profile.project_root).resolve()
        candidate_root = task_root / "candidate"
        if candidate_root.exists():
            shutil.rmtree(candidate_root)
        all_changes = []
        implementation_identities = []
        for index, path in enumerate(decision["target_paths"], start=1):
            mode = "ADOPT exact owner bytes" if path in request.adopt_existing_paths else "MODIFY through bounded line edits"
            live_event(
                "IMPLEMENT",
                f"target {index}/{len(decision['target_paths'])}",
                f"{path}; {mode}",
                data={"index": index, "total": len(decision["target_paths"]), "path": path, "mode": mode},
            )
            target_facts = [
                item for item in cited_facts
                if selected_path_by_key.get(item.file_key) == path
            ]
            if not target_facts:
                raise EvidenceError(
                    f"Decision target has no target-local cited evidence facts: {path}"
                )
            target_fact_ids = {item.fact_id for item in target_facts}
            checkpoint_path = task_root / "decision" / "implementation_checkpoints" / f"target-{index:03d}.json"
            target_payload = self._target_payload(owner_root, task_root / "evidence" / "selected_source", path)
            exact_delete_lines = (
                exact_diagnostic_removal_lines(request.goal, str(target_payload.get("text") or ""))
                if bool(target_payload.get("exists")) and path not in request.adopt_existing_paths
                else []
            )
            if checkpoint_path.is_file():
                live_event("IMPLEMENT", "checkpoint reused", f"{path}; decision-bound candidate checkpoint already validated")
                checkpoint = load_json(checkpoint_path)
                if (
                    checkpoint.get("path") != path
                    or checkpoint.get("before_sha256") != target_payload.get("before_sha256")
                    or checkpoint.get("decision_sha256") != decision_sha
                ):
                    raise EvidenceError(f"Implementation checkpoint target or decision drifted: {path}")
                payload = checkpoint.get("payload")
                provider_identity = checkpoint.get("provider") or {}
                if bool(target_payload.get("exists")) and path not in request.adopt_existing_paths:
                    current_bytes = safe_join(owner_root, path).read_bytes()
                    payload = seal_implementation_line_edits(
                        payload,
                        path,
                        current_bytes,
                        exact_delete_line_numbers=exact_delete_lines,
                    )
            else:
                narrowed = dict(decision)
                narrowed["target_paths"] = [path]
                narrowed["fact_ids"] = sorted(target_fact_ids)
                if path in request.adopt_existing_paths:
                    live_event("IMPLEMENT", "controller sealing ADOPT", f"{path}; exact current owner hash={target_payload.get('before_sha256')}")
                    payload = controller_adopt_payload(
                        path,
                        target_payload.get("before_sha256"),
                        target_fact_ids,
                    )
                    provider_identity = {
                        "provider_id": "workspace-controller",
                        "model": "deterministic-owner-adopt",
                        "mode": "controller-sealed-exact-owner-bytes",
                    }
                else:
                    live_event("IMPLEMENT", "bounded edit requested", f"{path}; full-file rewrite is forbidden")
                    implementation_response = self.router.call_json(
                        purpose="implementation",
                        system_prompt=implementation_system_prompt(),
                        user_payload=implementation_prompt_payload(
                            request,
                            narrowed,
                            target_facts,
                            [target_payload],
                        ),
                        response_contract=implementation_response_contract(
                            path,
                            target_fact_ids,
                            target_exists=bool(target_payload.get("exists")),
                            before_sha256=target_payload.get("before_sha256"),
                            adopt_authorized=False,
                            exact_delete_line_numbers=exact_delete_lines,
                        ),
                        call_dir=task_root / "provider_calls" / "implementation" / f"target-{index:03d}",
                    )
                    payload = dict(implementation_response.payload)
                    provider_identity = {
                        "provider_id": implementation_response.provider_id,
                        "model": implementation_response.actual_model,
                        "raw_payload_sha256": sha256_bytes(
                            canonical_json_bytes(implementation_response.payload)
                        ),
                        "controller_sealed_line_edit_hashes": bool(target_payload.get("exists")),
                    }
                # Parse and semantic-seal before persisting so invalid output cannot
                # become a resumable checkpoint.
                if bool(target_payload.get("exists")) and path not in request.adopt_existing_paths:
                    current_bytes = safe_join(owner_root, path).read_bytes()
                    payload = seal_implementation_line_edits(
                        payload,
                        path,
                        current_bytes,
                        exact_delete_line_numbers=exact_delete_lines,
                    )
                parse_proposed_changes(
                    payload,
                    [path],
                    target_fact_ids,
                    request.adopt_existing_paths,
                )
                atomic_write_json(checkpoint_path, {
                    "path": path,
                    "before_sha256": target_payload.get("before_sha256"),
                    "decision_sha256": decision_sha,
                    "provider": provider_identity,
                    "payload": payload,
                })
                live_event("IMPLEMENT", "target checkpoint sealed", f"{path}; provider={provider_identity.get('model', provider_identity.get('provider_id', 'controller'))}")
            implementation_identities.append((
                str(provider_identity.get("provider_id", "")),
                str(provider_identity.get("model", "")),
            ))
            all_changes.extend(parse_proposed_changes(
                payload,
                [path],
                target_fact_ids,
                request.adopt_existing_paths,
            ))

        targets = materialize_candidate(owner_root, candidate_root, all_changes)
        live_event(
            "IMPLEMENT",
            "candidate materialized",
            f"{len(targets)} targets in isolated task storage; owner repository still untouched",
            data={"targets": [{"path": item.path, "action": item.action, "after_sha256": item.after_sha256} for item in targets]},
        )

        planned_device_steps = self._controller_device_steps(
            request,
            profile,
            decision.get("device_steps", []),
        )
        planned_artifacts = [ArtifactSpec(
            relative_path=path,
            package_name=profile.package_name if path.casefold().endswith(".apk") else None,
            version_name=profile.version_name if path.casefold().endswith(".apk") else None,
            version_code=profile.version_code if path.casefold().endswith(".apk") else None,
            require_apk_metadata=path.casefold().endswith(".apk"),
        ) for path in profile.artifact_paths]
        controller_verification_plan = {
            "desktop_checks": list(decision["desktop_checks"]),
            "build_wrapper": profile.build_wrapper,
            "build_tasks": list(profile.build_tasks),
            "artifacts": [asdict(item) for item in planned_artifacts],
            "device_steps": [asdict(item) for item in planned_device_steps],
            "require_device": request.require_device,
        }

        review_records = [self._target_review_record(owner_root, candidate_root, target) for target in targets]
        semantic_review_records, adopted_review_context = partition_review_targets(review_records)
        semantic_review_fact_ids = {
            str(fact_id)
            for item in semantic_review_records
            for fact_id in item.get("rationale_fact_ids", [])
            if str(fact_id) in review_valid_fact_ids
        }
        semantic_review_facts = [
            item for item in cited_facts if item.fact_id in semantic_review_fact_ids
        ]
        total_diff_bytes = sum(
            len(str(item.get("unified_diff", "")).encode("utf-8"))
            for item in semantic_review_records
        )
        if total_diff_bytes > 2 * 1024 * 1024:
            raise EvidenceError(
                "Candidate review payload exceeds the safe boundary; review is not truncated.",
                details={"bytes": total_diff_bytes},
            )
        review_path = task_root / "decision" / "review.json"
        review_meta_path = task_root / "decision" / "review-provider.json"
        verification_plan_sha = sha256_bytes(canonical_json_bytes(controller_verification_plan))
        review_surface_sha = sha256_bytes(canonical_json_bytes(semantic_review_records))
        adopted_context_sha = sha256_bytes(canonical_json_bytes(adopted_review_context))
        candidate_review_sha = sha256_bytes(canonical_json_bytes({
            "all_targets": review_records,
            "semantic_review_targets": semantic_review_records,
            "adopted_context": adopted_review_context,
            "controller_verification_plan": controller_verification_plan,
        }))
        if request.require_independent_review:
            live_event(
                "REVIEW",
                "review surface sealed",
                (
                    f"candidate_changes={len(semantic_review_records)}; "
                    f"controller_verified_adopted_context={len(adopted_review_context)}; "
                    f"semantic_facts={len(semantic_review_fact_ids)}"
                ),
                data={
                    "semantic_review_paths": [item["path"] for item in semantic_review_records],
                    "adopted_context_paths": [item["path"] for item in adopted_review_context],
                    "review_surface_sha256": review_surface_sha,
                    "adopted_context_sha256": adopted_context_sha,
                },
            )
            exact_guarded_review = exact_guarded_baseline_review(
                request,
                decision,
                review_records,
                controller_verification_plan,
            )
            if exact_guarded_review is not None:
                review = {"approved": True, "findings": [], "fact_ids": []}
                review_meta = {
                    "provider_id": "workspace-controller",
                    "model": "deterministic-exact-guarded-baseline-review",
                    "decision_sha256": decision_sha,
                    "candidate_review_sha256": candidate_review_sha,
                    "review_surface_sha256": review_surface_sha,
                    "adopted_context_sha256": adopted_context_sha,
                    "verification_plan_sha256": verification_plan_sha,
                    "controller_semantic_retry_used": False,
                    "controller_fact_ids_derived_from_findings": False,
                    "review_mode": exact_guarded_review["review_mode"],
                    "policy_id": exact_guarded_review["policy_id"],
                    "semantic_review_paths": [item["path"] for item in semantic_review_records],
                    "adopted_context_paths": [item["path"] for item in adopted_review_context],
                }
                atomic_write_json(review_path, review)
                atomic_write_json(review_meta_path, review_meta)
                live_event(
                    "REVIEW",
                    "exact guarded candidate approved",
                    "The controller independently matched the complete one-line candidate, hashes, build plan, device plan, rollback, and owner finish criteria.",
                    data={"policy_id": exact_guarded_review["policy_id"]},
                )
            elif review_path.is_file() and review_meta_path.is_file():
                review = load_json(review_path)
                review_meta = load_json(review_meta_path)
                if (
                    review_meta.get("decision_sha256") != decision_sha
                    or review_meta.get("candidate_review_sha256") != candidate_review_sha
                    or review_meta.get("review_surface_sha256") != review_surface_sha
                    or review_meta.get("adopted_context_sha256") != adopted_context_sha
                    or review_meta.get("verification_plan_sha256") != verification_plan_sha
                ):
                    raise EvidenceError("Saved independent review does not match the current decision/candidate surface.")
            elif not semantic_review_records:
                # An all-ADOPT transaction has no candidate-authored semantic change. Exact owner-byte
                # authorization, hashes, build scope, and rollback remain controller-verified.
                review = {"approved": True, "findings": [], "fact_ids": []}
                review_meta = {
                    "provider_id": "workspace-controller",
                    "model": "deterministic-adopt-only-review",
                    "decision_sha256": decision_sha,
                    "candidate_review_sha256": candidate_review_sha,
                    "review_surface_sha256": review_surface_sha,
                    "adopted_context_sha256": adopted_context_sha,
                    "verification_plan_sha256": verification_plan_sha,
                    "controller_semantic_retry_used": False,
                    "review_mode": "controller-exact-adopt-only",
                }
                atomic_write_json(review_path, review)
                atomic_write_json(review_meta_path, review_meta)
            else:
                live_event(
                    "REVIEW",
                    "independent review requested",
                    f"diff_bytes={total_diff_bytes}; implementation model cannot review itself",
                )
                review_contract = review_response_contract(review_records, semantic_review_fact_ids)
                review_call_dir = task_root / "provider_calls" / "review"
                review_response = self.router.call_json(
                    purpose="review",
                    system_prompt=review_system_prompt(),
                    user_payload=review_prompt_payload(
                        request,
                        decision,
                        semantic_review_facts,
                        review_records,
                        controller_verification_plan=controller_verification_plan,
                    ),
                    response_contract=review_contract,
                    call_dir=review_call_dir,
                )
                semantic_retry_used = False
                review_payload, fact_ids_derived = normalize_review_fact_ids(review_response.payload)
                try:
                    validate_review_response(
                        review_payload,
                        request,
                        review_records,
                        semantic_review_fact_ids,
                    )
                except ProviderProtocolError as first_review_error:
                    review_error_kind = first_review_error.details.get("kind")
                    if review_error_kind not in {
                        "owner_adopt_authorization_contradiction",
                        "speculative_review_finding",
                        "review_diff_presence_contradiction",
                    }:
                        raise
                    live_event(
                        "LOCAL MODEL",
                        "response rejected",
                        (
                            "Independent review contradicted controller-owned authorization; one bounded review correction is allowed."
                            if review_error_kind == "owner_adopt_authorization_contradiction"
                            else (
                                "Independent review contradicted the sealed candidate diff; one bounded evidence-grounded correction is allowed."
                                if review_error_kind == "review_diff_presence_contradiction"
                                else "Independent review reported only a hypothetical risk; one bounded concrete-review correction is allowed."
                            )
                        ),
                        data={
                            "purpose": "review",
                            "kind": "controller_review_semantic_protocol",
                            "review_error_kind": review_error_kind,
                        },
                    )
                    atomic_write_json(review_call_dir / "controller-protocol-error.json", {
                        "schema": "workspace-v7-review-controller-protocol-error-1",
                        "created_utc": utc_now(),
                        "message": str(first_review_error),
                        "details": first_review_error.details,
                        "first_provider_id": review_response.provider_id,
                        "first_model": review_response.actual_model,
                        "first_raw_sha256": review_response.raw_sha256,
                    })
                    semantic_retry_used = True
                    if review_error_kind == "owner_adopt_authorization_contradiction":
                        correction = (
                            "The prior review contradicted controller-owned scope authorization. "
                            "Only candidate-authored final_targets are reviewable; adopted_context is exact controller-verified owner state and is not a finding surface. "
                        )
                    elif review_error_kind == "review_diff_presence_contradiction":
                        correction = (
                            "The prior review incorrectly claimed that the candidate diff showed no change. "
                            "The sealed final_targets unified_diff contains an exact deleted line. Re-read the leading '-' changed line before deciding. "
                        )
                    else:
                        correction = (
                            "The prior review stated only a hypothetical possibility. A blocking finding must identify an actual observed defect supported by the supplied candidate and fact. "
                            "Do not use could, may, might, possibly, potentially, or testing caveats. "
                        )
                    correction += (
                        "Report only a concrete allowed semantic/integration/compile/state/fact/verification defect on final_targets, or approve with empty findings."
                    )
                    review_response = self.router.call_json(
                        purpose="review",
                        system_prompt=review_system_prompt(),
                        user_payload=review_prompt_payload(
                            request,
                            decision,
                            semantic_review_facts,
                            review_records,
                            controller_verification_plan=controller_verification_plan,
                            controller_protocol_correction=correction,
                        ),
                        response_contract=review_contract,
                        call_dir=task_root / "provider_calls" / "review-controller-retry",
                    )
                    review_payload, retry_fact_ids_derived = normalize_review_fact_ids(review_response.payload)
                    fact_ids_derived = fact_ids_derived or retry_fact_ids_derived
                    validate_review_response(
                        review_payload,
                        request,
                        review_records,
                        semantic_review_fact_ids,
                    )
                review = review_payload
                review_meta = {
                    "provider_id": review_response.provider_id,
                    "model": review_response.actual_model,
                    "decision_sha256": decision_sha,
                    "candidate_review_sha256": candidate_review_sha,
                    "review_surface_sha256": review_surface_sha,
                    "adopted_context_sha256": adopted_context_sha,
                    "verification_plan_sha256": verification_plan_sha,
                    "controller_semantic_retry_used": semantic_retry_used,
                    "controller_fact_ids_derived_from_findings": fact_ids_derived,
                    "review_mode": "candidate-authored-targets-only",
                    "semantic_review_paths": [item["path"] for item in semantic_review_records],
                    "adopted_context_paths": [item["path"] for item in adopted_review_context],
                }
                atomic_write_json(review_path, review)
                atomic_write_json(review_meta_path, review_meta)
            if semantic_review_records:
                validate_review_response(review, request, review_records, semantic_review_fact_ids)
            implementation_models = {model for _, model in implementation_identities if model}
            if str(review_meta.get("model", "")) in implementation_models:
                raise ProviderProtocolError(
                    "Independent review used the same actual model as implementation.",
                    details={"review": review_meta, "implementation_identities": implementation_identities},
                )
            if not isinstance(review, dict) or not review.get("approved"):
                raise VerificationError(
                    "Independent review blocked the candidate.",
                    details={"findings": review.get("findings", []) if isinstance(review, dict) else []},
                )
            live_event(
                "REVIEW",
                "candidate approved",
                f"review model={review_meta.get('model')}; findings=0",
            )
            review_fact_ids = {str(item) for item in review.get("fact_ids", [])}
            if review_fact_ids and not review_fact_ids.issubset(semantic_review_fact_ids):
                raise ProviderProtocolError("Review cited a fact that was not supplied to the independent reviewer.")

        owner_state = GitRepository(owner_root).inspect()
        steps = planned_device_steps
        artifacts = planned_artifacts
        contract = SealedContract(
            protocol_version=CONTRACT_PROTOCOL_VERSION,
            contract_id=f"{request.task_id}-{decision_sha[:12]}",
            task_id=request.task_id,
            project_id=profile.project_id,
            project_root=str(owner_root),
            baseline_head=owner_state.head,
            baseline_branch=owner_state.branch,
            baseline_status_sha256=owner_state.status_sha256,
            baseline_index_sha256=owner_state.index_sha256,
            evidence_manifest_sha256=state.evidence["manifest_sha256"],
            facts_sha256=state.evidence["facts_sha256"],
            decision_sha256=decision_sha,
            targets=targets,
            approved_paths=decision["approved_paths"],
            build_wrapper=profile.build_wrapper,
            build_tasks=profile.build_tasks,
            artifacts=artifacts,
            desktop_checks=decision["desktop_checks"],
            device_steps=steps,
            require_device=request.require_device,
            documentation_targets=decision["documentation_targets"],
            rollback_policy="Owner repository remains untouched until all sandbox desktop/device gates pass; closure restores original target bytes on any exception.",
            goal_achieved_condition=(
                list(request.success_criteria)
                if request.success_criteria
                else list(decision["goal_achieved_condition"])
            ),
        )
        seal_contract(contract)
        contract_path = task_root / "contract" / "sealed-contract.json"
        save_contract(contract_path, contract)
        atomic_write_text(task_root / "contract" / "APPROVAL_REQUIRED.txt", approval_phrase(contract) + "\n")
        state.decision = {
            "path": str(decision_path),
            "sha256": decision_sha,
            "review_path": str(review_path) if request.require_independent_review else None,
            "target_count": len(targets),
            "decision_provider": decision_provider,
            "implementation_providers": [
                {"provider_id": provider_id, "model": model} for provider_id, model in implementation_identities
            ],
        }
        state.contract_path = str(contract_path)
        state.contract_sha256 = contract.contract_sha256
        live_event(
            "CONTRACT",
            "new contract sealed",
            f"targets={len(targets)}; sha256={contract.contract_sha256}; waiting for independent owner inspection",
            data={"contract_path": str(contract_path), "contract_sha256": contract.contract_sha256, "target_count": len(targets)},
        )
        store.mark_phase_complete(state, Phase.DECIDE.value, Phase.EXECUTE.value)
        state.verdict = Verdict.READY_FOR_OWNER_APPROVAL.value
        store.save(state)

    def _execute(self, state: TaskState, store: StateStore, profile: ProjectProfile, request: TaskRequest) -> None:
        store.increment_attempt(state, Phase.EXECUTE.value)
        task_root = Path(state.task_root)
        contract = load_contract(state.contract_path)
        self._verify_contract_chain(state, profile, request, contract, require_approval=True)
        owner_repo = GitRepository(profile.project_root)
        owner_state = owner_repo.inspect()
        verify_contract_baseline(contract, owner_state)
        baseline_state = state.baseline
        if asdict(owner_state) != baseline_state:
            raise ContractError("Owner Git state changed after UNDERSTAND.")

        execution_root = task_root / "execution" / "project"
        snapshot = create_isolated_snapshot(
            profile.project_root,
            execution_root,
            exclude_globs=_execution_snapshot_exclude_globs(profile),
        )
        apply_candidate_targets(execution_root, task_root / "candidate", contract.targets)
        changed = validate_changed_scope(execution_root, contract.targets)
        state.execution = {
            "owner_root": str(Path(profile.project_root).resolve()),
            "execution_root": str(execution_root),
            "snapshot": asdict(snapshot),
            "changed_paths": changed,
            "scope_verified": True,
            "owner_closure_applied": False,
            "owner_commit": None,
        }
        atomic_write_json(task_root / "execution" / "execution-record.json", state.execution)
        store.mark_phase_complete(state, Phase.EXECUTE.value, Phase.BUILD_VERIFY.value)

    @staticmethod
    def _verify_post_build_scope(execution_root: Path, contract: SealedContract, profile: ProjectProfile) -> List[str]:
        import fnmatch

        repo = GitRepository(execution_root)
        changed = repo.changed_paths()
        exact_allowed = {target.path for target in contract.targets}.union({item.relative_path for item in contract.artifacts})
        patterns = list(dict.fromkeys([
            *profile.exclude_globs,
            "build/**",
            "**/build/**",
            ".gradle/**",
            "**/.gradle/**",
            "local.properties",
        ]))
        unexpected = []
        for path in changed:
            if path in exact_allowed:
                continue
            if any(fnmatch.fnmatch(path, pattern) or fnmatch.fnmatch(Path(path).name, pattern) for pattern in patterns):
                continue
            unexpected.append(path)
        if unexpected:
            raise VerificationError(
                "Build created or modified files outside the generated-output allowlist.",
                details={"unexpected_paths": sorted(unexpected), "all_changed_paths": changed},
            )
        for target in contract.targets:
            path = safe_join(execution_root, target.path)
            if target.action == "DELETE":
                if path.exists():
                    raise VerificationError(f"Build recreated deleted target: {target.path}")
            elif not path.is_file() or sha256_file(path) != target.after_sha256:
                raise VerificationError(f"Build modified verified source target: {target.path}")
        return changed

    def _build_and_verify(self, state: TaskState, store: StateStore, profile: ProjectProfile, request: TaskRequest) -> bool:
        store.increment_attempt(state, Phase.BUILD_VERIFY.value)
        task_root = Path(state.task_root)
        contract = load_contract(state.contract_path)
        self._verify_contract_chain(state, profile, request, contract, require_approval=True)
        execution_root = Path(state.execution["execution_root"])
        environment = {}
        if profile.java_home:
            environment["JAVA_HOME"] = profile.java_home
        verifier = BuildVerifier(self.runner, profile.android_sdk, environment=environment)
        result = verifier.run(execution_root, contract, task_root / "build")
        state.build = {
            "success": result.success,
            "failures": result.failures,
            "artifacts": [asdict(item) for item in result.artifacts],
            "command": asdict(result.command) if result.command else None,
        }
        store.save(state)
        if not result.success:
            raise VerificationError("Desktop build/artifact verification failed.", details={"failures": result.failures})
        post_build_paths = self._verify_post_build_scope(execution_root, contract, profile)
        state.build["post_build_scope_verified"] = True
        state.build["post_build_changed_paths"] = post_build_paths
        store.save(state)

        if contract.require_device:
            if not result.artifacts:
                raise VerificationError("Device verification requires a desktop-verified APK artifact.", device=True)
            adb_path = find_adb(profile.android_sdk)
            inventory = device_inventory(adb_path)
            selection = select_device(inventory, profile.device_serial)
            if not selection.ready or not selection.serial:
                state.verdict = Verdict.WAITING_FOR_DEVICE_VERIFICATION.value
                state.device = {
                    "success": False,
                    "waiting": True,
                    "reason": selection.reason,
                    "devices": selection.devices,
                }
                store.save(state)
                return False
            serial = selection.serial
            artifact_path = Path(result.artifacts[0].absolute_path)
            transport = RealADBTransport(adb_path, serial, self.runner, task_root / "device")
            navigation_planner = None
            if any(
                step.action == "echo_autonomous_verification"
                for step in contract.device_steps
            ):
                from .echo_device_verify import LocalModelEchoNavigationPlanner

                navigation_planner = LocalModelEchoNavigationPlanner(self.router)
            device_result = DeviceVerifier(
                transport,
                serial,
                task_root / "device",
                interactive=self.interactive_device,
                echo_navigation_planner=navigation_planner,
            ).verify(artifact_path, contract)
            state.device = asdict(device_result)
            store.save(state)
            if not device_result.success:
                raise VerificationError("Device verification failed.", device=True, details={"failures": device_result.failures})
        else:
            state.device = {"success": True, "required": False, "settings_restored": True}
            store.save(state)
        store.mark_phase_complete(state, Phase.BUILD_VERIFY.value, Phase.EVALUATE.value)
        return True

    def _evaluate_preclosure(self, state: TaskState, store: StateStore, profile: ProjectProfile, request: TaskRequest) -> None:
        store.increment_attempt(state, Phase.EVALUATE.value)
        # This pass proves every gate that must precede touching the owner repository.
        contract = load_contract(state.contract_path)
        self._verify_contract_chain(state, profile, request, contract, require_approval=True)
        failures = []
        if not state.execution.get("scope_verified"):
            failures.append("execution scope")
        if not state.build.get("success"):
            failures.append("desktop verification")
        if contract.require_device and not state.device.get("success"):
            failures.append("device verification")
        if contract.require_device and not state.device.get("settings_restored"):
            failures.append("device restoration")
        if failures:
            raise VerificationError("Pre-closure evaluation failed: " + ", ".join(failures))
        atomic_write_json(Path(state.task_root) / "evaluation" / "preclosure.json", {
            "success": True,
            "gates": ["scope", "desktop", "device" if contract.require_device else "device-not-required"],
            "created_utc": utc_now(),
        })
        state.evaluation = {"preclosure_success": True}
        store.mark_phase_complete(state, Phase.EVALUATE.value, Phase.LEARN.value)

    @staticmethod
    def _seal_record(record: Mapping[str, Any], hash_field: str) -> Dict[str, Any]:
        value = dict(record)
        value[hash_field] = ""
        value[hash_field] = sha256_bytes(canonical_json_bytes(value))
        return value

    @staticmethod
    def _verify_sealed_record(path: Path, *, schema: str, hash_field: str) -> Dict[str, Any]:
        value = load_json(path)
        if not isinstance(value, dict) or value.get("schema") != schema:
            raise EvidenceError(f"Sealed record schema mismatch: {path}")
        claimed = str(value.get(hash_field, ""))
        unsigned = dict(value)
        unsigned[hash_field] = ""
        calculated = sha256_bytes(canonical_json_bytes(unsigned))
        if not claimed or claimed != calculated:
            raise EvidenceError(f"Sealed record integrity hash mismatch: {path}")
        return value

    def _verify_closure_receipt(
        self,
        task_root: Path,
        contract: SealedContract,
        baseline: Any,
        commit_message: str,
    ) -> Optional[str]:
        receipt_path = task_root / "closure" / "receipt.json"
        if not receipt_path.is_file():
            return None
        receipt = self._verify_sealed_record(
            receipt_path,
            schema="workspace-v7-closure-receipt-1",
            hash_field="receipt_sha256",
        )
        if receipt.get("task_id") != contract.task_id or receipt.get("contract_sha256") != contract.contract_sha256:
            raise ContractError("Closure receipt belongs to a different sealed transaction.")
        commit = recognize_completed_closure(
            contract.project_root,
            contract,
            baseline,
            commit_message=commit_message,
        )
        if not commit or commit != receipt.get("commit"):
            raise ContractError("Closure receipt cannot be reconciled with the owner repository.")
        return commit

    def _verify_bundle_receipt(self, task_id: str) -> Optional[Dict[str, Any]]:
        bundle_dir = self.runtime_root / "evidence_bundles"
        archive_path = (bundle_dir / f"{task_id}.zip").resolve()
        receipt_path = bundle_dir / f"{task_id}.receipt.json"
        if not receipt_path.is_file() and not archive_path.is_file():
            return None
        if not receipt_path.is_file() or not archive_path.is_file():
            raise EvidenceError("Evidence bundle archive/receipt pair is incomplete.")
        receipt = self._verify_sealed_record(
            receipt_path,
            schema="workspace-v7-evidence-bundle-receipt-1",
            hash_field="receipt_sha256",
        )
        if receipt.get("task_id") != task_id:
            raise EvidenceError("Evidence bundle receipt belongs to a different task.")
        if Path(str(receipt.get("archive_path", ""))).resolve() != archive_path:
            raise EvidenceError("Evidence bundle receipt points to an unexpected archive path.")
        verified = verify_evidence_bundle(archive_path)
        for key in ("archive_sha256", "file_count", "total_bytes", "manifest_sha256"):
            if receipt.get(key) != verified.get(key):
                raise EvidenceError(
                    "Evidence bundle receipt no longer matches the verified archive.",
                    details={"field": key, "receipt": receipt.get(key), "verified": verified.get(key)},
                )
        return receipt

    def _quarantine_bundle_pair(self, task_id: str, reason: BaseException) -> Optional[Path]:
        bundle_dir = self.runtime_root / "evidence_bundles"
        archive = bundle_dir / f"{task_id}.zip"
        receipt = bundle_dir / f"{task_id}.receipt.json"
        if not archive.exists() and not receipt.exists():
            return None
        quarantine = bundle_dir / "quarantine" / f"{task_id}-{utc_now().replace(':', '').replace('+', '_')}"
        quarantine.mkdir(parents=True, exist_ok=False)
        for path in (archive, receipt):
            if path.exists():
                os.replace(path, quarantine / path.name)
        atomic_write_json(quarantine / "reason.json", {
            "task_id": task_id,
            "error_type": type(reason).__name__,
            "error": str(reason),
            "created_utc": utc_now(),
        })
        return quarantine

    def _verify_completed_task(self, state: TaskState, profile: ProjectProfile, request: TaskRequest) -> None:
        task_root = Path(state.task_root).resolve()
        if state.current_phase != Phase.COMPLETED.value or state.verdict != Verdict.GOAL_ACHIEVED.value:
            raise EvidenceError("Task is not in a completed GOAL_ACHIEVED state.")
        contract = load_contract(state.contract_path)
        self._verify_contract_chain(state, profile, request, contract, require_approval=True)
        from .repository import GitState
        baseline = GitState(**state.baseline)
        commit_message = request.commit_message or f"{request.task_id}: {request.goal[:72]}"
        if request.apply_verified_state:
            commit = self._verify_closure_receipt(task_root, contract, baseline, commit_message)
            if commit != state.execution.get("owner_commit"):
                raise ContractError("Completed task state does not match its owner closure commit.")
        final_state = self._verify_sealed_record(
            task_root / "learning" / "final-state.json",
            schema="workspace-v7-final-state-1",
            hash_field="final_state_sha256",
        )
        if (
            final_state.get("task_id") != state.task_id
            or final_state.get("contract_sha256") != contract.contract_sha256
            or final_state.get("owner_commit") != state.execution.get("owner_commit")
            or final_state.get("verdict") != Verdict.GOAL_ACHIEVED.value
        ):
            raise EvidenceError("Completed task does not match its sealed final-state record.")
        self._verify_bundle_receipt(state.task_id)

    def _learn_and_close(self, state: TaskState, store: StateStore, profile: ProjectProfile, request: TaskRequest) -> None:
        store.increment_attempt(state, Phase.LEARN.value)
        task_root = Path(state.task_root).resolve()
        contract = load_contract(state.contract_path)
        self._verify_contract_chain(state, profile, request, contract, require_approval=True)
        execution_root = Path(state.execution["execution_root"])
        from .repository import GitState
        baseline = GitState(**state.baseline)
        commit_message = request.commit_message or f"{request.task_id}: {request.goal[:72]}"
        closure_dir = task_root / "closure"
        closure_dir.mkdir(parents=True, exist_ok=True)
        journal_root = closure_dir / "rollback-journal"
        closure_receipt_path = closure_dir / "receipt.json"
        bundle_verified = False

        # A valid bundle receipt proves every post-closure artifact already exists. This is the
        # only state in which a process interruption after owner closure can finalize without
        # first restoring the owner repository to its exact baseline.
        try:
            existing_bundle = self._verify_bundle_receipt(request.task_id)
        except EvidenceError as bundle_error:
            self._quarantine_bundle_pair(request.task_id, bundle_error)
            existing_bundle = None
        if existing_bundle is not None:
            try:
                commit = None
                if request.apply_verified_state:
                    commit = self._verify_closure_receipt(task_root, contract, baseline, commit_message)
                    if not commit:
                        raise ContractError("Evidence bundle exists without a reconcilable owner closure.")
                final_state = self._verify_sealed_record(
                    task_root / "learning" / "final-state.json",
                    schema="workspace-v7-final-state-1",
                    hash_field="final_state_sha256",
                )
                if (
                    final_state.get("task_id") != request.task_id
                    or final_state.get("contract_sha256") != contract.contract_sha256
                    or final_state.get("owner_commit") != commit
                    or final_state.get("verdict") != Verdict.GOAL_ACHIEVED.value
                ):
                    raise EvidenceError("Existing evidence bundle cannot be reconciled with final-state evidence.")
            except (EvidenceError, ContractError) as finalization_error:
                self._quarantine_bundle_pair(request.task_id, finalization_error)
                existing_bundle = None
            else:
                state.execution["owner_closure_applied"] = bool(request.apply_verified_state)
                state.execution["owner_commit"] = commit
                state.execution["evidence_bundle"] = existing_bundle
                bundle_verified = True
                state.current_phase = Phase.COMPLETED.value
                state.verdict = Verdict.GOAL_ACHIEVED.value
                if Phase.LEARN.value not in state.completed_phases:
                    state.completed_phases.append(Phase.LEARN.value)
                store.mark_side_effect_done(state, "evidence-bundle")
                if request.apply_verified_state:
                    store.mark_side_effect_done(state, "owner-closure")
                store.save(state)
                self._verify_completed_task(state, profile, request)
                return
        if existing_bundle is None and journal_root.exists():
            # Any incomplete closure from a hard kill or earlier controlled failure is rolled
            # back before retrying LEARN. The journal verifies unrelated owner state first.
            rollback_owner_closure(profile.project_root, contract, baseline, journal_root)
            try:
                closure_receipt_path.unlink()
            except FileNotFoundError:
                pass
            state.execution["owner_closure_applied"] = False
            state.execution["owner_commit"] = None
            state.execution.pop("evidence_bundle", None)
            store.clear_side_effect(state, "owner-closure")
            store.clear_side_effect(state, "evidence-bundle")
            store.save(state)

        try:
            if request.apply_verified_state and not state.execution.get("owner_closure_applied"):
                intent = self._seal_record({
                    "schema": "workspace-v7-closure-intent-1",
                    "task_id": request.task_id,
                    "baseline_head": baseline.head,
                    "baseline_branch": baseline.branch,
                    "baseline_status_sha256": baseline.status_sha256,
                    "baseline_index_sha256": baseline.index_sha256,
                    "contract_sha256": contract.contract_sha256,
                    "commit_message": commit_message,
                    "targets": [
                        {"path": item.path, "action": item.action, "after_sha256": item.after_sha256}
                        for item in contract.targets
                    ],
                    "created_utc": utc_now(),
                    "intent_sha256": "",
                }, "intent_sha256")
                atomic_write_json(closure_dir / "intent.json", intent)
                create_closure_rollback_journal(profile.project_root, contract, baseline, journal_root)

                commit = recognize_completed_closure(
                    profile.project_root, contract, baseline, commit_message=commit_message
                )
                if not commit:
                    commit = apply_verified_targets_to_owner(
                        profile.project_root,
                        execution_root,
                        contract,
                        baseline,
                        commit_message=commit_message,
                        rollback_journal_root=journal_root,
                    )
                receipt = self._seal_record({
                    "schema": "workspace-v7-closure-receipt-1",
                    "task_id": request.task_id,
                    "contract_sha256": contract.contract_sha256,
                    "commit": commit,
                    "created_utc": utc_now(),
                    "receipt_sha256": "",
                }, "receipt_sha256")
                atomic_write_json(closure_receipt_path, receipt)
                state.execution["owner_closure_applied"] = True
                state.execution["owner_commit"] = commit
                store.mark_side_effect_done(state, "owner-closure")
                store.save(state)

            evaluation = evaluate_task(
                task_root,
                state,
                require_owner_closure=request.apply_verified_state,
                require_commit=request.apply_verified_state and request.commit_verified_state,
            )
            state.evaluation = asdict(evaluation)
            store.save(state)
            if not evaluation.success:
                raise VerificationError("Final deterministic evaluation did not pass.", details={"failures": evaluation.failures})

            learning_record = {
                "task_id": request.task_id,
                "project_id": profile.project_id,
                "goal": request.goal,
                "verified_targets": [asdict(item) for item in contract.targets],
                "desktop_verified": True,
                "device_verified": bool(state.device.get("success")) if contract.require_device else "not-required",
                "owner_commit": state.execution.get("owner_commit"),
                "limitations": [],
                "created_utc": utc_now(),
            }
            atomic_write_json(task_root / "learning" / "verified-learning.json", learning_record)
            final_state = self._seal_record({
                "schema": "workspace-v7-final-state-1",
                "task_id": request.task_id,
                "project_id": profile.project_id,
                "contract_sha256": contract.contract_sha256,
                "owner_commit": state.execution.get("owner_commit"),
                "verdict": Verdict.GOAL_ACHIEVED.value,
                "completed_phases": [
                    Phase.UNDERSTAND.value,
                    Phase.DECIDE.value,
                    Phase.EXECUTE.value,
                    Phase.BUILD_VERIFY.value,
                    Phase.EVALUATE.value,
                    Phase.LEARN.value,
                ],
                "created_utc": utc_now(),
                "final_state_sha256": "",
            }, "final_state_sha256")
            atomic_write_json(task_root / "learning" / "final-state.json", final_state)

            if not bundle_verified:
                bundle_dir = self.runtime_root / "evidence_bundles"
                bundle_dir.mkdir(parents=True, exist_ok=True)
                archive_path = bundle_dir / f"{request.task_id}.zip"
                bundle = create_evidence_bundle(task_root, archive_path)
                verified = verify_evidence_bundle(archive_path)
                receipt = self._seal_record({
                    "schema": "workspace-v7-evidence-bundle-receipt-1",
                    "task_id": request.task_id,
                    "archive_path": str(archive_path.resolve()),
                    "archive_sha256": verified["archive_sha256"],
                    "file_count": verified["file_count"],
                    "total_bytes": verified["total_bytes"],
                    "manifest_sha256": verified["manifest_sha256"],
                    "created_utc": utc_now(),
                    "receipt_sha256": "",
                }, "receipt_sha256")
                atomic_write_json(bundle_dir / f"{request.task_id}.receipt.json", receipt)
                state.execution["evidence_bundle"] = receipt
                store.mark_side_effect_done(state, "evidence-bundle")
                store.save(state)
                bundle_verified = True

            state.current_phase = Phase.COMPLETED.value
            state.verdict = Verdict.GOAL_ACHIEVED.value
            if Phase.LEARN.value not in state.completed_phases:
                state.completed_phases.append(Phase.LEARN.value)
            store.save(state)
            self._verify_completed_task(state, profile, request)
        except BaseException:
            if request.apply_verified_state and state.execution.get("owner_closure_applied") and not bundle_verified:
                rollback_owner_closure(profile.project_root, contract, baseline, journal_root)
                try:
                    closure_receipt_path.unlink()
                except FileNotFoundError:
                    pass
                state.execution["owner_closure_applied"] = False
                state.execution["owner_commit"] = None
                state.execution.pop("evidence_bundle", None)
                store.clear_side_effect(state, "owner-closure")
                store.clear_side_effect(state, "evidence-bundle")
                store.save(state)
            raise
