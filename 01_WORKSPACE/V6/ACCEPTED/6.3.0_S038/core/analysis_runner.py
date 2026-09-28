from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
from typing import Any, Dict, Iterable, List, Sequence
import zipfile

from support.workspace_paths import LOGS_ROOT, WORKSPACE_ROOT


ANALYSIS_SCHEMA_VERSION = "1.1"
MAX_INVENTORY_FILES = 10000
MAX_SELECTION_CANDIDATES = 180
MAX_SELECTION_PROMPT_BYTES = 96 * 1024
MAX_SELECTED_FILES = 32
MAX_SELECTED_BYTES = 1024 * 1024
MAX_FILE_BYTES = 512 * 1024
MAX_CONTENT_SCAN_BYTES = 256 * 1024
MAX_EVIDENCE_CHUNK_BYTES = 24 * 1024
MAX_EVIDENCE_CHUNKS = 48
MAX_FACTS_PER_CHUNK = 3
MAX_FACT_CLAIM_CHARACTERS = 90
MAX_EXCERPT_CHARACTERS = 200
MAX_REFERENCED_SYMBOLS_PER_CHUNK = 8
MAX_REFERENCED_SYMBOL_CHARACTERS = 120
MAX_MISSING_EVIDENCE_PER_CHUNK = 1
MAX_MISSING_EVIDENCE_CHARACTERS = 80
MAX_DECISION_PROMPT_BYTES = 96 * 1024
ALLOWED_SUFFIXES = {
    ".kt", ".java", ".xml", ".kts", ".gradle", ".properties",
    ".json", ".md", ".txt", ".log", ".py", ".toml", ".yaml", ".yml",
}
TARGET_SUFFIXES = {
    ".kt", ".java", ".xml", ".kts", ".gradle", ".properties",
    ".json", ".md", ".txt", ".py", ".toml", ".yaml", ".yml",
}
IGNORED_DIRECTORIES = {
    ".git", ".gradle", ".idea", ".cxx", "node_modules", "__pycache__",
    ".venv", "venv", "dist", "out",
}


class AnalysisError(RuntimeError):
    pass


@dataclass(frozen=True)
class InventoryFile:
    key: str
    absolute_path: Path
    source_kind: str  # project | workspace_evidence
    relative_path: str
    size_bytes: int
    modified_utc: str


@dataclass(frozen=True)
class SelectionCandidate:
    item: InventoryFile
    score: int
    matched_terms: tuple[str, ...]
    signals: tuple[str, ...]


@dataclass(frozen=True)
class SelectedSource:
    item: InventoryFile
    sha256: str
    text: str


def _digest(data: bytes) -> str:
    return sha256(data).hexdigest().upper()


def _write_json(path: Path, payload: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False, default=str) + "\n",
        encoding="utf-8",
    )
    temp.replace(path)


def _safe_id(text: str) -> str:
    value = re.sub(r"[^A-Za-z0-9._-]+", "-", text.strip()).strip("-._")
    return value[:64] or "analysis"


def _is_allowed_file(path: Path) -> bool:
    return path.is_file() and path.suffix.casefold() in ALLOWED_SUFFIXES


def _project_inventory(project_root: Path) -> List[InventoryFile]:
    """Inventory eligible project text without traversing generated trees.

    The old implementation used ``Path.rglob`` and filtered generated paths
    only after visiting them. On an Android repository that can still walk a
    very large ``.git``/``build`` tree. v6 prunes those directories before
    descent and separately reads only textual ``build/reports`` evidence.
    """

    items: List[InventoryFile] = []
    seen: set[str] = set()

    def add_file(path: Path) -> None:
        try:
            if path.is_symlink() or not path.is_file():
                return
            relative = path.relative_to(project_root)
            if path.suffix.casefold() not in ALLOWED_SUFFIXES:
                return
            stat = path.stat()
            size = stat.st_size
            if size <= 0 or size > MAX_FILE_BYTES:
                return
            key = relative.as_posix().casefold()
            if key in seen:
                return
            seen.add(key)
            items.append(
                InventoryFile(
                    key="project/" + relative.as_posix(),
                    absolute_path=path.resolve(),
                    source_kind="project",
                    relative_path=relative.as_posix(),
                    size_bytes=size,
                    modified_utc=datetime.fromtimestamp(
                        stat.st_mtime, tz=timezone.utc
                    ).isoformat(),
                )
            )
        except (OSError, ValueError):
            return

    def scan_reports(report_root: Path) -> None:
        for current_root, directories, filenames in os.walk(report_root, followlinks=False):
            current = Path(current_root)
            directories[:] = [
                name
                for name in directories
                if name.casefold() not in IGNORED_DIRECTORIES
                and not (current / name).is_symlink()
            ]
            for name in filenames:
                add_file(current / name)

    for current_root, directories, filenames in os.walk(project_root, followlinks=False):
        current = Path(current_root)
        kept: List[str] = []
        report_roots: List[Path] = []
        for name in directories:
            candidate = current / name
            normalized = name.casefold()
            if candidate.is_symlink():
                continue
            if normalized == "build":
                reports = candidate / "reports"
                if reports.is_dir() and not reports.is_symlink():
                    report_roots.append(reports)
                continue
            if normalized in IGNORED_DIRECTORIES:
                continue
            kept.append(name)
        directories[:] = kept

        for name in filenames:
            add_file(current / name)
        for report_root in report_roots:
            scan_reports(report_root)

    return items


def _workspace_evidence_inventory() -> List[InventoryFile]:
    items: List[InventoryFile] = []
    evidence_roots = [
        LOGS_ROOT / "device",
        LOGS_ROOT / "builds",
        LOGS_ROOT / "contracts",
        LOGS_ROOT / "analysis",
    ]
    for root in evidence_roots:
        if not root.is_dir():
            continue
        files = [path for path in root.rglob("*") if _is_allowed_file(path)]
        files.sort(key=lambda path: path.stat().st_mtime, reverse=True)
        for path in files[:120]:
            try:
                size = path.stat().st_size
            except OSError:
                continue
            if size <= 0 or size > MAX_FILE_BYTES:
                continue
            relative = path.relative_to(WORKSPACE_ROOT).as_posix()
            items.append(
                InventoryFile(
                    key="workspace/" + relative,
                    absolute_path=path.resolve(),
                    source_kind="workspace_evidence",
                    relative_path=relative,
                    size_bytes=size,
                    modified_utc=datetime.fromtimestamp(
                        path.stat().st_mtime, tz=timezone.utc
                    ).isoformat(),
                )
            )
    return items


def _split_lexical_tokens(text: str) -> set[str]:
    expanded = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", text)
    expanded = re.sub(r"[^A-Za-z0-9]+", " ", expanded)
    return {
        token.casefold()
        for token in expanded.split()
        if len(token) >= 3
    }


def _request_terms(request: str) -> set[str]:
    stop = {
        "the", "and", "for", "with", "from", "this", "that", "into", "must",
        "should", "only", "phase", "workspace", "echo", "music", "project",
        "file", "files", "evidence", "verify", "verification", "exact",
        "current", "complete", "required", "owner", "approved", "read", "select",
        "every", "where", "what", "when", "safe", "safely", "smallest",
        "not", "one", "set", "use", "may", "rules", "rule", "task",
        "source", "implementation", "generate", "including", "requires",
        "objective", "determine", "still", "already", "available", "change",
    }
    return {
        token
        for token in _split_lexical_tokens(request)
        if token not in stop
    }


def _ranking_request_text(request: str) -> str:
    """Return the owner's objective text, excluding procedural rule noise.

    Structured Workspace requests commonly contain a ``Current objective:``
    section followed by ``Rules:``. Ranking on the full request previously
    promoted historical logs merely because they repeated generic words such
    as build, output, success, and target. When the objective section exists,
    use it for lexical discovery. Otherwise preserve compatibility by using the
    complete request.
    """

    lines = request.splitlines()
    start: int | None = None
    collected: list[str] = []
    for index, line in enumerate(lines):
        if line.strip().casefold() in {"current objective:", "objective:"}:
            start = index + 1
            break
    if start is None:
        return request
    for line in lines[start:]:
        stripped = line.strip()
        if stripped.endswith(":") and stripped.casefold() in {
            "rules:", "constraints:", "requirements:", "verification:"
        }:
            break
        collected.append(line)
    value = "\n".join(collected).strip()
    return value or request


def _previous_analysis_explicitly_requested(request: str) -> bool:
    lowered = request.casefold()
    return any(
        phrase in lowered
        for phrase in (
            "previous analysis", "prior analysis", "analysis history",
            "earlier analysis", "past analysis package",
        )
    )


