import os
import re
from typing import Dict, Iterable, List, Sequence, Tuple

from support.source_finder import build_file_context, read_file, scan_project


MAX_FILES = 8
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
    r"[A-Za-z0-9_.-]+\.(?:kt|java|xml|gradle|kts|properties|json|md)",
    re.IGNORECASE,
)
CAMEL_BOUNDARY = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")
TOKEN_PATTERN = re.compile(r"[A-Za-z][A-Za-z0-9_]{2,}")
IDENTIFIER_PATTERN = re.compile(r"\b[A-Za-z_][A-Za-z0-9_]{3,}\b")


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


def _artifact_kind(file_info: Dict[str, str]) -> str:
    extension = str(file_info.get("extension", "")).lower()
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

        if line_hit and len(match_lines) < 40:
            match_lines.append(line_number)

    return match_lines, sorted(matched_terms), occurrence_count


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

    score = 0
    reasons: List[str] = []

    explicit = name.lower() in {item.lower() for item in explicit_names}
    if explicit:
        if kind == "documentation" and source_decision_request:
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

    if source_decision_request:
        if kind != "documentation":
            score += 16
            reasons.append("implementation_artifact")
        elif not explicit:
            score -= 28
            reasons.append("documentation_penalty")
    elif documentation_focused and kind == "documentation":
        score += 20
        reasons.append("documentation_task")

    # Generic generated/resource files are weak unless the request actually
    # matches their name or content.
    if kind != "documentation" and not matched_terms and not explicit:
        score -= 10

    return {
        **file_info,
        "artifact_kind": kind,
        "relevance_score": score,
        "matched_terms": matched_terms,
        "match_lines": match_lines,
        "match_reasons": reasons,
        "explicit_reference": explicit,
        "content_line_count": len(content_lines),
    }


def _select_ranked_files(
    ranked: Sequence[Dict[str, object]],
    source_decision_request: bool,
) -> List[Dict[str, object]]:
    if not source_decision_request:
        return list(ranked[:MAX_FILES])

    implementation = [
        item
        for item in ranked
        if item.get("artifact_kind") != "documentation"
        and int(item.get("relevance_score", 0)) >= MIN_SUPPORTING_RELEVANCE_SCORE
    ]
    documentation = [
        item
        for item in ranked
        if item.get("artifact_kind") == "documentation"
        and int(item.get("relevance_score", 0)) > 0
    ]

    selected = implementation[: MAX_FILES - MAX_DOCUMENTATION_FILES]
    if len(selected) < MAX_FILES and documentation:
        selected.extend(documentation[:MAX_DOCUMENTATION_FILES])
    return selected[:MAX_FILES]


def investigate_request(project_path: str, user_request: str) -> Dict[str, object]:
    """Collect hybrid filename/content-ranked evidence for an engineering decision."""

    print("\n========== Evidence Collection ==========\n")

    scanned_files = scan_project(project_path)
    explicit_names = _explicit_filenames(user_request)
    goal_terms = _meaningful_terms(user_request)
    identifiers = _identifier_terms(user_request)
    phrases = _phrases(goal_terms)
    source_decision_request = _is_source_decision_request(user_request)
    documentation_focused = _is_documentation_focused(user_request)

    ranked: List[Dict[str, object]] = []
    unreadable: List[str] = []

    for file_info in scanned_files:
        content = read_file(str(file_info.get("path", "")))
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
        if int(candidate.get("relevance_score", 0)) > 0:
            ranked.append(candidate)

    ranked.sort(
        key=lambda item: (
            -int(item.get("relevance_score", 0)),
            1 if item.get("artifact_kind") == "documentation" else 0,
            str(item.get("path", "")).lower(),
        )
    )

    files = _select_ranked_files(ranked, source_decision_request)

    adequacy_errors: List[str] = []
    implementation_files = [
        item for item in files if item.get("artifact_kind") != "documentation"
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

    if adequacy_errors:
        print("Evidence adequacy gate: BLOCKED")
        for error in adequacy_errors:
            print(f"- {error}")
    else:
        print("Evidence adequacy gate: READY")

    print("\nReading selected evidence...\n")
    context = build_file_context(files)

    summary = [
        f"Investigation Goal: {user_request}",
        f"Relevant Files Found: {len(files)}",
        f"Evidence Adequate: {not adequacy_errors}",
    ]

    if files:
        summary.append("Ranked Evidence Files:")
        summary.extend(
            (
                f"- {file_info['name']} | score="
                f"{file_info.get('relevance_score', 0)} | "
                f"kind={file_info.get('artifact_kind', 'unknown')}"
            )
            for file_info in files
        )
    else:
        summary.append("No evidence files were located.")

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
        "query_terms": goal_terms,
        "identifier_terms": identifiers,
        "scanned_file_count": len(scanned_files),
        "unreadable_file_count": len(unreadable),
    }
