import os
import re
from typing import Dict, Iterable, List, Sequence, Set, Tuple

from support.source_finder import build_file_context, read_file, scan_project
from support.runtime_evidence import (
    RUNTIME_EVIDENCE_EXTENSIONS,
    RuntimeEvidenceResult,
    load_runtime_evidence,
    summarize_statuses,
)


MAX_FILES = 12
MAX_DOCUMENTATION_FILES = 1
MIN_SOURCE_RELEVANCE_SCORE = 18
MIN_SUPPORTING_RELEVANCE_SCORE = 10

DOCUMENTATION_EXTENSIONS = {".md"}

STOP_WORDS = {
    "the", "this", "that", "with", "from", "into", "about", "there",
    "their", "would", "should", "could", "please", "explain", "check",
    "find", "look", "show", "tell", "what", "where", "when", "which",
    "using", "only", "supplied", "source", "evidence", "determine",
    "verified", "role", "proven", "invent", "state", "implementation",
    "change", "justified", "modify", "files", "create", "smallest",
    "plan", "current", "project", "and", "not", "any", "for", "then",
    "after", "before", "must", "will", "should", "complete", "finish",
    "phase", "goal", "success", "condition", "rules", "constraints",
    "desktop", "phone", "device", "build", "verify", "verification",
    "evaluation", "learning", "documentation", "documents", "update",
    "git", "closure", "rollback", "approval", "owner", "workspace",
    "engineering", "task", "perform", "rerun", "runtime", "test",
    "tests", "acceptance", "offline", "exact", "safe",
}

SOURCE_DECISION_TERMS = {
    "analyze", "change", "debug", "defect", "edit", "fix", "implement",
    "inspect", "investigate", "modify", "refactor", "remove", "replace",
    "root", "cause", "crash", "regression", "navigation", "route",
    "destination", "behavior", "logic", "code", "source",
}

DOCUMENTATION_ONLY_TERMS = {
    "changelog", "documentation", "docs", "knowledge", "learning",
    "project_state", "project-state", "report", "record", "close",
}

FILE_PATTERN = re.compile(
    r"[A-Za-z0-9_.-]+\.(?:kt|java|xml|gradle|kts|properties|json|md|txt|log|trace|out)",
    re.IGNORECASE,
)
CAMEL_BOUNDARY = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")
TOKEN_PATTERN = re.compile(r"[A-Za-z][A-Za-z0-9_]{2,}")
IDENTIFIER_PATTERN = re.compile(r"\b[A-Za-z_][A-Za-z0-9_]{3,}\b")

WINDOWS_EVIDENCE_PATH_PATTERN = re.compile(
    r"(?im)([A-Za-z]:\\[^\r\n<>|\"?*]+?\.(?:txt|log|json|trace|out))(?=\s*$|\s+[A-Z][A-Z _-]{3,}:|\s*[`'\"),;])"
)
POSIX_EVIDENCE_PATH_PATTERN = re.compile(
    r"(?m)(/[^\r\n]+?\.(?:txt|log|json|trace|out))(?=\s*$|\s+[A-Z][A-Z _-]{3,}:|\s*[`'\"),;])"
)

RUNTIME_CRASH_COVERAGE = (
    "runtime_fatal_exception",
    "runtime_stack_trace",
    "runtime_source_frame",
)


RUNTIME_EVIDENCE_ROLE_CRASH = "crash_required"
RUNTIME_EVIDENCE_ROLE_CLEAN = "clean_verification"
RUNTIME_EVIDENCE_ROLE_SUPPORTING = "supporting"
RUNTIME_EVIDENCE_ROLE_CONFLICT = "conflicting"

_RUNTIME_UNREADABLE_STATUSES = {
    "missing",
    "not_a_file",
    "unsupported_extension",
    "permission_denied",
    "metadata_failed",
    "decode_failed",
    "read_failed",
}

# Deterministic architecture coverage used for Collector Mode live-navigation
# investigations. The gate checks selected evidence windows, not filenames.
COLLECTOR_NAVIGATION_COVERAGE = (
    "preference_declaration",
    "preference_write_path",
    "preference_observation_path",
    "navigation_graph",
    "live_destination_transition",
    "online_home_reachability",
)

DISPLAY_COVERAGE = {
    "preference_declaration": "preference declaration/persistence key",
    "preference_write_path": "preference write path",
    "preference_observation_path": "live preference observation path",
    "navigation_graph": "navigation graph/destination construction",
    "live_destination_transition": "active-destination transition surface",
    "online_home_reachability": "Online Home reachability surface",
    "runtime_fatal_exception": "captured fatal exception",
    "runtime_stack_trace": "captured relevant stack trace",
    "runtime_source_frame": "exact source line referenced by the crash stack",
}


