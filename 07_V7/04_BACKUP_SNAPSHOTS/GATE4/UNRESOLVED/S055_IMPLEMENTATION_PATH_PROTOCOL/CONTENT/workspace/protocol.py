"""Strict provider prompts and response materializers."""

from __future__ import annotations

from collections import Counter
from dataclasses import asdict
import math
import re
from typing import Any, Dict, Iterable, List, Mapping, Sequence

from .errors import ProviderProtocolError
from .constants import (
    DEFAULT_FACT_CLAIM_MAX_CHARS,
    DEFAULT_DECISION_FACT_MAX_ITEMS,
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
_DECISION_STATUSES = ["READY_FOR_IMPLEMENTATION", "BLOCKED_MISSING_EVIDENCE"]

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
        "blockers",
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
        "blockers": "array",
    },
}

_DECISION_TOKEN_RE = re.compile(r"[A-Za-z0-9_]+")
_DECISION_STOP_WORDS = frozenset({
    "the", "and", "for", "with", "that", "this", "from", "into", "only", "must", "when",
    "after", "before", "current", "existing", "exact", "owner", "verified", "verification",
    "without", "every", "all", "any", "one", "work", "working", "file", "files", "source",
    "state", "path", "paths", "project", "echo", "music", "app", "should", "required",
    "requires", "remains", "preserve", "preserved", "change", "changes", "changing", "result",
    "results", "using", "used", "does", "not", "are", "was", "were", "has", "have", "its",
    "their", "then", "than", "while", "through", "across", "plus", "or",
})


def _decision_tokens(value: str) -> set[str]:
    expanded = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", str(value))
    return {
        token.casefold()
        for token in _DECISION_TOKEN_RE.findall(expanded)
        if len(token) >= 3 and token.casefold() not in _DECISION_STOP_WORDS
    }


def select_decision_facts(
    request: TaskRequest,
    profile: ProjectProfile,
    manifest: Mapping[str, Any],
    facts: Sequence[Fact],
    *,
    max_items: int = DEFAULT_DECISION_FACT_MAX_ITEMS,
) -> List[Fact]:
    """Select a deterministic, context-bounded fact set for the DECIDE model.

    UNDERSTAND remains complete and durable. DECIDE receives the most relevant validated facts,
    rather than silently truncating the full fact corpus inside Ollama's context window.
    """

    limit = int(max_items)
    if limit < 1:
        raise ProviderProtocolError("Decision fact maximum must be positive.")
    path_by_key = {
        str(item.get("key", "")): str(item.get("relative_path", "")).replace("\\", "/")
        for item in manifest.get("selected", [])
        if isinstance(item, Mapping)
    }
    if not path_by_key:
        raise ProviderProtocolError("Decision fact selection requires a non-empty evidence manifest.")
    exact_paths = {
        str(path).replace("\\", "/")
        for path in set(request.adopt_existing_paths).union(request.required_file_sha256)
    }
    goal_text = " ".join([
        request.goal,
        *request.success_criteria,
        *sorted(exact_paths),
        *profile.build_tasks,
        *profile.artifact_paths,
        profile.package_name or "",
    ])
    goal_terms = _decision_tokens(goal_text)
    fact_terms = [_decision_tokens(f"{fact.claim} {path_by_key.get(fact.file_key, '')}") for fact in facts]
    document_frequency: Counter[str] = Counter()
    for tokens in fact_terms:
        document_frequency.update(tokens)
    fact_count = max(1, len(facts))
    emphasized_phrases = [
        phrase
        for phrase in (
            "high refresh", "log.d", "collector mode", "online home", "embedded artwork",
            "equalizer", "eac3", "apk", "gradle", "commit", "runtime", "crash", "anr",
            "adopt", "channel counts", "multichannel",
        )
        if phrase in goal_text.casefold()
    ]
    exact_names: List[str] = []
    for path in sorted(exact_paths):
        name = path.rsplit("/", 1)[-1].casefold()
        exact_names.extend([name, name.rsplit(".", 1)[0]])

    def score(index: int, fact: Fact) -> float:
        tokens = fact_terms[index]
        overlap = tokens.intersection(goal_terms)
        value = sum(
            (1.0 + math.log((fact_count + 1) / (document_frequency[token] + 1))) * 8.0
            for token in overlap
        )
        claim = fact.claim.casefold()
        for phrase in emphasized_phrases:
            if phrase in claim:
                value += 20.0
        for name in exact_names:
            if name and name in claim:
                value += 8.0
        return value

    ranked = sorted(
        enumerate(facts),
        key=lambda pair: (-score(pair[0], pair[1]), pair[1].fact_id),
    )
    selected: Dict[str, Fact] = {}

    # Guarantee direct evidence coverage for every exact owner target and the build wrapper.
    required_coverage = sorted(exact_paths)
    if profile.build_wrapper:
        required_coverage.append(profile.build_wrapper.replace("\\", "/"))
    for required_path in required_coverage:
        candidates = [
            (index, fact)
            for index, fact in enumerate(facts)
            if path_by_key.get(fact.file_key, "") == required_path
        ]
        if candidates:
            index, fact = sorted(candidates, key=lambda pair: (-score(pair[0], pair[1]), pair[1].fact_id))[0]
            selected[fact.fact_id] = fact

    for _, fact in ranked:
        if len(selected) >= limit:
            break
        selected.setdefault(fact.fact_id, fact)
    return [selected[key] for key in sorted(selected)]


