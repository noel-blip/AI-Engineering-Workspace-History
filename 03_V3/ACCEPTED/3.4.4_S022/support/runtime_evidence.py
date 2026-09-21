from __future__ import annotations

import os
import re
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Set, Tuple

RUNTIME_EVIDENCE_EXTENSIONS = {".txt", ".log", ".json", ".trace", ".out"}
NON_STREAMING_LIMIT = 8 * 1024 * 1024
PRE_CONTEXT_LINES = 12
POST_MARKER_LINES = 180
MAX_CANDIDATES = 32

_EXCEPTION_RE = re.compile(
    r"\b(?P<type>(?:java|kotlin|androidx|kotlinx)\.[A-Za-z0-9_.$]*(?:Exception|Error))\b"
)
_STACK_RE = re.compile(r"\bat\s+[A-Za-z0-9_.$]+\([^)]*\)")
_SOURCE_RE = re.compile(
    r"\((?P<name>[A-Za-z0-9_.$-]+\.(?:kt|java)):(?P<line>[1-9][0-9]*)\)",
    re.IGNORECASE,
)
_FAILED_SYMBOL_RE = re.compile(
    r"(?:virtual method|method)\s+'[^']*?\b(?P<class>[A-Za-z0-9_.$]+)\.(?P<method>[A-Za-z0-9_$<>]+)\(\)'",
    re.IGNORECASE,
)
_LOGCAT_PREFIX_RE = re.compile(
    r"^(?P<date>\d{2}-\d{2})\s+(?P<time>\d{2}:\d{2}:\d{2}\.\d+)\s+"
    r"(?P<pid>\d+)\s+(?P<tid>\d+)\s+[A-Z]\s+(?P<tag>[^:]+):\s?(?P<message>.*)$"
)


def _is_standard_fatal(line: str) -> bool:
    lower = line.lower()
    return "fatal exception" in lower or (
        "androidruntime:" in lower
        and ("uncaught exception" in lower or "process:" in lower)
    )


def _is_custom_fatal(line: str) -> bool:
    lower = line.lower()
    return (
        "composeinternal:" in lower
        and "error was captured in composition" in lower
    ) or (
        "crashhandler:" in lower and "app crashed" in lower
    )


def _is_fatal_marker(line: str) -> bool:
    return _is_standard_fatal(line) or _is_custom_fatal(line)


def _is_exception(line: str) -> bool:
    return bool(_EXCEPTION_RE.search(line))


def _is_stack(line: str) -> bool:
    lower = line.lower()
    return "caused by:" in lower or bool(_STACK_RE.search(line))


def _parse_pid(line: str) -> Optional[int]:
    match = _LOGCAT_PREFIX_RE.match(line)
    if not match:
        return None
    try:
        return int(match.group("pid"))
    except (TypeError, ValueError):
        return None


@dataclass
class _Candidate:
    start_line: int
    lines: List[str]
    marker_line: int
    marker_pid: Optional[int]
    remaining: int = POST_MARKER_LINES

    def append(self, line: str) -> None:
        self.lines.append(line)
        self.remaining -= 1


@dataclass
class RuntimeEvidenceResult:
    path: str
    status: str
    reason: str = ""
    content: str = ""
    original_line_start: int = 1
    original_total_lines: int = 0
    file_size: int = 0
    coverage_tags: List[str] = field(default_factory=list)
    coverage_lines: Dict[str, List[int]] = field(default_factory=dict)
    source_references: Dict[str, List[int]] = field(default_factory=dict)
    exception_types: List[str] = field(default_factory=list)
    failed_symbols: List[str] = field(default_factory=list)

    @property
    def selected(self) -> bool:
        return self.status in {"selected_crash_block", "selected_supporting"}