def _split_identifier(value: str) -> List[str]:
    value = CAMEL_BOUNDARY.sub(" ", value)
    value = value.replace("_", " ").replace("-", " ").replace(".", " ")
    return [token.lower() for token in TOKEN_PATTERN.findall(value)]


def _unique(values: Iterable[str]) -> List[str]:
    seen = set()
    result = []
    for value in values:
        normalized = value.strip().lower()
        if not normalized or normalized in seen:
            continue
        seen.add(normalized)
        result.append(normalized)
    return result


def _explicit_filenames(user_request: str) -> List[str]:
    return _unique(FILE_PATTERN.findall(user_request or ""))



def _clean_explicit_path(value: str) -> str:
    cleaned = value.strip().strip("`'\"")
    return cleaned.rstrip(".,);]")


def _explicit_evidence_results(user_request: str) -> List[RuntimeEvidenceResult]:
    """Inspect every explicitly named runtime-evidence path.

    Large Logcat files are streamed and reduced to one bounded, line-numbered
    fatal block. No named path is silently discarded.
    """

    results: List[RuntimeEvidenceResult] = []
    for candidate in _named_evidence_paths(user_request):
        extension = os.path.splitext(candidate)[1].lower()
        if extension not in RUNTIME_EVIDENCE_EXTENSIONS:
            results.append(
                RuntimeEvidenceResult(
                    path=os.path.abspath(candidate),
                    status="unsupported_extension",
                    reason=f"unsupported extension: {extension or '[none]'}",
                )
            )
            continue
        results.append(load_runtime_evidence(candidate, user_request))
    return results


def _explicit_evidence_paths(user_request: str) -> List[str]:
    """Compatibility helper returning selected runtime-evidence paths."""

    return [
        result.path
        for result in _explicit_evidence_results(user_request)
        if result.selected
    ]


def _named_evidence_paths(user_request: str) -> List[str]:
    """Return every syntactically named evidence path, including missing ones."""

    request = user_request or ""
    raw = WINDOWS_EVIDENCE_PATH_PATTERN.findall(request)
    raw.extend(POSIX_EVIDENCE_PATH_PATTERN.findall(request))
    result: List[str] = []
    seen = set()
    for value in raw:
        candidate = _clean_explicit_path(value)
        key = os.path.normcase(os.path.abspath(candidate))
        if key in seen:
            continue
        seen.add(key)
        result.append(candidate)
    return result


def _runtime_evidence_label(
    user_request: str,
    candidate: str,
) -> str:
    """Return the nearest explicit label associated with a named evidence path."""

    request = user_request or ""
    normalized_candidate = _clean_explicit_path(candidate)
    position = request.find(normalized_candidate)
    if position < 0:
        return ""

    line_start = request.rfind("\n", 0, position) + 1
    same_line_prefix = request[line_start:position].strip()
    if same_line_prefix:
        return same_line_prefix.rstrip(":").strip().lower()

    previous_lines = request[:line_start].splitlines()
    for line in reversed(previous_lines):
        stripped = line.strip()
        if stripped:
            return stripped.rstrip(":").strip().lower()
    return ""


def _classify_runtime_evidence_role(
    user_request: str,
    candidate: str,
) -> str:
    """Classify the semantic role of one explicitly named runtime artifact."""

    label = _runtime_evidence_label(user_request, candidate)
    if (
        "preserved verified device logcat" in label
        or (
            "preserved" in label
            and "logcat" in label
            and any(token in label for token in ("verified", "successful", "clean"))
        )
        or ("successful" in label and "logcat" in label)
        or ("clean" in label and "logcat" in label)
    ):
        return RUNTIME_EVIDENCE_ROLE_CLEAN

    if (
        "preserved verified device report" in label
        or "preserved package evidence" in label
        or "preserved window evidence" in label
        or (
            "preserved" in label
            and any(token in label for token in ("report", "package", "window"))
        )
    ):
        return RUNTIME_EVIDENCE_ROLE_SUPPORTING

    if _is_runtime_crash_request(user_request):
        return RUNTIME_EVIDENCE_ROLE_CRASH
    return RUNTIME_EVIDENCE_ROLE_SUPPORTING


def _runtime_evidence_roles(user_request: str) -> Dict[str, str]:
    """Return one conflict-aware role for every explicitly named evidence path."""

    roles: Dict[str, str] = {}
    for candidate in _named_evidence_paths(user_request):
        key = os.path.normcase(os.path.abspath(candidate))
        role = _classify_runtime_evidence_role(user_request, candidate)
        previous = roles.get(key)
        if previous is not None and previous != role:
            roles[key] = RUNTIME_EVIDENCE_ROLE_CONFLICT
        else:
            roles[key] = role
    return roles


def _runtime_evidence_role_for(
    role_map: Dict[str, str],
    path: str,
    user_request: str,
) -> str:
    key = os.path.normcase(os.path.abspath(path))
    return role_map.get(
        key,
        (
            RUNTIME_EVIDENCE_ROLE_CRASH
            if _is_runtime_crash_request(user_request)
            else RUNTIME_EVIDENCE_ROLE_SUPPORTING
        ),
    )