def _negative_request_terms(request: str) -> set[str]:
    negative: set[str] = set()
    for line in request.splitlines():
        lowered = line.casefold()
        if any(
            marker in lowered
            for marker in (
                "do not investigate", "do not revisit", "closed milestone",
                "is closed", "permanently fixed",
            )
        ):
            negative.update(_request_terms(line))
    return negative


def _localization_explicitly_requested(request: str) -> bool:
    terms = _split_lexical_tokens(request)
    return bool(
        terms.intersection(
            {
                "localization", "localisation", "translation", "translations",
                "locale", "locales", "language", "languages", "multilingual",
            }
        )
    )


def _is_localized_values_resource(item: InventoryFile) -> bool:
    path = item.relative_path.replace("\\", "/").casefold()
    return bool(re.search(r"(?:^|/)res/values-[^/]+/[^/]+\.xml$", path))


def _is_workspace_analysis_artifact(item: InventoryFile) -> bool:
    path = item.relative_path.replace("\\", "/").casefold()
    return (
        item.source_kind == "workspace_evidence"
        and "/workspace_logs/analysis/" in ("/" + path)
    )


def _is_base_strings_resource(item: InventoryFile) -> bool:
    path = item.relative_path.replace("\\", "/").casefold()
    return path.endswith("/res/values/strings.xml") or path == "res/values/strings.xml"


def _read_search_text(item: InventoryFile) -> str:
    try:
        data = item.absolute_path.read_bytes()[:MAX_CONTENT_SCAN_BYTES]
    except OSError:
        return ""
    if b"\x00" in data:
        return ""
    return data.decode("utf-8", errors="ignore")


def _candidate_score(
    item: InventoryFile,
    request_terms: set[str],
    negative_terms: set[str],
    *,
    localization_requested: bool,
    previous_analysis_requested: bool,
) -> tuple[int, tuple[str, ...], tuple[str, ...], str]:
    key = item.key.casefold()
    basename = item.absolute_path.name.casefold()
    stem_tokens = _split_lexical_tokens(item.absolute_path.stem)
    path_tokens = _split_lexical_tokens(item.relative_path)
    content = _read_search_text(item)
    content_folded = content.casefold()
    content_tokens = _split_lexical_tokens(content[:MAX_CONTENT_SCAN_BYTES])

    matched: set[str] = set()
    signals: list[str] = []
    score = 0

    if _is_localized_values_resource(item) and not localization_requested:
        return (-100000, (), ("localized-resource-suppressed",), content)
    if _is_workspace_analysis_artifact(item) and not previous_analysis_requested:
        return (-100000, (), ("prior-analysis-artifact-suppressed",), content)

    for term in request_terms:
        if term in stem_tokens:
            score += 90
            matched.add(term)
            signals.append(f"filename:{term}")
        elif term in basename:
            score += 45
            matched.add(term)
            signals.append(f"filename-fragment:{term}")
        elif term in path_tokens:
            score += 22
            matched.add(term)
            signals.append(f"path:{term}")

        if term in content_tokens:
            occurrences = min(content_folded.count(term), 12)
            score += 10 + occurrences * 3
            matched.add(term)
            signals.append(f"content:{term}:{occurrences}")

    negative_hits = {
        term
        for term in negative_terms
        if term in path_tokens or term in stem_tokens
    }
    if negative_hits:
        score -= 240 * len(negative_hits)
        signals.append("negative-request:" + ",".join(sorted(negative_hits)))

    relative = item.relative_path.casefold()
    if relative.endswith(("project_state.md", "knowledge_base.md", "investigation_log.md", "changelog.md", "vision.md", "workspace_specification.md")):
        score += 35
        signals.append("project-documentation")
    if _is_base_strings_resource(item):
        score += 40
        signals.append("base-strings-resource")
    if relative.endswith(("build.gradle.kts", "build.gradle", "gradle.properties", "settings.gradle.kts", "settings.gradle")):
        score += 20
        signals.append("build-contract")
    if item.source_kind == "workspace_evidence":
        score -= 40
        signals.append("workspace-evidence-penalty")
    if "/build/reports/" in ("/" + relative):
        score -= 220
        signals.append("historical-report-penalty")

    # Files with no lexical relationship should not crowd the bounded model index.
    if not matched and not any(
        signal in signals
        for signal in ("project-documentation", "base-strings-resource", "build-contract")
    ):
        score -= 30

    return score, tuple(sorted(matched)), tuple(dict.fromkeys(signals)), content


def _build_selection_candidates(
    items: Sequence[InventoryFile],
    request: str,
) -> List[SelectionCandidate]:
    ranking_text = _ranking_request_text(request)
    request_terms = _request_terms(ranking_text)
    negative_terms = _negative_request_terms(request) - request_terms
    localization_requested = _localization_explicitly_requested(ranking_text)
    previous_analysis_requested = _previous_analysis_explicitly_requested(request)

    scored: list[tuple[InventoryFile, int, tuple[str, ...], tuple[str, ...], str]] = []
    for item in items:
        score, matched, signals, content = _candidate_score(
            item,
            request_terms,
            negative_terms,
            localization_requested=localization_requested,
            previous_analysis_requested=previous_analysis_requested,
        )
        if score <= -100000:
            continue
        scored.append((item, score, matched, signals, content))

    scored.sort(
        key=lambda row: (
            -row[1],
            0 if row[0].source_kind == "project" else 1,
            row[0].relative_path.casefold(),
        )
    )

    # Reference-neighbor expansion: a highly relevant implementation file often
    # has a call site whose own filename does not contain the owner's words.
    # Search for exact filename stems from the strongest source candidates and
    # promote files that reference those symbols.
    anchor_stems: list[str] = []
    for item, score, _matched, _signals, _content in scored[:48]:
        if score <= 0:
            continue
        if item.absolute_path.suffix.casefold() not in {".kt", ".java", ".py"}:
            continue
        stem = item.absolute_path.stem
        if len(stem) >= 4 and stem.casefold() not in {value.casefold() for value in anchor_stems}:
            anchor_stems.append(stem)
        if len(anchor_stems) >= 24:
            break

    promoted: list[tuple[InventoryFile, int, tuple[str, ...], tuple[str, ...], str]] = []
    for item, score, matched, signals, content in scored:
        references = [stem for stem in anchor_stems if stem.casefold() in content.casefold() and stem.casefold() != item.absolute_path.stem.casefold()]
        if references:
            score += min(60, 18 * len(references))
            signals = tuple([*signals, "references:" + ",".join(references[:4])])
        promoted.append((item, score, matched, signals, content))

    promoted.sort(
        key=lambda row: (
            -row[1],
            0 if row[0].source_kind == "project" else 1,
            row[0].relative_path.casefold(),
        )
    )

    # Preserve canonical project contracts and direct path/filename matches
    # before filling the remaining bounded index by score. This prevents large
    # generic logs from crowding out small entities, scanners, call sites, and
    # build/resource contracts whose paths directly match the owner's objective.
    canonical_suffixes = (
        "project_state.md", "knowledge_base.md", "investigation_log.md",
        "changelog.md", "vision.md", "workspace_specification.md",
    )
    mandatory_keys = {
        row[0].key
        for row in promoted
        if row[0].relative_path.casefold().endswith(canonical_suffixes)
        or _is_base_strings_resource(row[0])
        or row[0].relative_path.casefold().endswith(
            ("build.gradle.kts", "build.gradle", "gradle.properties",
             "settings.gradle.kts", "settings.gradle")
        )
    }
    direct_rows = [
        row for row in promoted
        if row[0].source_kind == "project"
        and any(
            signal.startswith(("filename:", "filename-fragment:", "path:"))
            for signal in row[3]
        )
    ]

    chosen: list[tuple[InventoryFile, int, tuple[str, ...], tuple[str, ...], str]] = []
    chosen_keys: set[str] = set()

    for row in promoted:
        if row[0].key in mandatory_keys and row[0].key not in chosen_keys:
            chosen.append(row)
            chosen_keys.add(row[0].key)

    for row in direct_rows[:96]:
        if len(chosen) >= MAX_SELECTION_CANDIDATES:
            break
        if row[0].key in chosen_keys:
            continue
        chosen.append(row)
        chosen_keys.add(row[0].key)

    for row in promoted:
        if len(chosen) >= MAX_SELECTION_CANDIDATES:
            break
        if row[0].key in chosen_keys:
            continue
        chosen.append(row)
        chosen_keys.add(row[0].key)

    chosen.sort(
        key=lambda row: (
            -row[1],
            0 if row[0].source_kind == "project" else 1,
            row[0].relative_path.casefold(),
        )
    )
    return [
        SelectionCandidate(
            item=item,
            score=score,
            matched_terms=matched,
            signals=signals,
        )
        for item, score, matched, signals, _content in chosen[:MAX_SELECTION_CANDIDATES]
    ]