def decision_response_contract(
    valid_fact_ids: Sequence[str],
    allowed_target_paths: Sequence[str],
    document_paths: Sequence[str],
    supported_device_actions: Sequence[str],
) -> Dict[str, Any]:
    """Build a closed, bounded DECIDE response contract over exact known identities."""

    fact_ids = [str(item) for item in valid_fact_ids]
    targets = [str(item).replace("\\", "/") for item in allowed_target_paths]
    documents = [str(item).replace("\\", "/") for item in document_paths]
    actions = [str(item) for item in supported_device_actions]
    if not fact_ids or len(set(fact_ids)) != len(fact_ids):
        raise ProviderProtocolError("Decision contract fact IDs must be non-empty and unique.")
    if not targets or len(set(targets)) != len(targets):
        raise ProviderProtocolError("Decision contract target paths must be non-empty and unique.")
    if len(set(documents)) != len(documents) or len(set(actions)) != len(actions):
        raise ProviderProtocolError("Decision contract enums must be unique.")
    text_item = {"type": "string", "min_length": 1, "max_length": 360, "non_blank": True}
    contract = {
        "required": list(DECISION_CONTRACT["required"]),
        "allowed": list(DECISION_CONTRACT["allowed"]),
        "types": dict(DECISION_CONTRACT["types"]),
        "string_enums": {"status": list(_DECISION_STATUSES)},
        "array_items": {
            "target_paths": {"type": "string", "enum": targets},
            "approved_paths": {"type": "string", "enum": targets},
            "risks": dict(text_item),
            "desktop_checks": dict(text_item),
            "device_steps": {
                "type": "object",
                "required": ["action", "args", "required"],
                "allowed": ["action", "args", "required"],
                "properties": {
                    "action": {"type": "string", "enum": actions},
                    "args": {"type": "object"},
                    "required": {"type": "boolean"},
                },
            },
            "documentation_targets": (
                {"type": "string", "enum": documents} if documents else {"type": "string"}
            ),
            "goal_achieved_condition": dict(text_item),
            "fact_ids": {"type": "string", "enum": fact_ids},
            "blockers": dict(text_item),
        },
        "array_min_items": {
            "desktop_checks": 1,
            "goal_achieved_condition": 1,
            "fact_ids": 1,
        },
        "array_max_items": {
            "target_paths": len(targets),
            "approved_paths": len(targets),
            "risks": 8,
            "desktop_checks": 12,
            "device_steps": 16,
            "documentation_targets": len(documents),
            "goal_achieved_condition": 12,
            "fact_ids": len(fact_ids),
            "blockers": 8,
        },
        "array_unique_items": [
            "target_paths", "approved_paths", "documentation_targets", "fact_ids", "blockers",
        ],
        "conditional_array_min_items": [
            {
                "when_key": "status",
                "equals": "BLOCKED_MISSING_EVIDENCE",
                "array_key": "blockers",
                "min_items": 1,
            }
        ],
        "conditional_array_max_items": [
            {
                "when_key": "status",
                "equals": "READY_FOR_IMPLEMENTATION",
                "array_key": "blockers",
                "max_items": 0,
            }
        ],
    }
    return contract


IMPLEMENTATION_CONTRACT = {
    "required": ["changes"],
    "allowed": ["changes"],
    "types": {"changes": "array"},
}