def _runtime_result_is_readable(
    result: RuntimeEvidenceResult,
    role: str,
) -> bool:
    if result.status in {"selected_crash_block", "selected_supporting"}:
        return True
    return (
        result.status == "no_fatal_block_found"
        and role in {
            RUNTIME_EVIDENCE_ROLE_CLEAN,
            RUNTIME_EVIDENCE_ROLE_SUPPORTING,
        }
    )


def _is_runtime_crash_request(user_request: str) -> bool:
    lower = (user_request or "").lower()
    return (
        any(marker in lower for marker in ("runtime crash", "fatal exception", "logcat"))
        and any(marker in lower for marker in ("collector mode", "app crash", "crashed"))
    )


def _meaningful_terms(user_request: str) -> List[str]:
    terms: List[str] = []
    for raw in IDENTIFIER_PATTERN.findall(user_request or ""):
        for token in _split_identifier(raw):
            if len(token) < 3 or token in STOP_WORDS:
                continue
            terms.append(token)

    for filename in _explicit_filenames(user_request):
        stem = os.path.splitext(filename)[0]
        terms.extend(
            token
            for token in _split_identifier(stem)
            if token not in STOP_WORDS
        )

    return _unique(terms)


def _identifier_terms(user_request: str) -> List[str]:
    identifiers = []
    for raw in IDENTIFIER_PATTERN.findall(user_request or ""):
        if (
            "_" in raw
            or any(character.isupper() for character in raw[1:])
            or raw.endswith("Key")
            or raw.endswith("Screen")
            or raw.endswith("Activity")
        ):
            identifiers.append(raw.lower())
    return _unique(identifiers)


def _phrases(terms: Sequence[str]) -> List[str]:
    phrases = []
    for index in range(len(terms) - 1):
        left = terms[index]
        right = terms[index + 1]
        if left == right:
            continue
        phrases.append(f"{left} {right}")
    return _unique(phrases[:24])


def _is_source_decision_request(user_request: str) -> bool:
    lower = (user_request or "").lower()
    words = set(_split_identifier(lower))
    if words.intersection(SOURCE_DECISION_TERMS):
        return True
    return any(
        marker in lower
        for marker in (
            "root cause", "app crash", "runtime crash", "does not work",
            "not working", "live-disable", "live disable", "regression",
        )
    )


def _is_documentation_focused(user_request: str) -> bool:
    lower = (user_request or "").lower()
    words = set(_split_identifier(lower))
    return bool(words.intersection(DOCUMENTATION_ONLY_TERMS)) and not _is_source_decision_request(
        user_request
    )


def _required_coverage_tags(user_request: str) -> List[str]:
    lower = (user_request or "").lower()
    collector = "collector mode" in lower or "collectormodekey" in lower
    navigation = any(
        marker in lower
        for marker in (
            "navigation", "destination", "online home", "live-disable",
            "live disable", "start destination", "nav graph",
        )
    )
    required: List[str] = []
    if collector and navigation:
        required.extend(COLLECTOR_NAVIGATION_COVERAGE)
    if _is_runtime_crash_request(user_request):
        required.extend(RUNTIME_CRASH_COVERAGE)
    return list(dict.fromkeys(required))


def _artifact_kind(file_info: Dict[str, str]) -> str:
    extension = str(file_info.get("extension", "")).lower()
    if bool(file_info.get("external_evidence")):
        return "runtime_evidence"
    if extension in DOCUMENTATION_EXTENSIONS:
        return "documentation"
    if extension in {".xml", ".properties", ".json"}:
        return "resource_or_configuration"
    return "source"


def _line_matches(
    lines: Sequence[str],
    terms: Sequence[str],
    identifiers: Sequence[str],
) -> Tuple[List[int], List[str], int]:
    match_lines: List[int] = []
    matched_terms = set()
    occurrence_count = 0

    strong_terms = {term for term in terms if len(term) >= 4}
    for line_number, line in enumerate(lines, start=1):
        lower = line.lower()
        line_hit = False

        for identifier in identifiers:
            if identifier in lower:
                matched_terms.add(identifier)
                occurrence_count += min(lower.count(identifier), 3)
                line_hit = True

        normalized_line_tokens = set(_split_identifier(lower))
        line_term_hits = strong_terms.intersection(normalized_line_tokens)
        if line_term_hits:
            matched_terms.update(line_term_hits)
            occurrence_count += len(line_term_hits)
            line_hit = True

        if line_hit and len(match_lines) < 80:
            match_lines.append(line_number)

    return match_lines, sorted(matched_terms), occurrence_count