def _candidate_role_hints(candidate: SelectionCandidate) -> list[str]:
    path = candidate.item.relative_path.replace("\\", "/").casefold()
    hints: list[str] = []
    if candidate.item.source_kind == "workspace_evidence":
        hints.append("workspace-evidence")
    if "/build/reports/" in ("/" + path) or path.endswith((".log", ".txt")):
        hints.append("runtime-or-report")
    if any(token in ("/" + path) for token in ("/ui/", "/screen/", "/menu/", "/dialog/", "/component")):
        hints.append("ui-or-call-site")
    if any(token in ("/" + path) for token in ("/db/", "/entity", "/entities/", "/dao/", "/database/")):
        hints.append("data-or-storage")
    if any(token in path for token in ("scanner", "retriever", "fetcher", "repository", "/localmedia/")):
        hints.append("retrieval-or-scanner")
    if "/res/values/" in ("/" + path):
        hints.append("base-resource")
    if path.endswith(("build.gradle.kts", "build.gradle", "gradle.properties", "settings.gradle.kts", "settings.gradle")):
        hints.append("build-contract")
    if path.endswith((".md", ".markdown")):
        hints.append("documentation")
    return hints[:4]


def _selection_prompt(
    request: str,
    candidates: Sequence[SelectionCandidate],
    feedback: Sequence[str],
) -> str:
    # The verbose score ledger remains in 01-candidate-index.json for audit.
    # The model receives only the compact information needed to choose files.
    index = [
        {
            "key": candidate.item.key,
            "bytes": candidate.item.size_bytes,
            "score": candidate.score,
            "terms": list(candidate.matched_terms[:6]),
            "roles": _candidate_role_hints(candidate),
        }
        for candidate in candidates
    ]
    prompt = (
        "You are the UNDERSTAND source-selection gate in a read-only engineering "
        "workspace. Select the smallest complete set of files required to investigate "
        "the owner's request. Choose only exact keys from the supplied bounded candidate "
        "index. The complete repository inventory and verbose scoring ledger are retained "
        "separately as evidence. Prefer complete implementation-flow coverage: entry/call "
        "site, data model, storage, retrieval/scanner, UI surface, resources, build/API "
        "contract, and current runtime evidence when relevant. Do not guess a root cause "
        "and do not propose code. The Workspace can read selected files in bounded chunks, "
        f"so the combined selected source may be up to {MAX_SELECTED_BYTES} bytes across "
        f"at most {MAX_SELECTED_FILES} files. Return JSON only.\n\n"
        f"OWNER REQUEST\n{request}\n\nCOMPACT CANDIDATE INDEX\n"
        + json.dumps(index, ensure_ascii=False, separators=(",", ":"))
        + "\n\nPREVIOUS VALIDATION FEEDBACK\n"
        + json.dumps(list(feedback), ensure_ascii=False, separators=(",", ":"))
    )
    prompt_bytes = len(prompt.encode("utf-8"))
    if prompt_bytes > MAX_SELECTION_PROMPT_BYTES:
        raise AnalysisError(
            "Bounded source-selection prompt exceeds the fail-closed limit: "
            f"{prompt_bytes} bytes > {MAX_SELECTION_PROMPT_BYTES} bytes."
        )
    return prompt


def _selection_schema() -> Dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "summary": {"type": "string", "minLength": 1},
            "selected_files": {
                "type": "array",
                "minItems": 1,
                "maxItems": MAX_SELECTED_FILES,
                "items": {
                    "type": "object",
                    "properties": {
                        "key": {"type": "string", "minLength": 1},
                        "reason": {"type": "string", "minLength": 1},
                    },
                    "required": ["key", "reason"],
                },
            },
            "missing_evidence": {
                "type": "array",
                "items": {"type": "string"},
            },
        },
        "required": ["summary", "selected_files", "missing_evidence"],
    }


def _decision_schema() -> Dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "status": {
                "type": "string",
                "enum": ["READY_FOR_CONTRACT", "BLOCKED_MISSING_EVIDENCE", "NO_CHANGE"],
            },
            "summary": {"type": "string", "minLength": 1},
            "evidence_claims": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "claim": {"type": "string", "minLength": 1},
                        "fact_ids": {
                            "type": "array",
                            "minItems": 1,
                            "maxItems": 8,
                            "items": {"type": "string", "minLength": 1},
                        },
                    },
                    "required": ["claim", "fact_ids"],
                    "additionalProperties": False,
                },
            },
            "target_operations": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "operation": {
                            "type": "string",
                            "enum": ["create_file", "replace_file"],
                        },
                        "relative_path": {"type": "string", "minLength": 1},
                        "reason": {"type": "string", "minLength": 1},
                    },
                    "required": ["operation", "relative_path", "reason"],
                },
            },
            "missing_evidence": {
                "type": "array",
                "items": {"type": "string"},
            },
            "risks": {"type": "array", "items": {"type": "string"}},
            "build": {
                "type": "object",
                "properties": {
                    "tasks": {"type": "array", "items": {"type": "string"}},
                    "expected_artifacts": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["tasks", "expected_artifacts"],
            },
            "desktop_verification": {
                "type": "array",
                "items": {"type": "string"},
            },
            "device_verification": {
                "type": "array",
                "items": {"type": "string"},
            },
            "success_condition": {"type": "string"},
        },
        "required": [
            "status", "summary", "evidence_claims", "target_operations",
            "missing_evidence", "risks", "build", "desktop_verification",
            "device_verification", "success_condition",
        ],
    }


def _extract_json_object(raw: str) -> Dict[str, Any]:
    decoder = json.JSONDecoder()
    for index, char in enumerate(raw or ""):
        if char != "{":
            continue
        try:
            value, _ = decoder.raw_decode(raw[index:])
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            return value
    raise AnalysisError("Model response contained no JSON object.")


def _validate_selection(
    response: Dict[str, Any],
    inventory_by_key: Dict[str, InventoryFile],
) -> tuple[List[str], List[InventoryFile]]:
    errors: List[str] = []
    raw = response.get("selected_files")
    if not isinstance(raw, list) or not raw:
        return ["selected_files must be a non-empty list."], []
    selected: List[InventoryFile] = []
    seen = set()
    for index, entry in enumerate(raw, start=1):
        if not isinstance(entry, dict):
            errors.append(f"selected_files[{index}] must be an object.")
            continue
        key = str(entry.get("key", "")).strip()
        if key not in inventory_by_key:
            errors.append(f"selected_files[{index}] uses unknown key: {key!r}.")
            continue
        if key in seen:
            errors.append(f"selected_files[{index}] duplicates {key}.")
            continue
        if not str(entry.get("reason", "")).strip():
            errors.append(f"selected_files[{index}] reason is empty.")
        seen.add(key)
        selected.append(inventory_by_key[key])
    if len(selected) > MAX_SELECTED_FILES:
        errors.append(f"Selected file count exceeds {MAX_SELECTED_FILES}.")
    total = sum(item.size_bytes for item in selected)
    if total > MAX_SELECTED_BYTES:
        errors.append(
            f"Selected complete source is {total} bytes; limit is {MAX_SELECTED_BYTES}."
        )
    return errors, selected



def _required_selection_roles(request: str) -> set[str]:
    lowered = request.casefold()
    roles: set[str] = set()

    def contains_any(phrases: Sequence[str]) -> bool:
        return any(phrase in lowered for phrase in phrases)

    if contains_any(
        (
            "call site", "call sites", "ui ", " ui", "screen", "display",
            "displayed", "menu", "dialog", "user interface",
        )
    ):
        roles.add("ui-or-call-site")
    if contains_any(
        (
            "data entity", "data entities", "entity", "entities", "stored",
            "storage", "database", "schema", "data model", "persist",
        )
    ):
        roles.add("data-or-storage")
    if contains_any(
        (
            "scanner", "retrieval", "retrieve", "retrievable", "fetch",
            "extract", "resolver", "repository",
        )
    ):
        roles.add("retrieval-or-scanner")
    if contains_any(
        (
            "string resource", "strings/resource", "strings/resources",
            "strings", "resources", "resource label", "labels",
        )
    ):
        roles.add("base-resource")
    if contains_any(
        (
            "build task", "build/api", "build contract", "api contract",
            "gradle", "expected apk", "apk path", "build",
        )
    ):
        roles.add("build-contract")
    if contains_any(
        (
            "documentation", "project state", "knowledge base",
            "investigation log", "changelog", "vision",
            "workspace specification",
        )
    ):
        roles.add("documentation")
    if contains_any(
        (
            "runtime evidence", "runtime expectation", "runtime state",
            "logcat", "device evidence", "playback log",
        )
    ):
        roles.add("runtime-or-report")
    return roles