def implementation_response_contract(
    target_path: str,
    valid_fact_ids: Iterable[str],
    *,
    target_exists: bool,
    before_sha256: str | None,
    adopt_authorized: bool,
) -> Dict[str, Any]:
    """Close one implementation response over the controller's exact current target."""

    path = str(target_path).replace("\\", "/")
    if not path or not path.strip() or path != path.strip():
        raise ProviderProtocolError("Implementation target path must be one exact non-blank relative path.")
    facts = sorted({str(item) for item in valid_fact_ids if str(item).strip()})
    if not facts:
        raise ProviderProtocolError("Implementation response contract requires validated fact IDs.")
    if adopt_authorized and not target_exists:
        raise ProviderProtocolError("Owner-authorized ADOPT target is missing.")
    if target_exists:
        before = str(before_sha256 or "")
        if not before or not before.strip():
            raise ProviderProtocolError("Existing implementation target requires an exact before SHA-256.")
        actions = ["ADOPT"] if adopt_authorized else ["MODIFY", "DELETE"]
    else:
        before = None
        actions = ["CREATE"]

    required = ["path", "action", "rationale_fact_ids"]
    allowed = ["path", "action", "rationale_fact_ids"]
    properties: Dict[str, Any] = {
        "path": {"type": "string", "enum": [path]},
        "action": {"type": "string", "enum": actions},
        "rationale_fact_ids": {
            "type": "array",
            "items": {"type": "string", "enum": facts},
            "min_items": 1,
            "unique_items": True,
        },
    }
    if target_exists:
        required.append("before_sha256")
        allowed.append("before_sha256")
        properties["before_sha256"] = {"type": "string", "enum": [before]}

    if adopt_authorized:
        # ADOPT seals exact owner bytes and must never carry generated content.
        pass
    elif target_exists:
        allowed.extend(["line_edits", "replacement_text"])
        properties["line_edits"] = {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["start_line", "end_line", "expected_region_sha256", "replacement_text"],
                "allowed": ["start_line", "end_line", "expected_region_sha256", "replacement_text"],
                "properties": {
                    "start_line": {"type": "integer", "minimum": 1},
                    "end_line": {"type": "integer", "minimum": 1},
                    "expected_region_sha256": {"type": "string", "min_length": 1, "non_blank": True},
                    "replacement_text": {"type": "string"},
                },
            },
            "max_items": 512,
        }
        properties["replacement_text"] = {"type": "string"}
    else:
        required.append("create_text")
        allowed.append("create_text")
        properties["create_text"] = {"type": "string"}

    return {
        "required": ["changes"],
        "allowed": ["changes"],
        "types": {"changes": "array"},
        "array_min_items": {"changes": 1},
        "array_max_items": {"changes": 1},
        "array_items": {
            "changes": {
                "type": "object",
                "required": required,
                "allowed": allowed,
                "properties": properties,
            }
        },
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
    """Project durable validated facts into the smallest decision-safe model payload.

    Full fact records, record ranges, excerpt hashes, baseline hashes, and the complete evidence
    manifest remain durable controller evidence. DECIDE receives only exact fact IDs, paths, and
    claims needed to choose bounded targets and verification gates.
    """

    path_by_key = {
        str(item.get("key", "")): str(item.get("relative_path", "")).replace("\\", "/")
        for item in manifest.get("selected", [])
        if isinstance(item, Mapping)
    }
    compact_facts = []
    for fact in facts:
        path = path_by_key.get(fact.file_key)
        if not path:
            raise ProviderProtocolError(
                f"Decision fact {fact.fact_id} references an unknown evidence key."
            )
        compact_facts.append({
            "fact_id": fact.fact_id,
            "path": path,
            "claim": fact.claim,
        })
    return {
        "goal": request.goal,
        "owner_adopt_existing_paths": request.adopt_existing_paths,
        "forbidden_scope": request.forbidden_scope,
        "success": request.success_criteria,
        "require_device": request.require_device,
        "allow_project_documentation": request.allow_project_documentation,
        "controller_verified_baseline": True,
        "build": {
            "wrapper": profile.build_wrapper,
            "tasks": profile.build_tasks,
            "artifacts": profile.artifact_paths,
            "package": profile.package_name,
            "activity": profile.launcher_activity,
        },
        "missing_roles": list(manifest.get("missing_roles", [])),
        "facts": compact_facts,
        "rules": [
            "Use only supplied fact IDs and schema-allowed paths.",
            "BLOCKED_MISSING_EVIDENCE requires exact nonempty blockers; READY_FOR_IMPLEMENTATION requires blockers=[].",
            "Choose the smallest safe target set and never widen scope.",
            "Every owner_adopt_existing_paths item must be targeted and preserved byte-for-byte.",
            "Do not claim build, device, or runtime success beyond supplied facts.",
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
        raw_path = raw.get("path")
        if not isinstance(raw_path, str) or not raw_path.strip():
            raise ProviderProtocolError("Implementation target path must be a non-blank string.")
        path = raw_path.replace("\\", "/")
        raw_action = raw.get("action")
        if not isinstance(raw_action, str) or not raw_action.strip():
            raise ProviderProtocolError(f"Implementation action must be a non-blank string: {path}")
        action = raw_action.upper()
        if path not in allowed:
            raise ProviderProtocolError(f"Implementation widened target scope: {path}")
        if path in seen:
            raise ProviderProtocolError(f"Implementation duplicated target: {path}")
        if path in required_adopt and action != "ADOPT":
            raise ProviderProtocolError(f"Owner-authorized existing path must use ADOPT: {path}")
        if path not in required_adopt and action == "ADOPT":
            raise ProviderProtocolError(f"ADOPT was not explicitly authorized by the owner: {path}")
        seen.add(path)
        raw_fact_ids = raw.get("rationale_fact_ids")
        if not isinstance(raw_fact_ids, list):
            raise ProviderProtocolError(f"Implementation rationale_fact_ids must be an array: {path}")
        fact_ids = [str(item) for item in raw_fact_ids]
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