def _marker_lines(lines: Sequence[str], markers: Sequence[str]) -> List[int]:
    result: List[int] = []
    for number, line in enumerate(lines, start=1):
        lower = line.lower().replace(" ", "")
        if any(marker.lower().replace(" ", "") in lower for marker in markers):
            result.append(number)
    return result


def _coverage_hits(lines: Sequence[str]) -> Tuple[List[str], Dict[str, List[int]]]:
    content = "\n".join(lines).lower()
    compact_content = content.replace(" ", "")
    collector_lines = _marker_lines(lines, ("CollectorModeKey", "collector mode"))
    collector_present = bool(collector_lines)

    coverage_lines: Dict[str, List[int]] = {}

    declaration_lines = _marker_lines(
        lines,
        ("booleanPreferencesKey", "intPreferencesKey", "stringPreferencesKey"),
    )
    if collector_present and declaration_lines:
        coverage_lines["preference_declaration"] = sorted(
            set(declaration_lines)
        )

    write_lines = _marker_lines(
        lines,
        (
            "onCheckedChange", "onCollectorModeChange", "preferences.edit", "dataStore.edit",
            "putBoolean", "setPreference", "SwitchPreference",
            "rememberPreference",
        ),
    )
    if collector_present and write_lines:
        coverage_lines["preference_write_path"] = sorted(set(write_lines))

    observation_lines = _marker_lines(
        lines,
        (
            "collectAsState", "collectAsStateWithLifecycle", "StateFlow",
            ".flow", "dataStore.data", "rememberPreference", "getPreference",
            "preferences[",
        ),
    )
    if collector_present and observation_lines:
        coverage_lines["preference_observation_path"] = sorted(
            set(observation_lines)
        )

    navigation_lines = _marker_lines(
        lines,
        (
            "NavHost", "startDestination", "composable(", "navigation(",
            "NavController", "NavGraph", "route =", ".route",
        ),
    )
    if navigation_lines:
        coverage_lines["navigation_graph"] = navigation_lines

    transition_lines = _marker_lines(
        lines,
        (
            "LaunchedEffect", ".navigate(", "popBackStack", "currentDestination",
            "currentBackStack", "startDestination", "NavHost",
        ),
    )
    # The transition surface is evidence-bearing even when the defect is an
    # absent live navigation action: Collector Mode state and navigation
    # construction must both be present in the supplied windows.
    if collector_present and transition_lines:
        coverage_lines["live_destination_transition"] = sorted(
            set(transition_lines)
        )

    home_lines = _marker_lines(
        lines,
        (
            "HomeScreen", "HomeDestination", "NavigationEndpoint.Home",
            "Routes.Home", "Route.Home", "homeRoute", "home =",
            '"home"',
        ),
    )
    if home_lines and navigation_lines:
        coverage_lines["online_home_reachability"] = sorted(set(home_lines))

    # A compact fallback for projects that model Home as a bare enum/object.
    if (
        "online_home_reachability" not in coverage_lines
        and navigation_lines
        and re.search(r"\bhome\b", content)
    ):
        generic_home = [
            number
            for number, line in enumerate(lines, start=1)
            if re.search(r"\bhome\b", line, re.IGNORECASE)
        ]
        coverage_lines["online_home_reachability"] = sorted(
            set(generic_home[:20] + navigation_lines)
        )

    tags = [
        tag for tag in COLLECTOR_NAVIGATION_COVERAGE if tag in coverage_lines
    ]
    return tags, coverage_lines



def _runtime_coverage_hits(lines: Sequence[str]) -> Tuple[List[str], Dict[str, List[int]]]:
    """Detect standard AndroidRuntime crashes and app-owned uncaught handlers.

    Echo Music installs ``CrashHandler`` and therefore does not emit the normal
    ``AndroidRuntime: FATAL EXCEPTION`` header. Compose first logs the exception
    under ``ComposeInternal`` and CrashHandler then logs ``App crashed`` before
    launching CrashActivity and killing the process. Treat that sequence as
    fatal runtime evidence only when an exception plus stack frame is present.
    """
    coverage: Dict[str, List[int]] = {}
    fatal_lines: List[int] = []
    stack_lines: List[int] = []
    custom_crash_markers: List[int] = []
    exception_lines: List[int] = []

    for number, line in enumerate(lines, start=1):
        lower = line.lower()
        standard_fatal = (
            "fatal exception" in lower
            or ("androidruntime" in lower and ("exception" in lower or "error" in lower))
        )
        custom_fatal = (
            ("crashhandler:" in lower and "app crashed" in lower)
            or ("composeinternal:" in lower and "error was captured in composition" in lower)
        )
        exception_class = bool(
            re.search(
                r"\b(?:java|kotlin|androidx|kotlinx)\.[A-Za-z0-9_.$]*(?:Exception|Error)\b",
                line,
            )
        )
        stack_frame = bool(
            "caused by:" in lower
            or re.search(r"\bat\s+[a-zA-Z0-9_.$]+\([^)]*\)", line)
        )

        if standard_fatal:
            fatal_lines.append(number)
        if custom_fatal:
            custom_crash_markers.append(number)
        if exception_class:
            exception_lines.append(number)
            stack_lines.append(number)
        if stack_frame:
            stack_lines.append(number)

    # A custom handler marker alone is not enough: require a nearby exception
    # class and at least one stack frame so unrelated vendor "crash" logs do not
    # satisfy the runtime-crash adequacy gate.
    for marker in custom_crash_markers:
        nearby_exception = [
            number for number in exception_lines if marker <= number <= marker + 8
        ]
        nearby_frame = [
            number for number in stack_lines if marker <= number <= marker + 90
        ]
        if nearby_exception and nearby_frame:
            fatal_lines.extend([marker, *nearby_exception])

    fatal_lines = sorted(set(fatal_lines))
    stack_lines = sorted(set(stack_lines))
    if fatal_lines:
        coverage["runtime_fatal_exception"] = fatal_lines
    if fatal_lines and stack_lines:
        coverage["runtime_stack_trace"] = stack_lines
    return [tag for tag in RUNTIME_CRASH_COVERAGE if tag in coverage], coverage


