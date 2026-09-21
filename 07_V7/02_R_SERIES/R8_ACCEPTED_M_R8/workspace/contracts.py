"""Candidate materialization, immutable contract sealing, approval, and validation."""

from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence

from .constants import CONTRACT_PROTOCOL_VERSION
from .constants import SUPPORTED_ECHO_AUTONOMOUS_DEVICE_CRITERIA
from .errors import ContractError, ScopeViolation
from .io_utils import (
    atomic_write_bytes,
    atomic_write_json,
    canonical_json_bytes,
    detect_newline,
    load_json,
    normalize_relative_path,
    safe_join,
    sha256_bytes,
    sha256_file,
    utc_now,
)
from .models import (
    ArtifactSpec,
    ContractTarget,
    DeviceStep,
    LineEdit,
    ProposedChange,
    SealedContract,
)

_ALLOWED_ACTIONS = {"CREATE", "MODIFY", "DELETE", "ADOPT"}


# Exact historical compatibility only. This contract was sealed before autonomous
# screenshot/UI/log verification existed. It remains loadable for audit and evidence
# continuity, but no new contract can use manual observation to satisfy owner runtime
# criteria.
_LEGACY_MANUAL_DEVICE_CONTRACTS = {
    (
        "echo-baseline-reconciliation-20260801-production-facts",
        "6086e18da2ba6fb0e6aaa0d75b0cdd53e3c498d28486bb5f3af7b0c5ff6906c0",
    ),
}


def _is_legacy_manual_device_contract(contract: SealedContract) -> bool:
    return (contract.task_id, contract.contract_sha256) in _LEGACY_MANUAL_DEVICE_CONTRACTS


def _newline_bytes(data: bytes) -> bytes:
    style = detect_newline(data)
    if style == "CRLF":
        return b"\r\n"
    if style == "CR":
        return b"\r"
    return b"\n"


def _replacement_bytes(text: str, newline: bytes) -> bytes:
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    return normalized.encode("utf-8").replace(b"\n", newline)


def apply_line_edits(original: bytes, edits: Sequence[LineEdit]) -> bytes:
    lines = original.splitlines(keepends=True)
    if original and not lines:
        lines = [original]
    ordered = sorted(edits, key=lambda item: (item.start_line, item.end_line))
    previous_end = 0
    for edit in ordered:
        if edit.start_line < 1 or edit.start_line > len(lines) + 1:
            raise ContractError(f"Edit start line out of range: {edit.start_line}")
        if edit.end_line < edit.start_line - 1 or edit.end_line > len(lines):
            raise ContractError(
                f"Edit end line out of range: {edit.start_line}-{edit.end_line} for {len(lines)} lines"
            )
        if edit.start_line <= previous_end:
            raise ContractError("Line edits overlap or are not strictly ordered.")
        previous_end = max(previous_end, edit.end_line)
        start_index = edit.start_line - 1
        end_index = edit.end_line
        region = b"".join(lines[start_index:end_index])
        if sha256_bytes(region) != edit.expected_region_sha256:
            raise ContractError(
                f"Edit region hash mismatch at lines {edit.start_line}-{edit.end_line}"
            )

    newline = _newline_bytes(original)
    result = list(lines)
    for edit in sorted(ordered, key=lambda item: (item.start_line, item.end_line), reverse=True):
        start_index = edit.start_line - 1
        end_index = edit.end_line
        replacement = _replacement_bytes(edit.replacement_text, newline)
        replacement_lines = replacement.splitlines(keepends=True)
        if replacement and not replacement_lines:
            replacement_lines = [replacement]
        result[start_index:end_index] = replacement_lines
    return b"".join(result)


