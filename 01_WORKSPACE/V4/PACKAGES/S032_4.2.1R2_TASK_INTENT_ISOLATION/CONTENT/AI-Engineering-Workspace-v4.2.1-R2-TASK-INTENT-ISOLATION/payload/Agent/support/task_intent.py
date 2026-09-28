from __future__ import annotations

import re
from typing import Iterable, List, Optional


COLLECTOR_NAVIGATION_COVERAGE = (
    "preference_declaration",
    "preference_write_path",
    "preference_observation_path",
    "navigation_graph",
    "live_destination_transition",
    "online_home_reachability",
)

RUNTIME_CRASH_COVERAGE = (
    "runtime_fatal_exception",
    "runtime_stack_trace",
    "runtime_source_frame",
)

_SEPARATOR_RE = re.compile(r"^[=\-_\s]{6,}$")
_HEADING_PREFIX_RE = re.compile(r"^#{1,6}\s+")
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")

_EXCLUDED_HEADING_MARKERS = (
    "closed milestone",
    "project",
    "execute",
    "build & verify",
    "build and verify",
    "evaluate",
    "learn",
    "rollback",
    "goal_achieved",
    "goal achieved",
    "success condition",
    "final outcome",
)

_INCLUDED_HEADING_MARKERS = (
    "goal",
    "unresolved",
    "understand",
    "decide",
    "investigation",
    "problem",
    "defect",
    "feature",
    "evidence",
)

_NEGATED_CRASH_PATTERNS = (
    re.compile(
        r"\bdo\s+not\b.{0,100}\b(?:crash|fatal exception|logcat)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\bmust\s+not\b.{0,100}\b(?:crash|fatal exception|logcat)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\bno\s+(?:app\s+|runtime\s+)?crash\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\bwithout\b.{0,60}\bcrash(?:ing)?\b",
        re.IGNORECASE,
    ),
    re.compile(r"\bremain(?:s)?\s+functional\b", re.IGNORECASE),
    re.compile(
        r"\bfail\s+immediately\s+on\b.{0,80}\bfatal exception\b",
        re.IGNORECASE,
    ),
)

_CRASH_SIGNAL_RE = re.compile(
    r"\b(?:runtime crash|app crash|fatal exception|crash(?:es|ed|ing)?)\b",
    re.IGNORECASE,
)
_RUNTIME_EVIDENCE_SIGNAL_RE = re.compile(
    r"\b(?:runtime crash|fatal exception|uncaught exception|logcat|"
    r"stack trace|stacktrace)\b",
    re.IGNORECASE,
)
_CRASH_ACTION_RE = re.compile(
    r"\b(?:fix|resolve|investigate|debug|diagnose|repair|reproduce|"
    r"eliminate|prevent|parse|inspect|prove|root cause)\b",
    re.IGNORECASE,
)
_DIRECT_FAILURE_RE = re.compile(
    r"\b(?:app|echo music|collector mode|application)\b.{0,80}"
    r"\bcrash(?:es|ed|ing)?\b",
    re.IGNORECASE,
)

_NEGATED_NAVIGATION_PATTERNS = (
    re.compile(
        r"\bdo\s+not\b.{0,120}"
        r"\b(?:collector mode|navigation|destination|online home)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\bmust\s+not\b.{0,120}"
        r"\b(?:collector mode|navigation|destination|online home)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\bpreserve\b.{0,120}"
        r"\b(?:collector mode|navigation|destination|online home)\b",
        re.IGNORECASE,
    ),
    re.compile(r"\bremain(?:s)?\s+functional\b", re.IGNORECASE),
)

_COLLECTOR_RE = re.compile(
    r"\b(?:collector mode|collectormodekey)\b",
    re.IGNORECASE,
)
_NAVIGATION_RE = re.compile(
    r"\b(?:navigation|destination|online home|live[- ]disable|"
    r"disabled while|start destination|nav graph|redirect|route|"
    r"recomposition)\b",
    re.IGNORECASE,
)
_NAVIGATION_ACTION_RE = re.compile(
    r"\b(?:fix|resolve|investigate|debug|diagnose|implement|change|modify|"
    r"transition|redirect|inspect|prove|crash(?:es|ed|ing)?)\b",
    re.IGNORECASE,
)