def _candidate_role_set(candidate: SelectionCandidate) -> set[str]:
    return set(_candidate_role_hints(candidate))


def _expand_selection_for_coverage(
    *,
    request: str,
    selected_items: Sequence[InventoryFile],
    candidates: Sequence[SelectionCandidate],
) -> tuple[List[InventoryFile], List[Dict[str, Any]]]:
    """Deterministically complete explicit evidence roles and direct source neighbors.

    The model still chooses the initial bounded set. The Workspace then enforces
    coverage that the owner explicitly requested and expands exact filename-symbol
    references up to two hops. Every addition is recorded in 02-selection.json.
    """

    by_key = {candidate.item.key: candidate for candidate in candidates}
    selected: list[InventoryFile] = list(selected_items)
    selected_keys = {item.key for item in selected}
    additions: list[Dict[str, Any]] = []

    def total_bytes_with(item: InventoryFile) -> int:
        return sum(value.size_bytes for value in selected) + item.size_bytes

    def add(candidate: SelectionCandidate, reason: str) -> bool:
        if candidate.item.key in selected_keys:
            return False
        if len(selected) >= MAX_SELECTED_FILES:
            raise AnalysisError(
                "Deterministic evidence coverage requires more than "
                f"{MAX_SELECTED_FILES} files."
            )
        if total_bytes_with(candidate.item) > MAX_SELECTED_BYTES:
            raise AnalysisError(
                "Deterministic evidence coverage exceeds the complete-source limit: "
                f"{total_bytes_with(candidate.item)} bytes > {MAX_SELECTED_BYTES} bytes."
            )
        selected.append(candidate.item)
        selected_keys.add(candidate.item.key)
        additions.append(
            {
                "key": candidate.item.key,
                "reason": reason,
                "score": candidate.score,
                "roles": sorted(_candidate_role_set(candidate)),
            }
        )
        return True

    required_roles = _required_selection_roles(request)

    canonical_docs = (
        "project_state.md", "knowledge_base.md", "investigation_log.md",
        "changelog.md", "vision.md", "workspace_specification.md",
    )
    if "documentation" in required_roles:
        for candidate in candidates:
            if candidate.item.relative_path.casefold().endswith(canonical_docs):
                add(
                    candidate,
                    "Owner request explicitly requires current project documentation.",
                )

    if "base-resource" in required_roles:
        resource_candidates = [
            candidate
            for candidate in candidates
            if "base-resource" in _candidate_role_set(candidate)
            and candidate.score > 0
        ]
        for candidate in resource_candidates[:2]:
            add(
                candidate,
                "Owner request explicitly requires strings/resources coverage.",
            )

    if "build-contract" in required_roles:
        app_build = next(
            (
                candidate
                for candidate in candidates
                if candidate.item.relative_path.replace("\\", "/").casefold()
                == "app/build.gradle.kts"
            ),
            None,
        )
        if app_build is not None:
            add(
                app_build,
                "Owner request explicitly requires the app build/API contract.",
            )
        else:
            build_candidates = [
                candidate
                for candidate in candidates
                if "build-contract" in _candidate_role_set(candidate)
            ]
            if build_candidates:
                add(
                    build_candidates[0],
                    "Owner request explicitly requires a build/API contract.",
                )

    for role in sorted(required_roles - {"documentation", "base-resource", "build-contract"}):
        if any(
            role in _candidate_role_set(by_key[item.key])
            for item in selected
            if item.key in by_key
        ):
            continue
        role_candidates = [
            candidate
            for candidate in candidates
            if role in _candidate_role_set(candidate)
            and candidate.score > 0
        ]
        if role_candidates:
            add(
                role_candidates[0],
                f"Owner request explicitly requires {role} evidence.",
            )

    # Exact project-symbol neighbor expansion. Example: a selected screen can
    # reference SongMenu, which can reference ShowMediaInfo. A selected scanner
    # can reference FormatEntity. No semantic target is invented: only exact
    # filename stems present in complete selected source are followed.
    stem_map: Dict[str, List[SelectionCandidate]] = {}
    for candidate in candidates:
        suffix = candidate.item.absolute_path.suffix.casefold()
        if candidate.item.source_kind != "project" or suffix not in {".kt", ".java", ".py"}:
            continue
        stem = candidate.item.absolute_path.stem.casefold()
        if len(stem) < 4:
            continue
        stem_map.setdefault(stem, []).append(candidate)

    code_suffixes = {".kt", ".java", ".py"}
    frontier = [
        item
        for item in selected
        if item.source_kind == "project"
        and item.absolute_path.suffix.casefold() in code_suffixes
    ]
    expanded_count = 0
    max_reference_additions = 16
    for depth in range(2):
        next_frontier: list[InventoryFile] = []
        ordered_frontier = sorted(
            frontier,
            key=lambda item: (
                -by_key[item.key].score if item.key in by_key else 0,
                item.relative_path.casefold(),
            ),
        )
        per_source_limit = 4 if depth == 0 else 2
        for item in ordered_frontier:
            try:
                content = item.absolute_path.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                continue
            content_folded = content.casefold()
            referenced: list[SelectionCandidate] = []
            for stem, stem_candidates in stem_map.items():
                if not re.search(rf"\b{re.escape(stem)}\b", content_folded):
                    continue
                candidate = sorted(
                    stem_candidates,
                    key=lambda value: (
                        -value.score,
                        value.item.relative_path.casefold(),
                    ),
                )[0]
                if candidate.item.key in selected_keys:
                    continue
                candidate_roles = _candidate_role_set(candidate)
                if not candidate.matched_terms and not candidate_roles.intersection(required_roles):
                    continue
                if candidate.score <= 0:
                    continue
                referenced.append(candidate)

            referenced.sort(
                key=lambda candidate: (
                    -len(candidate.matched_terms),
                    -candidate.score,
                    candidate.item.relative_path.casefold(),
                )
            )
            added_for_source = 0
            for candidate in referenced:
                if add(
                    candidate,
                    (
                        f"Exact source-symbol neighbor referenced by "
                        f"{item.key} at expansion depth {depth + 1}."
                    ),
                ):
                    next_frontier.append(candidate.item)
                    expanded_count += 1
                    added_for_source += 1
                if (
                    added_for_source >= per_source_limit
                    or expanded_count >= max_reference_additions
                ):
                    break
            if expanded_count >= max_reference_additions:
                break
        frontier = next_frontier
        if not frontier or expanded_count >= max_reference_additions:
            break

    final_roles = {
        role
        for item in selected
        if item.key in by_key
        for role in _candidate_role_set(by_key[item.key])
    }
    missing_roles = sorted(required_roles - final_roles)
    if missing_roles:
        raise AnalysisError(
            "Explicit evidence-role coverage is still missing after deterministic "
            "expansion: " + ", ".join(missing_roles) + "."
        )

    return selected, additions

def _read_selected(items: Sequence[InventoryFile]) -> List[SelectedSource]:
    result: List[SelectedSource] = []
    for item in items:
        data = item.absolute_path.read_bytes()
        if b"\x00" in data:
            raise AnalysisError(f"Selected evidence is binary: {item.key}")
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError as error:
            raise AnalysisError(f"Selected evidence is not UTF-8: {item.key}") from error
        result.append(SelectedSource(item=item, sha256=_digest(data), text=text))
    return result


def _split_text_by_byte_limit(text: str, limit: int) -> list[str]:
    if limit < 1:
        raise ValueError("Byte limit must be positive.")
    if len(text.encode("utf-8")) <= limit:
        return [text]
    parts: list[str] = []
    current: list[str] = []
    current_bytes = 0
    for char in text:
        encoded = char.encode("utf-8")
        if current and current_bytes + len(encoded) > limit:
            parts.append("".join(current))
            current = []
            current_bytes = 0
        current.append(char)
        current_bytes += len(encoded)
    if current:
        parts.append("".join(current))
    return parts


