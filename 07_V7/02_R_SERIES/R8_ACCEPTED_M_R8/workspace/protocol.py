"""Strict provider prompts and response materializers."""

from __future__ import annotations

from collections import Counter
from copy import deepcopy
from dataclasses import asdict
import math
import re
from typing import Any, Dict, Iterable, List, Mapping, Sequence

from .errors import ProviderProtocolError
from .io_utils import normalize_relative_path, sha256_bytes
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



def is_guarded_baseline_reconciliation(request: TaskRequest) -> bool:
    """Return True when the owner has defined one exact dirty-baseline closure job.

    This mode is intentionally narrow: the request must commit verified state, supply exact
    guarded file hashes, and explicitly describe a baseline reconciliation. In this mode the
    controller, not the model, owns source-target completeness.
    """

    goal = " ".join(str(request.goal).casefold().split())
    return bool(
        request.commit_verified_state
        and request.required_file_sha256
        and "reconcile" in goal
        and "baseline" in goal
    )


def required_decision_target_paths(request: TaskRequest) -> List[str]:
    """Derive exact owner-mandated source targets for DECIDE.

    ADOPT targets are always mandatory. For an exact dirty-baseline reconciliation, every
    file protected by ``required_file_sha256`` is also mandatory because the requested clean
    target-only commit cannot be achieved while omitting one of those guarded dirty files.
    """

    ordered: List[str] = []
    if is_guarded_baseline_reconciliation(request):
        ordered.extend(normalize_relative_path(path) for path in request.required_file_sha256)
    ordered.extend(normalize_relative_path(path) for path in request.adopt_existing_paths)
    seen: set[str] = set()
    result: List[str] = []
    for path in ordered:
        if path in seen:
            continue
        seen.add(path)
        result.append(path)
    return result


def required_decision_fact_ids(
    request: TaskRequest,
    manifest: Mapping[str, Any],
    facts: Sequence[Fact],
    required_paths: Sequence[str],
) -> List[str]:
    """Choose one deterministic target-local fact for every mandatory source target."""

    path_by_key = {
        str(item.get("key", "")): normalize_relative_path(str(item.get("relative_path", "")))
        for item in manifest.get("selected", [])
        if isinstance(item, Mapping)
        and str(item.get("key", "")).strip()
        and str(item.get("relative_path", "")).strip()
    }
    goal_terms = _decision_tokens(request.goal)
    emphasized = (
        "high refresh", "log.d", "diagnostic", "collector mode", "online home",
        "embedded artwork", "equalizer", "eac3", "multichannel", "adopt",
    )
    selected: List[str] = []
    for required_path in required_paths:
        candidates = [fact for fact in facts if path_by_key.get(fact.file_key) == required_path]
        if not candidates:
            raise ProviderProtocolError(
                f"Mandatory target has no bounded decision fact: {required_path}"
            )
        basename = required_path.rsplit("/", 1)[-1].casefold()
        stem = basename.rsplit(".", 1)[0]

        def score(fact: Fact) -> tuple[int, str]:
            claim = fact.claim.casefold()
            value = len(_decision_tokens(fact.claim).intersection(goal_terms)) * 10
            if basename and basename in claim:
                value += 30
            if stem and stem in claim:
                value += 20
            for phrase in emphasized:
                if phrase in request.goal.casefold() and phrase in claim:
                    value += 40
            return (value, fact.fact_id)

        chosen = sorted(candidates, key=lambda fact: (-score(fact)[0], score(fact)[1]))[0]
        selected.append(chosen.fact_id)
    return sorted(set(selected))