def materialize_candidate(
    baseline_root: Path | str,
    candidate_root: Path | str,
    changes: Sequence[ProposedChange],
) -> List[ContractTarget]:
    baseline = Path(baseline_root).resolve()
    candidate = Path(candidate_root).resolve()
    files_root = candidate / "files"
    files_root.mkdir(parents=True, exist_ok=True)
    seen: set[str] = set()
    targets: List[ContractTarget] = []

    for change in changes:
        path = normalize_relative_path(change.path)
        if path in seen:
            raise ContractError(f"Duplicate proposed target: {path}")
        seen.add(path)
        action = change.action.upper().strip()
        if action not in _ALLOWED_ACTIONS:
            raise ContractError(f"Invalid proposed action {change.action!r} for {path}")
        if not change.rationale_fact_ids:
            raise ContractError(f"Target has no evidence fact IDs: {path}")
        baseline_path = safe_join(baseline, path)
        current = baseline_path.read_bytes() if baseline_path.is_file() else None
        current_hash = sha256_bytes(current) if current is not None else None
        if current_hash != change.before_sha256:
            raise ContractError(
                f"Proposed before hash does not match baseline for {path}: "
                f"expected {change.before_sha256}, got {current_hash}"
            )

        if action == "CREATE":
            if current is not None or baseline_path.exists():
                raise ContractError(f"CREATE target already exists: {path}")
            if change.create_text is None or change.line_edits or change.replacement_text is not None:
                raise ContractError(f"CREATE requires create_text only: {path}")
            final_bytes = change.create_text.encode("utf-8")
        elif action == "MODIFY":
            if current is None:
                raise ContractError(f"MODIFY target is missing: {path}")
            if change.create_text is not None:
                raise ContractError(f"MODIFY must not include create_text: {path}")
            if bool(change.line_edits) == (change.replacement_text is not None):
                raise ContractError(f"MODIFY requires exactly one of line_edits or replacement_text: {path}")
            if change.replacement_text is not None:
                # Whole-file replacement is intentionally supported for tool-less structured providers.
                # The controller, not the provider, derives the before/after hashes.
                final_bytes = change.replacement_text.encode("utf-8")
            else:
                final_bytes = apply_line_edits(current, change.line_edits)
            if final_bytes == current:
                raise ContractError(f"MODIFY produced no byte change: {path}")
        elif action == "ADOPT":
            if current is None:
                raise ContractError(f"ADOPT target is missing: {path}")
            if change.create_text is not None or change.replacement_text is not None or change.line_edits:
                raise ContractError(f"ADOPT must not include content or edits: {path}")
            final_bytes = current
        else:
            if current is None:
                raise ContractError(f"DELETE target is missing: {path}")
            if change.create_text is not None or change.replacement_text is not None or change.line_edits:
                raise ContractError(f"DELETE must not include content or edits: {path}")
            final_bytes = None

        if action == "ADOPT":
            candidate_relpath = None
            after_hash = current_hash
        elif final_bytes is None:
            candidate_relpath = None
            after_hash = None
        else:
            candidate_relpath = f"files/{path}"
            output = safe_join(candidate, candidate_relpath)
            output.parent.mkdir(parents=True, exist_ok=True)
            atomic_write_bytes(output, final_bytes)
            after_hash = sha256_file(output)

        targets.append(
            ContractTarget(
                path=path,
                action=action,
                before_sha256=current_hash,
                candidate_relpath=candidate_relpath,
                after_sha256=after_hash,
                rationale_fact_ids=sorted(set(change.rationale_fact_ids)),
            )
        )
    return targets


def _contract_payload(contract: SealedContract) -> Dict[str, Any]:
    payload = asdict(contract)
    payload["contract_sha256"] = ""
    return payload


def seal_contract(contract: SealedContract) -> SealedContract:
    contract.contract_sha256 = sha256_bytes(canonical_json_bytes(_contract_payload(contract)))
    return contract


def save_contract(path: Path | str, contract: SealedContract) -> None:
    validate_contract(contract)
    atomic_write_json(path, contract)


