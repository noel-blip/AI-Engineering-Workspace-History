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


ANALYSIS_SCHEMA_VERSION = "1.0"
MAX_INVENTORY_FILES = 10000
MAX_SELECTION_CANDIDATES = 180
MAX_SELECTION_PROMPT_BYTES = 96 * 1024
MAX_SELECTED_FILES = 24
MAX_SELECTED_BYTES = 64 * 1024
MAX_FILE_BYTES = 512 * 1024
MAX_CONTENT_SCAN_BYTES = 256 * 1024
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


def _is_localized_strings_resource(item: InventoryFile) -> bool:
    path = item.relative_path.replace("\\", "/").casefold()
    return bool(re.search(r"(?:^|/)res/values-[^/]+/strings\.xml$", path))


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

    if _is_localized_strings_resource(item) and not localization_requested:
        return (-100000, (), ("localized-resource-suppressed",), content)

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
        score -= 80 * len(negative_hits)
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
        score += 4
        signals.append("workspace-evidence")
    if "/build/reports/" in ("/" + relative):
        score -= 18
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
    request_terms = _request_terms(request)
    negative_terms = _negative_request_terms(request)
    localization_requested = _localization_explicitly_requested(request)

    scored: list[tuple[InventoryFile, int, tuple[str, ...], tuple[str, ...], str]] = []
    for item in items:
        score, matched, signals, content = _candidate_score(
            item,
            request_terms,
            negative_terms,
            localization_requested=localization_requested,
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

    # Preserve all canonical project documents while keeping one deterministic,
    # bounded candidate index for the local model.
    mandatory_keys = {
        row[0].key
        for row in promoted
        if row[0].relative_path.casefold().endswith(
            ("project_state.md", "knowledge_base.md", "investigation_log.md", "changelog.md", "vision.md", "workspace_specification.md")
        )
    }
    chosen: list[tuple[InventoryFile, int, tuple[str, ...], tuple[str, ...], str]] = []
    chosen_keys: set[str] = set()

    for row in promoted:
        if row[0].key in mandatory_keys and row[0].key not in chosen_keys:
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


def _selection_prompt(
    request: str,
    candidates: Sequence[SelectionCandidate],
    feedback: Sequence[str],
) -> str:
    index = [
        {
            "key": candidate.item.key,
            "bytes": candidate.item.size_bytes,
            "score": candidate.score,
            "matched_terms": list(candidate.matched_terms),
            "signals": list(candidate.signals),
        }
        for candidate in candidates
    ]
    prompt = (
        "You are the UNDERSTAND source-selection gate in a read-only engineering "
        "workspace. Select the smallest complete set of files required to investigate "
        "the owner's request. Choose only exact keys from the supplied bounded candidate "
        "index. The complete repository inventory was retained separately as evidence; "
        "this candidate index was deterministically reduced using path, content, canonical "
        "resource, documentation, and reference-neighbor signals. Prefer complete "
        "implementation flow coverage: entry/call site, data model, storage, API/framework "
        "contract, UI surface, build configuration, and exact runtime evidence when relevant. "
        "Do not guess a root cause and do not propose code. The combined selected size must "
        f"remain at or below {MAX_SELECTED_BYTES} bytes. Return JSON only.\n\n"
        f"OWNER REQUEST\n{request}\n\nBOUNDED CANDIDATE INDEX\n"
        + json.dumps(index, ensure_ascii=False, indent=2)
        + "\n\nPREVIOUS VALIDATION FEEDBACK\n"
        + json.dumps(list(feedback), ensure_ascii=False, indent=2)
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
                        "key": {"type": "string", "minLength": 1},
                        "exact_excerpt": {"type": "string", "minLength": 1},
                    },
                    "required": ["claim", "key", "exact_excerpt"],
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


def _decision_prompt(request: str, selected: Sequence[SelectedSource], feedback: Sequence[str]) -> str:
    package = [
        {
            "key": source.item.key,
            "source_kind": source.item.source_kind,
            "project_relative_path": (
                source.item.relative_path if source.item.source_kind == "project" else ""
            ),
            "sha256": source.sha256,
            "complete_text": source.text,
        }
        for source in selected
    ]
    return (
        "You are the DECIDE gate in an evidence-first engineering workspace. You are "
        "read-only. Determine whether the complete supplied evidence justifies a "
        "bounded change contract. Do not write code, patches, replacement snippets, or "
        "invent APIs. Every factual claim must cite one supplied key and an exact excerpt "
        "copied from that file. A replace_file target must be a supplied project file. A "
        "create_file target may be new but must be justified by supplied architecture. "
        "Use BLOCKED_MISSING_EVIDENCE whenever a root cause, integration surface, API "
        "contract, runtime state, or success criterion is not proven. READY_FOR_CONTRACT "
        "requires one exact target scope, exact build task/artifact, desktop checks, any "
        "necessary grouped device checks, and a precise GOAL_ACHIEVED condition. Return "
        "JSON only.\n\nOWNER REQUEST\n"
        + request
        + "\n\nCOMPLETE VERIFIED SOURCE PACKAGE\n"
        + json.dumps(package, ensure_ascii=False, indent=2)
        + "\n\nPREVIOUS VALIDATION FEEDBACK\n"
        + json.dumps(list(feedback), ensure_ascii=False, indent=2)
    )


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
) -> List[str]:
    errors: List[str] = []
    status = str(response.get("status", "")).strip().upper()
    if status not in {"READY_FOR_CONTRACT", "BLOCKED_MISSING_EVIDENCE", "NO_CHANGE"}:
        errors.append("status is invalid.")
    if not str(response.get("summary", "")).strip():
        errors.append("summary is empty.")

    corpora = {source.item.key: source.text for source in selected}
    claims = response.get("evidence_claims")
    if not isinstance(claims, list):
        errors.append("evidence_claims must be a list.")
        claims = []
    for index, claim in enumerate(claims, start=1):
        if not isinstance(claim, dict):
            errors.append(f"evidence_claims[{index}] must be an object.")
            continue
        key = str(claim.get("key", "")).strip()
        excerpt = str(claim.get("exact_excerpt", "")).strip()
        if key not in corpora:
            errors.append(f"evidence_claims[{index}] key is not selected evidence.")
        elif not excerpt or excerpt not in corpora[key]:
            errors.append(f"evidence_claims[{index}] excerpt is not exact source text.")
        if not str(claim.get("claim", "")).strip():
            errors.append(f"evidence_claims[{index}] claim is empty.")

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

    selected = _read_selected(selected_items)
    _write_json(
        package_dir / "02-selection.json",
        {
            "model": selection_model,
            "selection": selection,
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

    decision_model = model_router.resolve("decision", prompt=request)
    feedback = []
    decision: Dict[str, Any] = {}
    for attempt in range(1, 3):
        prompt = _decision_prompt(request, selected, feedback)
        try:
            raw = client.structured_chat(
                [{"role": "user", "content": prompt}],
                max_tokens=2600,
                temperature=0,
                response_format=_decision_schema(),
                model=decision_model,
                context_window=32768,
            )
            decision = _extract_json_object(raw)
            errors = _validate_decision(decision, selected, project_root)
        except Exception as error:
            errors = [f"{type(error).__name__}: {error}"]
            decision = {}
        _write_json(
            run_dir / f"decision-attempt-{attempt}.json",
            {
                "model": decision_model,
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