def _source_chunks(source: SelectedSource) -> list[Dict[str, Any]]:
    """Split a complete UTF-8 source snapshot without changing any source byte.

    Each chunk also carries deterministic record metadata. A record is one exact
    source-line segment inside the chunk. Normal lines produce one record; an
    unusually long line may produce multiple records with the same file line
    number. Models cite record ranges, while the Workspace reconstructs exact
    excerpts itself. This avoids asking a model to reproduce CRLF/LF bytes.
    """

    pieces: list[tuple[str, int, int, list[Dict[str, Any]]]] = []
    current_parts: list[str] = []
    current_records: list[Dict[str, Any]] = []
    current_bytes = 0
    current_start = 1
    current_end = 1
    line_number = 1

    def flush() -> None:
        nonlocal current_parts, current_records, current_bytes
        nonlocal current_start, current_end
        if not current_parts:
            return
        pieces.append(
            (
                "".join(current_parts),
                current_start,
                current_end,
                [
                    {
                        "record_index": index,
                        "line_number": record["line_number"],
                        "text": record["text"],
                    }
                    for index, record in enumerate(current_records, start=1)
                ],
            )
        )
        current_parts = []
        current_records = []
        current_bytes = 0

    for line in source.text.splitlines(keepends=True):
        line_parts = _split_text_by_byte_limit(line, MAX_EVIDENCE_CHUNK_BYTES)
        for part_index, part in enumerate(line_parts):
            part_bytes = len(part.encode("utf-8"))
            if current_parts and current_bytes + part_bytes > MAX_EVIDENCE_CHUNK_BYTES:
                flush()
                current_start = line_number
            if not current_parts:
                current_start = line_number
            current_parts.append(part)
            current_records.append(
                {
                    "line_number": line_number,
                    "text": part,
                }
            )
            current_bytes += part_bytes
            current_end = line_number
            if part_index < len(line_parts) - 1:
                flush()
                current_start = line_number
        line_number += 1
    flush()

    if not pieces and source.text == "":
        pieces = [("", 1, 1, [])]
    reconstructed = "".join(piece[0] for piece in pieces)
    if reconstructed != source.text:
        raise AnalysisError(f"Chunk reconstruction mismatch: {source.item.key}")

    count = len(pieces)
    return [
        {
            "file_key": source.item.key,
            "file_sha256": source.sha256,
            "chunk_index": index,
            "chunk_count": count,
            "line_start": start,
            "line_end": end,
            "text": chunk_text,
            "records": records,
            "chunk_sha256": _digest(chunk_text.encode("utf-8")),
        }
        for index, (chunk_text, start, end, records) in enumerate(pieces, start=1)
    ]


def _evidence_schema() -> Dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "file_key": {"type": "string", "minLength": 1},
            "chunk_index": {"type": "integer", "minimum": 1},
            "relevant": {"type": "boolean"},
            "facts": {
                "type": "array",
                "maxItems": MAX_FACTS_PER_CHUNK,
                "items": {
                    "type": "object",
                    "properties": {
                        "claim": {"type": "string", "minLength": 1, "maxLength": MAX_FACT_CLAIM_CHARACTERS},
                        "record_start": {"type": "integer", "minimum": 1},
                        "record_end": {"type": "integer", "minimum": 1},
                    },
                    "required": ["claim", "record_start", "record_end"],
                    "additionalProperties": False,
                },
            },
            "referenced_symbols": {
                "type": "array",
                "maxItems": MAX_REFERENCED_SYMBOLS_PER_CHUNK,
                "items": {
                    "type": "string",
                    "maxLength": MAX_REFERENCED_SYMBOL_CHARACTERS,
                },
            },
            "missing_evidence": {
                "type": "array",
                "maxItems": MAX_MISSING_EVIDENCE_PER_CHUNK,
                "items": {
                    "type": "string",
                    "maxLength": MAX_MISSING_EVIDENCE_CHARACTERS,
                },
            },
        },
        "required": [
            "file_key", "chunk_index", "relevant", "facts",
            "referenced_symbols", "missing_evidence",
        ],
        "additionalProperties": False,
    }


def _display_record_text(text: str) -> str:
    return text.rstrip("\r\n")


def _evidence_prompt(
    request: str,
    chunk: Dict[str, Any],
    feedback: Sequence[str],
) -> str:
    numbered_records = "\n".join(
        (
            f"R{record['record_index']:04d} "
            f"L{record['line_number']:06d} | "
            f"{_display_record_text(record['text'])}"
        )
        for record in chunk["records"]
    )
    return (
        "You are a read-only evidence extraction gate. Review this complete bounded "
        "chunk of one selected source file. Extract only facts relevant to the owner's "
        "request. Do not copy source excerpts into JSON. For every fact, cite one "
        "contiguous record range using record_start and record_end from the numbered "
        "records below. The Workspace will reconstruct the exact source excerpt itself, "
        "preserving CRLF/LF bytes. Choose only records that directly prove the claim; "
        "never use ellipses, paraphrased source, or records outside this chunk. "
        f"Return at most {MAX_FACTS_PER_CHUNK} facts. The exact text reconstructed from "
        f"each chosen range must be at most {MAX_EXCERPT_CHARACTERS} characters. "
        "If the chunk has no relevant fact, set relevant=false and return an empty facts "
        "list. Record referenced symbols or missing evidence only when visible in this "
        "chunk. Do not propose code, infer a root cause, or use knowledge outside the "
        "supplied text. Return JSON only.\n\n"
        f"OWNER REQUEST\n{request}\n\n"
        f"FILE KEY\n{chunk['file_key']}\n"
        f"FILE SHA-256\n{chunk['file_sha256']}\n"
        f"CHUNK\n{chunk['chunk_index']} of {chunk['chunk_count']} "
        f"(file lines {chunk['line_start']}-{chunk['line_end']})\n"
        f"CHUNK SHA-256\n{chunk['chunk_sha256']}\n\n"
        "NUMBERED EXACT SOURCE RECORDS\n"
        + numbered_records
        + "\n\nPREVIOUS VALIDATION FEEDBACK\n"
        + json.dumps(list(feedback), ensure_ascii=False, separators=(",", ":"))
    )


def _fact_excerpt(
    chunk: Dict[str, Any],
    record_start: int,
    record_end: int,
) -> str:
    records = chunk.get("records", [])
    return "".join(
        record["text"]
        for record in records[record_start - 1:record_end]
    )


def _validate_evidence_response(
    response: Dict[str, Any],
    chunk: Dict[str, Any],
) -> List[str]:
    errors: List[str] = []
    if str(response.get("file_key", "")).strip() != chunk["file_key"]:
        errors.append("file_key does not match the supplied chunk.")
    if response.get("chunk_index") != chunk["chunk_index"]:
        errors.append("chunk_index does not match the supplied chunk.")
    relevant = response.get("relevant")
    if not isinstance(relevant, bool):
        errors.append("relevant must be boolean.")
    facts = response.get("facts")
    if not isinstance(facts, list):
        errors.append("facts must be a list.")
        facts = []
    if len(facts) > MAX_FACTS_PER_CHUNK:
        errors.append(f"facts exceeds {MAX_FACTS_PER_CHUNK} items.")

    record_count = len(chunk.get("records", []))
    for index, fact in enumerate(facts, start=1):
        if not isinstance(fact, dict):
            errors.append(f"facts[{index}] must be an object.")
            continue
        unexpected = set(fact) - {"claim", "record_start", "record_end"}
        if unexpected:
            errors.append(
                f"facts[{index}] contains unsupported fields: "
                + ", ".join(sorted(unexpected))
                + "."
            )
        claim = str(fact.get("claim", "")).strip()
        if not claim:
            errors.append(f"facts[{index}] claim is empty.")
        elif len(claim) > MAX_FACT_CLAIM_CHARACTERS:
            errors.append(
                f"facts[{index}] claim exceeds "
                f"{MAX_FACT_CLAIM_CHARACTERS} characters."
            )

        record_start = fact.get("record_start")
        record_end = fact.get("record_end")
        if not isinstance(record_start, int) or isinstance(record_start, bool):
            errors.append(f"facts[{index}] record_start must be an integer.")
            continue
        if not isinstance(record_end, int) or isinstance(record_end, bool):
            errors.append(f"facts[{index}] record_end must be an integer.")
            continue
        if not (1 <= record_start <= record_end <= record_count):
            errors.append(
                f"facts[{index}] record range {record_start}-{record_end} "
                f"is outside 1-{record_count}."
            )
            continue
        excerpt = _fact_excerpt(chunk, record_start, record_end)
        if not excerpt:
            errors.append(f"facts[{index}] record range resolves to empty text.")
        elif len(excerpt) > MAX_EXCERPT_CHARACTERS:
            errors.append(
                f"facts[{index}] record range resolves to {len(excerpt)} characters; "
                f"limit is {MAX_EXCERPT_CHARACTERS}."
            )

    if relevant is False and facts:
        errors.append("relevant=false contradicts non-empty facts.")
    if relevant is True and not facts:
        errors.append("relevant=true requires at least one grounded fact.")

    bounded_string_lists = (
        (
            "referenced_symbols",
            MAX_REFERENCED_SYMBOLS_PER_CHUNK,
            MAX_REFERENCED_SYMBOL_CHARACTERS,
        ),
        (
            "missing_evidence",
            MAX_MISSING_EVIDENCE_PER_CHUNK,
            MAX_MISSING_EVIDENCE_CHARACTERS,
        ),
    )
    for field, item_limit, character_limit in bounded_string_lists:
        value = response.get(field)
        if not isinstance(value, list) or any(not isinstance(item, str) for item in value):
            errors.append(f"{field} must be a list of strings.")
            continue
        if len(value) > item_limit:
            errors.append(f"{field} exceeds {item_limit} items.")
        for index, item in enumerate(value, start=1):
            if len(item) > character_limit:
                errors.append(
                    f"{field}[{index}] exceeds {character_limit} characters."
                )
    return errors


