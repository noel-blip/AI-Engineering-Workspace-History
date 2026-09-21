"""Bounded evidence discovery that scales by sequential complete-file chunking."""

from __future__ import annotations

import fnmatch
import json
import os
import re
import shutil
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence

from .constants import DEFAULT_CHUNK_BYTES, EVIDENCE_PROTOCOL_VERSION, EVIDENCE_ROLE_NAMES
from .errors import EvidenceError, ProviderProtocolError
from .io_utils import (
    atomic_write_json,
    canonical_json_bytes,
    decode_text,
    detect_newline,
    normalize_relative_path,
    safe_join,
    sha256_bytes,
    sha256_file,
)
from .models import EvidenceFile, EvidenceManifest, Fact, ProjectProfile, TaskRequest

_TOKEN_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]{2,}")
_SOURCE_ROLE_NAMES = {
    "scanner": ("scan", "scanner", "retriev", "media", "metadata", "repository", "fetch"),
    "data": ("entity", "dao", "database", "schema", "model", "mapping", "format"),
    "ui": ("screen", "ui", "view", "compose", "menu", "dialog", "player", "badge", "activity"),
    "resource": ("strings.xml", "values/", "res/"),
    "build": ("build.gradle", "settings.gradle", "gradle.properties", "libs.versions", "manifest.xml", "gradlew"),
    "documentation": ("project_state", "changelog", "knowledge_base", "investigation_log", "vision", "specification"),
    "runtime": ("logcat", "report", "runtime", "crash", "anr"),
}

if set(_SOURCE_ROLE_NAMES).union({"source"}) != set(EVIDENCE_ROLE_NAMES):
    raise RuntimeError("Evidence role taxonomy is inconsistent.")


@dataclass(frozen=True)
class InventoryRecord:
    key: str
    relative_path: str
    size_bytes: int
    sha256: str
    encoding: str
    newline: str
    role: str
    score: int
    score_reasons: List[str]
    symbol_names: List[str]
    referenced_symbols: List[str]


@dataclass(frozen=True)
class SourceRecord:
    record_number: int
    line_number: int
    text: str
    exact_sha256: str


@dataclass(frozen=True)
class SourceChunk:
    file_key: str
    relative_path: str
    chunk_index: int
    first_record: int
    last_record: int
    byte_count: int
    records: List[SourceRecord]


def _matches_exclude(path: str, patterns: Sequence[str]) -> bool:
    normalized = path.replace("\\", "/")
    return any(fnmatch.fnmatch(normalized, pattern) or fnmatch.fnmatch(Path(normalized).name, pattern) for pattern in patterns)


def _is_link_like(path: Path) -> bool:
    is_junction = getattr(os.path, "isjunction", None)
    return path.is_symlink() or bool(is_junction and is_junction(path))


def _read_supported_source(path: Path, relative: str) -> tuple[bytes, str, str]:
    try:
        data = path.read_bytes()
    except OSError as exc:
        raise EvidenceError(
            f"Evidence source could not be read: {relative}",
            details={"path": relative, "error_type": type(exc).__name__, "error": str(exc)},
        ) from exc
    try:
        text, encoding = decode_text(data)
    except UnicodeDecodeError as exc:
        raise EvidenceError(
            f"Unsupported or invalid source text: {relative}",
            details={"path": relative, "size_bytes": len(data), "reason": str(exc)},
        ) from exc
    return data, text, encoding


def _split_utf8_bounded(text: str, max_bytes: int) -> List[str]:
    if max_bytes < 1:
        raise EvidenceError("Evidence chunk size must be at least one byte.")
    if len(text.encode("utf-8")) <= max_bytes:
        return [text]
    segments: List[str] = []
    current: List[str] = []
    current_bytes = 0
    for character in text:
        encoded_size = len(character.encode("utf-8"))
        if encoded_size > max_bytes:
            raise EvidenceError("A single Unicode code point exceeds the configured evidence chunk size.")
        if current and current_bytes + encoded_size > max_bytes:
            segments.append("".join(current))
            current = []
            current_bytes = 0
        current.append(character)
        current_bytes += encoded_size
    if current:
        segments.append("".join(current))
    return segments


def _role_for(path: str) -> str:
    lower = path.casefold()
    for role, markers in _SOURCE_ROLE_NAMES.items():
        if any(marker in lower for marker in markers):
            return role
    return "source"


def _request_terms(request: TaskRequest) -> set[str]:
    text = " ".join([request.goal, *request.requested_roles, *request.success_criteria])
    return {token.casefold() for token in _TOKEN_RE.findall(text) if len(token) >= 3}