def _analyze_block(lines: Sequence[str]) -> Dict[str, object]:
    fatal: List[int] = []
    stack: List[int] = []
    exception_types: Set[str] = set()
    failed_symbols: Set[str] = set()
    source_refs: Dict[str, Set[int]] = {}
    has_compose = False
    has_crash_handler = False

    for number, line in enumerate(lines, start=1):
        lower = line.lower()
        if _is_fatal_marker(line):
            fatal.append(number)
        has_compose = has_compose or (
            "composeinternal:" in lower
            and "error was captured in composition" in lower
        )
        has_crash_handler = has_crash_handler or (
            "crashhandler:" in lower and "app crashed" in lower
        )
        exception_match = _EXCEPTION_RE.search(line)
        if exception_match:
            exception_types.add(exception_match.group("type"))
            if number not in stack:
                stack.append(number)
        if _is_stack(line):
            stack.append(number)
        for match in _SOURCE_RE.finditer(line):
            source_refs.setdefault(match.group("name").lower(), set()).add(
                int(match.group("line"))
            )
        symbol_match = _FAILED_SYMBOL_RE.search(line)
        if symbol_match:
            failed_symbols.add(
                f"{symbol_match.group('class')}.{symbol_match.group('method')}"
            )

    fatal = sorted(set(fatal))
    stack = sorted(set(stack))
    coverage: Dict[str, List[int]] = {}
    if fatal and exception_types:
        coverage["runtime_fatal_exception"] = sorted(
            set(fatal + [
                index
                for index, line in enumerate(lines, start=1)
                if _is_exception(line)
            ])
        )
    if coverage.get("runtime_fatal_exception") and stack and source_refs:
        coverage["runtime_stack_trace"] = stack

    score = 0
    score += 90 if coverage.get("runtime_fatal_exception") else 0
    score += 90 if coverage.get("runtime_stack_trace") else 0
    score += 80 if source_refs else 0
    score += 30 if has_compose and has_crash_handler else 0
    score += min(sum(len(values) for values in source_refs.values()), 6) * 4

    return {
        "coverage": coverage,
        "source_references": {
            name: sorted(values) for name, values in source_refs.items()
        },
        "exception_types": sorted(exception_types),
        "failed_symbols": sorted(failed_symbols),
        "score": score,
    }



def _trim_candidate(candidate: _Candidate) -> _Candidate:
    """Trim a fixed capture to the contiguous fatal block for one process."""

    lines = list(candidate.lines)
    marker_offset = max(0, candidate.marker_line - candidate.start_line)
    marker_pid = candidate.marker_pid
    last_relevant = marker_offset
    gap = 0
    saw_stack = False

    for index in range(marker_offset, len(lines)):
        line = lines[index]
        lower = line.lower()
        pid = _parse_pid(line)
        same_process = marker_pid is None or pid is None or pid == marker_pid
        relevant = same_process and (
            _is_fatal_marker(line)
            or _is_exception(line)
            or _is_stack(line)
            or "suppressed:" in lower
            or "process is going to kill itself" in lower
        )
        if relevant:
            last_relevant = index
            gap = 0
            saw_stack = saw_stack or _is_stack(line)
            continue
        gap += 1
        if saw_stack and gap > 5:
            break

    # Preserve the pre-marker context and the complete relevant block only.
    return _Candidate(
        start_line=candidate.start_line,
        lines=lines[: last_relevant + 1],
        marker_line=candidate.marker_line,
        marker_pid=candidate.marker_pid,
        remaining=0,
    )

def _extract_best_crash_block(path: str, request_text: str = "") -> Tuple[Optional[_Candidate], int, Dict[str, object]]:
    before: deque[Tuple[int, str]] = deque(maxlen=PRE_CONTEXT_LINES)
    active: List[_Candidate] = []
    finished: List[_Candidate] = []
    total_lines = 0

    with open(path, "r", encoding="utf-8", errors="replace", newline="") as handle:
        for total_lines, raw in enumerate(handle, start=1):
            line = raw.rstrip("\r\n")

            for candidate in list(active):
                candidate.append(line)
                if candidate.remaining <= 0:
                    active.remove(candidate)
                    finished.append(candidate)

            if _is_fatal_marker(line):
                marker_pid = _parse_pid(line)
                duplicate = any(
                    candidate.marker_pid == marker_pid
                    and total_lines - candidate.marker_line < 120
                    for candidate in active
                )
                if not duplicate and len(active) + len(finished) < MAX_CANDIDATES:
                    context = list(before)
                    start_line = context[0][0] if context else total_lines
                    candidate = _Candidate(
                        start_line=start_line,
                        lines=[entry[1] for entry in context] + [line],
                        marker_line=total_lines,
                        marker_pid=marker_pid,
                    )
                    active.append(candidate)

            before.append((total_lines, line))

    finished.extend(active)
    if not finished:
        return None, total_lines, {}

    request_lower = (request_text or "").lower()
    ranked: List[Tuple[int, _Candidate, Dict[str, object]]] = []
    for candidate in finished:
        candidate = _trim_candidate(candidate)
        analysis = _analyze_block(candidate.lines)
        score = int(analysis.get("score", 0))
        block_lower = "\n".join(candidate.lines).lower()
        for marker in (
            "iad1tya.echo.music",
            "mainactivity",
            "collector mode",
            "screens.getroute",
        ):
            if marker in request_lower and marker in block_lower:
                score += 18
            elif marker in block_lower:
                score += 6
        ranked.append((score, candidate, analysis))

    ranked.sort(key=lambda item: (item[0], item[1].marker_line), reverse=True)
    score, candidate, analysis = ranked[0]
    if not analysis.get("coverage", {}).get("runtime_fatal_exception"):
        return None, total_lines, analysis
    if not analysis.get("coverage", {}).get("runtime_stack_trace"):
        return None, total_lines, analysis
    return candidate, total_lines, analysis