def _materialize_evidence_response(
    response: Dict[str, Any],
    chunk: Dict[str, Any],
) -> Dict[str, Any]:
    materialized = {
        "file_key": chunk["file_key"],
        "chunk_index": chunk["chunk_index"],
        "relevant": bool(response.get("relevant")),
        "facts": [],
        "referenced_symbols": list(response.get("referenced_symbols", [])),
        "missing_evidence": list(response.get("missing_evidence", [])),
    }
    records = chunk.get("records", [])
    for fact in response.get("facts", []):
        start = int(fact["record_start"])
        end = int(fact["record_end"])
        excerpt = _fact_excerpt(chunk, start, end)
        fact_id_seed = (
            f"{chunk['file_key']}|{chunk['chunk_index']}|{start}|{end}|"
            f"{str(fact['claim']).strip()}"
        ).encode("utf-8")
        materialized["facts"].append(
            {
                "fact_id": "F-" + _digest(fact_id_seed)[:20],
                "claim": str(fact["claim"]).strip(),
                "record_start": start,
                "record_end": end,
                "file_line_start": records[start - 1]["line_number"],
                "file_line_end": records[end - 1]["line_number"],
                "exact_excerpt": excerpt,
            }
        )
    return materialized

def _build_evidence_ledger(
    *,
    request: str,
    selected: Sequence[SelectedSource],
    client: Any,
    model: str,
    run_dir: Path,
) -> Dict[str, Any]:
    source_chunks = [(source, chunk) for source in selected for chunk in _source_chunks(source)]
    if len(source_chunks) > MAX_EVIDENCE_CHUNKS:
        raise AnalysisError(
            "Selected complete evidence requires too many bounded model reads: "
            f"{len(source_chunks)} chunks > {MAX_EVIDENCE_CHUNKS} chunks."
        )

    ledger_files: list[Dict[str, Any]] = []
    by_key: Dict[str, Dict[str, Any]] = {}
    for source in selected:
        entry = {
            "key": source.item.key,
            "sha256": source.sha256,
            "size_bytes": source.item.size_bytes,
            "chunks": [],
        }
        ledger_files.append(entry)
        by_key[source.item.key] = entry

    total = len(source_chunks)
    for ordinal, (_source, chunk) in enumerate(source_chunks, start=1):
        feedback: List[str] = []
        parsed: Dict[str, Any] = {}
        materialized: Dict[str, Any] = {}
        for attempt in range(1, 4):
            prompt = _evidence_prompt(request, chunk, feedback)
            prompt_bytes = len(prompt.encode("utf-8"))
            if prompt_bytes > MAX_SELECTION_PROMPT_BYTES:
                raise AnalysisError(
                    "Evidence chunk prompt exceeds the fail-closed limit: "
                    f"{prompt_bytes} bytes > {MAX_SELECTION_PROMPT_BYTES} bytes."
                )
            try:
                raw = client.structured_chat(
                    [{"role": "user", "content": prompt}],
                    max_tokens=900,
                    temperature=0,
                    response_format=_evidence_schema(),
                    model=model,
                    context_window=32768,
                    progress_label=(
                        f"evidence read {ordinal}/{total} "
                        f"{Path(chunk['file_key']).name} "
                        f"chunk {chunk['chunk_index']}/{chunk['chunk_count']} "
                        f"attempt {attempt}/3"
                    ),
                )
                parsed = _extract_json_object(raw)
                errors = _validate_evidence_response(parsed, chunk)
                materialized = (
                    _materialize_evidence_response(parsed, chunk)
                    if not errors
                    else {}
                )
            except Exception as error:
                errors = [f"{type(error).__name__}: {error}"]
                parsed = {}
                materialized = {}
            attempt_path = (
                run_dir / "evidence-attempts"
                / _safe_id(chunk["file_key"])
                / f"chunk-{chunk['chunk_index']:03d}-attempt-{attempt}.json"
            )
            _write_json(
                attempt_path,
                {
                    "model": model,
                    "prompt_bytes": prompt_bytes,
                    "chunk": {
                        key: value
                        for key, value in chunk.items()
                        if key not in {"text", "records"}
                    },
                    "record_count": len(chunk.get("records", [])),
                    "client_metadata": getattr(
                        client, "last_structured_response_metadata", {}
                    ),
                    "response": parsed,
                    "materialized_response": materialized,
                    "validation_errors": errors,
                },
            )
            if not errors:
                break
            feedback = errors
        else:
            raise AnalysisError(
                "Complete evidence reading failed for "
                f"{chunk['file_key']} chunk {chunk['chunk_index']}: "
                + " | ".join(feedback)
            )

        by_key[chunk["file_key"]]["chunks"].append(
            {
                "chunk_index": chunk["chunk_index"],
                "chunk_count": chunk["chunk_count"],
                "line_start": chunk["line_start"],
                "line_end": chunk["line_end"],
                "chunk_sha256": chunk["chunk_sha256"],
                "response": materialized,
            }
        )

    return {
        "model": model,
        "total_files": len(selected),
        "total_chunks": total,
        "chunk_byte_limit": MAX_EVIDENCE_CHUNK_BYTES,
        "files": ledger_files,
    }


def _ledger_fact_catalog(
    evidence_ledger: Dict[str, Any],
) -> list[Dict[str, Any]]:
    catalog: list[Dict[str, Any]] = []
    for file_entry in evidence_ledger.get("files", []):
        key = str(file_entry.get("key", ""))
        for chunk in file_entry.get("chunks", []):
            response = chunk.get("response", {})
            for fact in response.get("facts", []):
                catalog.append(
                    {
                        "fact_id": fact["fact_id"],
                        "key": key,
                        "file_line_start": fact["file_line_start"],
                        "file_line_end": fact["file_line_end"],
                        "claim": fact["claim"],
                        "exact_excerpt": fact["exact_excerpt"],
                    }
                )
    return catalog


def _decision_prompt(
    request: str,
    selected: Sequence[SelectedSource],
    evidence_ledger: Dict[str, Any],
    feedback: Sequence[str],
) -> str:
    selected_manifest = [
        {
            "key": source.item.key,
            "source_kind": source.item.source_kind,
            "project_relative_path": (
                source.item.relative_path if source.item.source_kind == "project" else ""
            ),
            "sha256": source.sha256,
            "size_bytes": source.item.size_bytes,
        }
        for source in selected
    ]
    catalog = _ledger_fact_catalog(evidence_ledger)
    missing_by_file = [
        {
            "key": file_entry["key"],
            "missing_evidence": [
                item
                for chunk in file_entry.get("chunks", [])
                for item in chunk.get("response", {}).get("missing_evidence", [])
            ],
        }
        for file_entry in evidence_ledger.get("files", [])
        if any(
            chunk.get("response", {}).get("missing_evidence", [])
            for chunk in file_entry.get("chunks", [])
        )
    ]
    prompt = (
        "You are the DECIDE gate in an evidence-first engineering workspace. You are "
        "read-only. Every selected file was read completely. The Workspace, not the "
        "model, reconstructed each exact source excerpt and assigned a fact_id. "
        "Use only supplied fact_ids to support factual claims; do not copy or rewrite "
        "source excerpts into JSON. A replace_file target must be a supplied project "
        "file. A create_file target may be new but must be justified by supplied "
        "architecture. Do not write code, patches, replacement snippets, or invent APIs. "
        "Use BLOCKED_MISSING_EVIDENCE whenever a root cause, integration surface, API "
        "contract, runtime state, or success criterion is not proven. "
        "READY_FOR_CONTRACT requires one exact target scope, exact build task/artifact, "
        "desktop checks, any necessary grouped device checks, and a precise "
        "GOAL_ACHIEVED condition. Return JSON only.\n\nOWNER REQUEST\n"
        + request
        + "\n\nSELECTED FILE MANIFEST\n"
        + json.dumps(selected_manifest, ensure_ascii=False, separators=(",", ":"))
        + "\n\nVALIDATED FACT CATALOG\n"
        + json.dumps(catalog, ensure_ascii=False, separators=(",", ":"))
        + "\n\nCHUNK-LEVEL MISSING EVIDENCE\n"
        + json.dumps(missing_by_file, ensure_ascii=False, separators=(",", ":"))
        + "\n\nPREVIOUS VALIDATION FEEDBACK\n"
        + json.dumps(list(feedback), ensure_ascii=False, separators=(",", ":"))
    )
    prompt_bytes = len(prompt.encode("utf-8"))
    if prompt_bytes > MAX_DECISION_PROMPT_BYTES:
        raise AnalysisError(
            "Grounded decision prompt exceeds the fail-closed limit: "
            f"{prompt_bytes} bytes > {MAX_DECISION_PROMPT_BYTES} bytes."
        )
    return prompt