def _runtime_source_references(lines: Sequence[str]) -> Dict[str, List[int]]:
    """Return source filename -> exact line numbers referenced by stack frames."""
    references: Dict[str, Set[int]] = {}
    pattern = re.compile(
        r"\((?P<name>[A-Za-z0-9_.$-]+\.(?:kt|java)):(?P<line>[1-9][0-9]*)\)",
        re.IGNORECASE,
    )
    for line in lines:
        for match in pattern.finditer(line):
            name = match.group("name").lower()
            references.setdefault(name, set()).add(int(match.group("line")))
    return {
        name: sorted(numbers)
        for name, numbers in references.items()
    }


def _score_file(
    file_info: Dict[str, str],
    content: str,
    goal_terms: Sequence[str],
    identifiers: Sequence[str],
    phrases: Sequence[str],
    explicit_names: Sequence[str],
    source_decision_request: bool,
    documentation_focused: bool,
) -> Dict[str, object]:
    name = str(file_info.get("name", ""))
    path = str(file_info.get("path", ""))
    kind = _artifact_kind(file_info)

    name_tokens = set(_split_identifier(name))
    path_tokens = set(_split_identifier(path))
    content_lower = content.lower()
    normalized_content = " ".join(_split_identifier(content))
    content_lines = content.splitlines()

    match_lines, matched_terms, occurrence_count = _line_matches(
        content_lines,
        goal_terms,
        identifiers,
    )
    if kind == "runtime_evidence":
        coverage_tags, coverage_lines = _runtime_coverage_hits(content_lines)
    else:
        coverage_tags, coverage_lines = _coverage_hits(content_lines)
    focus_lines = sorted(
        set(
            line
            for lines_for_tag in coverage_lines.values()
            for line in lines_for_tag
        )
    )
    if not focus_lines:
        focus_lines = match_lines

    score = 0
    reasons: List[str] = []

    explicit = name.lower() in {item.lower() for item in explicit_names}
    if explicit:
        if kind == "runtime_evidence":
            score += 140
            reasons.append("explicit_runtime_evidence_reference")
        elif kind == "documentation" and source_decision_request:
            score += 8
            reasons.append("explicit_documentation_reference")
        else:
            score += 80
            reasons.append("explicit_file_reference")

    filename_overlap = sorted(set(goal_terms).intersection(name_tokens))
    if filename_overlap:
        score += 14 * len(filename_overlap)
        reasons.append("filename_terms:" + ",".join(filename_overlap[:6]))

    path_overlap = sorted(set(goal_terms).intersection(path_tokens))
    if path_overlap:
        score += 4 * len(path_overlap)
        reasons.append("path_terms:" + ",".join(path_overlap[:6]))

    if matched_terms:
        score += 5 * min(len(matched_terms), 8)
        score += min(occurrence_count, 18)
        reasons.append("content_terms:" + ",".join(matched_terms[:8]))

    phrase_hits = []
    for phrase in phrases:
        if phrase in normalized_content:
            phrase_hits.append(phrase)
    if phrase_hits:
        score += 10 * min(len(phrase_hits), 4)
        reasons.append("content_phrases:" + ",".join(phrase_hits[:4]))

    identifier_hits = [
        identifier for identifier in identifiers if identifier in content_lower
    ]
    if identifier_hits:
        score += 18 * min(len(identifier_hits), 4)
        reasons.append("identifiers:" + ",".join(identifier_hits[:4]))

    if coverage_tags:
        score += 24 * len(coverage_tags)
        reasons.append("coverage:" + ",".join(coverage_tags))

    if source_decision_request:
        if kind in {"source", "resource_or_configuration"}:
            score += 16
            reasons.append("implementation_artifact")
        elif kind == "runtime_evidence":
            score += 24
            reasons.append("captured_runtime_evidence")
        elif not explicit:
            score -= 28
            reasons.append("documentation_penalty")
    elif documentation_focused and kind == "documentation":
        score += 20
        reasons.append("documentation_task")

    if kind not in {"documentation", "runtime_evidence"} and not matched_terms and not explicit:
        score -= 10

    return {
        **file_info,
        "artifact_kind": kind,
        "relevance_score": score,
        "matched_terms": matched_terms,
        "match_lines": match_lines,
        "focus_lines": focus_lines,
        "coverage_tags": coverage_tags,
        "coverage_lines": coverage_lines,
        "match_reasons": reasons,
        "explicit_reference": explicit,
        "content_line_count": len(content_lines),
    }