def _heading_text(line: str) -> Optional[str]:
    stripped = line.strip()
    if not stripped or _SEPARATOR_RE.match(stripped):
        return None

    candidate = _HEADING_PREFIX_RE.sub("", stripped).strip().strip(":")
    letters = [character for character in candidate if character.isalpha()]
    if not letters or len(candidate) > 140:
        return None

    normalized = candidate.casefold().replace("_", " ")
    known_heading = (
        normalized in {
            "project",
            "understand",
            "decide",
            "execute",
            "evaluate",
            "learn",
            "rollback",
            "goal achieved",
        }
        or normalized.startswith("phase ")
        or any(
            marker in normalized
            for marker in (
                *_EXCLUDED_HEADING_MARKERS,
                *_INCLUDED_HEADING_MARKERS,
            )
        )
    )

    uppercase_ratio = sum(
        character.isupper() for character in letters
    ) / len(letters)

    if stripped.startswith("#") or uppercase_ratio >= 0.80 or known_heading:
        return normalized
    return None


def _section_mode(heading: str) -> str:
    normalized = heading.casefold().replace("_", " ")
    if any(
        marker in normalized for marker in _EXCLUDED_HEADING_MARKERS
    ):
        return "exclude"
    if any(
        marker in normalized for marker in _INCLUDED_HEADING_MARKERS
    ):
        return "include"
    return "neutral"


def active_investigation_text(request: str) -> str:
    """Project a long owner prompt onto active investigation scope.

    Closed milestones, execution instructions, build/runtime verification,
    learning, rollback, and success conditions remain in the full owner goal
    passed to later phases. They are excluded only from source-ranking and
    task-intent classification so guardrails cannot become the active defect.
    """

    text = request or ""
    lines = text.splitlines()
    recognized_modes = [
        _section_mode(heading)
        for line in lines
        if (heading := _heading_text(line)) is not None
        and _section_mode(heading) != "neutral"
    ]
    if not recognized_modes:
        return text

    output: List[str] = []
    mode = "include"
    for line in lines:
        heading = _heading_text(line)
        if heading is not None:
            heading_mode = _section_mode(heading)
            if heading_mode != "neutral":
                mode = heading_mode
            if mode == "include":
                output.append(line)
            continue

        if mode == "include":
            output.append(line)

    projected = "\n".join(output).strip()
    return projected or text


def _segments(text: str) -> Iterable[str]:
    for raw_line in (text or "").splitlines():
        line = raw_line.strip()
        if not line or _SEPARATOR_RE.match(line):
            continue
        for segment in _SENTENCE_SPLIT_RE.split(line):
            segment = segment.strip()
            if segment:
                yield segment


def is_runtime_crash_goal(request: str) -> bool:
    """Return True only for a positively scoped crash investigation/fix.

    Mentioning Logcat, fatal-error fail-fast policy, a no-crash success check,
    or a closed Collector Mode milestone must not activate the Phase-7 crash
    protocol.
    """

    active_text = active_investigation_text(request)
    if not _RUNTIME_EVIDENCE_SIGNAL_RE.search(active_text):
        return False

    for segment in _segments(active_text):
        if not _CRASH_SIGNAL_RE.search(segment):
            continue
        if any(pattern.search(segment) for pattern in _NEGATED_CRASH_PATTERNS):
            continue
        if _CRASH_ACTION_RE.search(segment) or _DIRECT_FAILURE_RE.search(segment):
            return True
    return False


def requires_collector_navigation_coverage(request: str) -> bool:
    """Return True only when Collector navigation is an active target."""

    for segment in _segments(active_investigation_text(request)):
        if not _COLLECTOR_RE.search(segment):
            continue
        if not _NAVIGATION_RE.search(segment):
            continue
        if any(
            pattern.search(segment)
            for pattern in _NEGATED_NAVIGATION_PATTERNS
        ):
            continue
        lower = segment.casefold()
        if (
            _NAVIGATION_ACTION_RE.search(segment)
            or "live-disable" in lower
            or "live disable" in lower
        ):
            return True
    return False


def required_architecture_coverage(request: str) -> List[str]:
    required: List[str] = []
    if requires_collector_navigation_coverage(request):
        required.extend(COLLECTOR_NAVIGATION_COVERAGE)
    if is_runtime_crash_goal(request):
        required.extend(RUNTIME_CRASH_COVERAGE)
    return list(dict.fromkeys(required))