def _contract_from_data(data: Any) -> SealedContract:
    if not isinstance(data, dict):
        raise ContractError("Contract file is not one JSON object.")
    try:
        targets = [ContractTarget(**item) for item in data.get("targets", [])]
        artifacts = [ArtifactSpec(**item) for item in data.get("artifacts", [])]
        steps = [DeviceStep(**item) for item in data.get("device_steps", [])]
        return SealedContract(
            protocol_version=data["protocol_version"],
            contract_id=data["contract_id"],
            task_id=data["task_id"],
            project_id=data["project_id"],
            project_root=data["project_root"],
            baseline_head=data["baseline_head"],
            baseline_branch=data["baseline_branch"],
            baseline_status_sha256=data["baseline_status_sha256"],
            baseline_index_sha256=data.get("baseline_index_sha256"),
            evidence_manifest_sha256=data["evidence_manifest_sha256"],
            facts_sha256=data["facts_sha256"],
            decision_sha256=data["decision_sha256"],
            targets=targets,
            approved_paths=list(data.get("approved_paths", [])),
            build_wrapper=data.get("build_wrapper"),
            build_tasks=list(data.get("build_tasks", [])),
            artifacts=artifacts,
            desktop_checks=list(data.get("desktop_checks", [])),
            device_steps=steps,
            require_device=bool(data.get("require_device", False)),
            documentation_targets=list(data.get("documentation_targets", [])),
            rollback_policy=data.get("rollback_policy", ""),
            goal_achieved_condition=list(data.get("goal_achieved_condition", [])),
            contract_sha256=data.get("contract_sha256", ""),
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise ContractError(f"Contract file cannot be parsed deterministically: {exc}") from exc


def validate_contract_seal(contract: SealedContract) -> None:
    """Verify immutable contract identity without asserting execution semantics.

    This narrow verifier exists only for rejecting an exact, unapproved contract that
    independent owner review has already proved semantically unsafe. It never authorizes
    approval, execution, build, device verification, or closure.
    """

    if contract.protocol_version != CONTRACT_PROTOCOL_VERSION:
        raise ContractError(f"Unsupported contract protocol: {contract.protocol_version}")
    if not contract.contract_sha256:
        raise ContractError("Unsealed contract is rejected.")
    expected = sha256_bytes(canonical_json_bytes(_contract_payload(contract)))
    if expected != contract.contract_sha256:
        raise ContractError(
            f"Contract seal mismatch: expected {expected}, got {contract.contract_sha256}"
        )


def load_contract_for_rejection(path: Path | str) -> SealedContract:
    """Load one cryptographically sealed contract without requiring it to be executable.

    Normal consumers must use ``load_contract``. This function is intentionally restricted
    to the pre-execution rejection path so a semantically invalid but correctly sealed
    contract can be archived and removed without modifying the owner repository.
    """

    contract = _contract_from_data(load_json(path))
    validate_contract_seal(contract)
    return contract


def load_contract(path: Path | str) -> SealedContract:
    contract = _contract_from_data(load_json(path))
    validate_contract(contract)
    return contract


def _sealed_device_criteria(goal_conditions: Sequence[str]) -> List[str]:
    markers = (
        "device verification",
        "on-device",
        "phone verification",
        "adb verification",
        "runtime verification",
    )
    return [
        str(item)
        for item in goal_conditions
        if any(marker in str(item).casefold() for marker in markers)
    ]


def validate_contract(contract: SealedContract) -> None:
    validate_contract_seal(contract)
    if not contract.targets:
        raise ContractError("Contract has no target operations.")
    if not contract.baseline_head or not contract.baseline_branch:
        raise ContractError("Contract baseline Git identity is incomplete.")
    if len(contract.baseline_head) not in (40, 64) or any(
        ch not in "0123456789abcdefABCDEF" for ch in contract.baseline_head
    ):
        raise ContractError("Contract baseline_head is not one supported Git object ID.")
    for label, value in (
        ("baseline_status_sha256", contract.baseline_status_sha256),
        ("evidence_manifest_sha256", contract.evidence_manifest_sha256),
        ("facts_sha256", contract.facts_sha256),
        ("decision_sha256", contract.decision_sha256),
    ):
        if len(str(value)) != 64 or any(ch not in "0123456789abcdefABCDEF" for ch in str(value)):
            raise ContractError(f"Contract {label} is not one SHA-256 value.")
    if contract.baseline_index_sha256 is not None and (
        len(contract.baseline_index_sha256) != 64
        or any(ch not in "0123456789abcdefABCDEF" for ch in contract.baseline_index_sha256)
    ):
        raise ContractError("Contract baseline_index_sha256 is invalid.")
    if not contract.approved_paths:
        raise ContractError("Contract has no approved paths.")
    approved = [normalize_relative_path(path) for path in contract.approved_paths]
    target_paths: set[str] = set()
    for target in contract.targets:
        path = normalize_relative_path(target.path)
        if path in target_paths:
            raise ContractError(f"Duplicate contract target: {path}")
        target_paths.add(path)
        if target.action not in _ALLOWED_ACTIONS:
            raise ContractError(f"Unsupported action {target.action!r}: {path}")
        if not any(path == root or path.startswith(root.rstrip("/") + "/") for root in approved):
            raise ScopeViolation(f"Target is outside approved paths: {path}")
        if not target.rationale_fact_ids:
            raise ContractError(f"Target has no evidence rationale: {path}")
        if target.action == "CREATE":
            if target.before_sha256 is not None or not target.candidate_relpath or not target.after_sha256:
                raise ContractError(f"Invalid CREATE target: {path}")
        elif target.action == "MODIFY":
            if not target.before_sha256 or not target.candidate_relpath or not target.after_sha256:
                raise ContractError(f"Invalid MODIFY target: {path}")
            if target.before_sha256 == target.after_sha256:
                raise ContractError(f"MODIFY has identical before/after hashes: {path}")
        elif target.action == "ADOPT":
            if (
                not target.before_sha256
                or target.candidate_relpath is not None
                or not target.after_sha256
                or target.before_sha256 != target.after_sha256
            ):
                raise ContractError(f"Invalid ADOPT target: {path}")
        elif target.action == "DELETE":
            if not target.before_sha256 or target.candidate_relpath is not None or target.after_sha256 is not None:
                raise ContractError(f"Invalid DELETE target: {path}")
    if not contract.rollback_policy.strip():
        raise ContractError("Rollback policy is required.")
    if not contract.goal_achieved_condition:
        raise ContractError("Exact GOAL_ACHIEVED conditions are required.")
    if contract.require_device and not contract.device_steps:
        raise ContractError("Device verification is required but no device steps are defined.")
    if contract.require_device:
        owner_device_criteria = _sealed_device_criteria(contract.goal_achieved_condition)
        if owner_device_criteria and not _is_legacy_manual_device_contract(contract):
            autonomous_steps = [
                step
                for step in contract.device_steps
                if step.action == "echo_autonomous_verification"
            ]
            if contract.project_id != "echo-music":
                raise ContractError(
                    "Owner-sealed runtime criteria require a registered autonomous project verifier; "
                    f"none is registered for {contract.project_id!r}."
                )
            unsupported_criteria = [
                criterion
                for criterion in owner_device_criteria
                if criterion not in SUPPORTED_ECHO_AUTONOMOUS_DEVICE_CRITERIA
            ]
            if unsupported_criteria:
                raise ContractError(
                    "Echo owner runtime criteria are not supported by the registered autonomous verifier: "
                    + "; ".join(unsupported_criteria)
                )
            represented = {
                str(item)
                for step in autonomous_steps
                for item in step.args.get("criteria", [])
                if str(item).strip()
            }
            missing_criteria = [
                criterion
                for criterion in owner_device_criteria
                if criterion not in represented
            ]
            if missing_criteria:
                raise ContractError(
                    "Owner-sealed device criteria are not represented by exact autonomous verification steps: "
                    + "; ".join(missing_criteria)
                )
            if any(step.action == "manual_observation" for step in contract.device_steps):
                raise ContractError(
                    "Manual observation cannot satisfy an autonomous Echo runtime contract."
                )
    if contract.build_tasks and not contract.build_wrapper:
        raise ContractError("Build tasks exist without an exact build wrapper.")
    docs = {normalize_relative_path(item) for item in contract.documentation_targets}
    for target in contract.targets:
        if target.path.lower().endswith(".md") and target.path not in docs:
            raise ContractError(f"Documentation target was not explicitly approved: {target.path}")


def approval_phrase(contract: SealedContract) -> str:
    return f"APPROVE {contract.contract_id} {contract.contract_sha256[:12]}"


def write_approval(path: Path | str, contract: SealedContract, typed_phrase: str) -> None:
    expected = approval_phrase(contract)
    if typed_phrase.strip() != expected:
        raise ContractError("Owner approval phrase does not match the sealed contract.")
    record = {
        "schema": "workspace-v7-owner-approval-1",
        "contract_id": contract.contract_id,
        "contract_sha256": contract.contract_sha256,
        "approved_utc": utc_now(),
        "typed_phrase_sha256": sha256_bytes(typed_phrase.encode("utf-8")),
        "approval_sha256": "",
    }
    record["approval_sha256"] = sha256_bytes(canonical_json_bytes(record))
    atomic_write_json(path, record)


def verify_approval(path: Path | str, contract: SealedContract) -> None:
    if not Path(path).is_file():
        raise ContractError("Owner approval record is missing.")
    data = load_json(path)
    if not isinstance(data, dict):
        raise ContractError("Owner approval record is not one JSON object.")
    expected_keys = {
        "schema",
        "contract_id",
        "contract_sha256",
        "approved_utc",
        "typed_phrase_sha256",
        "approval_sha256",
    }
    if set(data) != expected_keys:
        raise ContractError(
            "Owner approval record schema mismatch.",
            details={"missing": sorted(expected_keys.difference(data)), "unexpected": sorted(set(data).difference(expected_keys))},
        )
    claimed = str(data.get("approval_sha256", ""))
    unsigned = dict(data)
    unsigned["approval_sha256"] = ""
    calculated = sha256_bytes(canonical_json_bytes(unsigned))
    if not claimed or claimed != calculated:
        raise ContractError("Owner approval integrity hash mismatch.")
    if data.get("schema") != "workspace-v7-owner-approval-1":
        raise ContractError("Unsupported owner approval schema.")
    if data.get("contract_id") != contract.contract_id or data.get("contract_sha256") != contract.contract_sha256:
        raise ContractError("Owner approval does not match the current sealed contract.")
    expected_phrase_hash = sha256_bytes(approval_phrase(contract).encode("utf-8"))
    if data.get("typed_phrase_sha256") != expected_phrase_hash:
        raise ContractError("Owner approval phrase hash does not match the sealed contract.")