def _select_ranked_files(
    ranked: Sequence[Dict[str, object]],
    source_decision_request: bool,
    required_coverage: Sequence[str],
) -> List[Dict[str, object]]:
    if not source_decision_request:
        return list(ranked[:MAX_FILES])

    implementation = [
        item
        for item in ranked
        if item.get("artifact_kind") != "documentation"
        and int(item.get("relevance_score", 0)) >= MIN_SUPPORTING_RELEVANCE_SCORE
    ]
    implementation.sort(
        key=lambda item: (
            0 if item.get("artifact_kind") == "runtime_evidence" and item.get("explicit_reference") else 1,
            -int(item.get("relevance_score", 0)),
            str(item.get("path", "")).lower(),
        )
    )
    documentation = [
        item
        for item in ranked
        if item.get("artifact_kind") == "documentation"
        and int(item.get("relevance_score", 0)) > 0
    ]

    selected: List[Dict[str, object]] = []
    remaining = list(implementation)
    uncovered: Set[str] = set(required_coverage)

    # Greedy set-cover: choose implementation files that add the most missing
    # architecture surfaces before filling by generic relevance.
    while uncovered and remaining and len(selected) < MAX_FILES - MAX_DOCUMENTATION_FILES:
        best = max(
            remaining,
            key=lambda item: (
                len(uncovered.intersection(set(item.get("coverage_tags", [])))),
                int(item.get("relevance_score", 0)),
                -len(str(item.get("path", ""))),
            ),
        )
        new_tags = uncovered.intersection(set(best.get("coverage_tags", [])))
        if not new_tags:
            break
        selected.append(best)
        remaining.remove(best)
        uncovered.difference_update(new_tags)

    for item in implementation:
        if len(selected) >= MAX_FILES - MAX_DOCUMENTATION_FILES:
            break
        if item not in selected:
            selected.append(item)

    if len(selected) < MAX_FILES and documentation:
        selected.extend(documentation[:MAX_DOCUMENTATION_FILES])
    return selected[:MAX_FILES]