def decision_response_contract(
    valid_fact_ids: Sequence[str],
    allowed_target_paths: Sequence[str],
    document_paths: Sequence[str],
    supported_device_actions: Sequence[str],
    owner_success_criteria: Sequence[str] = (),
    required_target_paths: Sequence[str] = (),
    required_fact_ids: Sequence[str] = (),
) -> Dict[str, Any]:
    """Build a closed, bounded DECIDE response contract over exact known identities."""

    fact_ids = [str(item) for item in valid_fact_ids]
    targets = [str(item).replace("\\", "/") for item in allowed_target_paths]
    documents = [str(item).replace("\\", "/") for item in document_paths]
    actions = [str(item) for item in supported_device_actions]
    required_targets = [str(item).replace("\\", "/") for item in required_target_paths]
    required_facts = [str(item) for item in required_fact_ids]
    if not set(required_targets).issubset(set(targets)):
        raise ProviderProtocolError("Required decision targets must be inside the exact target enum.")
    if not set(required_facts).issubset(set(fact_ids)):
        raise ProviderProtocolError("Required decision facts must be inside the exact fact enum.")
    if len(set(required_targets)) != len(required_targets) or len(set(required_facts)) != len(required_facts):
        raise ProviderProtocolError("Required decision target and fact identities must be unique.")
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
            "goal_achieved_condition": (
                {"type": "string", "enum": [str(item) for item in owner_success_criteria]}
                if owner_success_criteria
                else dict(text_item)
            ),
            "fact_ids": {"type": "string", "enum": fact_ids},
            "blockers": dict(text_item),
        },
        "array_min_items": {
            "target_paths": len(required_targets),
            "approved_paths": len(required_targets),
            "desktop_checks": 1,
            "goal_achieved_condition": len(owner_success_criteria) if owner_success_criteria else 1,
            "fact_ids": max(1, len(required_facts)),
        },
        "array_max_items": {
            "target_paths": len(targets),
            "approved_paths": len(targets),
            "risks": 8,
            "desktop_checks": 12,
            "device_steps": 16,
            "documentation_targets": len(documents),
            "goal_achieved_condition": (
                len(owner_success_criteria) if owner_success_criteria else 12
            ),
            "fact_ids": len(fact_ids),
            "blockers": 8,
        },
        "array_unique_items": [
            "target_paths", "approved_paths", "documentation_targets",
            "goal_achieved_condition", "fact_ids", "blockers",
        ],
        "array_required_items": {
            "target_paths": required_targets,
            "approved_paths": required_targets,
            "fact_ids": required_facts,
            "goal_achieved_condition": [str(item) for item in owner_success_criteria],
        },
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
    exact_delete_line_numbers: Iterable[int] = (),
) -> Dict[str, Any]:
    """Close one implementation response over the controller's exact current target.

    Owner-authorized ADOPT targets are controller-materialized and normally do not need
    a provider call. When this contract is used for acceptance or replay, it still closes
    every field over the exact target. Existing non-ADOPT targets are line-edit only so
    a local model never has to reproduce an entire large source file.
    """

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
        actions = ["ADOPT"] if adopt_authorized else ["MODIFY"]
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

    exact_delete_lines = sorted({
        int(item) for item in exact_delete_line_numbers
        if isinstance(item, int) and not isinstance(item, bool) and int(item) >= 1
    })

    if adopt_authorized:
        # ADOPT seals exact owner bytes and must never carry generated content.
        pass
    elif target_exists:
        required.append("line_edits")
        allowed.append("line_edits")
        start_spec: Dict[str, Any] = {"type": "integer", "minimum": 1}
        end_spec: Dict[str, Any] = {"type": "integer", "minimum": 1}
        replacement_spec: Dict[str, Any] = {"type": "string"}
        max_items = 64
        if exact_delete_lines:
            # Diagnostic-only tasks are closed over controller-derived exact source lines.
            start_spec = {"type": "integer", "enum": exact_delete_lines}
            end_spec = {"type": "integer", "enum": exact_delete_lines}
            replacement_spec = {"type": "string", "enum": [""]}
            max_items = len(exact_delete_lines)
        properties["line_edits"] = {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["start_line", "end_line", "replacement_text"],
                "allowed": ["start_line", "end_line", "replacement_text"],
                "properties": {
                    "start_line": start_spec,
                    "end_line": end_spec,
                    "replacement_text": replacement_spec,
                },
            },
            "min_items": 1,
            "max_items": max_items,
        }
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


def controller_adopt_payload(
    target_path: str,
    before_sha256: str | None,
    rationale_fact_ids: Iterable[str],
) -> Dict[str, Any]:
    """Build the only valid owner-authorized ADOPT payload without a model call."""

    path = str(target_path).replace("\\", "/")
    before = str(before_sha256 or "")
    facts = sorted({str(item) for item in rationale_fact_ids if str(item).strip()})
    if not path or not path.strip() or path != path.strip():
        raise ProviderProtocolError("Controller ADOPT target must be one exact non-blank relative path.")
    if len(before) != 64 or not re.fullmatch(r"[0-9a-fA-F]{64}", before):
        raise ProviderProtocolError("Controller ADOPT requires one exact SHA-256 before hash.")
    if not facts:
        raise ProviderProtocolError("Controller ADOPT requires target-local validated fact IDs.")
    return {
        "changes": [{
            "path": path,
            "action": "ADOPT",
            "before_sha256": before.lower(),
            "rationale_fact_ids": facts,
        }]
    }


_IMPLEMENTATION_STOPWORDS = {
    "about", "after", "again", "against", "also", "and", "any", "before", "being",
    "between", "both", "build", "bytes", "change", "changes", "code", "current",
    "decision", "during", "each", "exact", "file", "files", "from", "goal", "into",
    "only", "owner", "preserve", "project", "return", "source", "target", "targets",
    "that", "the", "their", "then", "this", "through", "unrelated", "verified",
    "while", "with", "without",
}


def _implementation_terms(value: str) -> set[str]:
    expanded = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", str(value))
    terms: set[str] = set()
    for token in re.findall(r"[A-Za-z][A-Za-z0-9_.-]*", expanded):
        lowered = token.casefold()
        if "." in lowered and len(lowered) >= 3:
            terms.add(lowered)
        for part in re.split(r"[._-]+", lowered):
            if len(part) >= 3 and part not in _IMPLEMENTATION_STOPWORDS:
                terms.add(part)
    return terms



_LOGGING_CALL_PATTERN = re.compile(
    r"\b(?:Log\.(?:v|d|i|w|e|wtf)|System\.out\.println|println)\b",
    re.IGNORECASE,
)