def _normalize_relative(raw: Any) -> str:
    value = str(raw or "").strip().strip('"\'').replace("\\", "/")
    while value.startswith("./"):
        value = value[2:]
    path = Path(value)
    if not value or path.is_absolute() or any(part in {"", ".", ".."} for part in path.parts):
        raise AnalysisError(f"Unsafe target path: {raw!r}")
    if path.suffix.casefold() not in TARGET_SUFFIXES:
        raise AnalysisError(f"Unsupported target path: {value}")
    return "/".join(path.parts)


def _validate_decision(
    response: Dict[str, Any],
    selected: Sequence[SelectedSource],
    project_root: Path,
    evidence_ledger: Dict[str, Any],
) -> List[str]:
    errors: List[str] = []
    status = str(response.get("status", "")).strip().upper()
    if status not in {"READY_FOR_CONTRACT", "BLOCKED_MISSING_EVIDENCE", "NO_CHANGE"}:
        errors.append("status is invalid.")
    if not str(response.get("summary", "")).strip():
        errors.append("summary is empty.")

    fact_catalog = {
        fact["fact_id"]: fact
        for fact in _ledger_fact_catalog(evidence_ledger)
    }
    claims = response.get("evidence_claims")
    if not isinstance(claims, list):
        errors.append("evidence_claims must be a list.")
        claims = []
    for index, claim in enumerate(claims, start=1):
        if not isinstance(claim, dict):
            errors.append(f"evidence_claims[{index}] must be an object.")
            continue
        unexpected = set(claim) - {"claim", "fact_ids"}
        if unexpected:
            errors.append(
                f"evidence_claims[{index}] contains unsupported fields: "
                + ", ".join(sorted(unexpected))
                + "."
            )
        if not str(claim.get("claim", "")).strip():
            errors.append(f"evidence_claims[{index}] claim is empty.")
        fact_ids = claim.get("fact_ids")
        if not isinstance(fact_ids, list) or not fact_ids:
            errors.append(f"evidence_claims[{index}] fact_ids must be a non-empty list.")
            continue
        if len(fact_ids) > 8:
            errors.append(f"evidence_claims[{index}] fact_ids exceeds 8 items.")
        seen_fact_ids: set[str] = set()
        for fact_id in fact_ids:
            value = str(fact_id).strip()
            if not value:
                errors.append(f"evidence_claims[{index}] contains an empty fact_id.")
                continue
            if value in seen_fact_ids:
                errors.append(
                    f"evidence_claims[{index}] duplicates fact_id {value}."
                )
            seen_fact_ids.add(value)
            if value not in fact_catalog:
                errors.append(
                    f"evidence_claims[{index}] uses unknown fact_id {value}."
                )

    selected_project_paths = {
        source.item.relative_path
        for source in selected
        if source.item.source_kind == "project"
    }
    operations = response.get("target_operations")
    if not isinstance(operations, list):
        errors.append("target_operations must be a list.")
        operations = []
    seen = set()
    for index, operation in enumerate(operations, start=1):
        if not isinstance(operation, dict):
            errors.append(f"target_operations[{index}] must be an object.")
            continue
        op = str(operation.get("operation", "")).strip().casefold()
        if op not in {"create_file", "replace_file"}:
            errors.append(f"target_operations[{index}] operation is invalid.")
            continue
        try:
            relative = _normalize_relative(operation.get("relative_path"))
        except AnalysisError as error:
            errors.append(str(error))
            continue
        if relative.casefold() in seen:
            errors.append(f"Duplicate target path: {relative}.")
        seen.add(relative.casefold())
        target = (project_root / relative).resolve()
        try:
            target.relative_to(project_root)
        except ValueError:
            errors.append(f"Target escapes project root: {relative}.")
            continue
        if op == "replace_file" and relative not in selected_project_paths:
            errors.append(
                f"replace_file target was not supplied as complete selected source: {relative}."
            )
        if op == "replace_file" and not target.is_file():
            errors.append(f"replace_file target is missing: {relative}.")
        if op == "create_file" and target.exists():
            errors.append(f"create_file target already exists: {relative}.")
        if not str(operation.get("reason", "")).strip():
            errors.append(f"target_operations[{index}] reason is empty.")

    missing = response.get("missing_evidence")
    if not isinstance(missing, list):
        errors.append("missing_evidence must be a list.")
        missing = []
    build = response.get("build")
    if not isinstance(build, dict):
        errors.append("build must be an object.")
        build = {}
    tasks = build.get("tasks", [])
    artifacts = build.get("expected_artifacts", [])
    desktop = response.get("desktop_verification", [])
    device = response.get("device_verification", [])
    success = str(response.get("success_condition", "")).strip()

    if status == "READY_FOR_CONTRACT":
        if missing:
            errors.append("READY_FOR_CONTRACT contradicts non-empty missing_evidence.")
        if not operations:
            errors.append("READY_FOR_CONTRACT requires target_operations.")
        if not claims:
            errors.append("READY_FOR_CONTRACT requires grounded evidence_claims.")
        if not isinstance(tasks, list) or not tasks:
            errors.append("READY_FOR_CONTRACT requires exact build.tasks.")
        if not isinstance(artifacts, list) or not artifacts:
            errors.append("READY_FOR_CONTRACT requires expected_artifacts.")
        if not isinstance(desktop, list) or not desktop:
            errors.append("READY_FOR_CONTRACT requires desktop_verification.")
        if not success:
            errors.append("READY_FOR_CONTRACT requires success_condition.")
    else:
        if operations:
            errors.append(f"{status} must not include target_operations.")
        if status == "BLOCKED_MISSING_EVIDENCE" and not missing:
            errors.append("BLOCKED_MISSING_EVIDENCE requires explicit missing_evidence.")

    return errors


def _materialize_decision(
    response: Dict[str, Any],
    evidence_ledger: Dict[str, Any],
) -> Dict[str, Any]:
    catalog = {
        fact["fact_id"]: fact
        for fact in _ledger_fact_catalog(evidence_ledger)
    }
    materialized = dict(response)
    claims: list[Dict[str, Any]] = []
    for claim in response.get("evidence_claims", []):
        fact_ids = [str(value).strip() for value in claim.get("fact_ids", [])]
        claims.append(
            {
                "claim": str(claim.get("claim", "")).strip(),
                "fact_ids": fact_ids,
                "evidence": [catalog[fact_id] for fact_id in fact_ids],
            }
        )
    materialized["evidence_claims"] = claims
    return materialized

def _copy_package_source(source: SelectedSource, destination_root: Path) -> str:
    destination = destination_root / source.item.key
    destination.parent.mkdir(parents=True, exist_ok=True)

    # SelectedSource.text came from an exact UTF-8 byte snapshot. Writing through
    # text mode on Windows can translate every ``\n`` to ``\r\n`` and corrupt an
    # already-CRLF file into ``\r\r\n``. Re-encode and write bytes so the evidence
    # package is byte-for-byte identical to the selected source on every OS.
    data = source.text.encode("utf-8")
    if _digest(data) != source.sha256:
        raise AnalysisError(
            f"Selected evidence snapshot changed before packaging: {source.item.key}"
        )
    destination.write_bytes(data)
    if _digest(destination.read_bytes()) != source.sha256:
        raise AnalysisError(
            f"Packaged evidence hash mismatch: {source.item.key}"
        )
    return destination.relative_to(destination_root).as_posix()