def _read_supporting_file(path: str) -> Tuple[str, int]:
    lines: List[str] = []
    total = 0
    with open(path, "r", encoding="utf-8", errors="replace", newline="") as handle:
        for total, raw in enumerate(handle, start=1):
            if len(lines) < 4000:
                lines.append(raw.rstrip("\r\n"))
    return "\n".join(lines), total


def load_runtime_evidence(path: str, request_text: str = "") -> RuntimeEvidenceResult:
    absolute = os.path.abspath(path)
    extension = Path(absolute).suffix.lower()
    result = RuntimeEvidenceResult(path=absolute, status="missing")

    if extension not in RUNTIME_EVIDENCE_EXTENSIONS:
        result.status = "unsupported_extension"
        result.reason = f"unsupported extension: {extension or '[none]'}"
        return result
    if not os.path.exists(absolute):
        result.status = "missing"
        result.reason = "path does not exist"
        return result
    if not os.path.isfile(absolute):
        result.status = "not_a_file"
        result.reason = "path is not a regular file"
        return result
    try:
        result.file_size = os.path.getsize(absolute)
    except PermissionError:
        result.status = "permission_denied"
        result.reason = "permission denied while reading file metadata"
        return result
    except OSError as exc:
        result.status = "metadata_failed"
        result.reason = str(exc)
        return result

    try:
        candidate, total_lines, analysis = _extract_best_crash_block(
            absolute, request_text
        )
        result.original_total_lines = total_lines
        if candidate is not None:
            result.status = "selected_crash_block"
            result.content = "\n".join(candidate.lines)
            result.original_line_start = candidate.start_line
            result.coverage_lines = {
                str(tag): [int(value) for value in values]
                for tag, values in dict(analysis.get("coverage", {})).items()
            }
            result.coverage_tags = sorted(result.coverage_lines)
            result.source_references = {
                str(name): [int(value) for value in values]
                for name, values in dict(
                    analysis.get("source_references", {})
                ).items()
            }
            result.exception_types = [
                str(value) for value in analysis.get("exception_types", [])
            ]
            result.failed_symbols = [
                str(value) for value in analysis.get("failed_symbols", [])
            ]
            return result

        # Small non-crash files such as package/window/device reports remain
        # useful supporting evidence. Large crash-like logs without a valid
        # fatal block are not copied into memory.
        if result.file_size <= NON_STREAMING_LIMIT:
            content, total_lines = _read_supporting_file(absolute)
            result.status = "selected_supporting"
            result.content = content
            result.original_total_lines = total_lines
            result.original_line_start = 1
            result.reason = "readable runtime support file; no fatal block found"
            return result

        result.status = "no_fatal_block_found"
        result.reason = (
            "large runtime file was streamed completely but no bounded fatal "
            "exception with a relevant stack/source frame was found"
        )
        return result
    except PermissionError:
        result.status = "permission_denied"
        result.reason = "permission denied while reading file"
        return result
    except UnicodeError as exc:
        result.status = "decode_failed"
        result.reason = str(exc)
        return result
    except OSError as exc:
        result.status = "read_failed"
        result.reason = str(exc)
        return result


def summarize_statuses(results: Iterable[RuntimeEvidenceResult]) -> List[Dict[str, object]]:
    return [
        {
            "path": item.path,
            "status": item.status,
            "reason": item.reason,
            "file_size": item.file_size,
            "original_line_start": item.original_line_start,
            "original_total_lines": item.original_total_lines,
            "coverage_tags": list(item.coverage_tags),
            "exception_types": list(item.exception_types),
            "failed_symbols": list(item.failed_symbols),
        }
        for item in results
    ]