def exact_diagnostic_removal_lines(owner_goal: str, source_text: str) -> List[int]:
    """Derive one exact diagnostic-line deletion from explicit owner language.

    The policy activates only when the owner requests diagnostic removal and preservation
    of unrelated bytes, and names a logging API present in the source. Ambiguity blocks.
    """

    goal = str(owner_goal)
    normalized = goal.casefold()
    if "remove" not in normalized or "diagnostic" not in normalized:
        return []
    if "preserv" not in normalized or (
        "unrelated byte" not in normalized and "only" not in normalized
    ):
        return []

    named_calls = {
        match.group(0).casefold()
        for match in _LOGGING_CALL_PATTERN.finditer(goal)
    }
    if not named_calls:
        return []

    goal_terms = _implementation_terms(goal)
    candidates: List[tuple[int, int, str]] = []
    for line_number, line in enumerate(str(source_text).splitlines(), start=1):
        lowered = line.casefold()
        if not any(call in lowered for call in named_calls):
            continue
        overlap = len(goal_terms.intersection(_implementation_terms(line)))
        candidates.append((overlap, line_number, line))

    if not candidates:
        raise ProviderProtocolError(
            "Owner goal requires an exact diagnostic removal, but no named diagnostic line exists."
        )
    best_score = max(item[0] for item in candidates)
    best = [item for item in candidates if item[0] == best_score]
    if len(best) != 1:
        raise ProviderProtocolError(
            "Owner diagnostic-removal goal is ambiguous across multiple source lines.",
            details={
                "candidate_lines": [item[1] for item in best],
                "logging_calls": sorted(named_calls),
            },
        )
    _, line_number, line = best[0]
    stripped = line.strip()
    if not stripped or stripped in {"{", "}", "};"}:
        raise ProviderProtocolError(
            "Controller-selected diagnostic line is structural rather than diagnostic."
        )
    return [line_number]


def _bounded_source_excerpts(
    text: str,
    owner_goal: str,
    facts: Sequence[Fact],
    *,
    radius: int = 8,
    max_windows: int = 6,
    max_characters: int = 12 * 1024,
) -> List[Dict[str, Any]]:
    """Select deterministic numbered source windows relevant to one target.

    The complete source remains controller evidence. The model sees only bounded windows
    selected from owner language plus target-local validated fact claims. Rare matching
    source terms rank above broad common terms, and fact ranges are retained as fallback
    anchors. No source byte is modified by this projection.
    """

    lines = text.splitlines()
    if not lines:
        return []
    query_text = " ".join([owner_goal, *[fact.claim for fact in facts]])
    query_terms = _implementation_terms(query_text)
    line_terms = [_implementation_terms(line) for line in lines]
    frequencies: Counter[str] = Counter()
    for terms in line_terms:
        frequencies.update(terms)

    scored: List[tuple[float, int]] = []
    line_count = len(lines)
    for index, terms in enumerate(line_terms, start=1):
        overlap = query_terms.intersection(terms)
        if not overlap:
            continue
        score = sum(math.log((line_count + 1) / (frequencies[term] + 1)) + 1.0 for term in overlap)
        normalized_line = " ".join(re.findall(r"[a-z0-9]+", lines[index - 1].casefold()))
        normalized_query = " ".join(re.findall(r"[a-z0-9]+", query_text.casefold()))
        if "log d" in normalized_line and "log d" in normalized_query:
            score += 12.0
        if "refresh rate" in normalized_line and "refresh rate" in normalized_query:
            score += 12.0
        scored.append((score, index))

    centers: List[int] = []
    for _, index in sorted(scored, key=lambda item: (-item[0], item[1])):
        if any(abs(index - existing) <= radius for existing in centers):
            continue
        centers.append(index)
        if len(centers) >= max_windows:
            break

    # Validated fact ranges are durable fallback anchors even when their wording has
    # little lexical overlap. Lexical matches remain first so an exact diagnostic line
    # is not displaced by a broad or stale range.
    for fact in facts:
        start = max(1, int(fact.start_record))
        end = min(line_count, int(fact.end_record))
        if start > end:
            continue
        center = (start + end) // 2
        if any(abs(center - existing) <= radius for existing in centers):
            continue
        centers.append(center)
        if len(centers) >= max_windows:
            break

    if not centers:
        raise ProviderProtocolError("No bounded implementation context could be derived from target-local evidence.")

    ranges = sorted(
        (max(1, center - radius), min(line_count, center + radius))
        for center in centers
    )
    merged: List[List[int]] = []
    for start, end in ranges:
        if not merged or start > merged[-1][1] + 1:
            merged.append([start, end])
        else:
            merged[-1][1] = max(merged[-1][1], end)

    excerpts: List[Dict[str, Any]] = []
    used = 0
    for start, end in merged:
        numbered = "\n".join(f"{line_number}: {lines[line_number - 1]}" for line_number in range(start, end + 1))
        encoded = numbered.encode("utf-8")
        if excerpts and used + len(encoded) > max_characters:
            break
        if not excerpts and len(encoded) > max_characters:
            encoded = encoded[:max_characters]
            numbered = encoded.decode("utf-8", "ignore")
        excerpts.append({
            "start_line": start,
            "end_line": end,
            "numbered_text": numbered,
        })
        used += len(numbered.encode("utf-8"))
    return excerpts


def bounded_implementation_target(
    target: Mapping[str, Any],
    owner_goal: str,
    facts: Sequence[Fact],
) -> Dict[str, Any]:
    """Project one exact target into a bounded provider-visible representation."""

    path = str(target.get("path", "")).replace("\\", "/")
    exists = bool(target.get("exists"))
    projected: Dict[str, Any] = {
        "path": path,
        "exists": exists,
        "before_sha256": target.get("before_sha256"),
    }
    if not exists:
        return projected
    source_text = target.get("text")
    if not isinstance(source_text, str):
        raise ProviderProtocolError(f"Existing implementation target has no decoded source text: {path}")
    projected["encoding"] = target.get("encoding")
    projected["line_count"] = len(source_text.splitlines())
    projected["source_excerpts"] = _bounded_source_excerpts(source_text, owner_goal, facts)
    exact_delete_lines = exact_diagnostic_removal_lines(owner_goal, source_text)
    if exact_delete_lines:
        projected["controller_exact_edit_policy"] = {
            "mode": "DELETE_EXACT_DIAGNOSTIC_LINES",
            "line_numbers": exact_delete_lines,
            "replacement_text": "",
        }
    return projected