def _symbols(path: str, text: str) -> tuple[List[str], List[str]]:
    names = {Path(path).stem}
    for match in re.finditer(r"\b(?:class|object|interface|enum\s+class|fun|data\s+class)\s+([A-Za-z_][A-Za-z0-9_]*)", text):
        names.add(match.group(1))
    references = set()
    for match in re.finditer(r"\b(?:import\s+[A-Za-z0-9_.]*\.)?([A-Z][A-Za-z0-9_]{2,})\b", text):
        references.add(match.group(1))
    return sorted(names), sorted(references.difference(names))


def _score(path: str, text: str, terms: set[str], role: str, request: TaskRequest) -> tuple[int, List[str]]:
    path_lower = path.casefold()
    text_lower = text[:256 * 1024].casefold()
    score = 0
    reasons: List[str] = []
    for term in sorted(terms):
        if term in path_lower:
            score += 20
            reasons.append(f"path:{term}")
        elif term in text_lower:
            score += 3
            reasons.append(f"content:{term}")
    if role in request.requested_roles:
        score += 30
        reasons.append(f"requested-role:{role}")
    if role == "build" and any(word in request.goal.casefold() for word in ("build", "android", "apk", "gradle")):
        score += 12
        reasons.append("build-contract")
    if role == "documentation" and request.allow_project_documentation:
        score += 8
        reasons.append("documentation-requested")
    if any(forbidden.casefold() in path_lower for forbidden in request.forbidden_scope if forbidden):
        score -= 1000
        reasons.append("forbidden-scope")
    return score, reasons