def run_analysis(
    *,
    project_path: str,
    request: str,
    client: Any,
    model_router: Any,
) -> Dict[str, Any]:
    project_root = Path(project_path).resolve()
    if not project_root.is_dir():
        raise AnalysisError(f"Project root does not exist: {project_root}")
    request = request.strip()
    if not request:
        raise AnalysisError("Analysis request is empty.")

    # Inventory is captured before the current run directory exists, preventing
    # the analysis package from selecting its own request/output as evidence.
    all_inventory = [*_project_inventory(project_root), *_workspace_evidence_inventory()]
    full_inventory = sorted(
        all_inventory,
        key=lambda item: (
            0 if item.source_kind == "project" else 1,
            item.relative_path.casefold(),
        ),
    )
    if len(full_inventory) > MAX_INVENTORY_FILES:
        raise AnalysisError(
            "Eligible evidence inventory exceeds the fail-closed limit: "
            f"{len(full_inventory)} files > {MAX_INVENTORY_FILES} files. "
            "The Workspace will not silently truncate evidence."
        )
    candidates = _build_selection_candidates(full_inventory, request)
    if not candidates:
        raise AnalysisError("Deterministic source candidate discovery produced no files.")

    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-%f-UTC")
    request_id = _safe_id(request.splitlines()[0])
    run_dir = LOGS_ROOT / "analysis" / f"{stamp}-{request_id}"
    package_dir = run_dir / "package"
    package_dir.mkdir(parents=True, exist_ok=False)
    (package_dir / "REQUEST.txt").write_text(request + "\n", encoding="utf-8")
    inventory_payload = [
        {
            "key": item.key,
            "source_kind": item.source_kind,
            "relative_path": item.relative_path,
            "size_bytes": item.size_bytes,
            "modified_utc": item.modified_utc,
        }
        for item in full_inventory
    ]
    _write_json(package_dir / "01-inventory.json", {"files": inventory_payload})
    candidate_payload = [
        {
            "key": candidate.item.key,
            "source_kind": candidate.item.source_kind,
            "relative_path": candidate.item.relative_path,
            "size_bytes": candidate.item.size_bytes,
            "score": candidate.score,
            "matched_terms": list(candidate.matched_terms),
            "signals": list(candidate.signals),
        }
        for candidate in candidates
    ]
    _write_json(
        package_dir / "01-candidate-index.json",
        {
            "full_inventory_count": len(full_inventory),
            "candidate_count": len(candidates),
            "candidate_limit": MAX_SELECTION_CANDIDATES,
            "prompt_byte_limit": MAX_SELECTION_PROMPT_BYTES,
            "files": candidate_payload,
        },
    )
    inventory_by_key = {candidate.item.key: candidate.item for candidate in candidates}

    selection_model = model_router.resolve("investigation", prompt=request)
    feedback: List[str] = []
    selection: Dict[str, Any] = {}
    selected_items: List[InventoryFile] = []
    for attempt in range(1, 3):
        prompt = _selection_prompt(request, candidates, feedback)
        prompt_bytes = len(prompt.encode("utf-8"))
        try:
            raw = client.structured_chat(
                [{"role": "user", "content": prompt}],
                max_tokens=1800,
                temperature=0,
                response_format=_selection_schema(),
                model=selection_model,
                context_window=32768,
            )
            selection = _extract_json_object(raw)
            errors, selected_items = _validate_selection(selection, inventory_by_key)
        except Exception as error:
            errors = [f"{type(error).__name__}: {error}"]
            selection = {}
            selected_items = []
        _write_json(
            run_dir / f"selection-attempt-{attempt}.json",
            {
                "model": selection_model,
                "full_inventory_count": len(full_inventory),
                "candidate_count": len(candidates),
                "prompt_bytes": prompt_bytes,
                "client_metadata": getattr(client, "last_structured_response_metadata", {}),
                "response": selection,
                "validation_errors": errors,
            },
        )
        if not errors:
            break
        feedback = errors
    else:
        raise AnalysisError(
            "Source selection did not produce a valid complete evidence set: "
            + " | ".join(feedback)
        )

    selected_items, coverage_additions = _expand_selection_for_coverage(
        request=request,
        selected_items=selected_items,
        candidates=candidates,
    )
    selected = _read_selected(selected_items)
    _write_json(
        package_dir / "02-selection.json",
        {
            "model": selection_model,
            "model_selection": selection,
            "workspace_coverage_additions": coverage_additions,
            "required_roles": sorted(_required_selection_roles(request)),
            "total_selected_bytes": sum(item.item.size_bytes for item in selected),
            "selected": [
                {
                    "key": item.item.key,
                    "sha256": item.sha256,
                    "size_bytes": item.item.size_bytes,
                }
                for item in selected
            ],
        },
    )
    copied: List[str] = []
    for source in selected:
        copied.append(_copy_package_source(source, package_dir / "selected_source"))

    evidence_model = model_router.resolve("investigation", prompt=request)
    evidence_ledger = _build_evidence_ledger(
        request=request,
        selected=selected,
        client=client,
        model=evidence_model,
        run_dir=run_dir,
    )
    _write_json(package_dir / "03-evidence-ledger.json", evidence_ledger)

    decision_model = model_router.resolve("decision", prompt=request)
    feedback = []
    decision: Dict[str, Any] = {}
    for attempt in range(1, 3):
        prompt = _decision_prompt(request, selected, evidence_ledger, feedback)
        prompt_bytes = len(prompt.encode("utf-8"))
        try:
            raw = client.structured_chat(
                [{"role": "user", "content": prompt}],
                max_tokens=2600,
                temperature=0,
                response_format=_decision_schema(),
                model=decision_model,
                context_window=32768,
                progress_label="grounded decision",
            )
            decision = _extract_json_object(raw)
            errors = _validate_decision(
                decision,
                selected,
                project_root,
                evidence_ledger,
            )
        except Exception as error:
            errors = [f"{type(error).__name__}: {error}"]
            decision = {}
        _write_json(
            run_dir / f"decision-attempt-{attempt}.json",
            {
                "model": decision_model,
                "prompt_bytes": prompt_bytes,
                "client_metadata": getattr(
                    client, "last_structured_response_metadata", {}
                ),
                "response": decision,
                "validation_errors": errors,
            },
        )
        if not errors:
            break
        feedback = errors
    else:
        raise AnalysisError(
            "Decision did not produce a grounded valid result: " + " | ".join(feedback)
        )

    decision = _materialize_decision(decision, evidence_ledger)

    target_hashes: List[Dict[str, Any]] = []
    for operation in decision.get("target_operations", []):
        relative = _normalize_relative(operation["relative_path"])
        target = (project_root / relative).resolve()
        target_hashes.append(
            {
                "operation": operation["operation"],
                "relative_path": relative,
                "current_state": "PRESENT" if target.is_file() else "ABSENT",
                "current_sha256": _digest(target.read_bytes()) if target.is_file() else "ABSENT",
            }
        )

    final = {
        "analysis_schema_version": ANALYSIS_SCHEMA_VERSION,
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "project_root": str(project_root),
        "request_sha256": _digest(request.encode("utf-8")),
        "selection_model": selection_model,
        "decision_model": decision_model,
        "decision": decision,
        "target_baselines": target_hashes,
        "selected_evidence": [
            {
                "key": item.item.key,
                "source_kind": item.item.source_kind,
                "project_relative_path": (
                    item.item.relative_path if item.item.source_kind == "project" else ""
                ),
                "sha256": item.sha256,
                "size_bytes": item.item.size_bytes,
            }
            for item in selected
        ],
        "package_rule": (
            "This package is evidence only. It contains no generated implementation and "
            "authorizes no source mutation."
        ),
    }
    _write_json(package_dir / "03-analysis-result.json", final)

    manifest: List[Dict[str, Any]] = []
    for path in sorted(package_dir.rglob("*")):
        if not path.is_file():
            continue
        data = path.read_bytes()
        manifest.append(
            {
                "relative_path": path.relative_to(package_dir).as_posix(),
                "size_bytes": len(data),
                "sha256": _digest(data),
            }
        )
    _write_json(package_dir / "EVIDENCE-MANIFEST.json", {"files": manifest})

    zip_path = run_dir / f"ANALYSIS-PACKAGE-{stamp}.zip"
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(package_dir.rglob("*")):
            if path.is_file():
                archive.write(path, path.relative_to(package_dir).as_posix())

    print("\n" + "=" * 70)
    print("READ-ONLY ANALYSIS COMPLETE")
    print("=" * 70)
    print("Status: " + str(decision.get("status", "UNKNOWN")))
    print("Summary: " + str(decision.get("summary", "")))
    print("Selected complete files: " + str(len(selected)))
    print("Analysis package: " + str(zip_path))
    print("No project file was modified.")

    return {"run_dir": str(run_dir), "zip_path": str(zip_path), "result": final}