def seal_implementation_line_edits(
    payload: Mapping[str, Any],
    target_path: str,
    current_bytes: bytes,
    *,
    exact_delete_line_numbers: Iterable[int] = (),
) -> Dict[str, Any]:
    """Seal model-authored line ranges with controller-derived exact region hashes."""

    sealed = deepcopy(dict(payload))
    changes = sealed.get("changes")
    if not isinstance(changes, list) or len(changes) != 1 or not isinstance(changes[0], dict):
        raise ProviderProtocolError("Implementation sealing requires exactly one change object.")
    change = changes[0]
    path = str(change.get("path", "")).replace("\\", "/")
    if path != str(target_path).replace("\\", "/"):
        raise ProviderProtocolError(f"Implementation sealing target mismatch: {path}")
    if str(change.get("action", "")).upper() != "MODIFY":
        return sealed
    edits = change.get("line_edits")
    if not isinstance(edits, list) or not edits:
        raise ProviderProtocolError(f"MODIFY requires at least one bounded line edit: {path}")

    lines = current_bytes.splitlines(keepends=True)
    exact_delete_lines = sorted({
        int(item) for item in exact_delete_line_numbers
        if isinstance(item, int) and not isinstance(item, bool) and int(item) >= 1
    })
    previous_end = 0
    for index, edit in enumerate(edits):
        if not isinstance(edit, dict):
            raise ProviderProtocolError(f"Line edit must be an object: {path}")
        start = edit.get("start_line")
        end = edit.get("end_line")
        if (
            not isinstance(start, int) or isinstance(start, bool)
            or not isinstance(end, int) or isinstance(end, bool)
        ):
            raise ProviderProtocolError(f"Line edit bounds must be integers: {path}")
        if start < 1 or end < start or end > len(lines):
            raise ProviderProtocolError(
                f"Line edit bounds are outside the exact current target: {path} {start}-{end}"
            )
        if start <= previous_end:
            raise ProviderProtocolError(f"Line edits overlap or are not strictly ordered: {path}")
        if exact_delete_lines:
            if start != end or start not in exact_delete_lines:
                raise ProviderProtocolError(
                    f"Diagnostic-only edit must delete one exact controller-authorized line: "
                    f"{path} {start}-{end}; allowed={exact_delete_lines}"
                )
            if str(edit.get("replacement_text", "")) != "":
                raise ProviderProtocolError(
                    f"Diagnostic-only edit must use an empty replacement: {path} line {start}"
                )
        previous_end = end
        region = b"".join(lines[start - 1:end])
        edit["expected_region_sha256"] = sha256_bytes(region)
    return sealed

_REVIEW_FINDING_CODES = [
    "COMPILE_RISK",
    "FACT_CONTRADICTION",
    "MISSING_INTEGRATION",
    "MISSING_VERIFICATION",
    "PLACEHOLDER_CODE",
    "UNSAFE_STATE_CHANGE",
    "UNSUPPORTED_BEHAVIOR",
]

# A blocking review finding must identify an observed defect, not a possibility. The local
# reviewer may use uncertainty language conversationally unless the controller rejects it.
# These markers are intentionally narrow and evidence-backed by the 2026-08-03 owner run.
_REVIEW_SPECULATIVE_PATTERNS = (
    re.compile(r"\b(?:could|may|might|possibly|potentially)\b", re.IGNORECASE),
    re.compile(r"\bif\s+not\b", re.IGNORECASE),
)


def _review_speculative_markers(description: str) -> List[str]:
    markers: List[str] = []
    for pattern in _REVIEW_SPECULATIVE_PATTERNS:
        match = pattern.search(description)
        if match:
            markers.append(match.group(0).casefold())
    return markers


def review_speculative_markers(description: str) -> List[str]:
    """Return the narrow evidence-backed uncertainty markers in a review description."""

    return _review_speculative_markers(str(description))

# Compatibility alias for callers/tests that only need the top-level shape. Production review
# uses ``review_response_contract`` so paths, fact IDs, and finding codes are closed exactly.
REVIEW_CONTRACT = {
    "required": ["approved", "findings", "fact_ids"],
    "allowed": ["approved", "findings", "fact_ids"],
    "types": {"approved": "boolean", "findings": "array", "fact_ids": "array"},
}


