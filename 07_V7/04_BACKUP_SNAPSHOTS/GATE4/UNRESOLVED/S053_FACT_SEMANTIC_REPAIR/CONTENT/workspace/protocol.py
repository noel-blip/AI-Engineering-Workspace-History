"""Strict provider prompts and response materializers."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any, Dict, Iterable, List, Mapping, Sequence

from .errors import ProviderProtocolError
from .constants import (
    DEFAULT_FACT_CLAIM_MAX_CHARS,
    DEFAULT_FACT_MAX_ITEMS,
    DEFAULT_SELECTION_MAX_ITEMS,
)
from .models import Fact, LineEdit, ProposedChange, ProjectProfile, TaskRequest


SELECT_CONTRACT = {
    "required": ["selected_keys", "reasoning_summary"],
    "allowed": ["selected_keys", "reasoning_summary"],
    "types": {"selected_keys": "array", "reasoning_summary": "string"},
}


def selection_response_contract(
    candidate_keys: Sequence[str],
    max_items: int = DEFAULT_SELECTION_MAX_ITEMS,
    min_items: int = 1,
) -> Dict[str, Any]:
    """Return a selection contract whose array values are closed over exact candidate keys."""

    keys = [str(item) for item in candidate_keys]
    if not keys:
        raise ProviderProtocolError("Evidence selection requires at least one candidate key.")
    if len(set(keys)) != len(keys):
        raise ProviderProtocolError("Evidence selection candidate keys must be unique.")
    if max_items < 1:
        raise ProviderProtocolError("Evidence selection maximum must be positive.")
    if min_items < 0 or min_items > max_items:
        raise ProviderProtocolError("Evidence selection minimum is invalid.")
    return {
        "required": list(SELECT_CONTRACT["required"]),
        "allowed": list(SELECT_CONTRACT["allowed"]),
        "types": dict(SELECT_CONTRACT["types"]),
        "array_items": {
            "selected_keys": {"type": "string", "enum": keys},
        },
        "array_min_items": {"selected_keys": int(min_items)},
        "array_max_items": {"selected_keys": min(int(max_items), len(keys))},
        "array_unique_items": ["selected_keys"],
    }


def fact_response_contract(
    first_record: int = 1,
    last_record: int | None = None,
    *,
    max_items: int = DEFAULT_FACT_MAX_ITEMS,
    claim_max_length: int = DEFAULT_FACT_CLAIM_MAX_CHARS,
) -> Dict[str, Any]:
    """Return a closed, output-bounded fact contract for one exact source chunk."""

    first = int(first_record)
    if first < 1:
        first = 1
    if last_record is not None and int(last_record) < first:
        raise ProviderProtocolError("Fact response record boundary is invalid.")
    if int(max_items) < 1:
        raise ProviderProtocolError("Fact response maximum item count must be positive.")
    if int(claim_max_length) < 1:
        raise ProviderProtocolError("Fact claim maximum length must be positive.")
    integer_bounds: Dict[str, Any] = {"type": "integer", "minimum": first}
    if last_record is not None:
        integer_bounds["maximum"] = int(last_record)
    return {
        "required": ["facts"],
        "allowed": ["facts"],
        "types": {"facts": "array"},
        "array_max_items": {"facts": int(max_items)},
        "array_items": {
            "facts": {
                "type": "object",
                "required": ["start_record", "end_record", "claim"],
                "allowed": ["start_record", "end_record", "claim"],
                "properties": {
                    "start_record": dict(integer_bounds),
                    "end_record": dict(integer_bounds),
                    "claim": {
                        "type": "string",
                        "min_length": 1,
                        "max_length": int(claim_max_length),
                        "non_blank": True,
                    },
                },
            }
        },
        "array_item_integer_order": {
            "facts": [["start_record", "end_record"]],
        },
        "array_item_unique_by": {
            "facts": ["start_record", "end_record", "claim"],
        },
    }


FACT_CONTRACT = fact_response_contract()
DECISION_CONTRACT = {
    "required": [
        "status",
        "target_paths",
        "approved_paths",
        "risks",
        "desktop_checks",
        "device_steps",
        "documentation_targets",
        "goal_achieved_condition",
        "fact_ids",
    ],
    "allowed": [
        "status",
        "target_paths",
        "approved_paths",
        "risks",
        "desktop_checks",
        "device_steps",
        "documentation_targets",
        "goal_achieved_condition",
        "fact_ids",
        "blockers",
    ],
    "types": {
        "status": "string",
        "target_paths": "array",
        "approved_paths": "array",
        "risks": "array",
        "desktop_checks": "array",
        "device_steps": "array",
        "documentation_targets": "array",
        "goal_achieved_condition": "array",
        "fact_ids": "array",
    },
}
IMPLEMENTATION_CONTRACT = {
    "required": ["changes"],
    "allowed": ["changes"],
    "types": {"changes": "array"},
}
REVIEW_CONTRACT = {
    "required": ["approved", "findings", "fact_ids"],
    "allowed": ["approved", "findings", "fact_ids"],
    "types": {"approved": "boolean", "findings": "array", "fact_ids": "array"},
}


def selection_prompt_payload(request: TaskRequest, candidates: Sequence[Any]) -> Dict[str, Any]:
    """Build a compact selector prompt that preserves the owner goal inside small local contexts."""

    exact_paths = sorted(set(request.adopt_existing_paths).union(request.required_file_sha256))
    return {
        "owner_goal": request.goal,
        "requested_roles": request.requested_roles,
        "forbidden_scope": request.forbidden_scope,
        "controller_required_paths": exact_paths,
        "rules": [
            "Copy complete exact candidate keys from this payload; never shorten, hash, transform, or invent a key.",
            "Select only the smallest additional integration surfaces needed to understand the owner goal; selected_keys may be empty when controller-required paths are sufficient.",
            "Do not select forbidden-scope files.",
            "The controller deterministically adds owner-required paths, project documents, the build wrapper, and missing role coverage.",
            "Do not decide whether evidence is missing.",
        ],
        "candidates": [
            {
                "key": item.key,
                "path": item.relative_path,
                "role": item.role,
            }
            for item in candidates
        ],
    }


def selection_system_prompt() -> str:
    return (
        "You are the evidence-selection component of a software engineering controller. "
        "Return one strict JSON object matching the supplied contract. Do not propose code, root causes, "
        "or targets. Select complete evidence files only. Missing-evidence decisions are controller-owned, not model-authored."
    )


def fact_prompt_payload(request: TaskRequest, chunk: Any) -> Dict[str, Any]:
    return {
        "owner_goal": request.goal,
        "file_key": chunk.file_key,
        "relative_path": chunk.relative_path,
        "chunk_index": chunk.chunk_index,
        "first_record": chunk.first_record,
        "last_record": chunk.last_record,
        "rules": [
            "Return at most six concise facts that are directly relevant to the owner goal.",
            "Merge adjacent records that support one engineering conclusion into one fact.",
            "Omit repeated summaries, duplicated lifecycle history, and line-by-line restatements.",
            "Return claims plus contiguous record-number ranges only.",
            "For every fact, start_record must be less than or equal to end_record and both must stay inside this exact chunk.",
            "Do not return duplicate facts with the same start_record, end_record, and claim.",
            "Every claim must contain non-whitespace text.",
            "Do not copy or paraphrase source as an excerpt field.",
            "Every claim must be directly supported by its exact record range.",
            "Return an empty facts array when this chunk has no relevant fact.",
        ],
        "records": [
            {"record": record.record_number, "line": record.line_number, "text": record.text}
            for record in chunk.records
        ],
    }


def fact_system_prompt() -> str:
    return (
        "You extract evidence facts from numbered source records. Return strict JSON only. "
        "Never invent a field, source line, target, behavior, or runtime result."
    )


def decision_prompt_payload(
    request: TaskRequest,
    profile: ProjectProfile,
    manifest: Mapping[str, Any],
    facts: Sequence[Fact],
) -> Dict[str, Any]:
    return {
        "owner_goal": request.goal,
        "requested_roles": request.requested_roles,
        "forbidden_scope": request.forbidden_scope,
        "owner_adopt_existing_paths": request.adopt_existing_paths,
        "baseline_guards": {
            "required_git_head": request.required_git_head,
            "required_status_sha256": request.required_status_sha256,
            "required_file_sha256": request.required_file_sha256,
        },
        "owner_success_criteria": request.success_criteria,
        "project_contract": {
            "project_type": profile.project_type,
            "build_wrapper": profile.build_wrapper,
            "build_tasks": profile.build_tasks,
            "artifact_paths": profile.artifact_paths,
            "package_name": profile.package_name,
            "launcher_activity": profile.launcher_activity,
        },
        "evidence_manifest": manifest,
        "facts": [asdict(fact) for fact in facts],
        "rules": [
            "Use only supplied fact IDs.",
            "Return BLOCKED_MISSING_EVIDENCE when any target, integration surface, build contract, runtime check, or success criterion is unproved.",
            "READY_FOR_IMPLEMENTATION requires the smallest safe bounded target set.",
            "Do not widen scope beyond the owner goal.",
            "Every owner_adopt_existing_paths entry must be included in target_paths and preserved as the exact current working-tree bytes.",
            "Device steps must be explicit machine-observable actions; subjective checks must be marked manual_observation.",
        ],
    }


def decision_system_prompt() -> str:
    return (
        "You make a bounded engineering decision from validated fact IDs. Return strict JSON only. "
        "Do not copy source, write code, or claim runtime verification."
    )


def implementation_prompt_payload(
    request: TaskRequest,
    decision: Mapping[str, Any],
    facts: Sequence[Fact],
    target_files: Sequence[Mapping[str, Any]],
) -> Dict[str, Any]:
    return {
        "owner_goal": request.goal,
        "owner_adopt_existing_paths": request.adopt_existing_paths,
        "decision": decision,
        "facts": [asdict(fact) for fact in facts],
        "targets": list(target_files),
        "rules": [
            "Return only the smallest changes required by the decision.",
            "For paths listed in owner_adopt_existing_paths, return action ADOPT with before_sha256 and rationale_fact_ids only; return no content. The controller seals the exact current bytes without rewriting them.",
            "For MODIFY, return complete UTF-8 replacement_text for the one requested target. The controller derives exact hashes and rejects unchanged bytes.",
            "For CREATE, return complete UTF-8 create_text.",
            "For DELETE, return no content.",
            "ADOPT is forbidden for paths not explicitly listed in owner_adopt_existing_paths.",
            "Do not modify files not listed by the decision.",
            "Every change must cite supporting fact IDs.",
            "Do not claim build or device success.",
        ],
    }


def implementation_system_prompt() -> str:
    return (
        "You produce an exact candidate implementation without touching the repository. Return strict JSON only. "
        "Use the provided complete current source and return complete candidate bytes. No ellipses, placeholders, TODOs, or unrelated refactors."
    )


def review_prompt_payload(
    request: TaskRequest,
    decision: Mapping[str, Any],
    facts: Sequence[Fact],
    final_targets: Sequence[Mapping[str, Any]],
) -> Dict[str, Any]:
    return {
        "owner_goal": request.goal,
        "owner_adopt_existing_paths": request.adopt_existing_paths,
        "decision": decision,
        "facts": [asdict(fact) for fact in facts],
        "final_targets": list(final_targets),
        "review_rules": [
            "Block unsupported behavior, missing integration surfaces, unrelated changes, placeholder code, compile risks, unsafe state changes, and success criteria not represented by verification.",
            "Approve only when the candidate is the smallest evidence-supported implementation.",
            "Cite fact IDs for every substantive finding.",
            "Do not repair or rewrite source in the review response.",
        ],
    }


def review_system_prompt() -> str:
    return (
        "You are an independent blocking code reviewer. Return strict JSON only. "
        "You may approve or block; you may not generate a repair."
    )


def parse_proposed_changes(
    payload: Mapping[str, Any],
    allowed_targets: Iterable[str],
    valid_fact_ids: set[str],
    adopt_targets: Iterable[str] = (),
) -> List[ProposedChange]:
    allowed = {str(path).replace("\\", "/") for path in allowed_targets}
    required_adopt = {str(path).replace("\\", "/") for path in adopt_targets}
    raw_changes = payload.get("changes")
    if not isinstance(raw_changes, list) or not raw_changes:
        raise ProviderProtocolError("Implementation response contains no changes.")
    changes: List[ProposedChange] = []
    seen = set()
    for raw in raw_changes:
        if not isinstance(raw, dict):
            raise ProviderProtocolError("Each implementation change must be an object.")
        path = str(raw.get("path", "")).replace("\\", "/")
        action = str(raw.get("action", "")).upper()
        if path not in allowed:
            raise ProviderProtocolError(f"Implementation widened target scope: {path}")
        if path in seen:
            raise ProviderProtocolError(f"Implementation duplicated target: {path}")
        if path in required_adopt and action != "ADOPT":
            raise ProviderProtocolError(f"Owner-authorized existing path must use ADOPT: {path}")
        if path not in required_adopt and action == "ADOPT":
            raise ProviderProtocolError(f"ADOPT was not explicitly authorized by the owner: {path}")
        seen.add(path)
        fact_ids = [str(item) for item in raw.get("rationale_fact_ids", [])]
        if not fact_ids or any(item not in valid_fact_ids for item in fact_ids):
            raise ProviderProtocolError(f"Implementation cites unknown or empty fact IDs: {path}")
        line_edits = []
        for edit in raw.get("line_edits", []):
            if not isinstance(edit, dict):
                raise ProviderProtocolError(f"Line edit must be an object: {path}")
            line_edits.append(LineEdit(
                start_line=int(edit["start_line"]),
                end_line=int(edit["end_line"]),
                expected_region_sha256=str(edit["expected_region_sha256"]),
                replacement_text=str(edit.get("replacement_text", "")),
            ))
        changes.append(ProposedChange(
            path=path,
            action=action,
            rationale_fact_ids=fact_ids,
            before_sha256=raw.get("before_sha256"),
            line_edits=line_edits,
            create_text=raw.get("create_text"),
            replacement_text=raw.get("replacement_text"),
        ))
    missing = sorted(allowed.difference(seen))
    if missing:
        raise ProviderProtocolError(f"Implementation omitted decision targets: {missing}")
    return changes