def investigate_request(project_path: str, user_request: str) -> Dict[str, object]:
    """Collect coverage-ranked evidence for an engineering decision."""

    print("\n========== Evidence Collection ==========\n")

    scanned_files = scan_project(project_path)
    named_external_paths = _named_evidence_paths(user_request)
    external_results = _explicit_evidence_results(user_request)
    runtime_role_map = _runtime_evidence_roles(user_request)
    external_roles = {
        os.path.normcase(os.path.abspath(result.path)):
        _runtime_evidence_role_for(
            runtime_role_map,
            result.path,
            user_request,
        )
        for result in external_results
    }
    readable_external_paths = [
        result.path
        for result in external_results
        if _runtime_result_is_readable(
            result,
            external_roles[
                os.path.normcase(os.path.abspath(result.path))
            ],
        )
    ]
    external_files = [
        {
            "name": os.path.basename(result.path),
            "path": result.path,
            "extension": os.path.splitext(result.path)[1].lower(),
            "external_evidence": True,
            "content_override": result.content,
            "original_line_start": result.original_line_start,
            "original_total_lines": result.original_total_lines,
            "runtime_evidence_status": result.status,
            "runtime_evidence_role": external_roles[
                os.path.normcase(os.path.abspath(result.path))
            ],
            "runtime_exception_types": list(result.exception_types),
            "runtime_failed_symbols": list(result.failed_symbols),
        }
        for result in external_results
        if result.selected
    ]
    explicit_names = _explicit_filenames(user_request)
    goal_terms = _meaningful_terms(user_request)
    identifiers = _identifier_terms(user_request)
    phrases = _phrases(goal_terms)
    source_decision_request = _is_source_decision_request(user_request)
    documentation_focused = _is_documentation_focused(user_request)
    required_coverage = _required_coverage_tags(user_request)

    runtime_source_refs: Dict[str, List[int]] = {}
    if _is_runtime_crash_request(user_request):
        for external_info in external_files:
            external_content = str(external_info.get("content_override", ""))
            if not external_content:
                continue
            for name, numbers in _runtime_source_references(
                external_content.splitlines()
            ).items():
                runtime_source_refs[name] = sorted(
                    set(runtime_source_refs.get(name, []))
                    | set(numbers)
                )

    ranked: List[Dict[str, object]] = []
    unreadable: List[str] = []

    for file_info in external_files + scanned_files:
        override = file_info.get("content_override")
        content = str(override) if override is not None else read_file(
            str(file_info.get("path", ""))
        )
        if content is None:
            unreadable.append(str(file_info.get("path", "")))
            continue

        candidate = _score_file(
            file_info,
            content,
            goal_terms,
            identifiers,
            phrases,
            explicit_names,
            source_decision_request,
            documentation_focused,
        )

        if candidate.get("artifact_kind") in {"source", "resource_or_configuration"}:
            source_name = str(candidate.get("name", "")).lower()
            referenced_lines = [
                number
                for number in runtime_source_refs.get(source_name, [])
                if 1 <= number <= int(candidate.get("content_line_count", 0) or 0)
            ]
            if referenced_lines:
                coverage_tags = list(candidate.get("coverage_tags", []))
                if "runtime_source_frame" not in coverage_tags:
                    coverage_tags.append("runtime_source_frame")
                coverage_lines = dict(candidate.get("coverage_lines", {}))
                coverage_lines["runtime_source_frame"] = referenced_lines
                candidate["coverage_tags"] = coverage_tags
                candidate["coverage_lines"] = coverage_lines
                candidate["focus_lines"] = sorted(
                    set(candidate.get("focus_lines", []))
                    | set(referenced_lines)
                )
                candidate["runtime_source_frame_lines"] = referenced_lines
                candidate["relevance_score"] = int(
                    candidate.get("relevance_score", 0)
                ) + 72
                reasons = list(candidate.get("match_reasons", []))
                reasons.append(
                    "runtime_stack_frame_lines:"
                    + ",".join(str(number) for number in referenced_lines[:8])
                )
                candidate["match_reasons"] = reasons

        if int(candidate.get("relevance_score", 0)) > 0:
            ranked.append(candidate)

    ranked.sort(
        key=lambda item: (
            -len(set(item.get("coverage_tags", [])).intersection(required_coverage)),
            -int(item.get("relevance_score", 0)),
            1 if item.get("artifact_kind") == "documentation" else 0,
            str(item.get("path", "")).lower(),
        )
    )

    files = _select_ranked_files(
        ranked,
        source_decision_request,
        required_coverage,
    )

    adequacy_errors: List[str] = []
    implementation_files = [
        item
        for item in files
        if item.get("artifact_kind") in {"source", "resource_or_configuration"}
    ]
    runtime_files = [
        item for item in files if item.get("artifact_kind") == "runtime_evidence"
    ]
    if source_decision_request:
        if not implementation_files:
            adequacy_errors.append(
                "The request requires an implementation decision, but no readable "
                "source or configuration evidence was selected."
            )
        else:
            strongest = max(
                int(item.get("relevance_score", 0))
                for item in implementation_files
            )
            strongest_terms = max(
                len(item.get("matched_terms", []))
                for item in implementation_files
            )
            explicit_source = any(
                bool(item.get("explicit_reference"))
                for item in implementation_files
            )
            if (
                strongest < MIN_SOURCE_RELEVANCE_SCORE
                or (strongest_terms < 2 and not explicit_source)
            ):
                adequacy_errors.append(
                    "Selected implementation evidence is too weak for DECIDE; "
                    "investigation must expand or the owner must name a source artifact."
                )

    selected_coverage = sorted(
        {
            tag
            for item in files
            if item.get("artifact_kind") != "documentation"
            for tag in item.get("coverage_tags", [])
        }
    )
    if _is_runtime_crash_request(user_request):
        crash_role_seen = False
        crash_block_selected = False
        for result in external_results:
            role = external_roles[
                os.path.normcase(os.path.abspath(result.path))
            ]

            if role == RUNTIME_EVIDENCE_ROLE_CONFLICT:
                adequacy_errors.append(
                    "Named runtime evidence has conflicting semantic roles: "
                    f"{result.path}."
                )
                continue

            if result.status in _RUNTIME_UNREADABLE_STATUSES:
                adequacy_errors.append(
                    "Named runtime evidence is missing or unreadable: "
                    f"{result.path} | role={role} | "
                    f"status={result.status} | "
                    f"reason={result.reason or 'unspecified'}."
                )
                continue

            if role == RUNTIME_EVIDENCE_ROLE_CRASH:
                crash_role_seen = True
                if result.status == "selected_crash_block":
                    crash_block_selected = True
                else:
                    adequacy_errors.append(
                        "Required crash evidence contains no relevant fatal block: "
                        f"{result.path} | role={role} | "
                        f"status={result.status} | "
                        f"reason={result.reason or 'unspecified'}."
                    )
                continue

            if role == RUNTIME_EVIDENCE_ROLE_CLEAN:
                if result.status == "selected_crash_block":
                    adequacy_errors.append(
                        "Preserved successful-run Logcat contains a relevant "
                        "fatal block and cannot prove a clean verification run: "
                        f"{result.path} | role={role} | "
                        f"status={result.status}."
                    )
                elif result.status not in {
                    "selected_supporting",
                    "no_fatal_block_found",
                }:
                    adequacy_errors.append(
                        "Preserved successful-run Logcat has an unsupported "
                        "verification status: "
                        f"{result.path} | role={role} | "
                        f"status={result.status}."
                    )

        if not crash_role_seen:
            adequacy_errors.append(
                "Runtime-crash investigation requires explicitly named crash "
                "evidence, but no crash-role artifact was named."
            )
        elif not crash_block_selected and not any(
            "Required crash evidence contains no relevant fatal block" in error
            for error in adequacy_errors
        ):
            adequacy_errors.append(
                "Runtime-crash investigation requires a selected fatal block "
                "from the named crash evidence."
            )

    missing_coverage = [
        tag for tag in required_coverage if tag not in selected_coverage
    ]
    if missing_coverage:
        adequacy_errors.append(
            "Selected files do not cover required architecture surfaces: "
            + ", ".join(DISPLAY_COVERAGE.get(tag, tag) for tag in missing_coverage)
            + "."
        )

    if files:
        print(f"Found {len(files)} ranked evidence file(s):\n")
        for file_info in files:
            score = file_info.get("relevance_score", 0)
            kind = file_info.get("artifact_kind", "unknown")
            print(f"{file_info['name']}  [score={score}, kind={kind}]")
            print(file_info["path"])
            reasons = file_info.get("match_reasons", [])
            if reasons:
                print("  " + " | ".join(str(reason) for reason in reasons))
            print()
    else:
        print("No matching files found.")

    if external_results:
        print("Named runtime evidence status:")
        for result in external_results:
            role = external_roles[
                os.path.normcase(os.path.abspath(result.path))
            ]
            details = f"role={role}, status={result.status}"
            if result.file_size:
                details += f", bytes={result.file_size}"
            if result.original_line_start > 1:
                details += f", extracted_start_line={result.original_line_start}"
            if result.reason:
                details += f", reason={result.reason}"
            print(f"- {result.path} | {details}")
        print()

    if required_coverage:
        print("Required architecture coverage:")
        for tag in required_coverage:
            status = "FOUND" if tag in selected_coverage else "MISSING"
            print(f"- [{status}] {DISPLAY_COVERAGE.get(tag, tag)}")
        print()

    if adequacy_errors:
        print("Evidence adequacy gate: BLOCKED")
        for error in adequacy_errors:
            print(f"- {error}")
    else:
        print("Evidence adequacy gate: READY")

    print("\nReading selected evidence...\n")
    context = build_file_context(files)

    # Do not duplicate the complete owner goal inside the model prompt. The
    # goal is supplied separately by the collaboration layer.
    summary = [
        f"Relevant Files Found: {len(files)}",
        f"Evidence Adequate: {not adequacy_errors}",
    ]

    if files:
        summary.append("Ranked Evidence Files:")
        summary.extend(
            (
                f"- {file_info['name']} | score="
                f"{file_info.get('relevance_score', 0)} | "
                f"kind={file_info.get('artifact_kind', 'unknown')} | "
                f"coverage={','.join(file_info.get('coverage_tags', [])) or 'none'}"
            )
            for file_info in files
        )
    else:
        summary.append("No evidence files were located.")

    if required_coverage:
        summary.append("Required Architecture Coverage:")
        summary.extend(
            f"- {tag}: {'FOUND' if tag in selected_coverage else 'MISSING'}"
            for tag in required_coverage
        )

    if adequacy_errors:
        summary.append("Evidence Adequacy Errors:")
        summary.extend(f"- {error}" for error in adequacy_errors)

    return {
        "goal": user_request,
        "files": files,
        "summary": "\n".join(summary),
        "context": context,
        "adequate": not adequacy_errors,
        "adequacy_errors": adequacy_errors,
        "required_coverage": required_coverage,
        "covered_coverage": selected_coverage,
        "query_terms": goal_terms,
        "identifier_terms": identifiers,
        "scanned_file_count": len(scanned_files),
        "unreadable_file_count": len(unreadable) + len([
            result
            for result in external_results
            if not _runtime_result_is_readable(
                result,
                external_roles[
                    os.path.normcase(os.path.abspath(result.path))
                ],
            )
        ]),
        "external_evidence_paths": readable_external_paths,
        "external_evidence_statuses": [
            {
                **status,
                "role": external_roles[
                    os.path.normcase(os.path.abspath(str(status["path"])))
                ],
            }
            for status in summarize_statuses(external_results)
        ],
    }