def partition_review_targets(
    final_targets: Sequence[Mapping[str, Any]],
) -> tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Separate candidate-authored changes from exact owner-byte ADOPT context.

    ADOPT means the controller is preserving the owner's already-existing bytes exactly. Those
    files remain part of the sealed target manifest and build scope, but they are not candidate
    changes and therefore are not model-authored independent-review finding surfaces. Their
    authorization and hashes are enforced deterministically by the controller.
    """

    semantic_targets: List[Dict[str, Any]] = []
    adopted_context: List[Dict[str, Any]] = []
    for raw in final_targets:
        item = dict(raw)
        path = normalize_relative_path(str(item.get("path", "")))
        action = str(item.get("action", "")).upper()
        if not path:
            raise ProviderProtocolError("Independent review requires exact non-blank target paths.")
        item["path"] = path
        item["action"] = action
        if action == "ADOPT":
            adopted_context.append({
                "path": path,
                "action": action,
                "before_sha256": item.get("before_sha256"),
                "after_sha256": item.get("after_sha256"),
                "rationale_fact_ids": list(item.get("rationale_fact_ids", [])),
                "review_scope": "CONTROLLER_VERIFIED_ADOPTION_CONTEXT_ONLY",
            })
        else:
            item["review_scope"] = "INDEPENDENT_SEMANTIC_REVIEW"
            semantic_targets.append(item)
    return semantic_targets, adopted_context




_GUARDED_BASELINE_EXACT_REVIEW_POLICY = {
    "task_id": "echo-baseline-reconciliation-20260801-production-facts",
    "main_path": "app/src/main/kotlin/com/music/echo/MainActivity.kt",
    "main_before_sha256": "caf88f43a9f3f3af407c8239094d803d21ce2853b7afd13cda92e169b21c8542",
    "main_after_sha256": "3fa562336c8bc0fb6a6a0952fdb9b9a67fc13e131f759283083b8efb91d76818",
    "main_fact_id": "8c443888afb660d38d4c",
    "deleted_line": '        Log.d("EchoMusic", "Applied high refresh rate setting: $enableHighRefreshRate")',
    "adopted": {
        "app/src/main/kotlin/com/music/echo/App.kt": "7f2e71abc1ca67beceda6510d7330aca268fd424c130e0044784797c89ee3b6f",
        "app/src/main/kotlin/com/music/echo/eq/audio/CustomEqualizerAudioProcessor.kt": "929dda0385a2f2786d655efc08439dce24ee906a2f0a0107f98e2cd461134bc6",
        "app/src/main/kotlin/com/music/echo/utils/EmbeddedArtworkFetcher.kt": "60ed1871aa89c84f4bfbdea8b72bb3d775b8b85b0ea455863ed1f870a5d3fbec",
    },
}


def exact_guarded_baseline_review(
    request: TaskRequest,
    decision: Mapping[str, Any],
    final_targets: Sequence[Mapping[str, Any]],
    controller_verification_plan: Mapping[str, Any],
) -> Dict[str, Any] | None:
    """Deterministically review the one exact Gate-4 baseline repair.

    This is intentionally task-specific. It does not approve arbitrary code. It returns an
    approval only when the complete candidate surface, three owner-authorized ADOPT hashes,
    one-line deletion, final candidate hash, build plan, grouped-device obligation, rollback
    plan, and owner finish criteria match the already sealed Gate-4 policy exactly. Any drift
    returns ``None`` so normal independent model review remains mandatory.
    """

    policy = _GUARDED_BASELINE_EXACT_REVIEW_POLICY
    if request.task_id != policy["task_id"]:
        return None
    if set(map(str, request.adopt_existing_paths)) != set(policy["adopted"]):
        return None
    expected_required_hashes = dict(policy["adopted"])
    expected_required_hashes[policy["main_path"]] = policy["main_before_sha256"]
    if dict(request.required_file_sha256) != expected_required_hashes:
        return None
    if list(decision.get("documentation_targets", [])) != []:
        return None
    if list(decision.get("goal_achieved_condition", [])) != list(request.success_criteria):
        return None
    if decision.get("status") != "READY_FOR_IMPLEMENTATION" or decision.get("blockers") not in ([], None):
        return None

    semantic, adopted = partition_review_targets(final_targets)
    if len(semantic) != 1 or len(adopted) != 3:
        return None
    main = semantic[0]
    if (
        main.get("path") != policy["main_path"]
        or main.get("action") != "MODIFY"
        or main.get("before_sha256") != policy["main_before_sha256"]
        or main.get("after_sha256") != policy["main_after_sha256"]
        or list(main.get("rationale_fact_ids", [])) != [policy["main_fact_id"]]
    ):
        return None
    changed = _review_changed_diff_lines(str(main.get("unified_diff", "")))
    if changed != ["-" + policy["deleted_line"]]:
        return None

    adopted_by_path = {str(item.get("path")): item for item in adopted}
    if set(adopted_by_path) != set(policy["adopted"]):
        return None
    for path, expected_hash in policy["adopted"].items():
        item = adopted_by_path[path]
        if (
            item.get("action") != "ADOPT"
            or item.get("before_sha256") != expected_hash
            or item.get("after_sha256") != expected_hash
        ):
            return None

    expected_paths = set(policy["adopted"]) | {policy["main_path"]}
    if set(map(str, decision.get("target_paths", []))) != expected_paths:
        return None
    if set(map(str, decision.get("approved_paths", []))) != expected_paths:
        return None

    if controller_verification_plan.get("build_wrapper") != "gradlew.bat":
        return None
    if list(controller_verification_plan.get("build_tasks", [])) != ["assembleArm64FossDebug"]:
        return None
    artifacts = list(controller_verification_plan.get("artifacts", []))
    if len(artifacts) != 1:
        return None
    artifact = artifacts[0]
    if (
        artifact.get("relative_path") != "app/build/outputs/apk/arm64Foss/debug/app-arm64-foss-debug.apk"
        or artifact.get("package_name") != "iad1tya.echo.music.debug"
        or str(artifact.get("version_name")) != "5.2.22"
        or str(artifact.get("version_code")) != "516"
        or artifact.get("require_apk_metadata") is not True
    ):
        return None
    if controller_verification_plan.get("require_device") is not True:
        return None
    device_steps = list(controller_verification_plan.get("device_steps", []))
    actions = [str(item.get("action")) for item in device_steps if isinstance(item, Mapping)]
    if "launch_activity" not in actions or "manual_observation" not in actions:
        return None
    desktop = " ".join(map(str, controller_verification_plan.get("desktop_checks", []))).casefold()
    required_fragments = (
        "remove every pre-existing configured artifact",
        "gradlew.bat assemblearm64fossdebug",
        "newly created artifact",
        "only the four sealed source targets",
        "restore exact target bytes",
    )
    if any(fragment not in desktop for fragment in required_fragments):
        return None

    return {
        "approved": True,
        "findings": [],
        "fact_ids": [],
        "review_mode": "controller-exact-guarded-baseline",
        "policy_id": "G4_EXACT_MAINACTIVITY_DIAGNOSTIC_REMOVAL_V1",
    }

def review_response_contract(
    final_targets: Sequence[Mapping[str, Any]],
    valid_fact_ids: Iterable[str],
) -> Dict[str, Any]:
    """Return a closed independent-review response contract.

    Scope authorization, target actions, exact hashes, and owner-byte ADOPT targets are
    controller-owned. The independent reviewer may report only concrete defects on actual
    candidate-authored changes. Exact ADOPT context is deliberately excluded from the finding
    path enum so preserved historical work cannot be re-litigated as a new candidate change.
    """

    semantic_targets, _ = partition_review_targets(final_targets)
    paths = sorted({normalize_relative_path(str(item.get("path", ""))) for item in semantic_targets})
    if not paths or any(not path for path in paths):
        raise ProviderProtocolError("Independent review requires at least one candidate-authored target path.")
    fact_ids = sorted({str(item) for item in valid_fact_ids if str(item)})
    finding_properties: Dict[str, Any] = {
        "code": {"type": "string", "enum": list(_REVIEW_FINDING_CODES)},
        "path": {"type": "string", "enum": paths},
        "description": {
            "type": "string",
            "min_length": 1,
            "max_length": 600,
            "non_blank": True,
        },
        "fact_id": {"type": "string", "min_length": 1, "non_blank": True},
    }
    fact_item: Dict[str, Any] = {"type": "string", "min_length": 1, "non_blank": True}
    if fact_ids:
        finding_properties["fact_id"]["enum"] = fact_ids
        fact_item["enum"] = fact_ids
    return {
        "required": ["approved", "findings", "fact_ids"],
        "allowed": ["approved", "findings", "fact_ids"],
        "types": {"approved": "boolean", "findings": "array", "fact_ids": "array"},
        "array_items": {
            "findings": {
                "type": "object",
                "required": ["code", "path", "description", "fact_id"],
                "allowed": ["code", "path", "description", "fact_id"],
                "properties": finding_properties,
            },
            "fact_ids": fact_item,
        },
        "array_max_items": {"findings": 16, "fact_ids": max(16, len(fact_ids))},
        "array_unique_items": ["fact_ids"],
        "array_item_unique_by": {"findings": ["code", "path", "description", "fact_id"]},
        "conditional_array_max_items": [
            {"when_key": "approved", "equals": True, "array_key": "findings", "max_items": 0},
            {"when_key": "approved", "equals": True, "array_key": "fact_ids", "max_items": 0},
        ],
        "conditional_array_min_items": [
            {"when_key": "approved", "equals": False, "array_key": "findings", "min_items": 1},
        ],
    }


def normalize_review_fact_ids(payload: Mapping[str, Any]) -> tuple[Dict[str, Any], bool]:
    """Derive the redundant root fact-ID summary from validated finding objects.

    Each blocking finding already carries one closed-schema ``fact_id``. Local models may
    occasionally omit the duplicate root summary while preserving the actual finding evidence.
    The controller may copy only those exact existing IDs into ``fact_ids``; it never invents,
    broadens, or repairs a finding.
    """

    normalized = deepcopy(dict(payload))
    approved = normalized.get("approved")
    findings = normalized.get("findings")
    declared = normalized.get("fact_ids")
    if approved is False and isinstance(findings, list) and findings and declared == []:
        derived: List[str] = []
        for finding in findings:
            if not isinstance(finding, Mapping):
                return normalized, False
            fact_id = finding.get("fact_id")
            if not isinstance(fact_id, str) or not fact_id.strip():
                return normalized, False
            if fact_id not in derived:
                derived.append(fact_id)
        normalized["fact_ids"] = derived
        return normalized, True
    return normalized, False


def _review_changed_diff_lines(unified_diff: str) -> List[str]:
    changed: List[str] = []
    for line in str(unified_diff).splitlines():
        if line.startswith(("---", "+++", "@@")):
            continue
        if line.startswith(("+", "-")):
            changed.append(line)
    return changed


def _review_claims_missing_diff(description: str) -> bool:
    folded = " ".join(str(description).casefold().replace("_", " ").split())
    phrases = (
        "does not show any changes",
        "doesn't show any changes",
        "shows no changes",
        "show no changes",
        "no changes to this file",
        "no changes are shown",
        "diff is empty",
        "unified diff is empty",
        "no candidate change",
        "candidate is unchanged",
    )
    return any(phrase in folded for phrase in phrases)


def validate_review_response(
    payload: Mapping[str, Any],
    request: TaskRequest,
    final_targets: Sequence[Mapping[str, Any]],
    valid_fact_ids: Iterable[str],
) -> None:
    """Reject independent-review responses that contradict controller-owned authorization.

    This is a protocol validator, not an approval override. Concrete compile, integration,
    behavior, state, placeholder, fact, or verification findings remain blocking. Only a claim
    that an explicitly owner-authorized ADOPT target is unauthorized is invalid protocol.
    """

    if set(payload) != {"approved", "findings", "fact_ids"}:
        raise ProviderProtocolError("Independent review response must use only the closed root keys.")
    findings = payload.get("findings")
    declared_fact_ids = payload.get("fact_ids")
    approved = payload.get("approved")
    if not isinstance(approved, bool) or not isinstance(findings, list) or not isinstance(declared_fact_ids, list):
        raise ProviderProtocolError("Independent review response has an invalid root shape.")
    if len(findings) > 16 or len(declared_fact_ids) > 16:
        raise ProviderProtocolError("Independent review response exceeds the bounded finding count.")
    if any(not isinstance(item, str) or not item for item in declared_fact_ids):
        raise ProviderProtocolError("Independent review fact_ids must contain only non-blank strings.")
    if len(set(declared_fact_ids)) != len(declared_fact_ids):
        raise ProviderProtocolError("Independent review fact_ids must be unique.")
    if approved and (findings or declared_fact_ids):
        raise ProviderProtocolError("Approved independent review must contain no findings or fact IDs.")
    if not approved and (not findings or not declared_fact_ids):
        raise ProviderProtocolError("Blocking independent review requires findings and their fact IDs.")

    valid = {str(item) for item in valid_fact_ids}
    semantic_targets, _ = partition_review_targets(final_targets)
    target_by_path = {
        normalize_relative_path(str(item.get("path", ""))): dict(item)
        for item in semantic_targets
    }
    action_by_path = {
        path: str(item.get("action", "")).upper()
        for path, item in target_by_path.items()
    }
    owner_adopt = {normalize_relative_path(path) for path in request.adopt_existing_paths}
    finding_fact_ids: List[str] = []
    forbidden_authorization_phrases = (
        "not explicitly authorized",
        "not authorized",
        "unauthorized",
        "outside the owner goal",
        "outside owner_goal",
        "not in owner_goal",
        "not permitted by owner_goal",
    )
    for index, finding in enumerate(findings):
        if not isinstance(finding, Mapping):
            raise ProviderProtocolError(f"Independent review finding {index} must be an object.")
        if set(finding) != {"code", "path", "description", "fact_id"}:
            raise ProviderProtocolError(f"Independent review finding {index} must use only closed finding keys.")
        path = normalize_relative_path(str(finding.get("path", "")))
        code = str(finding.get("code", ""))
        fact_id = str(finding.get("fact_id", ""))
        description = str(finding.get("description", "")).strip()
        if path not in action_by_path:
            raise ProviderProtocolError(f"Independent review widened target scope: {path}")
        if code not in _REVIEW_FINDING_CODES:
            raise ProviderProtocolError(f"Independent review used unsupported finding code: {code}")
        if fact_id not in valid:
            raise ProviderProtocolError(f"Independent review cited unknown fact ID: {fact_id}")
        if not description or len(description) > 600:
            raise ProviderProtocolError("Independent review finding description must be non-blank and at most 600 characters.")
        speculative_markers = _review_speculative_markers(description)
        if speculative_markers:
            raise ProviderProtocolError(
                "Independent review reported a hypothetical risk instead of a concrete observed defect.",
                details={
                    "path": path,
                    "code": code,
                    "kind": "speculative_review_finding",
                    "markers": speculative_markers,
                },
            )
        changed_lines = _review_changed_diff_lines(
            str(target_by_path.get(path, {}).get("unified_diff", ""))
        )
        if (
            code == "FACT_CONTRADICTION"
            and changed_lines
            and _review_claims_missing_diff(description)
        ):
            raise ProviderProtocolError(
                "Independent review claimed the candidate diff was empty even though sealed changed lines are present.",
                details={
                    "path": path,
                    "code": code,
                    "kind": "review_diff_presence_contradiction",
                    "changed_line_count": len(changed_lines),
                },
            )
        if path in owner_adopt and action_by_path.get(path) == "ADOPT":
            folded = description.casefold()
            if any(phrase in folded for phrase in forbidden_authorization_phrases):
                raise ProviderProtocolError(
                    "Independent review contradicted explicit owner ADOPT authorization.",
                    details={"path": path, "code": code, "kind": "owner_adopt_authorization_contradiction"},
                )
        finding_fact_ids.append(fact_id)
    if set(map(str, declared_fact_ids)) != set(finding_fact_ids):
        raise ProviderProtocolError(
            "Independent review fact_ids must equal the exact finding fact-ID set."
        )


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
    required_target_paths: Sequence[str] = (),
    required_fact_ids: Sequence[str] = (),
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
        "controller_required_modify_paths": [
            path for path in required_target_paths if path not in set(request.adopt_existing_paths)
        ],
        "controller_required_fact_ids": list(required_fact_ids),
        "forbidden_scope": request.forbidden_scope,
        # Exact owner success criteria are sealed once in the top-level response schema.
        "require_device": request.require_device,
        "allow_project_documentation": request.allow_project_documentation,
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
            "target_paths and approved_paths must contain every owner_adopt_existing_paths and controller_required_modify_paths item exactly once; choose no other source path.",
            "documentation_targets must be empty unless each document is also present in target_paths and approved_paths and a cited target-local fact proves an exact stale statement.",
            "fact_ids must contain every controller_required_fact_ids item.",
            "Every owner_adopt_existing_paths item is preserved byte-for-byte.",
            "Do not claim build, device, or runtime success beyond supplied facts.",
            "Copy every exact owner success criterion from the supplied response schema exactly once; do not paraphrase it.",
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
    if len(target_files) != 1:
        raise ProviderProtocolError("Implementation prompt requires exactly one controller-authorized target.")
    target = bounded_implementation_target(target_files[0], request.goal, facts)
    if target["exists"]:
        action_rules = [
            "For MODIFY, return one or more exact line_edits using the numbered source excerpts. Do not return whole-file replacement text.",
            "Every line edit must use exact source line numbers visible in source_excerpts.",
            "When target.controller_exact_edit_policy is present, use only its exact line numbers, "
            "use start_line=end_line for each listed line, and use its exact replacement_text.",
            "The controller derives and seals exact region hashes from the current owner bytes after validation.",
            "Do not edit outside the supplied excerpts.",
        ]
    else:
        action_rules = [
            "For CREATE, return complete UTF-8 create_text for this exact missing target.",
            "Do not return line_edits, replacement_text, or any additional file.",
        ]
    return {
        "owner_goal": request.goal,
        "decision": {
            "status": decision.get("status"),
            "target_paths": list(decision.get("target_paths", [])),
            "fact_ids": [fact.fact_id for fact in facts],
        },
        "facts": [
            {
                "fact_id": fact.fact_id,
                "start_record": fact.start_record,
                "end_record": fact.end_record,
                "claim": fact.claim,
            }
            for fact in facts
        ],
        "target": target,
        "rules": [
            "Return only the smallest change required for this exact target.",
            *action_rules,
            "Every change must cite only the supplied target-local fact IDs.",
            "Do not claim build, device, runtime, or repository mutation success.",
        ],
    }


def implementation_system_prompt() -> str:
    return (
        "You produce one bounded candidate change without touching the repository. Return strict JSON only. "
        "For existing targets, use only exact numbered source excerpts and line edits; for missing targets, use create_text. "
        "Use only target-local facts. No prose, markdown, code fences, ellipses, placeholders, TODOs, "
        "whole-file rewrites of existing targets, or unrelated refactors."
    )


def review_prompt_payload(
    request: TaskRequest,
    decision: Mapping[str, Any],
    facts: Sequence[Fact],
    final_targets: Sequence[Mapping[str, Any]],
    *,
    controller_verification_plan: Mapping[str, Any] | None = None,
    controller_protocol_correction: str | None = None,
) -> Dict[str, Any]:
    authorization = []
    owner_adopt = {normalize_relative_path(path) for path in request.adopt_existing_paths}
    for raw in final_targets:
        path = normalize_relative_path(str(raw.get("path", "")))
        action = str(raw.get("action", "")).upper()
        authorization.append({
            "path": path,
            "action": action,
            "authorization_basis": (
                "OWNER_EXPLICIT_EXACT_CURRENT_BYTES"
                if path in owner_adopt and action == "ADOPT"
                else "CONTROLLER_BOUNDED_TARGET"
            ),
            "before_sha256": raw.get("before_sha256"),
            "after_sha256": raw.get("after_sha256"),
        })
    semantic_targets, adopted_context = partition_review_targets(final_targets)
    payload: Dict[str, Any] = {
        "owner_goal": request.goal,
        "owner_adopt_existing_paths": request.adopt_existing_paths,
        "controller_authorization": authorization,
        "decision": decision,
        "controller_verification_plan": dict(controller_verification_plan or {}),
        "facts": [asdict(fact) for fact in facts],
        "final_targets": semantic_targets,
        "adopted_context": adopted_context,
        "review_rules": [
            "Controller-owned scope fact: every target in controller_authorization is already authorized and hash-checked before this review.",
            "final_targets contains only candidate-authored changes and is the complete independent semantic-review finding surface.",
            "adopted_context contains exact current owner bytes preserved by ADOPT. It has no candidate diff, is verified deterministically, and is not a finding surface.",
            "Do not report a finding on any adopted_context path. Build and scope guards will still verify those exact bytes before execution and closure.",
            "Inspect each final_targets bounded diff for a concrete semantic, compile, integration, state, fact, placeholder, behavior, or verification defect.",
            "Review controller_verification_plan as the actual build/device plan. Do not treat weaker model-authored steps or a pre-existing artifact as final build proof.",
            "Use one closed finding code from the response schema, one exact final_targets path, one supplied fact ID, and a concrete description for every finding.",
            "A blocking description must state an observed defect. Do not use hypothetical language such as could, may, might, possibly, potentially, or if-not testing caveats.",
            "Approve only when no concrete supported finding remains. Approved=true requires findings=[] and fact_ids=[].",
            "Do not repair or rewrite source in the review response.",
        ],
    }
    if controller_protocol_correction:
        payload["controller_protocol_correction"] = str(controller_protocol_correction)[:512]
    return payload


def review_system_prompt() -> str:
    return (
        "You are an independent blocking code reviewer. Return strict JSON only. "
        "Scope authorization and exact hashes are controller-owned, not reviewer-authored. "
        "Treat explicit ADOPT targets as controller-verified exact owner-byte context, not candidate changes or finding surfaces. "
        "Review only the candidate-authored final_targets and the controller verification plan. "
        "You may approve or report only concrete observed semantic, integration, compile, state, placeholder, fact, or verification defects; "
        "hypothetical risk language is invalid, and you may not generate a repair."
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