class EvidenceCollector:
    def __init__(self, profile: ProjectProfile, request: TaskRequest, task_root: Path):
        self.profile = profile
        self.request = request
        self.project_root = Path(profile.project_root).resolve()
        self.task_root = task_root.resolve()
        self.evidence_root = self.task_root / "evidence"
        self.selected_copy_root = self.evidence_root / "selected_source"
        self.inventory: Dict[str, InventoryRecord] = {}

    def build_inventory(self) -> List[InventoryRecord]:
        if not self.project_root.is_dir():
            raise EvidenceError(f"Project root does not exist: {self.project_root}")
        extensions = {item.casefold() for item in self.profile.include_extensions}
        terms = _request_terms(self.request)
        records: Dict[str, InventoryRecord] = {}
        roots = list(self.profile.source_roots)
        for document in self.profile.document_paths:
            parent = str(Path(document).parent).replace("\\", "/")
            if parent not in roots:
                roots.append(parent or ".")

        seen_casefold: Dict[str, str] = {}
        for root_rel in roots:
            root_rel = "." if root_rel in ("", ".") else normalize_relative_path(root_rel)
            root = self.project_root if root_rel == "." else safe_join(self.project_root, root_rel)
            if not root.exists():
                continue
            if _is_link_like(root):
                raise EvidenceError(
                    f"Configured evidence root is a symlink or junction: {root_rel}",
                    details={"root": root_rel},
                )
            candidates = [root] if root.is_file() else root.rglob("*")
            for path in candidates:
                relative = path.relative_to(self.project_root).as_posix()
                if _matches_exclude(relative, self.profile.exclude_globs):
                    continue
                if _is_link_like(path):
                    raise EvidenceError(
                        f"Evidence source contains a symlink or junction: {relative}",
                        details={"path": relative},
                    )
                if not path.is_file():
                    continue
                if extensions and path.suffix.casefold() not in extensions and path.name.casefold() not in extensions:
                    continue
                collision_key = relative.casefold()
                previous = seen_casefold.get(collision_key)
                if previous is not None and previous != relative:
                    raise EvidenceError(
                        "Evidence source contains case-colliding paths.",
                        details={"first": previous, "second": relative},
                    )
                seen_casefold[collision_key] = relative
                data, text, encoding = _read_supported_source(path, relative)
                role = _role_for(relative)
                score, reasons = _score(relative, text, terms, role, self.request)
                names, references = _symbols(relative, text)
                key = sha256_bytes(relative.encode("utf-8"))[:16]
                records[relative] = InventoryRecord(
                    key=key,
                    relative_path=relative,
                    size_bytes=len(data),
                    sha256=sha256_bytes(data),
                    encoding=encoding,
                    newline=detect_newline(data),
                    role=role,
                    score=score,
                    score_reasons=reasons,
                    symbol_names=names,
                    referenced_symbols=references,
                )
        ordered = sorted(records.values(), key=lambda item: (-item.score, item.relative_path.casefold()))
        self.inventory = {item.key: item for item in ordered}
        atomic_write_json(self.evidence_root / "inventory.json", {
            "protocol_version": EVIDENCE_PROTOCOL_VERSION,
            "project_root": str(self.project_root),
            "count": len(ordered),
            "bytes": sum(item.size_bytes for item in ordered),
            "records": [asdict(item) for item in ordered],
        })
        return ordered

    def _controller_required_paths(self) -> List[str]:
        paths = set(self.request.adopt_existing_paths)
        paths.update(self.request.required_file_sha256)
        if self.request.allow_project_documentation:
            paths.update(self.profile.document_paths)
        if self.profile.build_wrapper:
            paths.add(self.profile.build_wrapper)
        return sorted(path.replace("\\", "/") for path in paths if path)

    def candidate_index(self, limit: int = 24, per_role: int = 2) -> List[InventoryRecord]:
        """Return a bounded shortlist with controller-required paths pinned exactly."""

        if not self.inventory:
            self.build_inventory()
        if limit < 1 or per_role < 1:
            raise EvidenceError("Candidate shortlist boundaries must be positive.")
        candidates = [item for item in self.inventory.values() if item.score > -1000]
        by_path = {item.relative_path: item for item in candidates}
        selected_keys: set[str] = set()
        missing_required_paths: List[str] = []
        for relative in self._controller_required_paths():
            item = by_path.get(relative)
            if item is None:
                missing_required_paths.append(relative)
            else:
                selected_keys.add(item.key)
        if missing_required_paths:
            raise EvidenceError(
                "Controller-required evidence paths are absent from the inventory.",
                details={"missing_paths": missing_required_paths},
            )
        for role in sorted(set(self.request.requested_roles)):
            role_candidates = [item for item in candidates if item.role == role]
            selected_keys.update(item.key for item in role_candidates[:per_role])
        if len(selected_keys) > limit:
            raise EvidenceError(
                "Controller-required candidate shortlist exceeds its configured boundary.",
                details={
                    "required_candidates": len(selected_keys),
                    "candidate_limit": limit,
                    "required_paths": self._controller_required_paths(),
                },
            )
        for item in candidates:
            if len(selected_keys) >= limit:
                break
            selected_keys.add(item.key)
        selected = [item for item in candidates if item.key in selected_keys]
        atomic_write_json(self.evidence_root / "candidate_index.json", {
            "candidate_limit": limit,
            "per_role": per_role,
            "count": len(selected),
            "controller_required_paths": self._controller_required_paths(),
            "records": [asdict(item) for item in selected],
        })
        return selected

    def complete_selection(self, selected_keys: Sequence[str]) -> EvidenceManifest:
        if not self.inventory:
            self.build_inventory()
        selected: Dict[str, InventoryRecord] = {}
        additions: List[Dict[str, str]] = []
        for key in selected_keys:
            if key not in self.inventory:
                raise ProviderProtocolError(f"Provider selected unknown evidence key: {key}")
            selected[key] = self.inventory[key]

        # Owner-guarded paths, project documents, and the build wrapper are controller-owned evidence.
        by_path = {item.relative_path: item for item in self.inventory.values()}
        for normalized in self._controller_required_paths():
            item = by_path.get(normalized)
            if item is None:
                raise EvidenceError(
                    "Controller-required evidence path disappeared after inventory.",
                    details={"path": normalized},
                )
            if item.key not in selected:
                selected[item.key] = item
                additions.append({"key": item.key, "path": item.relative_path, "reason": "controller-required-path"})

        missing_roles = []
        requested_roles = sorted(set(self.request.requested_roles))
        for role in requested_roles:
            if any(item.role == role for item in selected.values()):
                continue
            options = [item for item in self.inventory.values() if item.role == role and item.score > -1000]
            if options:
                item = options[0]
                selected[item.key] = item
                additions.append({"key": item.key, "path": item.relative_path, "reason": f"missing-role:{role}"})
            else:
                missing_roles.append(role)

        # Exact symbol-neighbor expansion is deliberately scope-sensitive.
        # Guarded/adoption tasks already identify the owner files whose current bytes
        # define the task boundary. Expanding recursively from every model-selected
        # document or integration surface can pull in the entire application graph,
        # so guarded tasks do not perform automatic symbol-neighbor expansion. General
        # investigation tasks retain the existing two-hop behavior.
        symbol_to_items: Dict[str, List[InventoryRecord]] = {}
        for item in self.inventory.values():
            for symbol in item.symbol_names:
                symbol_to_items.setdefault(symbol, []).append(item)

        guarded_paths = sorted({
            *(path.replace("\\", "/") for path in self.request.adopt_existing_paths if path),
            *(path.replace("\\", "/") for path in self.request.required_file_sha256 if path),
        })
        if guarded_paths:
            expansion_mode = "guarded-owner-no-hop"
            max_hops = 0
            frontier = []
        else:
            expansion_mode = "general-two-hop"
            max_hops = 2
            frontier = list(selected.values())

        for hop in range(1, max_hops + 1):
            next_frontier: List[InventoryRecord] = []
            for item in frontier:
                for symbol in item.referenced_symbols:
                    matches = symbol_to_items.get(symbol, [])
                    if len(matches) != 1:
                        continue
                    neighbor = matches[0]
                    if neighbor.score <= -1000 or neighbor.key in selected:
                        continue
                    selected[neighbor.key] = neighbor
                    next_frontier.append(neighbor)
                    additions.append({
                        "key": neighbor.key,
                        "path": neighbor.relative_path,
                        "reason": f"{expansion_mode}:symbol-hop-{hop}:{symbol}<-{item.relative_path}",
                    })
            frontier = next_frontier
            if not frontier:
                break

        ordered = sorted(selected.values(), key=lambda item: (-item.score, item.relative_path.casefold()))
        total_bytes = sum(item.size_bytes for item in ordered)
        if missing_roles:
            raise EvidenceError("Required evidence roles could not be found.", details={"missing_roles": missing_roles})
        if len(ordered) > self.request.max_selected_files or total_bytes > self.request.max_selected_bytes:
            raise EvidenceError(
                "Complete evidence exceeds the configured task boundary; no source is truncated.",
                details={
                    "selected_files": len(ordered),
                    "selected_bytes": total_bytes,
                    "max_selected_files": self.request.max_selected_files,
                    "max_selected_bytes": self.request.max_selected_bytes,
                    "ordered_paths": [item.relative_path for item in ordered],
                },
            )

        evidence_files = [
            EvidenceFile(
                key=item.key,
                relative_path=item.relative_path,
                sha256=item.sha256,
                size_bytes=item.size_bytes,
                role=item.role,
                reason="model-selected" if item.key in selected_keys else next(
                    (entry["reason"] for entry in additions if entry["key"] == item.key), "deterministic-coverage"
                ),
                encoding=item.encoding,
                newline=item.newline,
            )
            for item in ordered
        ]
        manifest = EvidenceManifest(
            task_id=self.request.task_id,
            project_root=str(self.project_root),
            inventory_count=len(self.inventory),
            inventory_bytes=sum(item.size_bytes for item in self.inventory.values()),
            selected=evidence_files,
            missing_roles=[],
            additions=additions,
        )
        manifest.manifest_sha256 = sha256_bytes(canonical_json_bytes({
            "task_id": manifest.task_id,
            "project_root": manifest.project_root,
            "inventory_count": manifest.inventory_count,
            "inventory_bytes": manifest.inventory_bytes,
            "selected": [asdict(item) for item in manifest.selected],
            "missing_roles": manifest.missing_roles,
            "additions": manifest.additions,
        }))
        self._copy_selected(manifest)
        atomic_write_json(self.evidence_root / "selection_manifest.json", asdict(manifest))
        return manifest

    def _copy_selected(self, manifest: EvidenceManifest) -> None:
        self.evidence_root.mkdir(parents=True, exist_ok=True)
        stage = Path(tempfile.mkdtemp(prefix=".selected_source.stage-", dir=str(self.evidence_root)))
        try:
            for item in manifest.selected:
                source = safe_join(self.project_root, item.relative_path)
                if _is_link_like(source) or not source.is_file():
                    raise EvidenceError(f"Selected source is missing or link-like: {item.relative_path}")
                try:
                    source_hash = sha256_file(source)
                except OSError as exc:
                    raise EvidenceError(
                        f"Selected source could not be read: {item.relative_path}",
                        details={"path": item.relative_path, "error_type": type(exc).__name__, "error": str(exc)},
                    ) from exc
                if source_hash != item.sha256:
                    raise EvidenceError(f"Selected source changed during acquisition: {item.relative_path}")
                destination = safe_join(stage, item.relative_path)
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source, destination, follow_symlinks=False)
                if _is_link_like(source) or sha256_file(source) != item.sha256:
                    raise EvidenceError(f"Selected source changed during acquisition: {item.relative_path}")
                if sha256_file(destination) != item.sha256:
                    raise EvidenceError(f"Selected source copy hash mismatch: {item.relative_path}")
            previous = self.evidence_root / ".selected_source.previous"
            if previous.exists():
                shutil.rmtree(previous)
            if self.selected_copy_root.exists():
                os.replace(self.selected_copy_root, previous)
            try:
                os.replace(stage, self.selected_copy_root)
            except Exception:
                if previous.exists() and not self.selected_copy_root.exists():
                    os.replace(previous, self.selected_copy_root)
                raise
            if previous.exists():
                shutil.rmtree(previous)
        except Exception:
            if stage.exists():
                shutil.rmtree(stage, ignore_errors=True)
            raise

    def chunks_for(
        self,
        item: EvidenceFile,
        chunk_bytes: int = DEFAULT_CHUNK_BYTES,
        max_records: Optional[int] = None,
    ) -> List[SourceChunk]:
        source = safe_join(self.selected_copy_root, item.relative_path)
        data = source.read_bytes()
        if sha256_bytes(data) != item.sha256:
            raise EvidenceError(f"Selected source snapshot drifted: {item.relative_path}")
        try:
            text, _ = decode_text(data)
        except UnicodeDecodeError as exc:
            raise EvidenceError(f"Selected source snapshot is no longer supported text: {item.relative_path}") from exc
        if chunk_bytes < 1:
            raise EvidenceError("Evidence chunk size must be at least one byte.")
        if max_records is not None and max_records < 1:
            raise EvidenceError("Evidence chunk record limit must be at least one record.")
        lines = text.splitlines(keepends=True)
        if text and not lines:
            lines = [text]
        records: List[SourceRecord] = []
        record_number = 1
        for line_number, line in enumerate(lines, start=1):
            for segment in _split_utf8_bounded(line, chunk_bytes):
                records.append(SourceRecord(
                    record_number=record_number,
                    line_number=line_number,
                    text=segment,
                    exact_sha256=sha256_bytes(segment.encode("utf-8")),
                ))
                record_number += 1
        chunks: List[SourceChunk] = []
        current: List[SourceRecord] = []
        current_bytes = 0
        for record in records:
            record_bytes = len(record.text.encode("utf-8"))
            if current and (
                current_bytes + record_bytes > chunk_bytes
                or (max_records is not None and len(current) >= max_records)
            ):
                chunks.append(SourceChunk(
                    file_key=item.key,
                    relative_path=item.relative_path,
                    chunk_index=len(chunks) + 1,
                    first_record=current[0].record_number,
                    last_record=current[-1].record_number,
                    byte_count=current_bytes,
                    records=current,
                ))
                current = []
                current_bytes = 0
            current.append(record)
            current_bytes += record_bytes
        if current or not chunks:
            chunks.append(SourceChunk(
                file_key=item.key,
                relative_path=item.relative_path,
                chunk_index=len(chunks) + 1,
                first_record=current[0].record_number if current else 0,
                last_record=current[-1].record_number if current else 0,
                byte_count=current_bytes,
                records=current,
            ))
        return chunks

    def validate_facts(self, item: EvidenceFile, chunks: Sequence[SourceChunk], raw_facts: Sequence[Mapping[str, Any]]) -> List[Fact]:
        record_map: Dict[int, SourceRecord] = {}
        for chunk in chunks:
            for record in chunk.records:
                record_map[record.record_number] = record
        result: List[Fact] = []
        seen_ranges: set[tuple[int, int, str]] = set()
        for index, raw in enumerate(raw_facts, start=1):
            try:
                start = int(raw["start_record"])
                end = int(raw["end_record"])
                claim = str(raw["claim"]).strip()
            except (KeyError, TypeError, ValueError) as exc:
                raise ProviderProtocolError(f"Invalid fact response for {item.relative_path}: {raw}") from exc
            if not claim or start < 1 or end < start or any(number not in record_map for number in range(start, end + 1)):
                raise ProviderProtocolError(f"Invalid fact record range {start}-{end} for {item.relative_path}")
            fingerprint = (start, end, claim.casefold())
            if fingerprint in seen_ranges:
                raise ProviderProtocolError(f"Duplicate fact response for {item.relative_path}: {fingerprint}")
            seen_ranges.add(fingerprint)
            excerpt = "".join(record_map[number].text for number in range(start, end + 1)).encode("utf-8")
            fact_id = sha256_bytes(f"{item.key}:{start}:{end}:{claim}".encode("utf-8"))[:20]
            result.append(Fact(
                fact_id=fact_id,
                file_key=item.key,
                start_record=start,
                end_record=end,
                claim=claim,
                excerpt_sha256=sha256_bytes(excerpt),
            ))
        return result
