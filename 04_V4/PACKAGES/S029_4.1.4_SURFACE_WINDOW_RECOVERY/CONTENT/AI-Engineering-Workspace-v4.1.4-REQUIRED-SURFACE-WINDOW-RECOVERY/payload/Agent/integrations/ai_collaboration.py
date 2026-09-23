import hashlib
import json
import math
import os
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from support.source_finder import read_file as read_source_file
from engines.code_review_engine import CodeReviewEngine
from integrations.openwebui_client import StructuredRequestTimeout
from support.strict_policy import (
    deterministic_decision_contract,
    fail_closed_message,
    StrictPolicyViolation,
)


@dataclass
class EvidenceRecord:
    evidence_id: str
    name: str
    path: str
    lines: List[str]
    total_lines: int
    required_for_decision: bool = False
    selection_reason: str = "supporting"
    source_line_start: int = 1
    artifact_kind: str = "source"
    relevance_score: int = 0
    matched_terms: List[str] = field(default_factory=list)
    focus_source_lines: List[int] = field(default_factory=list)
    runtime_source_frame_lines: List[int] = field(default_factory=list)
    coverage_tags: List[str] = field(default_factory=list)
    # Exact source excerpts verified directly from the current project file.
    # These supplemental ranges let deterministic checkpoint recovery repair
    # an old, poorly centered evidence window without changing the record
    # fingerprint or discarding otherwise valid checkpoints.
    verified_source_ranges: Dict[str, List[str]] = field(
        default_factory=dict, repr=False
    )

    @property
    def source_line_end(self) -> int:
        if not self.lines:
            return self.source_line_start - 1
        return self.source_line_start + len(self.lines) - 1

    @property
    def truncated(self) -> bool:
        return (
            self.source_line_start > 1
            or self.source_line_end < self.total_lines
        )

    @staticmethod
    def _range_key(line_start: int, line_end: int) -> str:
        return f"{int(line_start)}:{int(line_end)}"

    def add_verified_source_range(
        self,
        line_start: int,
        line_end: int,
        lines: List[str],
    ) -> None:
        if line_end < line_start or len(lines) != line_end - line_start + 1:
            return
        self.verified_source_ranges[self._range_key(line_start, line_end)] = (
            list(lines)
        )

    def contains_source_range(self, line_start: int, line_end: int) -> bool:
        if line_end < line_start:
            return False
        in_primary_window = (
            bool(self.lines)
            and line_start >= self.source_line_start
            and line_end <= self.source_line_end
        )
        if in_primary_window:
            return True
        for key in self.verified_source_ranges:
            try:
                verified_start, verified_end = (
                    int(value) for value in key.split(":", 1)
                )
            except (TypeError, ValueError):
                continue
            if line_start >= verified_start and line_end <= verified_end:
                return True
        return False

    def excerpt(self, line_start: int, line_end: int) -> List[str]:
        if (
            bool(self.lines)
            and line_start >= self.source_line_start
            and line_end <= self.source_line_end
            and line_end >= line_start
        ):
            offset_start = line_start - self.source_line_start
            offset_end = line_end - self.source_line_start + 1
            return self.lines[offset_start:offset_end]
        for key, verified_lines in self.verified_source_ranges.items():
            try:
                verified_start, verified_end = (
                    int(value) for value in key.split(":", 1)
                )
            except (TypeError, ValueError):
                continue
            if line_start < verified_start or line_end > verified_end:
                continue
            offset_start = line_start - verified_start
            offset_end = line_end - verified_start + 1
            return list(verified_lines[offset_start:offset_end])
        return []


@dataclass
class DecisionAttempt:
    attempt_number: int
    package: Optional[Dict[str, Any]] = None
    validation_errors: List[str] = field(default_factory=list)


class AICollaborationLayer:
    """Creates and verifies structured AI outputs from project evidence."""

    MAX_DECISION_FILES = 10
    MAX_EVIDENCE_RECORDS = 12
    DECISION_WINDOW_LINE_LIMIT = 72
    MAX_WINDOWS_PER_FILE = 3
    MIN_SOURCE_RELEVANCE_SCORE = 18
    MIN_SUPPORTING_RELEVANCE_SCORE = 10
    PROJECT_CONTEXT_MAX_CHARS = 1800
    GOAL_MAX_CHARS = 6500
    MAX_OUTPUT_TOKENS = 3200
    MAX_STAGE_B_OUTPUT_TOKENS = 4096
    MIN_REPAIR_OUTPUT_TOKENS = 900
    MAX_REPAIR_OUTPUT_TOKENS = 2048
    FACT_EXTRACTION_OUTPUT_TOKENS = 900
    MIN_STAGE_A_OUTPUT_TOKENS = 700
    MAX_STAGE_A_OUTPUT_TOKENS = 1200
    MAX_STAGE_A_ESTIMATED_INPUT_TOKENS = 3600
    MAX_JSON_PROTOCOL_ATTEMPTS = 2

    # v2.0.0 keeps the compatible v1.5.6 Stage-A checkpoint key while
    # replacing Phase-7 model-owned synthesis with a deterministic decision
    # compiler. Exact source blocks establish the state transition, target,
    # bounded operation, risks, rollback, and verification contract. Local
    # models remain available for general tasks but cannot stall this proven
    # architecture pattern or override its evidence contract.
    CONTEXT_WINDOW_OPTIONS = (8192, 12288, 16384)
    MAX_CONTEXT_WINDOW = 16384
    TOKEN_SAFETY_MARGIN = 768
    CONSERVATIVE_CHARS_PER_TOKEN = 3.0
    CHECKPOINT_VERSION = "1.5.6"
    MAX_HARD_TIMEOUT_SECONDS = 3600
    MIN_HARD_TIMEOUT_SECONDS = 600
    MIN_IDLE_TIMEOUT_SECONDS = 240
    MAX_IDLE_TIMEOUT_SECONDS = 900
    MAX_MERGED_EVIDENCE_LINES = 120
    REPAIR_CONTEXT_LINES = 5
    REPAIR_FALLBACK_LINES = 100
    MAX_REFERENCE_LINES = 100
    DETERMINISTIC_FACT_CONTEXT_RADIUS = 3
    DETERMINISTIC_FACT_CODE_CHARS = 210

    DECISION_JSON_SCHEMA = {
        "type": "object",
        "additionalProperties": False,
        "required": ["analysis", "plan"],
        "properties": {
            "analysis": {
                "type": "object",
                "additionalProperties": False,
                "required": [
                    "evidence_summary", "evidence_references", "root_cause",
                    "risks", "tradeoffs", "implementation_strategy",
                    "assumptions", "unknowns", "confidence",
                ],
                "properties": {
                    "evidence_summary": {"type": "string", "maxLength": 700},
                    "evidence_references": {
                        "type": "array",
                        "maxItems": 12,
                        "items": {
                            "type": "object",
                            "additionalProperties": False,
                            "required": [
                                "evidence_id", "line_start", "line_end", "claim"
                            ],
                            "properties": {
                                "evidence_id": {"type": "string"},
                                "line_start": {"type": "integer"},
                                "line_end": {"type": "integer"},
                                "claim": {"type": "string", "maxLength": 240},
                            },
                        },
                    },
                    "root_cause": {
                        "type": "array", "maxItems": 4, "items": {"type": "string", "maxLength": 240}
                    },
                    "risks": {
                        "type": "array", "maxItems": 4, "items": {"type": "string", "maxLength": 240}
                    },
                    "tradeoffs": {
                        "type": "array", "maxItems": 4, "items": {"type": "string", "maxLength": 240}
                    },
                    "implementation_strategy": {
                        "type": "array", "maxItems": 4, "items": {"type": "string", "maxLength": 240}
                    },
                    "assumptions": {
                        "type": "array", "maxItems": 4, "items": {"type": "string", "maxLength": 240}
                    },
                    "unknowns": {
                        "type": "array", "maxItems": 4, "items": {"type": "string", "maxLength": 240}
                    },
                    "confidence": {
                        "type": "string",
                        "enum": ["LOW", "MEDIUM", "HIGH"],
                    },
                },
            },
            "plan": {
                "type": "object",
                "additionalProperties": False,
                "required": [
                    "change_required", "verification_only", "decision_reason",
                    "summary", "target_evidence_ids", "implementation_tasks",
                    "verification_plan", "rollback_plan", "risks",
                    "expected_outcome", "estimated_impact",
                ],
                "properties": {
                    "change_required": {"type": "boolean"},
                    "verification_only": {"type": "boolean"},
                    "decision_reason": {"type": "string", "maxLength": 700},
                    "summary": {"type": "string", "maxLength": 500},
                    "target_evidence_ids": {
                        "type": "array", "maxItems": 8, "items": {"type": "string", "maxLength": 16}
                    },
                    "implementation_tasks": {
                        "type": "array", "maxItems": 6, "items": {"type": "string", "maxLength": 240}
                    },
                    "verification_plan": {
                        "type": "array", "maxItems": 10, "items": {"type": "string", "maxLength": 240}
                    },
                    "rollback_plan": {
                        "type": "array", "maxItems": 4, "items": {"type": "string", "maxLength": 240}
                    },
                    "risks": {
                        "type": "array", "maxItems": 4, "items": {"type": "string", "maxLength": 240}
                    },
                    "expected_outcome": {"type": "string", "maxLength": 600},
                    "estimated_impact": {
                        "type": "string",
                        "enum": ["LOW", "MEDIUM", "HIGH"],
                    },
                },
            },
        },
    }

    FACT_EXTRACTION_JSON_SCHEMA = {
        "type": "object",
        "additionalProperties": False,
        "required": ["facts", "unknowns"],
        "properties": {
            "facts": {
                "type": "array",
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": [
                        "evidence_id", "line_start", "line_end",
                        "surface", "fact",
                    ],
                    "properties": {
                        "evidence_id": {"type": "string"},
                        "line_start": {"type": "integer"},
                        "line_end": {"type": "integer"},
                        "surface": {"type": "string"},
                        "fact": {"type": "string"},
                    },
                },
            },
            "unknowns": {
                "type": "array", "items": {"type": "string"}
            },
        },
    }

    DECISION_CONTEXT_TERMS = {
        "add",
        "analyze",
        "change",
        "compare",
        "create",
        "debug",
        "edit",
        "explain",
        "fix",
        "implement",
        "inside",
        "inspect",
        "investigate",
        "modify",
        "refactor",
        "remove",
        "rename",
        "replace",
        "review",
        "target",
        "update",
        "within",
    }

    VERIFICATION_CONTEXT_TERMS = {
        "artifact",
        "build",
        "exists",
        "hash",
        "integrity",
        "present",
        "sha-256",
        "verify",
        "verification",
        "zip",
    }

    @staticmethod
    def _filename_context_lines(
        goal: str,
        filename: str,
    ) -> List[str]:
        normalized_name = filename.strip().lower()
        if not normalized_name:
            return []

        return [
            line.strip().lower()
            for line in goal.splitlines()
            if normalized_name in line.lower()
        ]

    @classmethod
    def _is_decision_file_reference(
        cls,
        goal: str,
        filename: str,
    ) -> bool:
        """Classify whether an explicit file belongs in DECIDE evidence.

        Project records named only for final documentation, learning, build,
        artifact checks, or Git closure are lifecycle outputs, not root-cause
        evidence. Source artifacts named in investigation/change sentences
        remain required decision evidence.
        """

        contexts = cls._filename_context_lines(goal, filename)
        if not contexts:
            return False

        is_documentation = filename.lower().endswith(".md")
        lifecycle_markers = {
            "after", "changelog", "closure", "documentation", "docs",
            "evaluation", "final", "git", "learning", "record", "report",
            "success", "update", "upon", "when",
        }

        for context in contexts:
            words = set(
                context.replace(":", " ")
                .replace(",", " ")
                .replace(".", " ")
                .replace("(", " ")
                .replace(")", " ")
                .replace("/", " ")
                .split()
            )

            if is_documentation and words.intersection(lifecycle_markers):
                direct_document_analysis = words.intersection(
                    {"analyze", "inspect", "review", "read", "repair"}
                )
                if not direct_document_analysis:
                    continue

            if words.intersection(cls.DECISION_CONTEXT_TERMS):
                return True

        verification_only = all(
            any(term in context for term in cls.VERIFICATION_CONTEXT_TERMS)
            or (
                is_documentation
                and any(marker in context for marker in lifecycle_markers)
            )
            for context in contexts
        )
        if verification_only:
            return False

        return not is_documentation

    @staticmethod
    def _is_documentation_path(path: str) -> bool:
        return str(path).lower().endswith(".md")

    @staticmethod
    def _goal_requires_source_evidence(goal: str) -> bool:
        lower = (goal or "").lower()
        markers = (
            "fix", "debug", "defect", "crash", "regression", "root cause",
            "implement", "modify", "source", "navigation", "route",
            "destination", "behavior", "logic", "live-disable", "live disable",
        )
        return any(marker in lower for marker in markers)

    @staticmethod
    def _select_line_window(
        all_lines: List[str],
        match_lines: List[int],
        line_limit: int,
    ) -> tuple[int, List[str]]:
        if not all_lines:
            return 1, []
        if len(all_lines) <= line_limit:
            return 1, list(all_lines)

        valid_matches = sorted(
            line for line in match_lines if 1 <= int(line) <= len(all_lines)
        )
        if not valid_matches:
            return 1, list(all_lines[:line_limit])

        best_start = 1
        best_count = -1
        for anchor in valid_matches:
            candidate_start = max(1, anchor - line_limit // 3)
            candidate_start = min(
                candidate_start,
                len(all_lines) - line_limit + 1,
            )
            candidate_end = candidate_start + line_limit - 1
            count = sum(
                candidate_start <= line <= candidate_end
                for line in valid_matches
            )
            if count > best_count:
                best_count = count
                best_start = candidate_start

        end = best_start + line_limit - 1
        return best_start, list(all_lines[best_start - 1 : end])

    @staticmethod
    def _is_phase7_runtime_crash_goal(goal: str) -> bool:
        lower = (goal or "").lower()
        return (
            any(marker in lower for marker in ("runtime crash", "fatal exception", "logcat"))
            and any(marker in lower for marker in ("collector mode", "app crash", "crashed"))
        )

    @classmethod
    def _required_architecture_coverage(cls, goal: str) -> List[str]:
        lower = (goal or "").lower()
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
            required.extend(
                [
                    "preference_declaration",
                    "preference_write_path",
                    "preference_observation_path",
                    "navigation_graph",
                    "live_destination_transition",
                    "online_home_reachability",
                ]
            )
        if cls._is_phase7_runtime_crash_goal(goal):
            required.extend([
                "runtime_fatal_exception",
                "runtime_stack_trace",
                "runtime_source_frame",
            ])
        return list(dict.fromkeys(required))

    @staticmethod
    def _select_line_windows(
        all_lines: List[str],
        focus_lines: List[int],
        line_limit: int,
        max_windows: int,
    ) -> List[tuple[int, List[str]]]:
        if not all_lines:
            return []
        if len(all_lines) <= line_limit:
            return [(1, list(all_lines))]

        anchors = sorted(
            {
                int(line)
                for line in focus_lines
                if 1 <= int(line) <= len(all_lines)
            }
        )
        if not anchors:
            return [(1, list(all_lines[:line_limit]))]

        candidates: List[tuple[int, int, int]] = []
        seen_starts = set()
        for anchor in anchors:
            start = max(1, anchor - line_limit // 2)
            start = min(start, len(all_lines) - line_limit + 1)
            if start in seen_starts:
                continue
            seen_starts.add(start)
            end = start + line_limit - 1
            covered = sum(start <= line <= end for line in anchors)
            candidates.append((covered, start, end))

        candidates.sort(key=lambda item: (-item[0], item[1]))
        chosen: List[tuple[int, int]] = []
        for _, start, end in candidates:
            if len(chosen) >= max_windows:
                break
            # Avoid near-duplicate windows while allowing distinct regions in
            # one large source file.
            overlap = False
            for chosen_start, chosen_end in chosen:
                intersection = max(
                    0,
                    min(end, chosen_end) - max(start, chosen_start) + 1,
                )
                if intersection >= line_limit // 2:
                    overlap = True
                    break
            if not overlap:
                chosen.append((start, end))

        chosen.sort()
        return [
            (start, list(all_lines[start - 1 : end]))
            for start, end in chosen
        ]

    @classmethod
    def validate_evidence_adequacy(
        cls,
        records: List[EvidenceRecord],
        goal: str,
    ) -> List[str]:
        errors: List[str] = []
        if not records:
            return ["No readable decision evidence was selected."]

        if not cls._goal_requires_source_evidence(goal):
            return errors

        source_records = [
            record
            for record in records
            if record.artifact_kind != "documentation"
        ]
        if not source_records:
            errors.append(
                "DECIDE requires implementation evidence, but only project "
                "documentation was selected."
            )
            return errors

        strongest = max(record.relevance_score for record in source_records)
        explicit_source = any(
            "explicit" in record.selection_reason
            for record in source_records
        )
        if strongest < cls.MIN_SOURCE_RELEVANCE_SCORE and not explicit_source:
            errors.append(
                "Selected source evidence is below the minimum relevance "
                "threshold; investigation must expand before DECIDE."
            )

        if not any(record.required_for_decision for record in source_records):
            errors.append(
                "No implementation artifact is marked as required decision "
                "evidence."
            )

        required_coverage = cls._required_architecture_coverage(goal)
        covered = {
            tag
            for record in source_records
            for tag in record.coverage_tags
        }
        missing = [tag for tag in required_coverage if tag not in covered]
        if missing:
            errors.append(
                "Supplied source-line windows do not cover required "
                "architecture surfaces: " + ", ".join(missing) + "."
            )

        return errors

    def __init__(self, client, model_router):
        self.client = client
        self.model_router = model_router
        self._last_decision_package: Optional[Dict[str, Any]] = None
        self._last_validated_facts: List[Dict[str, Any]] = []

    @staticmethod
    def _extract_json_object(text: str) -> Dict[str, Any]:
        """Parse one complete top-level JSON object.

        Structured DECIDE output must be a complete object. Never scan an
        incomplete outer response for a valid nested object: a truncated
        ``facts`` entry is not a valid Stage-A payload. A single Markdown JSON
        fence is tolerated because some local models add it despite schema
        mode.
        """

        normalized = (text or "").strip()
        if normalized.startswith("```"):
            lines = normalized.splitlines()
            if lines and lines[0].strip().lower() in {"```", "```json"}:
                lines = lines[1:]
            if lines and lines[-1].strip() == "```":
                lines = lines[:-1]
            normalized = "\n".join(lines).strip()

        try:
            value = json.loads(normalized)
        except json.JSONDecodeError as error:
            raise ValueError(
                "The model response was not one complete top-level JSON "
                f"object: {error.msg} at character {error.pos}."
            ) from error

        if not isinstance(value, dict):
            raise ValueError(
                "The model response must be one top-level JSON object."
            )
        return value

    @staticmethod
    def _structured_output_metadata(client) -> Dict[str, Any]:
        metadata = getattr(
            client,
            "last_structured_response_metadata",
            {},
        )
        return (
            dict(metadata)
            if isinstance(metadata, dict)
            else {}
        )

    @staticmethod
    def _write_json_protocol_failure(
        *,
        model: str,
        attempt: int,
        error: Exception,
        raw_response: str,
        metadata: Dict[str, Any],
    ) -> str:
        log_root = (
            Path.cwd()
            / "workspace_logs"
            / "decision_protocol"
        )
        log_root.mkdir(parents=True, exist_ok=True)

        timestamp = datetime.now(
            timezone.utc
        ).strftime("%Y%m%d_%H%M%S_%f_UTC")
        path = (
            log_root
            / (
                f"DECISION_JSON_{timestamp}"
                f"_attempt-{attempt}.json"
            )
        )

        raw_bytes = raw_response.encode(
            "utf-8",
            errors="replace",
        )
        payload = {
            "timestamp_utc": datetime.now(
                timezone.utc
            ).isoformat(),
            "model": model,
            "protocol_attempt": attempt,
            "error": str(error),
            "raw_response_length": len(raw_response),
            "raw_response_sha256": hashlib.sha256(
                raw_bytes
            ).hexdigest().upper(),
            "ollama_metadata": metadata,
            "raw_response": raw_response,
        }
        path.write_text(
            json.dumps(
                payload,
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        return str(path)

    def _decision_model_candidates(
        self,
        *,
        primary_model: str,
        goal: str,
    ) -> List[str]:
        candidates = [primary_model]

        try:
            routes = self.model_router.describe_routes()
            configured = routes.get("decision", [])
        except Exception:
            configured = []

        for model in configured:
            normalized = str(model).strip()
            if normalized and normalized not in candidates:
                candidates.append(normalized)

        try:
            installed = self.model_router.installed_models()
        except Exception:
            installed = None

        if installed is not None:
            candidates = [
                model
                for model in candidates
                if model in installed
            ]

        return candidates or [primary_model]

    @staticmethod
    def _json_protocol_retry_prompt(
        original_prompt: str,
        *,
        previous_error: str,
        previous_metadata: Dict[str, Any],
    ) -> str:
        done_reason = str(
            previous_metadata.get("done_reason") or "unknown"
        )
        return (
            "CRITICAL JSON PROTOCOL RETRY\n"
            "The previous model response could not be parsed as a "
            "complete JSON object.\n"
            f"Parser error: {previous_error}\n"
            f"Ollama done reason: {done_reason}\n\n"
            "Regenerate the ENTIRE answer from scratch.\n"
            "Return exactly one complete JSON object.\n"
            "Do not use Markdown fences, comments, prose before JSON, "
            "or prose after JSON.\n"
            "Close every array, object, and string.\n"
            "Keep every field concise so the object completes within "
            "the output budget.\n\n"
            + original_prompt
        )

    @staticmethod
    def _project_relative_path(project_path: str, filepath: str) -> str:
        project_abs = os.path.abspath(project_path)
        file_abs = os.path.abspath(filepath)
        try:
            inside_project = os.path.commonpath([project_abs, file_abs]) == project_abs
        except (OSError, ValueError):
            inside_project = False
        if inside_project:
            return os.path.relpath(file_abs, project_abs).replace("\\", "/")
        # Explicit preserved runtime evidence may live under the Workspace logs,
        # outside the selected repository. Keep its absolute read-only path so
        # later evidence hydration never accidentally joins it to the project.
        return file_abs.replace("\\", "/")

    @classmethod
    def _merge_overlapping_evidence_records(
        cls,
        records: List[EvidenceRecord],
    ) -> List[EvidenceRecord]:
        """Merge overlapping windows from the same source file.

        v1.5.4 could send the same source lines more than once (for example,
        103-174 and 141-212). Merging preserves original line numbers and
        coverage tags while eliminating duplicated model input.
        """

        grouped: Dict[str, List[EvidenceRecord]] = {}
        path_order: List[str] = []
        for record in records:
            key = record.path.lower()
            if key not in grouped:
                grouped[key] = []
                path_order.append(key)
            grouped[key].append(record)

        merged_records: List[EvidenceRecord] = []
        for key in path_order:
            pending = sorted(
                grouped[key],
                key=lambda item: (
                    item.source_line_start,
                    item.source_line_end,
                ),
            )
            current: Optional[EvidenceRecord] = None
            for record in pending:
                if current is None:
                    current = EvidenceRecord(
                        evidence_id="",
                        name=record.name,
                        path=record.path,
                        lines=list(record.lines),
                        total_lines=record.total_lines,
                        required_for_decision=record.required_for_decision,
                        selection_reason=record.selection_reason,
                        source_line_start=record.source_line_start,
                        artifact_kind=record.artifact_kind,
                        relevance_score=record.relevance_score,
                        matched_terms=list(record.matched_terms),
                        focus_source_lines=list(record.focus_source_lines),
                        runtime_source_frame_lines=list(record.runtime_source_frame_lines),
                        coverage_tags=list(record.coverage_tags),
                    )
                    continue

                union_start = min(
                    current.source_line_start,
                    record.source_line_start,
                )
                union_end = max(
                    current.source_line_end,
                    record.source_line_end,
                )
                overlaps = record.source_line_start <= current.source_line_end + 1
                union_size = union_end - union_start + 1

                if overlaps and union_size <= cls.MAX_MERGED_EVIDENCE_LINES:
                    line_map: Dict[int, str] = {}
                    for existing in (current, record):
                        for number, line in enumerate(
                            existing.lines,
                            start=existing.source_line_start,
                        ):
                            line_map[number] = line
                    current.source_line_start = union_start
                    current.lines = [
                        line_map.get(number, "")
                        for number in range(union_start, union_end + 1)
                    ]
                    current.required_for_decision = (
                        current.required_for_decision
                        or record.required_for_decision
                    )
                    current.relevance_score = max(
                        current.relevance_score,
                        record.relevance_score,
                    )
                    current.coverage_tags = sorted(
                        set(current.coverage_tags)
                        | set(record.coverage_tags)
                    )
                    current.focus_source_lines = sorted(
                        set(current.focus_source_lines)
                        | set(record.focus_source_lines)
                    )
                    current.runtime_source_frame_lines = sorted(
                        set(current.runtime_source_frame_lines)
                        | set(record.runtime_source_frame_lines)
                    )
                    current.matched_terms = sorted(
                        set(current.matched_terms)
                        | set(record.matched_terms)
                    )
                    current.selection_reason = "merged_coverage_windows"
                    continue

                merged_records.append(current)
                current = EvidenceRecord(
                    evidence_id="",
                    name=record.name,
                    path=record.path,
                    lines=list(record.lines),
                    total_lines=record.total_lines,
                    required_for_decision=record.required_for_decision,
                    selection_reason=record.selection_reason,
                    source_line_start=record.source_line_start,
                    artifact_kind=record.artifact_kind,
                    relevance_score=record.relevance_score,
                    matched_terms=list(record.matched_terms),
                    focus_source_lines=list(record.focus_source_lines),
                    runtime_source_frame_lines=list(record.runtime_source_frame_lines),
                    coverage_tags=list(record.coverage_tags),
                )

            if current is not None:
                merged_records.append(current)

        for index, record in enumerate(merged_records, start=1):
            record.evidence_id = f"E{index}"
        return merged_records

    @classmethod
    def _mark_minimal_required_records(
        cls,
        records: List[EvidenceRecord],
        goal: str,
    ) -> None:
        """Mark only a minimal architecture-covering subset as REQUIRED."""

        for record in records:
            record.required_for_decision = False

        required = set(cls._required_architecture_coverage(goal))
        source_records = [
            record
            for record in records
            if record.artifact_kind != "documentation"
        ]

        if not required:
            for record in source_records[:2]:
                record.required_for_decision = True
            return

        uncovered = set(required)
        remaining = list(source_records)
        while uncovered and remaining:
            best = max(
                remaining,
                key=lambda record: (
                    len(uncovered.intersection(record.coverage_tags)),
                    record.relevance_score,
                    -len(record.lines),
                ),
            )
            covered = uncovered.intersection(best.coverage_tags)
            if not covered:
                break
            best.required_for_decision = True
            uncovered.difference_update(covered)
            remaining.remove(best)

    def prepare_evidence(
        self,
        project_path: str,
        investigation: Dict[str, Any],
        goal: str,
    ) -> List[EvidenceRecord]:
        # A decision repair package belongs only to one owner request.
        self._last_decision_package = None
        self._last_validated_facts = []
        self._prepared_project_path = os.path.abspath(project_path)
        files = list(investigation.get("files", []))
        source_required = self._goal_requires_source_evidence(goal)
        required_coverage = set(
            investigation.get("required_coverage", [])
            or self._required_architecture_coverage(goal)
        )

        phase7_deterministic = (
            self._is_phase7_transition_goal(goal)
            or self._is_phase7_runtime_crash_goal(goal)
        )
        candidates = []
        for file_info in files:
            artifact_kind = str(file_info.get("artifact_kind", ""))
            coverage_tags = set(file_info.get("coverage_tags", []))
            if source_required and artifact_kind == "documentation":
                continue
            if (
                phase7_deterministic
                and artifact_kind == "runtime_evidence"
                and not required_coverage.intersection(coverage_tags)
            ):
                # Clean verification Logcat, device report, package dump, and
                # window dump are required later by DEVICE_VERIFY/EVALUATE.
                # They do not prove implementation architecture and must not
                # displace exact source records from DECIDE.
                continue
            candidates.append(file_info)

        # Preserve the Investigation Engine's set-cover ordering, then fill by
        # semantic relevance. Explicit filenames no longer override missing
        # architecture coverage.
        selected_files: List[Dict[str, Any]] = []
        uncovered = set(required_coverage)
        remaining = list(candidates)
        while uncovered and remaining and len(selected_files) < self.MAX_DECISION_FILES:
            best = max(
                remaining,
                key=lambda item: (
                    len(uncovered.intersection(set(item.get("coverage_tags", [])))),
                    int(item.get("relevance_score", 0)),
                ),
            )
            added = uncovered.intersection(set(best.get("coverage_tags", [])))
            if not added:
                break
            selected_files.append(best)
            remaining.remove(best)
            uncovered.difference_update(added)

        ranked_remaining = sorted(
            remaining,
            key=lambda item: (
                -int(item.get("relevance_score", 0)),
                str(item.get("path", "")).lower(),
            ),
        )
        for file_info in ranked_remaining:
            if len(selected_files) >= self.MAX_DECISION_FILES:
                break
            if (
                int(file_info.get("relevance_score", 0))
                < self.MIN_SUPPORTING_RELEVANCE_SCORE
                and not bool(file_info.get("explicit_reference"))
            ):
                continue
            selected_files.append(file_info)

        window_candidates: List[Dict[str, Any]] = []
        for file_info in selected_files:
            filepath = str(file_info.get("path", ""))
            override = file_info.get("content_override")
            content = str(override) if override is not None else (
                read_source_file(filepath) or ""
            )
            all_lines = content.splitlines()
            if not all_lines:
                continue
            original_line_start = int(
                file_info.get("original_line_start", 1) or 1
            )
            original_total_lines = int(
                file_info.get("original_total_lines", len(all_lines))
                or len(all_lines)
            )

            focus_lines = [
                int(line)
                for line in (
                    file_info.get("focus_lines", [])
                    or file_info.get("match_lines", [])
                )
                if str(line).isdigit() or isinstance(line, int)
            ]
            max_windows = (
                self.MAX_WINDOWS_PER_FILE
                if required_coverage
                else 1
            )
            windows = self._select_line_windows(
                all_lines,
                focus_lines,
                self.DECISION_WINDOW_LINE_LIMIT,
                max_windows,
            )

            # A runtime stack frame is not an ordinary relevance hint. It is a
            # mandatory evidence anchor. Dense files such as MainActivity.kt can
            # have enough higher-density focus regions that the generic window
            # selector exhausts max_windows before reaching the crashing line.
            # Force every validated runtime source frame into the bounded window
            # set, replacing optional windows rather than silently dropping the
            # exact source named by the captured stack trace.
            mandatory_frame_lines = sorted({
                int(line)
                for line in file_info.get("runtime_source_frame_lines", [])
                if 1 <= int(line) <= len(all_lines)
            })
            mandatory_windows: List[tuple[int, List[str]]] = []
            for anchor in mandatory_frame_lines:
                if any(
                    start <= anchor <= start + len(lines) - 1
                    for start, lines in mandatory_windows
                ):
                    continue
                start = max(1, anchor - self.DECISION_WINDOW_LINE_LIMIT // 2)
                start = min(
                    start,
                    len(all_lines) - self.DECISION_WINDOW_LINE_LIMIT + 1,
                )
                end = min(
                    len(all_lines),
                    start + self.DECISION_WINDOW_LINE_LIMIT - 1,
                )
                mandatory_windows.append(
                    (start, list(all_lines[start - 1 : end]))
                )

            optional_windows = [
                (start, lines)
                for start, lines in windows
                if not any(
                    mandatory_start <= start + len(lines) - 1
                    and start <= mandatory_start + len(mandatory_lines) - 1
                    for mandatory_start, mandatory_lines in mandatory_windows
                )
            ]
            remaining_optional_slots = max(
                0, max_windows - len(mandatory_windows)
            )
            windows = sorted(
                mandatory_windows + optional_windows[:remaining_optional_slots],
                key=lambda item: item[0],
            )
            coverage_lines = {
                str(tag): [int(line) for line in lines]
                for tag, lines in dict(
                    file_info.get("coverage_lines", {})
                ).items()
            }

            for source_line_start, evidence_lines in windows:
                source_line_end = source_line_start + len(evidence_lines) - 1
                window_excerpt = "\n".join(evidence_lines)
                window_coverage = sorted(
                    tag
                    for tag, lines in coverage_lines.items()
                    if (
                        any(
                            source_line_start <= line <= source_line_end
                            for line in lines
                        )
                        and self._surface_has_semantic_support(
                            tag,
                            window_excerpt,
                        )
                    )
                )
                window_focus = sorted(
                    line
                    for line in focus_lines
                    if source_line_start <= line <= source_line_end
                )
                window_candidates.append(
                    {
                        "file_info": file_info,
                        "filepath": filepath,
                        "all_lines": all_lines,
                        "source_line_start": source_line_start,
                        "original_source_line_start": (
                            original_line_start + source_line_start - 1
                        ),
                        "original_total_lines": original_total_lines,
                        "evidence_lines": evidence_lines,
                        "coverage_tags": window_coverage,
                        "focus_lines": window_focus,
                    }
                )

        # Broad file-level coverage can contain many unrelated markers. For
        # example, a settings file may contain dozens of unrelated Switch
        # callbacks, causing density-ranked windows to omit the one exact
        # Collector Mode write block. Recover only required architecture
        # surfaces that remain absent after normal bounded window selection.
        # The recovered range is accepted only when the existing exact
        # surface-semantic validator proves it from current source.
        covered_window_surfaces = {
            tag
            for item in window_candidates
            for tag in item["coverage_tags"]
        }
        missing_window_surfaces = sorted(
            required_coverage.difference(covered_window_surfaces)
        )
        for surface in missing_window_surfaces:
            for file_info in selected_files:
                if str(file_info.get("artifact_kind", "source")) in {
                    "runtime_evidence",
                    "documentation",
                }:
                    continue
                if surface not in set(file_info.get("coverage_tags", [])):
                    continue

                filepath = str(file_info.get("path", ""))
                override = file_info.get("content_override")
                content = str(override) if override is not None else (
                    read_source_file(filepath) or ""
                )
                all_lines = content.splitlines()
                if not all_lines:
                    continue

                anchor = self._find_surface_anchor_in_lines(
                    all_lines,
                    surface,
                    source_line_start=1,
                )
                if anchor is None:
                    continue

                source_line_start, source_line_end, evidence_lines = anchor
                excerpt = "\n".join(evidence_lines)
                if not self._surface_has_semantic_support(surface, excerpt):
                    continue

                original_line_start = int(
                    file_info.get("original_line_start", 1) or 1
                )
                original_total_lines = int(
                    file_info.get("original_total_lines", len(all_lines))
                    or len(all_lines)
                )
                coverage_lines = {
                    str(tag): [int(line) for line in lines]
                    for tag, lines in dict(
                        file_info.get("coverage_lines", {})
                    ).items()
                }
                surface_focus = sorted(
                    line
                    for line in coverage_lines.get(surface, [])
                    if source_line_start <= line <= source_line_end
                )
                if not surface_focus:
                    surface_focus = [
                        source_line_start
                        + max(0, len(evidence_lines) // 2)
                    ]

                existing = next(
                    (
                        item
                        for item in window_candidates
                        if (
                            os.path.normcase(
                                os.path.abspath(str(item["filepath"]))
                            )
                            == os.path.normcase(os.path.abspath(filepath))
                            and int(item["source_line_start"])
                            == source_line_start
                            and len(item["evidence_lines"])
                            == len(evidence_lines)
                        )
                    ),
                    None,
                )
                if existing is not None:
                    existing["coverage_tags"] = sorted(
                        set(existing["coverage_tags"]) | {surface}
                    )
                    existing["focus_lines"] = sorted(
                        set(existing["focus_lines"]) | set(surface_focus)
                    )
                else:
                    window_candidates.append(
                        {
                            "file_info": file_info,
                            "filepath": filepath,
                            "all_lines": all_lines,
                            "source_line_start": source_line_start,
                            "original_source_line_start": (
                                original_line_start + source_line_start - 1
                            ),
                            "original_total_lines": original_total_lines,
                            "evidence_lines": evidence_lines,
                            "coverage_tags": [surface],
                            "focus_lines": surface_focus,
                            "required_surface_recovery": True,
                        }
                    )
                break

        selected_windows: List[Dict[str, Any]] = []
        remaining_windows = list(window_candidates)
        uncovered = set(required_coverage)

        while uncovered and remaining_windows and len(selected_windows) < self.MAX_EVIDENCE_RECORDS:
            best = max(
                remaining_windows,
                key=lambda item: (
                    len(uncovered.intersection(set(item["coverage_tags"]))),
                    int(item["file_info"].get("relevance_score", 0)),
                    len(item["focus_lines"]),
                ),
            )
            added = uncovered.intersection(set(best["coverage_tags"]))
            if not added:
                break
            selected_windows.append(best)
            remaining_windows.remove(best)
            uncovered.difference_update(added)

        represented_paths = {
            os.path.normcase(os.path.abspath(str(item["filepath"])))
            for item in selected_windows
        }
        explicit_source_windows = sorted(
            (
                item
                for item in remaining_windows
                if (
                    str(
                        item["file_info"].get("artifact_kind", "source")
                    )
                    not in {"runtime_evidence", "documentation"}
                    and bool(
                        item["file_info"].get("explicit_reference")
                    )
                )
            ),
            key=lambda value: (
                -len(value["coverage_tags"]),
                -len(value["focus_lines"]),
                -int(value["file_info"].get("relevance_score", 0)),
                str(value["filepath"]).lower(),
                int(value["source_line_start"]),
            ),
        )
        for item in explicit_source_windows:
            if len(selected_windows) >= self.MAX_EVIDENCE_RECORDS:
                break
            path_key = os.path.normcase(
                os.path.abspath(str(item["filepath"]))
            )
            if path_key in represented_paths:
                continue
            selected_windows.append(item)
            remaining_windows.remove(item)
            represented_paths.add(path_key)

        for item in sorted(
            remaining_windows,
            key=lambda value: (
                -int(value["file_info"].get("relevance_score", 0)),
                str(value["filepath"]).lower(),
                int(value["source_line_start"]),
            ),
        ):
            if len(selected_windows) >= self.MAX_EVIDENCE_RECORDS:
                break
            if item not in selected_windows:
                selected_windows.append(item)

        records: List[EvidenceRecord] = []
        for item in selected_windows:
            file_info = item["file_info"]
            filepath = item["filepath"]
            coverage_tags = list(item["coverage_tags"])
            required_for_decision = bool(
                set(coverage_tags).intersection(required_coverage)
            )
            if not required_coverage:
                required_for_decision = (
                    len(records) < 2
                    and str(file_info.get("artifact_kind", "")) != "documentation"
                )

            match_reasons = [
                str(reason)
                for reason in file_info.get("match_reasons", [])
                if str(reason).strip()
            ]
            selection_reason = "coverage_ranked_window"
            if coverage_tags:
                selection_reason += ":" + ",".join(coverage_tags)
            elif match_reasons:
                selection_reason += ":" + "|".join(match_reasons[:3])

            records.append(
                EvidenceRecord(
                    evidence_id=f"E{len(records) + 1}",
                    name=str(
                        file_info.get("name", os.path.basename(filepath))
                    ),
                    path=self._project_relative_path(project_path, filepath),
                    lines=list(item["evidence_lines"]),
                    total_lines=int(item.get("original_total_lines", len(item["all_lines"]))),
                    required_for_decision=required_for_decision,
                    selection_reason=selection_reason,
                    source_line_start=int(item.get("original_source_line_start", item["source_line_start"])),
                    artifact_kind=str(
                        file_info.get("artifact_kind", "source")
                    ),
                    relevance_score=int(
                        file_info.get("relevance_score", 0)
                    ),
                    matched_terms=[
                        str(term)
                        for term in file_info.get("matched_terms", [])
                    ],
                    focus_source_lines=[
                        int(item.get("original_source_line_start", item["source_line_start"]))
                        + int(line) - int(item["source_line_start"])
                        for line in item["focus_lines"]
                    ],
                    runtime_source_frame_lines=[
                        int(line)
                        for line in file_info.get("runtime_source_frame_lines", [])
                        if int(item["source_line_start"])
                        <= int(line)
                        <= int(item["source_line_start"]) + len(item["evidence_lines"]) - 1
                    ],
                    coverage_tags=coverage_tags,
                )
            )

        records = self._merge_overlapping_evidence_records(records)
        self._mark_minimal_required_records(records, goal)
        self._hydrate_verified_source_ranges(project_path, records, goal)
        return records

    @classmethod
    def _find_surface_anchor_in_lines(
        cls,
        all_lines: List[str],
        surface: str,
        source_line_start: int = 1,
    ) -> Optional[tuple[int, int, List[str]]]:
        markers = cls._surface_markers(surface)
        if not markers:
            return None
        for offset, line in enumerate(all_lines):
            lower = line.lower()
            if not any(marker in lower for marker in markers):
                continue
            radius = cls.DETERMINISTIC_FACT_CONTEXT_RADIUS
            start_offset = max(0, offset - radius)
            end_offset = min(len(all_lines) - 1, offset + radius)
            excerpt_lines = list(all_lines[start_offset : end_offset + 1])
            excerpt = "\n".join(excerpt_lines)
            if not cls._surface_has_semantic_support(surface, excerpt):
                continue
            return (
                source_line_start + start_offset,
                source_line_start + end_offset,
                excerpt_lines,
            )
        return None

    @classmethod
    def _hydrate_verified_source_ranges(
        cls,
        project_path: str,
        records: List[EvidenceRecord],
        goal: str,
    ) -> None:
        """Attach exact full-file anchors without changing record identity.

        Older Workspace releases sometimes centered a required evidence window
        on unrelated declarations elsewhere in the same file. The evidence ID
        and checkpoint remain useful, but the exact required symbol may sit
        outside that primary window. We verify that symbol directly from the
        current project file and expose only a tiny exact range to citation
        validation. The record fingerprint intentionally remains based on the
        original primary window, preserving existing checkpoints.
        """

        required_surfaces = set(cls._required_architecture_coverage(goal))
        if not required_surfaces:
            return
        project_root = Path(project_path)
        for record in records:
            if record.artifact_kind == "runtime_evidence":
                continue
            record_path = Path(record.path)
            candidate_path = record_path if record_path.is_absolute() else project_root / record_path
            content = read_source_file(str(candidate_path)) or ""
            full_lines = content.splitlines()
            if not full_lines:
                continue
            for surface in sorted(
                required_surfaces.intersection(record.coverage_tags)
            ):
                # Do not duplicate ranges already represented by the primary
                # evidence window. Supplemental ranges exist only for missing
                # exact anchors.
                if cls._surface_anchor(record, surface) is not None:
                    continue
                anchor = cls._find_surface_anchor_in_lines(
                    full_lines,
                    surface,
                    source_line_start=1,
                )
                if anchor is None:
                    continue
                line_start, line_end, excerpt_lines = anchor
                record.add_verified_source_range(
                    line_start,
                    line_end,
                    excerpt_lines,
                )

    def _compact_project_context(self, project_context: str) -> str:
        if len(project_context) <= self.PROJECT_CONTEXT_MAX_CHARS:
            return project_context

        return (
            project_context[: self.PROJECT_CONTEXT_MAX_CHARS]
            + "\n\n[Project documentation context truncated by the workspace.]"
        )

    def _compact_goal(self, goal: str) -> str:
        normalized = (goal or "").strip()
        if len(normalized) <= self.GOAL_MAX_CHARS:
            return normalized

        head = normalized[: self.GOAL_MAX_CHARS // 2]
        tail = normalized[-self.GOAL_MAX_CHARS // 2 :]
        return (
            head
            + "\n\n[Middle of owner goal omitted only for model transport; "
            "deterministic workspace gates retain the complete goal.]\n\n"
            + tail
        )

    @staticmethod
    def _numbered_evidence(records: List[EvidenceRecord]) -> str:
        sections: List[str] = []

        for record in records:
            sections.append(
                "\n"
                + "=" * 70
                + f"\n{record.evidence_id} | {record.path}\n"
                + "=" * 70
            )
            sections.append(
                "[Supplied source-line window: "
                f"{record.source_line_start}-{record.source_line_end} "
                f"of {record.total_lines}; relevance={record.relevance_score}; "
                f"coverage={','.join(record.coverage_tags) or 'supporting'}]"
            )

            for line_number, line in enumerate(
                record.lines,
                start=record.source_line_start,
            ):
                sections.append(f"L{line_number:04d} | {line}")

            if record.truncated:
                sections.append(
                    "[Evidence window selected by the workspace; citations "
                    "outside the supplied source-line window are invalid.]"
                )

        return "\n".join(sections)

    def build_decision_prompt(
        self,
        project_context: str,
        investigation: Dict[str, Any],
        goal: str,
        records: List[EvidenceRecord],
        validation_feedback: str = "",
    ) -> str:
        manifest = "\n".join(
            (
                f"- {record.evidence_id} | {record.path} | "
                f"lines {record.source_line_start}-{record.source_line_end} | "
                f"coverage={','.join(record.coverage_tags) or 'supporting'} | "
                + (
                    "REQUIRED"
                    if record.required_for_decision
                    else "SUPPORTING"
                )
            )
            for record in records
        )

        sections = [
            "ENGINEERING DECISION REQUEST",
            "Return one JSON object matching the supplied JSON schema.",
            "",
            "OWNER GOAL",
            self._compact_goal(goal),
            "",
            "INVESTIGATION SUMMARY",
            str(investigation.get("summary", "")),
            "",
            "EVIDENCE MANIFEST",
            manifest or "- None",
            "",
            "LINE-NUMBERED SOURCE EVIDENCE",
            self._numbered_evidence(records),
        ]

        compact_context = self._compact_project_context(project_context)
        if compact_context.strip():
            sections.extend(
                [
                    "",
                    "PROJECT RECORD CONTEXT (SUPPORTING ONLY)",
                    compact_context,
                ]
            )

        sections.extend(
            [
                "",
                "DECISION RULES",
                "- Use only supplied evidence and project context.",
                "- Cite original source-line numbers inside supplied windows.",
                "- Cite every evidence item marked REQUIRED.",
                "- Never invent paths, facts, defects, or citations.",
                "- Unknown is valid when evidence is insufficient.",
                "- A source change requires evidence-backed targets, the smallest "
                "safe implementation, desktop verification, grouped device "
                "verification when required, and rollback.",
                "- Keep all strings concise.",
            ]
        )

        if validation_feedback:
            sections.extend(
                [
                    "",
                    "VALIDATION FAILURES TO CORRECT",
                    validation_feedback,
                ]
            )

        return "\n".join(sections)


    @staticmethod
    def _merge_line_ranges(
        ranges: List[tuple[int, int]],
    ) -> List[tuple[int, int]]:
        if not ranges:
            return []

        normalized = sorted(
            (max(1, start), max(1, end))
            for start, end in ranges
            if end >= start
        )

        merged: List[tuple[int, int]] = []
        for start, end in normalized:
            if not merged or start > merged[-1][1] + 1:
                merged.append((start, end))
                continue

            previous_start, previous_end = merged[-1]
            merged[-1] = (previous_start, max(previous_end, end))

        return merged

    def _build_repair_evidence(
        self,
        records: List[EvidenceRecord],
        goal: str,
        previous_package: Dict[str, Any],
    ) -> str:
        allowed_by_id = {
            record.evidence_id.upper(): record
            for record in records
        }
        ranges_by_id: Dict[str, List[tuple[int, int]]] = {
            evidence_id: []
            for evidence_id in allowed_by_id
        }

        analysis = previous_package.get("analysis", {})
        references = (
            analysis.get("evidence_references", [])
            if isinstance(analysis, dict)
            else []
        )

        if isinstance(references, list):
            for reference in references:
                if not isinstance(reference, dict):
                    continue

                evidence_id = str(
                    reference.get("evidence_id", "")
                ).strip().upper()
                record = allowed_by_id.get(evidence_id)
                if record is None:
                    continue

                try:
                    line_start = int(reference.get("line_start"))
                    line_end = int(reference.get("line_end"))
                except (TypeError, ValueError):
                    continue

                if not record.contains_source_range(line_start, line_end):
                    continue

                context_start = max(
                    record.source_line_start,
                    line_start - self.REPAIR_CONTEXT_LINES,
                )
                context_end = min(
                    record.source_line_end,
                    line_end + self.REPAIR_CONTEXT_LINES,
                )
                ranges_by_id[evidence_id].append(
                    (context_start, context_end)
                )

        # Invalid/out-of-window citations cannot define their own repair
        # context. Always supply a bounded valid window for every record so
        # the repair model can select a real citation instead of repeating the
        # fabricated range.
        for evidence_id, record in allowed_by_id.items():
            if ranges_by_id[evidence_id]:
                continue
            focus_lines = [
                line
                for line in record.focus_source_lines
                if record.source_line_start <= line <= record.source_line_end
            ]
            if focus_lines:
                anchor = focus_lines[len(focus_lines) // 2]
                fallback_start = max(
                    record.source_line_start,
                    anchor - self.REPAIR_FALLBACK_LINES // 2,
                )
                fallback_start = min(
                    fallback_start,
                    max(
                        record.source_line_start,
                        record.source_line_end
                        - self.REPAIR_FALLBACK_LINES
                        + 1,
                    ),
                )
            else:
                fallback_start = record.source_line_start

            fallback_end = min(
                record.source_line_end,
                fallback_start + self.REPAIR_FALLBACK_LINES - 1,
            )
            if fallback_end >= fallback_start:
                ranges_by_id[evidence_id].append(
                    (fallback_start, fallback_end)
                )

        sections: List[str] = []

        for evidence_id, record in allowed_by_id.items():
            merged_ranges = self._merge_line_ranges(
                ranges_by_id[evidence_id]
            )
            if not merged_ranges:
                continue

            sections.append(
                "\n"
                + "=" * 60
                + f"\n{record.evidence_id} | {record.path}\n"
                + "=" * 60
            )
            sections.append(
                "VALID SUPPLIED BOUNDS: "
                f"{record.source_line_start}-{record.source_line_end}"
            )

            for line_start, line_end in merged_ranges:
                sections.append(f"[Lines {line_start}-{line_end}]")
                for line_number in range(line_start, line_end + 1):
                    offset = line_number - record.source_line_start
                    sections.append(
                        f"L{line_number:04d} | {record.lines[offset]}"
                    )

        return "\n".join(sections)


    @staticmethod
    def _compact_previous_decision(
        previous_package: Dict[str, Any],
    ) -> Dict[str, Any]:
        """Return only fields that a repair request may need to inspect.

        The first v1.6.0 real run proved that replaying the complete goal,
        complete decision and source excerpts can exceed the local context
        window. The repair contract therefore carries only the existing plan
        plus analysis citations/claims needed to correct deterministic errors.
        """

        analysis = previous_package.get("analysis", {})
        plan = previous_package.get("plan", {})
        compact_analysis = {}
        if isinstance(analysis, dict):
            for key in (
                "evidence_summary",
                "evidence_references",
                "root_cause",
                "risks",
                "tradeoffs",
                "implementation_strategy",
                "assumptions",
                "unknowns",
                "confidence",
            ):
                if key in analysis:
                    compact_analysis[key] = analysis[key]
        compact_plan = plan if isinstance(plan, dict) else {}
        return {
            "analysis": compact_analysis,
            "plan": compact_plan,
        }

    def _validated_fact_catalog(self) -> List[Dict[str, Any]]:
        return [
            {
                "evidence_id": str(fact.get("evidence_id", "")),
                "line_start": int(fact.get("line_start", 0)),
                "line_end": int(fact.get("line_end", 0)),
                "surface": str(fact.get("surface", "supporting")),
                "fact": str(fact.get("fact", ""))[:260],
            }
            for fact in self._last_validated_facts
            if str(fact.get("evidence_id", "")).strip()
        ]

    def _decision_repair_schema(
        self,
        records: List[EvidenceRecord],
    ) -> Dict[str, Any]:
        evidence_ids = sorted({record.evidence_id for record in records})
        minimum_line = min(
            (record.source_line_start for record in records),
            default=1,
        )
        maximum_line = max(
            (record.source_line_end for record in records),
            default=1,
        )
        return {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "analysis": {
                    "type": "object",
                    "additionalProperties": False,
                    "properties": {
                        "evidence_summary": {
                            "type": "string", "maxLength": 700,
                        },
                        "evidence_references": {
                            "type": "array",
                            "maxItems": 12,
                            "items": {
                                "type": "object",
                                "additionalProperties": False,
                                "required": [
                                    "evidence_id", "line_start",
                                    "line_end", "claim",
                                ],
                                "properties": {
                                    "evidence_id": {
                                        "type": "string",
                                        "enum": evidence_ids,
                                    },
                                    "line_start": {
                                        "type": "integer",
                                        "minimum": minimum_line,
                                        "maximum": maximum_line,
                                    },
                                    "line_end": {
                                        "type": "integer",
                                        "minimum": minimum_line,
                                        "maximum": maximum_line,
                                    },
                                    "claim": {
                                        "type": "string",
                                        "maxLength": 240,
                                    },
                                },
                            },
                        },
                        "root_cause": {
                            "type": "array",
                            "maxItems": 4,
                            "items": {"type": "string", "maxLength": 240},
                        },
                        "risks": {
                            "type": "array",
                            "maxItems": 4,
                            "items": {"type": "string", "maxLength": 240},
                        },
                        "tradeoffs": {
                            "type": "array",
                            "maxItems": 4,
                            "items": {"type": "string", "maxLength": 240},
                        },
                        "implementation_strategy": {
                            "type": "array",
                            "maxItems": 4,
                            "items": {"type": "string", "maxLength": 240},
                        },
                        "assumptions": {
                            "type": "array",
                            "maxItems": 4,
                            "items": {"type": "string", "maxLength": 240},
                        },
                        "unknowns": {
                            "type": "array",
                            "maxItems": 4,
                            "items": {"type": "string", "maxLength": 240},
                        },
                        "confidence": {
                            "type": "string",
                            "enum": ["LOW", "MEDIUM", "HIGH"],
                        },
                    },
                },
                "plan": {
                    "type": "object",
                    "additionalProperties": False,
                    "properties": {
                        "change_required": {"type": "boolean"},
                        "verification_only": {"type": "boolean"},
                        "decision_reason": {
                            "type": "string", "maxLength": 700,
                        },
                        "summary": {"type": "string", "maxLength": 500},
                        "target_evidence_ids": {
                            "type": "array",
                            "maxItems": 8,
                            "items": {
                                "type": "string",
                                "enum": evidence_ids,
                            },
                        },
                        "implementation_tasks": {
                            "type": "array",
                            "maxItems": 6,
                            "items": {"type": "string", "maxLength": 240},
                        },
                        "verification_plan": {
                            "type": "array",
                            "maxItems": 10,
                            "items": {"type": "string", "maxLength": 240},
                        },
                        "rollback_plan": {
                            "type": "array",
                            "maxItems": 4,
                            "items": {"type": "string", "maxLength": 240},
                        },
                        "risks": {
                            "type": "array",
                            "maxItems": 4,
                            "items": {"type": "string", "maxLength": 240},
                        },
                        "expected_outcome": {
                            "type": "string", "maxLength": 600,
                        },
                        "estimated_impact": {
                            "type": "string",
                            "enum": ["LOW", "MEDIUM", "HIGH"],
                        },
                    },
                },
            },
        }

    @classmethod
    def _repair_output_tokens(cls, prompt: str) -> int:
        estimated = cls._estimate_tokens(prompt)
        # Repair responses are patches, not full decisions. Scale modestly for
        # multiple invalid fields while preserving a bounded context reserve.
        desired = max(cls.MIN_REPAIR_OUTPUT_TOKENS, min(
            cls.MAX_REPAIR_OUTPUT_TOKENS,
            900 + estimated // 5,
        ))
        available = cls.MAX_CONTEXT_WINDOW - estimated - cls.TOKEN_SAFETY_MARGIN
        if available < cls.MIN_REPAIR_OUTPUT_TOKENS:
            raise RuntimeError(
                "DECIDE repair preflight blocked: compact repair context "
                "still exceeds the supported local-model budget."
            )
        return min(desired, available)

    def build_repair_prompt(
        self,
        goal: str,
        records: List[EvidenceRecord],
        previous_package: Dict[str, Any],
        validation_feedback: str,
    ) -> str:
        del goal  # The deterministic feedback and validated facts are enough.
        allowed_ids = ", ".join(
            (
                f"{record.evidence_id}="
                f"{record.source_line_start}-{record.source_line_end}"
            )
            for record in records
        )
        fact_catalog = self._validated_fact_catalog()
        previous = self._compact_previous_decision(previous_package)

        return "\n".join(
            [
                "DECISION REPAIR — INVALID FIELDS ONLY",
                "Return exactly one JSON patch object matching the supplied schema.",
                "Do not regenerate the complete decision package.",
                "",
                "EXACT DETERMINISTIC VALIDATION FAILURES",
                validation_feedback.strip() or "No validation feedback supplied.",
                "",
                "ALLOWED EVIDENCE IDS AND SOURCE-LINE BOUNDS",
                allowed_ids,
                "",
                "CITATION-VALIDATED STAGE-A FACT CATALOG",
                json.dumps(
                    fact_catalog,
                    ensure_ascii=False,
                    separators=(",", ":"),
                ),
                "",
                "CURRENT DECISION FIELDS THAT MAY REQUIRE REPAIR",
                json.dumps(
                    previous,
                    ensure_ascii=False,
                    separators=(",", ":"),
                ),
                "",
                "REPAIR RULES",
                "- Patch only fields needed to correct the listed failures.",
                "- Reuse citation ranges exactly from the validated fact catalog.",
                "- Never invent evidence IDs, line ranges, files, defects, or facts.",
                "- Omit every unrelated field so valid content remains unchanged.",
                "- Keep the patch concise.",
            ]
        )

    def _canonicalize_decision_references(
        self,
        package: Dict[str, Any],
        records: List[EvidenceRecord],
        goal: str,
    ) -> None:
        """Replace citation drift with a minimal validated Stage-A set.

        This changes only analysis.evidence_references. Root cause and plan
        semantics remain model-owned. Every inserted citation is copied from a
        previously validated Stage-A fact.
        """

        if not self._last_validated_facts:
            return
        allowed_ids = {record.evidence_id.upper(): record for record in records}

        guard = package.get("decision_guard", {})
        if (
            isinstance(guard, dict)
            and bool(guard.get("preserve_compiler_references"))
        ):
            analysis = package.get("analysis", {})
            current = analysis.get("evidence_references", []) if isinstance(analysis, dict) else []
            if guard.get("action") == "DETERMINISTIC_MAIN_SCREENS_INIT_COMPILER":
                current_valid = bool(current)
                for reference in current if isinstance(current, list) else []:
                    if not isinstance(reference, dict):
                        current_valid = False
                        break
                    evidence_id = str(
                        reference.get("evidence_id", "")
                    ).strip().upper()
                    record = allowed_ids.get(evidence_id)
                    try:
                        line_start = int(reference.get("line_start", 0))
                        line_end = int(reference.get("line_end", 0))
                    except (TypeError, ValueError):
                        current_valid = False
                        break
                    if (
                        record is None
                        or line_start <= 0
                        or line_end < line_start
                        or not record.contains_source_range(line_start, line_end)
                        or not str(reference.get("claim", "")).strip()
                    ):
                        current_valid = False
                        break
                if current_valid:
                    return

            valid_fact_keys = {
                (
                    str(fact.get("evidence_id", "")).upper(),
                    int(fact.get("line_start", 0) or 0),
                    int(fact.get("line_end", 0) or 0),
                )
                for fact in self._last_validated_facts
                if isinstance(fact, dict)
            }
            current_keys = set()
            current_valid = bool(current)
            for reference in current if isinstance(current, list) else []:
                if not isinstance(reference, dict):
                    current_valid = False
                    break
                try:
                    key = (
                        str(reference.get("evidence_id", "")).upper(),
                        int(reference.get("line_start", 0)),
                        int(reference.get("line_end", 0)),
                    )
                except (TypeError, ValueError):
                    current_valid = False
                    break
                if key not in valid_fact_keys or key[0] not in allowed_ids:
                    current_valid = False
                    break
                current_keys.add(key)
            if current_valid and current_keys:
                return
        # Architecture-surface completeness is an UNDERSTAND/Stage-A
        # adequacy invariant. Final Stage-B citations are claim-scoped and
        # target-scoped; they are not required to cite every selected evidence
        # window merely because it participated in investigation.
        plan = package.get("plan", {})
        target_ids = set()
        if isinstance(plan, dict):
            target_ids = {
                str(item).strip().upper()
                for item in plan.get("target_evidence_ids", [])
                if str(item).strip().upper() in allowed_ids
            }

        facts = []
        for fact in self._last_validated_facts:
            evidence_id = str(fact.get("evidence_id", "")).strip().upper()
            if evidence_id not in allowed_ids:
                continue
            facts.append(fact)
        if not facts:
            return

        mandatory_ids = set(target_ids)
        if self._is_phase7_runtime_crash_goal(goal):
            mandatory_ids.update(
                record.evidence_id.upper()
                for record in records
                if (
                    (
                        record.artifact_kind == "runtime_evidence"
                        and set(record.coverage_tags).intersection(
                            {"runtime_fatal_exception", "runtime_stack_trace"}
                        )
                    )
                    or "runtime_source_frame" in record.coverage_tags
                )
            )
        uncovered_ids = set(mandatory_ids)
        selected = []
        remaining = list(facts)
        while remaining and uncovered_ids:
            best = max(
                remaining,
                key=lambda fact: (
                    int(str(fact.get("evidence_id", "")).upper() in uncovered_ids),
                    -int(fact.get("line_end", 0)) + int(fact.get("line_start", 0)),
                ),
            )
            selected.append(best)
            remaining.remove(best)
            uncovered_ids.discard(str(best.get("evidence_id", "")).upper())
            if len(selected) >= 12:
                break

        # Preserve any valid model-selected citation that adds distinct detail,
        # but never exceed the schema cap.
        selected_keys = {
            (
                str(fact.get("evidence_id", "")).upper(),
                int(fact.get("line_start", 0)),
                int(fact.get("line_end", 0)),
            )
            for fact in selected
        }
        analysis = package.setdefault("analysis", {})
        if not isinstance(analysis, dict):
            analysis = {}
            package["analysis"] = analysis
        current = analysis.get("evidence_references", [])
        if isinstance(current, list) and not mandatory_ids:
            fact_by_key = {
                (
                    str(fact.get("evidence_id", "")).upper(),
                    int(fact.get("line_start", 0)),
                    int(fact.get("line_end", 0)),
                ): fact
                for fact in facts
            }
            for reference in current:
                if not isinstance(reference, dict):
                    continue
                try:
                    key = (
                        str(reference.get("evidence_id", "")).upper(),
                        int(reference.get("line_start", 0)),
                        int(reference.get("line_end", 0)),
                    )
                except (TypeError, ValueError):
                    continue
                fact = fact_by_key.get(key)
                if fact is not None and key not in selected_keys and len(selected) < 12:
                    selected.append(fact)
                    selected_keys.add(key)

        analysis["evidence_references"] = [
            {
                "evidence_id": str(fact.get("evidence_id")),
                "line_start": int(fact.get("line_start", 0)),
                "line_end": int(fact.get("line_end", 0)),
                "claim": str(fact.get("fact", ""))[:240],
            }
            for fact in selected
        ]

    @staticmethod
    def apply_decision_patch(
        previous_package: Dict[str, Any],
        patch: Dict[str, Any],
    ) -> Dict[str, Any]:
        merged = json.loads(json.dumps(previous_package))

        allowed_analysis_fields = {
            "evidence_summary",
            "evidence_references",
            "root_cause",
            "risks",
            "tradeoffs",
            "implementation_strategy",
            "assumptions",
            "unknowns",
            "confidence",
        }
        allowed_plan_fields = {
            "change_required",
            "verification_only",
            "decision_reason",
            "summary",
            "target_evidence_ids",
            "implementation_tasks",
            "verification_plan",
            "rollback_plan",
            "risks",
            "expected_outcome",
            "estimated_impact",
        }

        patch_analysis = patch.get("analysis", {})
        if isinstance(patch_analysis, dict):
            merged_analysis = merged.setdefault("analysis", {})
            if not isinstance(merged_analysis, dict):
                merged_analysis = {}
                merged["analysis"] = merged_analysis

            for key in allowed_analysis_fields:
                if key in patch_analysis:
                    merged_analysis[key] = patch_analysis[key]

        patch_plan = patch.get("plan", {})
        if isinstance(patch_plan, dict):
            merged_plan = merged.setdefault("plan", {})
            if not isinstance(merged_plan, dict):
                merged_plan = {}
                merged["plan"] = merged_plan

            for key in allowed_plan_fields:
                if key in patch_plan:
                    merged_plan[key] = patch_plan[key]

        return merged


    @classmethod
    def _estimate_tokens(cls, text: str) -> int:
        """Conservative dependency-free token estimate for mixed code/text.

        Qwen tokenization is model-specific and the local Workspace does not
        require a heavyweight tokenizer package. Three UTF-8 characters per
        token intentionally overestimates typical English/Kotlin input.
        """

        byte_count = len((text or "").encode("utf-8", errors="replace"))
        return max(
            1,
            int(math.ceil(byte_count / cls.CONSERVATIVE_CHARS_PER_TOKEN)),
        )

    @classmethod
    def _choose_context_window(
        cls,
        prompt: str,
        output_tokens: int,
    ) -> Optional[int]:
        input_tokens = cls._estimate_tokens(prompt)
        required = input_tokens + int(output_tokens) + cls.TOKEN_SAFETY_MARGIN
        for context_window in cls.CONTEXT_WINDOW_OPTIONS:
            if required <= context_window:
                return context_window
        return None

    @staticmethod
    def _performance_history_path() -> Path:
        return Path.cwd() / "workspace_logs" / "model_performance.json"

    @classmethod
    def _load_performance_history(cls) -> Dict[str, Any]:
        path = cls._performance_history_path()
        if not path.exists():
            return {"version": 1, "models": {}}
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {"version": 1, "models": {}}
        if not isinstance(payload, dict):
            return {"version": 1, "models": {}}
        payload.setdefault("version", 1)
        payload.setdefault("models", {})
        return payload

    @classmethod
    def _record_model_performance(
        cls,
        *,
        model: str,
        stage: str,
        outcome: str,
        metadata: Dict[str, Any],
        estimated_input_tokens: int,
        requested_output_tokens: int,
    ) -> None:
        history = cls._load_performance_history()
        models = history.setdefault("models", {})
        model_entry = models.setdefault(model, {"stages": {}})
        stages = model_entry.setdefault("stages", {})
        entry = stages.setdefault(
            stage,
            {
                "requests": 0,
                "successes": 0,
                "timeouts": 0,
                "prompt_tokens_per_second_avg": None,
                "output_tokens_per_second_avg": None,
                "first_token_latency_seconds_avg": None,
            },
        )
        entry["requests"] = int(entry.get("requests", 0)) + 1
        if outcome == "success":
            entry["successes"] = int(entry.get("successes", 0)) + 1
        if outcome == "timeout":
            entry["timeouts"] = int(entry.get("timeouts", 0)) + 1

        successful_count = max(1, int(entry.get("successes", 0)))
        for metadata_key, history_key in (
            ("prompt_tokens_per_second", "prompt_tokens_per_second_avg"),
            ("output_tokens_per_second", "output_tokens_per_second_avg"),
            ("first_token_latency_seconds", "first_token_latency_seconds_avg"),
        ):
            value = metadata.get(metadata_key)
            if not isinstance(value, (int, float)) or value <= 0:
                continue
            previous = entry.get(history_key)
            if not isinstance(previous, (int, float)) or successful_count <= 1:
                entry[history_key] = float(value)
            else:
                entry[history_key] = (
                    float(previous) * (successful_count - 1) + float(value)
                ) / successful_count

        entry["last_outcome"] = outcome
        entry["last_estimated_input_tokens"] = estimated_input_tokens
        entry["last_requested_output_tokens"] = requested_output_tokens
        entry["last_elapsed_seconds"] = metadata.get("elapsed_seconds")
        entry["last_timeout_kind"] = metadata.get("timeout_kind")
        entry["updated_utc"] = datetime.now(timezone.utc).isoformat()

        path = cls._performance_history_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(".tmp")
        temporary.write_text(
            json.dumps(history, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        temporary.replace(path)

    @classmethod
    def _adaptive_timeouts(
        cls,
        *,
        model: str,
        stage: str,
        input_tokens: int,
        output_tokens: int,
        fallback: bool,
    ) -> tuple[int, int]:
        lower_model = model.lower()
        default_prompt_tps = 8.0 if "14b" in lower_model else 12.0
        default_output_tps = 1.5 if "14b" in lower_model else 2.4
        first_token_seconds = 90.0

        history = cls._load_performance_history()
        stage_history = (
            history.get("models", {})
            .get(model, {})
            .get("stages", {})
            .get(stage, {})
        )
        prompt_tps = stage_history.get("prompt_tokens_per_second_avg")
        output_tps = stage_history.get("output_tokens_per_second_avg")
        first_token = stage_history.get("first_token_latency_seconds_avg")
        if isinstance(prompt_tps, (int, float)) and prompt_tps > 0:
            default_prompt_tps = max(0.5, float(prompt_tps) * 0.75)
        if isinstance(output_tps, (int, float)) and output_tps > 0:
            default_output_tps = max(0.25, float(output_tps) * 0.70)
        if isinstance(first_token, (int, float)) and first_token > 0:
            first_token_seconds = float(first_token) * 1.75

        estimated_seconds = (
            120.0
            + first_token_seconds
            + (input_tokens / default_prompt_tps) * 1.35
            + (output_tokens / default_output_tps) * 1.45
        )
        if stage == "decision_synthesis":
            estimated_seconds *= 1.15
        if fallback:
            estimated_seconds *= 1.30

        hard_timeout = int(math.ceil(estimated_seconds / 30.0) * 30)
        hard_timeout = max(cls.MIN_HARD_TIMEOUT_SECONDS, hard_timeout)
        hard_timeout = min(cls.MAX_HARD_TIMEOUT_SECONDS, hard_timeout)

        estimated_prompt_seconds = input_tokens / default_prompt_tps
        idle_timeout = int(
            math.ceil(
                max(
                    cls.MIN_IDLE_TIMEOUT_SECONDS,
                    first_token_seconds + estimated_prompt_seconds * 1.75 + 120,
                )
                / 30.0
            )
            * 30
        )
        idle_timeout = min(cls.MAX_IDLE_TIMEOUT_SECONDS, idle_timeout)
        idle_timeout = min(idle_timeout, max(240, hard_timeout - 60))
        return hard_timeout, idle_timeout

    @staticmethod
    def _record_fingerprint(record: EvidenceRecord) -> str:
        digest = hashlib.sha256()
        digest.update(record.path.encode("utf-8", errors="replace"))
        digest.update(str(record.source_line_start).encode("ascii"))
        digest.update(str(record.source_line_end).encode("ascii"))
        digest.update("\n".join(record.lines).encode("utf-8", errors="replace"))
        return digest.hexdigest().upper()

    @classmethod
    def _decision_checkpoint_key(
        cls,
        goal: str,
        records: List[EvidenceRecord],
    ) -> str:
        digest = hashlib.sha256()
        digest.update(cls.CHECKPOINT_VERSION.encode("ascii"))
        digest.update((goal or "").encode("utf-8", errors="replace"))
        for record in records:
            digest.update(cls._record_fingerprint(record).encode("ascii"))
        return digest.hexdigest().upper()

    @classmethod
    def _decision_checkpoint_path(
        cls,
        goal: str,
        records: List[EvidenceRecord],
    ) -> Path:
        key = cls._decision_checkpoint_key(goal, records)
        return (
            Path.cwd()
            / "workspace_logs"
            / "decision_checkpoints"
            / f"DECIDE_{key[:20]}.json"
        )

    @classmethod
    def _load_decision_checkpoint(
        cls,
        goal: str,
        records: List[EvidenceRecord],
    ) -> Dict[str, Any]:
        key = cls._decision_checkpoint_key(goal, records)
        path = cls._decision_checkpoint_path(goal, records)
        if not path.exists():
            return {
                "version": cls.CHECKPOINT_VERSION,
                "key": key,
                "completed_batches": {},
            }
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {
                "version": cls.CHECKPOINT_VERSION,
                "key": key,
                "completed_batches": {},
            }
        if (
            not isinstance(payload, dict)
            or payload.get("version") != cls.CHECKPOINT_VERSION
            or payload.get("key") != key
        ):
            return {
                "version": cls.CHECKPOINT_VERSION,
                "key": key,
                "completed_batches": {},
            }
        payload.setdefault("completed_batches", {})
        return payload

    @classmethod
    def _save_decision_checkpoint(
        cls,
        goal: str,
        records: List[EvidenceRecord],
        payload: Dict[str, Any],
    ) -> str:
        path = cls._decision_checkpoint_path(goal, records)
        path.parent.mkdir(parents=True, exist_ok=True)
        payload["version"] = cls.CHECKPOINT_VERSION
        payload["key"] = cls._decision_checkpoint_key(goal, records)
        payload["updated_utc"] = datetime.now(timezone.utc).isoformat()
        temporary = path.with_suffix(".tmp")
        temporary.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        temporary.replace(path)
        return str(path)

    @classmethod
    def _fact_extraction_schema(
        cls,
        records: List[EvidenceRecord],
    ) -> Dict[str, Any]:
        """Build a batch-specific schema for the Stage-A contract.

        Ollama receives only evidence IDs and surface labels that are valid for
        the current batch. The deterministic validator still enforces the
        evidence-ID-to-surface relationship and exact source-line bounds.
        """
        evidence_ids = sorted({
            record.evidence_id for record in records
        })
        allowed_surfaces = sorted(
            {
                tag
                for record in records
                for tag in record.coverage_tags
            }
            | {"supporting"}
        )
        minimum_line = min(
            (record.source_line_start for record in records),
            default=1,
        )
        maximum_line = max(
            (record.source_line_end for record in records),
            default=1,
        )
        return {
            "type": "object",
            "additionalProperties": False,
            "required": ["facts", "unknowns"],
            "properties": {
                "facts": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "additionalProperties": False,
                        "required": [
                            "evidence_id", "line_start", "line_end",
                            "surface", "fact",
                        ],
                        "properties": {
                            "evidence_id": {
                                "type": "string",
                                "enum": evidence_ids,
                            },
                            "line_start": {
                                "type": "integer",
                                "minimum": minimum_line,
                                "maximum": maximum_line,
                            },
                            "line_end": {
                                "type": "integer",
                                "minimum": minimum_line,
                                "maximum": maximum_line,
                            },
                            "surface": {
                                "type": "string",
                                "enum": allowed_surfaces,
                            },
                            "fact": {"type": "string"},
                        },
                    },
                },
                "unknowns": {
                    "type": "array",
                    "items": {"type": "string"},
                },
            },
        }

    def _stage_a_prompt(
        self,
        goal: str,
        records: List[EvidenceRecord],
        batch_number: int,
        batch_count: int,
    ) -> str:
        required_surfaces = self._required_architecture_coverage(goal)
        compact_goal = self._compact_goal(goal)
        if len(compact_goal) > 2600:
            compact_goal = (
                compact_goal[:1300]
                + "\n[Owner-goal middle omitted for evidence extraction.]\n"
                + compact_goal[-1300:]
            )
        required_ids = [
            record.evidence_id
            for record in records
            if record.required_for_decision
        ]
        allowed_surface_lines = [
            f"{record.evidence_id}: "
            + ", ".join(sorted(set(record.coverage_tags) | {"supporting"}))
            for record in records
        ]
        return "\n".join(
            [
                "STAGE A — CITATION-VALIDATED SOURCE FACT EXTRACTION",
                f"Evidence batch {batch_number} of {batch_count}.",
                "Return exactly one JSON object matching the supplied schema.",
                "",
                "OWNER OBJECTIVE (COMPACT)",
                compact_goal,
                "",
                "OVERALL ARCHITECTURE SURFACES (CONTEXT ONLY)",
                ", ".join(required_surfaces) or "supporting",
                "Do not use a surface label merely because it appears above.",
                "",
                "ALLOWED SURFACES BY EVIDENCE ID",
                *allowed_surface_lines,
                "",
                "REQUIRED EVIDENCE IDS IN THIS BATCH",
                ", ".join(required_ids) or "None",
                "",
                "LINE-NUMBERED SOURCE EVIDENCE",
                self._numbered_evidence(records),
                "",
                "EXTRACTION RULES",
                "- Extract implementation facts only; do not propose a fix.",
                "- Every fact must cite one supplied evidence ID and a range "
                "inside that ID's exact source-line bounds.",
                "- For each fact, surface MUST be exactly one label listed "
                "for that fact's evidence ID under ALLOWED SURFACES BY "
                "EVIDENCE ID.",
                "- Never copy an overall architecture surface into a fact "
                "unless that exact label is allowed for the cited evidence ID.",
                "- If a fact does not cleanly match an allowed architecture "
                "surface, use supporting.",
                "- Produce at least one meaningful fact for every REQUIRED "
                "evidence ID in this batch.",
                "- Cover every required architecture surface present in this "
                "batch's evidence tags.",
                "- Record unresolved questions in unknowns; never invent facts.",
                "- Keep facts concise.",
            ]
        )

    @classmethod
    def _stage_a_output_tokens(
        cls,
        records: List[EvidenceRecord],
    ) -> int:
        required_count = max(
            1,
            sum(1 for record in records if record.required_for_decision),
        )
        calculated = 420 + required_count * 220 + len(records) * 60
        return min(
            cls.MAX_STAGE_A_OUTPUT_TOKENS,
            max(cls.MIN_STAGE_A_OUTPUT_TOKENS, calculated),
        )

    def _pack_stage_a_batches(
        self,
        goal: str,
        records: List[EvidenceRecord],
    ) -> List[List[EvidenceRecord]]:
        ordered = sorted(
            records,
            key=lambda record: (
                not record.required_for_decision,
                -record.relevance_score,
                record.path.lower(),
                record.source_line_start,
            ),
        )
        batches: List[List[EvidenceRecord]] = []
        current: List[EvidenceRecord] = []
        for record in ordered:
            proposed = current + [record]
            probe = self._stage_a_prompt(goal, proposed, 1, 1)
            proposed_output = self._stage_a_output_tokens(proposed)
            proposed_input = self._estimate_tokens(probe)
            fits_context = self._choose_context_window(
                probe,
                proposed_output,
            ) is not None
            fits_practical_budget = (
                proposed_input <= self.MAX_STAGE_A_ESTIMATED_INPUT_TOKENS
            )
            if fits_context and fits_practical_budget:
                current = proposed
                continue
            if not current:
                if not fits_context:
                    raise RuntimeError(
                        "DECIDE preflight blocked: one evidence window exceeds "
                        "the maximum supported context budget. Investigation "
                        "must produce a smaller source window."
                    )
                # A single evidence window may marginally exceed the practical
                # throughput target. It is still safer than splitting source
                # lines without a semantic boundary, and remains hard-bounded
                # by the context preflight.
                current = [record]
                continue
            batches.append(current)
            current = [record]
            single = self._stage_a_prompt(goal, current, 1, 1)
            if self._choose_context_window(
                single,
                self._stage_a_output_tokens(current),
            ) is None:
                raise RuntimeError(
                    "DECIDE preflight blocked: one evidence window exceeds "
                    "the maximum supported context budget."
                )
        if current:
            batches.append(current)
        return batches

    @staticmethod
    def _batch_fingerprint(records: List[EvidenceRecord]) -> str:
        digest = hashlib.sha256()
        for record in records:
            digest.update(
                AICollaborationLayer._record_fingerprint(record).encode("ascii")
            )
        return digest.hexdigest().upper()


    @staticmethod
    def _surface_markers(surface: str) -> tuple[str, ...]:
        marker_groups = {
            "preference_declaration": (
                "val collectormodekey",
                'booleanpreferenceskey("collectormode',
                'booleanpreferenceskey("collector_mode',
            ),
            "preference_write_path": (
                "oncollectormodechange(",
                "oncheckedchange",
                "collectormodekey] =",
            ),
            "preference_observation_path": (
                "rememberpreference(collectormodekey",
                "rememberpreference(key = collectormodekey",
                "collectasstate",
                "collectasstatewithlifecycle",
                "stateflow",
                ".flow",
                "datastore.data",
                "getpreference(",
                "preferences[",
                "launchedeffect(collectormode",
            ),
            "navigation_graph": (
                "navigationitems",
                "navhost(",
                "composable(",
                "screens.mainscreens",
                "startdestination",
            ),
            "live_destination_transition": (
                "launchedeffect(",
                "navcontroller.navigate(",
                ".navigate(",
                "popbackstack(",
                "currentdestination",
                "currentbackstack",
                "currentroute",
                "popupto(",
                "startdestination",
                "navhost(",
            ),
            "online_home_reachability": (
                "screens.home",
                "navigationtab.home",
                "homescreen(",
                "onlinehome(",
            ),
            "runtime_fatal_exception": (
                "fatal exception",
                "androidruntime",
                "process:",
                "crashhandler:",
                "composeinternal:",
                "app crashed",
                "error was captured in composition",
            ),
            "runtime_stack_trace": (
                "caused by:",
                " at ",
                "exception",
                "error",
            ),
        }
        return marker_groups.get(surface, ())

    @classmethod
    def _surface_has_semantic_support(
        cls,
        surface: str,
        excerpt: str,
    ) -> bool:
        if surface in {"supporting", "runtime_source_frame"}:
            return bool(excerpt.strip())
        lower = excerpt.lower()
        if surface == "preference_write_path":
            return (
                "oncollectormodechange(" in lower
                or "collectormodekey] =" in lower
                or (
                    "oncheckedchange" in lower
                    and (
                        "collectormode" in lower
                        or "collectormodekey" in lower
                    )
                )
            )
        if surface == "preference_observation_path":
            collector_context = (
                "collectormode" in lower
                or "collectormodekey" in lower
            )
            observation_marker = any(
                marker in lower
                for marker in (
                    "rememberpreference(",
                    "collectasstate",
                    "collectasstatewithlifecycle",
                    "stateflow",
                    ".flow",
                    "datastore.data",
                    "getpreference(",
                    "preferences[",
                    "launchedeffect(collectormode",
                )
            )
            return collector_context and observation_marker
        if surface == "live_destination_transition":
            # Investigation assigns this tag only when Collector Mode context
            # exists in the file. The exact decision window must prove the
            # transition/navigation construction itself; Collector Mode may be
            # in another bounded window from the same source file.
            return any(
                marker in lower
                for marker in (
                    "launchedeffect(",
                    "navcontroller.navigate(",
                    ".navigate(",
                    "popbackstack(",
                    "currentdestination",
                    "currentbackstack",
                    "currentroute",
                    "popupto(",
                    "startdestination",
                    "navhost(",
                )
            )
        if surface == "runtime_stack_trace" and re.search(
            r"\bat\s+[A-Za-z0-9_.$]+\([^)]*\)",
            excerpt,
        ):
            return True
        markers = cls._surface_markers(surface)
        if not markers:
            return True
        return any(marker in lower for marker in markers)

    @staticmethod
    def _runtime_fatal_block(
        record: EvidenceRecord,
    ) -> Optional[tuple[int, int, List[str]]]:
        lines = list(record.lines)
        fatal_offset = next(
            (
                index
                for index, line in enumerate(lines)
                if (
                    "fatal exception" in line.lower()
                    or (
                        "crashhandler:" in line.lower()
                        and "app crashed" in line.lower()
                    )
                    or (
                        "composeinternal:" in line.lower()
                        and "error was captured in composition" in line.lower()
                    )
                )
            ),
            None,
        )
        if fatal_offset is None:
            return None
        end = min(len(lines) - 1, fatal_offset + 79)
        # Stop after the useful exception/stack region when Logcat moves to an
        # unrelated process lifecycle line. Preserve at least eight lines.
        for index in range(fatal_offset + 8, min(len(lines), fatal_offset + 80)):
            lower = lines[index].lower()
            if any(
                marker in lower
                for marker in (
                    "process has died",
                    "force finishing activity",
                    "am_crash",
                    "win death",
                )
            ):
                end = index
                break
        return (
            record.source_line_start + fatal_offset,
            record.source_line_start + end,
            lines[fatal_offset : end + 1],
        )

    @classmethod
    def _runtime_surface_anchor(
        cls,
        record: EvidenceRecord,
        surface: str,
    ) -> Optional[tuple[int, int, str]]:
        block = cls._runtime_fatal_block(record)
        if block is None:
            return None
        block_start, block_end, block_lines = block
        if surface == "runtime_fatal_exception":
            exception_offsets = [
                index
                for index, line in enumerate(block_lines)
                if (
                    "fatal exception" in line.lower()
                    or (
                        "crashhandler:" in line.lower()
                        and "app crashed" in line.lower()
                    )
                    or (
                        "composeinternal:" in line.lower()
                        and "error was captured in composition" in line.lower()
                    )
                    or re.search(
                        r"\b(?:java|kotlin|androidx|kotlinx)\.[A-Za-z0-9_.$]*(?:Exception|Error)\b",
                        line,
                    )
                    or "process:" in line.lower()
                )
            ]
            if not exception_offsets:
                return None
            start_offset = min(exception_offsets)
            end_offset = min(max(exception_offsets) + 1, len(block_lines) - 1)
            return (
                block_start + start_offset,
                block_start + end_offset,
                "\n".join(block_lines[start_offset : end_offset + 1]),
            )
        if surface == "runtime_stack_trace":
            frame_offsets = [
                index
                for index, line in enumerate(block_lines)
                if (
                    "caused by:" in line.lower()
                    or re.search(r"\bat\s+[A-Za-z0-9_.$]+\([^)]*\)", line)
                )
            ]
            if not frame_offsets:
                return None
            start_offset = min(frame_offsets)
            end_offset = max(frame_offsets)
            return (
                block_start + start_offset,
                block_start + end_offset,
                "\n".join(block_lines[start_offset : end_offset + 1]),
            )
        return None

    @classmethod
    def _surface_anchor(
        cls,
        record: EvidenceRecord,
        surface: str,
    ) -> Optional[tuple[int, int, str]]:
        """Locate a small exact source range that proves one surface.

        This intentionally uses the same marker contract as validation. It is
        therefore safe for checkpoint migration: generated facts cannot pass
        merely because a filename or an unrelated part of the file was ranked
        for the surface.
        """

        if surface in {"runtime_fatal_exception", "runtime_stack_trace"}:
            return cls._runtime_surface_anchor(record, surface)
        if surface == "runtime_source_frame":
            for source_line in record.runtime_source_frame_lines:
                if not record.contains_source_range(source_line, source_line):
                    continue
                radius = cls.DETERMINISTIC_FACT_CONTEXT_RADIUS
                line_start = max(record.source_line_start, source_line - radius)
                line_end = min(record.source_line_end, source_line + radius)
                excerpt_lines = record.excerpt(line_start, line_end)
                if excerpt_lines:
                    return line_start, line_end, "\n".join(excerpt_lines)
            return None
        markers = cls._surface_markers(surface)
        if not markers:
            return None
        primary = cls._find_surface_anchor_in_lines(
            list(record.lines),
            surface,
            source_line_start=record.source_line_start,
        )
        if primary is not None:
            line_start, line_end, excerpt_lines = primary
            return line_start, line_end, "\n".join(excerpt_lines)

        for key, verified_lines in record.verified_source_ranges.items():
            try:
                verified_start, _ = (
                    int(value) for value in key.split(":", 1)
                )
            except (TypeError, ValueError):
                continue
            anchor = cls._find_surface_anchor_in_lines(
                list(verified_lines),
                surface,
                source_line_start=verified_start,
            )
            if anchor is None:
                continue
            line_start, line_end, excerpt_lines = anchor
            return line_start, line_end, "\n".join(excerpt_lines)
        return None

    @classmethod
    def _deterministic_fact(
        cls,
        record: EvidenceRecord,
        surface: str,
    ) -> Optional[Dict[str, Any]]:
        anchor = cls._surface_anchor(record, surface)
        if anchor is None:
            return None
        line_start, line_end, excerpt = anchor
        compact_code = " ".join(
            line.strip()
            for line in excerpt.splitlines()
            if line.strip()
        )
        limit = 900 if surface.startswith("runtime_") else cls.DETERMINISTIC_FACT_CODE_CHARS
        if len(compact_code) > limit:
            compact_code = compact_code[: limit - 3] + "..."
        label = surface.replace("_", " ")
        evidence_kind = "captured runtime evidence" if surface.startswith("runtime_") else "source code"
        return {
            "evidence_id": record.evidence_id,
            "line_start": line_start,
            "line_end": line_end,
            "surface": surface,
            "fact": f"{label} is evidenced by {evidence_kind}: {compact_code}",
        }

    @classmethod
    def _deterministic_stage_a_payload(
        cls,
        goal: str,
        records: List[EvidenceRecord],
        existing_facts: Optional[List[Dict[str, Any]]] = None,
        existing_unknowns: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        """Build or repair Phase-7 Stage-A facts without a model call.

        Saved valid facts are retained. Missing Phase-7 architecture surfaces
        and missing required evidence IDs are filled from exact source anchors.
        This keeps interrupted migrations bounded to milliseconds rather than
        rerunning two local models for every evidence window.
        """

        facts = [dict(item) for item in (existing_facts or [])]
        unknowns = [str(item) for item in (existing_unknowns or [])]
        seen = {
            (
                str(item.get("evidence_id", "")).upper(),
                int(item.get("line_start", 0) or 0),
                int(item.get("line_end", 0) or 0),
                str(item.get("surface", "supporting")),
            )
            for item in facts
            if isinstance(item, dict)
        }
        represented_surfaces = {
            str(item.get("surface", ""))
            for item in facts
            if isinstance(item, dict)
        }
        cited_ids = {
            str(item.get("evidence_id", "")).upper()
            for item in facts
            if isinstance(item, dict)
        }
        required_surfaces = set(cls._required_architecture_coverage(goal))

        def add_fact(record: EvidenceRecord, surface: str) -> bool:
            fact = cls._deterministic_fact(record, surface)
            if fact is None:
                return False
            key = (
                record.evidence_id.upper(),
                int(fact["line_start"]),
                int(fact["line_end"]),
                surface,
            )
            if key in seen:
                return True
            seen.add(key)
            facts.append(fact)
            represented_surfaces.add(surface)
            cited_ids.add(record.evidence_id.upper())
            return True

        # First add semantically provable architecture facts. The intersection
        # prevents over-ranked evidence tags from becoming fabricated facts.
        for surface in sorted(required_surfaces - represented_surfaces):
            for record in records:
                if surface not in record.coverage_tags:
                    continue
                if add_fact(record, surface):
                    break

        # Every record selected as REQUIRED must still contribute a meaningful
        # fact. Prefer an architecture surface that the exact excerpt proves.
        for record in records:
            if (
                not record.required_for_decision
                or record.evidence_id.upper() in cited_ids
            ):
                continue
            candidate_surfaces = [
                surface
                for surface in record.coverage_tags
                if surface in required_surfaces
            ]
            added = any(add_fact(record, surface) for surface in candidate_surfaces)
            if added:
                continue
            # Do not fabricate a generic supporting claim from irrelevant code.
            unknowns.append(
                f"No deterministic goal-relevant source anchor was found for "
                f"required evidence {record.evidence_id} ({record.path})."
            )

        return {
            "facts": facts,
            "unknowns": cls._unique_strings(unknowns),
        }

    @staticmethod
    def _factset_fingerprint(
        facts: List[Dict[str, Any]],
        unknowns: List[str],
    ) -> str:
        canonical_facts = sorted(
            [
                {
                    "evidence_id": str(item.get("evidence_id", "")),
                    "line_start": int(item.get("line_start", 0) or 0),
                    "line_end": int(item.get("line_end", 0) or 0),
                    "surface": str(item.get("surface", "")),
                    "fact": str(item.get("fact", "")),
                }
                for item in facts
                if isinstance(item, dict)
            ],
            key=lambda item: (
                item["evidence_id"],
                item["line_start"],
                item["line_end"],
                item["surface"],
                item["fact"],
            ),
        )
        payload = {
            "facts": canonical_facts,
            "unknowns": sorted(str(item) for item in unknowns),
        }
        return hashlib.sha256(
            json.dumps(
                payload,
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            ).encode("utf-8")
        ).hexdigest().upper()

    @staticmethod
    def _invalidate_stage_b_checkpoint(
        checkpoint: Dict[str, Any],
        reason: str,
    ) -> None:
        checkpoint["stage_b_completed"] = False
        checkpoint.pop("stage_b_package", None)
        checkpoint.pop("stage_b_package_sha256", None)
        checkpoint.pop("stage_b_factset_sha256", None)
        checkpoint["stage_b_validation_errors"] = [reason]

    def _validate_fact_payload(
        self,
        payload: Dict[str, Any],
        records: List[EvidenceRecord],
        goal: str = "",
    ) -> tuple[List[Dict[str, Any]], List[str], List[str]]:
        errors: List[str] = []
        allowed = {
            record.evidence_id.upper(): record
            for record in records
        }
        raw_facts = payload.get("facts")
        raw_unknowns = payload.get("unknowns")
        if not isinstance(raw_facts, list):
            return [], [], ["Stage-A facts must be a list."]
        if not isinstance(raw_unknowns, list):
            errors.append("Stage-A unknowns must be a list.")
            raw_unknowns = []

        facts: List[Dict[str, Any]] = []
        cited_ids = set()
        for index, fact in enumerate(raw_facts, start=1):
            if not isinstance(fact, dict):
                errors.append(f"Stage-A fact {index} is not an object.")
                continue
            evidence_id = str(fact.get("evidence_id", "")).strip().upper()
            record = allowed.get(evidence_id)
            if record is None:
                errors.append(
                    f"Stage-A fact {index} uses unknown evidence ID "
                    f"{evidence_id or '[empty]'}."
                )
                continue
            try:
                line_start = int(fact.get("line_start"))
                line_end = int(fact.get("line_end"))
            except (TypeError, ValueError):
                errors.append(f"Stage-A fact {index} has invalid line numbers.")
                continue
            if not record.contains_source_range(line_start, line_end):
                errors.append(
                    f"Stage-A fact {index} is outside {record.evidence_id} "
                    f"bounds {record.source_line_start}-{record.source_line_end}."
                )
                continue
            statement = str(fact.get("fact", "")).strip()
            if len(statement) < 10:
                errors.append(f"Stage-A fact {index} is not meaningful.")
                continue
            surface = str(fact.get("surface", "supporting")).strip()
            if surface != "supporting" and surface not in record.coverage_tags:
                errors.append(
                    f"Stage-A fact {index} assigns unsupported surface "
                    f"{surface} to {record.evidence_id}."
                )
                continue
            verified_excerpt = "\n".join(
                record.excerpt(line_start, line_end)
            )
            if not self._surface_has_semantic_support(
                surface,
                verified_excerpt,
            ):
                errors.append(
                    f"Stage-A fact {index} assigns surface {surface} to "
                    f"{record.evidence_id}, but the cited source excerpt does "
                    "not contain the implementation markers required for that "
                    "surface."
                )
                continue
            if (
                surface == "supporting"
                and record.required_for_decision
                and self._required_architecture_coverage(goal)
            ):
                required = set(self._required_architecture_coverage(goal))
                candidate_surfaces = [
                    tag for tag in record.coverage_tags if tag in required
                ]
                if candidate_surfaces and not any(
                    self._surface_has_semantic_support(tag, verified_excerpt)
                    for tag in candidate_surfaces
                ):
                    errors.append(
                        f"Stage-A fact {index} labels unrelated source as "
                        f"supporting for required evidence {record.evidence_id}; "
                        "the cited excerpt contains none of that record's "
                        "Phase-7 architecture markers."
                    )
                    continue
            canonical = {
                "evidence_id": record.evidence_id,
                "file": record.path,
                "line_start": line_start,
                "line_end": line_end,
                "surface": surface,
                "fact": statement,
                "verified_excerpt": verified_excerpt,
            }
            facts.append(canonical)
            cited_ids.add(record.evidence_id.upper())

        for record in records:
            if (
                record.required_for_decision
                and record.evidence_id.upper() not in cited_ids
            ):
                errors.append(
                    "Stage A did not extract a fact from REQUIRED evidence: "
                    f"{record.evidence_id} | {record.path}."
                )

        unknowns = [
            str(item).strip()
            for item in raw_unknowns
            if str(item).strip()
        ]
        if not facts:
            supporting_only_phase7_batch = (
                (self._is_phase7_transition_goal(goal)
                 or self._is_phase7_runtime_crash_goal(goal))
                and not any(record.required_for_decision for record in records)
            )
            if not supporting_only_phase7_batch:
                errors.append("Stage A produced no citation-valid facts.")
        return facts, unknowns, errors


    @classmethod
    def _is_phase7_transition_goal(cls, goal: str) -> bool:
        lower = (goal or "").lower()
        if cls._is_phase7_runtime_crash_goal(goal):
            return False
        return bool(cls._required_architecture_coverage(goal)) and all(
            marker in lower
            for marker in ("collector mode", "online home")
        ) and any(
            marker in lower
            for marker in ("live-disable", "live disable", "disabled while")
        )

    def _resolve_record_source_path(
        self,
        record: EvidenceRecord,
    ) -> Optional[Path]:
        """Resolve one evidence record back to its current project file.

        Evidence paths may be absolute, project-relative, relative to the
        parent of a nested repository, or normalized with forward slashes on
        Windows.  Deterministic recovery must not depend on which repository
        root the owner selected at startup.
        """

        project_text = str(getattr(self, "_prepared_project_path", "") or "")
        if not project_text:
            return None

        project = Path(project_text)
        raw = Path(record.path)
        candidates: List[Path] = []
        if raw.is_absolute():
            candidates.append(raw)
        else:
            candidates.extend(
                [
                    project / raw,
                    project.parent / raw,
                ]
            )

        seen = set()
        for candidate in candidates:
            key = os.path.normcase(os.path.abspath(str(candidate)))
            if key in seen:
                continue
            seen.add(key)
            if candidate.is_file():
                return candidate

        # Final bounded fallback: locate the same filename under the selected
        # project and prefer the path whose normalized suffix matches the
        # evidence path.  This handles the Echo-Music-main/Echo-Music-main
        # nesting without scanning outside the selected project tree.
        wanted = str(record.path).replace("\\", "/").lower().lstrip("./")
        filename = Path(record.path).name
        if not filename or not project.is_dir():
            return None
        matches: List[tuple[int, str, Path]] = []
        try:
            for candidate in project.rglob(filename):
                if not candidate.is_file():
                    continue
                try:
                    relative = candidate.relative_to(project)
                    relative_text = str(relative).replace("\\", "/").lower()
                except ValueError:
                    relative_text = str(candidate).replace("\\", "/").lower()
                suffix_score = len(relative_text) if wanted.endswith(relative_text) else 0
                matches.append((suffix_score, relative_text, candidate))
        except OSError:
            return None
        if not matches:
            return None
        matches.sort(key=lambda item: (-item[0], len(item[1]), item[1]))
        return matches[0][2]

    def _full_source_lines_for_record(
        self,
        record: EvidenceRecord,
    ) -> List[str]:
        candidate = self._resolve_record_source_path(record)
        if candidate is None:
            return []
        content = read_source_file(str(candidate)) or ""
        return content.splitlines()

    def _recover_missing_surfaces_from_full_sources(
        self,
        goal: str,
        records: List[EvidenceRecord],
        missing_surfaces: List[str],
        existing_facts: List[Dict[str, Any]],
    ) -> tuple[List[Dict[str, Any]], List[str]]:
        """Recover exact Stage-A facts directly from current source files.

        This is the last deterministic guard before DECIDE blocks.  It scans
        the complete current files represented by the already selected
        evidence records, adds only a small verified citation range, and never
        uses documentation or owner prose as implementation evidence.
        """

        recovered: List[Dict[str, Any]] = []
        errors: List[str] = []
        existing_keys = {
            (
                str(item.get("evidence_id", "")).upper(),
                int(item.get("line_start", 0) or 0),
                int(item.get("line_end", 0) or 0),
                str(item.get("surface", "")),
            )
            for item in existing_facts
            if isinstance(item, dict)
        }

        for surface in missing_surfaces:
            source_records = [
                record
                for record in records
                if record.artifact_kind not in {"runtime_evidence", "documentation"}
            ]
            source_records.sort(
                key=lambda record: (
                    surface not in record.coverage_tags,
                    Path(record.path).name.lower()
                    not in {
                        "mainactivity.kt",
                        "homescreen.kt",
                        "navigationbuilder.kt",
                        "contentsettings.kt",
                    },
                    -int(record.relevance_score),
                    record.path.lower(),
                )
            )

            found = False
            for record in source_records:
                full_lines = self._full_source_lines_for_record(record)
                if not full_lines:
                    continue
                anchor = self._find_surface_anchor_in_lines(
                    full_lines,
                    surface,
                    source_line_start=1,
                )
                if anchor is None:
                    continue
                line_start, line_end, excerpt_lines = anchor
                excerpt = "\n".join(excerpt_lines)
                if not self._surface_has_semantic_support(surface, excerpt):
                    continue

                # Exact source content, not ranking metadata, authorizes this
                # surface on the record.
                if surface not in record.coverage_tags:
                    record.coverage_tags.append(surface)
                record.add_verified_source_range(
                    line_start,
                    line_end,
                    excerpt_lines,
                )

                compact_code = " ".join(
                    line.strip() for line in excerpt_lines if line.strip()
                )
                if len(compact_code) > self.DETERMINISTIC_FACT_CODE_CHARS:
                    compact_code = compact_code[
                        : self.DETERMINISTIC_FACT_CODE_CHARS - 3
                    ] + "..."
                fact = {
                    "evidence_id": record.evidence_id,
                    "file": record.path,
                    "line_start": int(line_start),
                    "line_end": int(line_end),
                    "surface": surface,
                    "fact": (
                        f"{surface.replace('_', ' ')} is evidenced by current "
                        f"source code: {compact_code}"
                    ),
                    "verified_excerpt": excerpt,
                }
                key = (
                    record.evidence_id.upper(),
                    int(line_start),
                    int(line_end),
                    surface,
                )
                if key not in existing_keys:
                    recovered.append(fact)
                    existing_keys.add(key)
                found = True
                break

            if not found:
                errors.append(
                    f"No exact current-source anchor was found for {surface}."
                )

        return recovered, errors

    @staticmethod
    def _record_named(
        records: List[EvidenceRecord],
        filename: str,
    ) -> Optional[EvidenceRecord]:
        target = filename.lower()
        for record in records:
            if Path(record.path).name.lower() == target:
                return record
        return None

    @staticmethod
    def _balanced_source_block(
        lines: List[str],
        pattern: str,
        *,
        max_lines: int = 96,
    ) -> Optional[tuple[int, int, List[str]]]:
        regex = re.compile(pattern, re.IGNORECASE)
        anchor = next(
            (index for index, line in enumerate(lines) if regex.search(line)),
            None,
        )
        if anchor is None:
            return None

        balance = 0
        opened = False
        end = min(len(lines) - 1, anchor + max_lines - 1)
        for index in range(anchor, min(len(lines), anchor + max_lines)):
            line = lines[index]
            opens = line.count("{")
            closes = line.count("}")
            if opens:
                opened = True
            balance += opens - closes
            end = index
            if opened and balance <= 0:
                break
        if not opened:
            end = min(len(lines) - 1, anchor + 5)
        return anchor + 1, end + 1, list(lines[anchor : end + 1])

    @staticmethod
    def _source_range_around(
        lines: List[str],
        pattern: str,
        *,
        before: int = 2,
        after: int = 3,
    ) -> Optional[tuple[int, int, List[str]]]:
        regex = re.compile(pattern, re.IGNORECASE)
        anchor = next(
            (index for index, line in enumerate(lines) if regex.search(line)),
            None,
        )
        if anchor is None:
            return None
        start = max(0, anchor - before)
        end = min(len(lines) - 1, anchor + after)
        return start + 1, end + 1, list(lines[start : end + 1])

    def _phase7_transition_context(
        self,
        goal: str,
        records: List[EvidenceRecord],
    ) -> Optional[Dict[str, Any]]:
        if not self._is_phase7_transition_goal(goal):
            return None

        main = self._record_named(records, "MainActivity.kt")
        settings = self._record_named(records, "ContentSettings.kt")
        preferences = self._record_named(records, "PreferenceKeys.kt")
        if main is None or settings is None or preferences is None:
            return None

        main_lines = self._full_source_lines_for_record(main)
        settings_lines = self._full_source_lines_for_record(settings)
        preference_lines = self._full_source_lines_for_record(preferences)
        if not main_lines or not settings_lines or not preference_lines:
            return None

        transition = self._balanced_source_block(
            main_lines,
            r"LaunchedEffect\s*\(\s*collectorMode\s*,\s*currentRoute\s*\)",
        )
        observation = self._source_range_around(
            main_lines,
            r"rememberPreference\s*\(\s*CollectorModeKey",
            before=1,
            after=22,
        )
        write_path = self._source_range_around(
            settings_lines,
            r"\bonCollectorModeChange\s*\(",
            before=2,
            after=5,
        )
        declaration = self._source_range_around(
            preference_lines,
            r"\bval\s+CollectorModeKey\b",
            before=1,
            after=2,
        )
        if transition is None or observation is None or write_path is None or declaration is None:
            return None

        transition_start, transition_end, transition_lines = transition
        transition_text = "\n".join(transition_lines)
        compact_transition = re.sub(r"\s+", "", transition_text).lower()
        enabled_redirect = (
            "if(collectormode" in compact_transition
            and "navcontroller.navigate(screens.library.route)" in compact_transition
        )
        if not enabled_redirect:
            return None

        disable_redirect = (
            (
                "!collectormode" in compact_transition
                or "collectormode==false" in compact_transition
            )
            and "navcontroller.navigate(screens.home.route)" in compact_transition
        )

        for record, source_range in (
            (main, transition),
            (main, observation),
            (settings, write_path),
            (preferences, declaration),
        ):
            start, end, excerpt = source_range
            record.add_verified_source_range(start, end, excerpt)

        return {
            "main": main,
            "settings": settings,
            "preferences": preferences,
            "transition": transition,
            "observation": observation,
            "write_path": write_path,
            "declaration": declaration,
            "disable_redirect_present": disable_redirect,
        }

    @staticmethod
    def _phase7_fact(
        record: EvidenceRecord,
        source_range: tuple[int, int, List[str]],
        surface: str,
        statement: str,
    ) -> Dict[str, Any]:
        line_start, line_end, excerpt_lines = source_range
        return {
            "evidence_id": record.evidence_id,
            "file": record.path,
            "line_start": int(line_start),
            "line_end": int(line_end),
            "surface": surface,
            "fact": statement,
            "verified_excerpt": "\n".join(excerpt_lines),
        }

    def _augment_phase7_compiler_facts(
        self,
        goal: str,
        records: List[EvidenceRecord],
        facts: List[Dict[str, Any]],
    ) -> tuple[List[Dict[str, Any]], Optional[Dict[str, Any]]]:
        context = self._phase7_transition_context(goal, records)
        if context is None:
            return list(facts), None

        main = context["main"]
        settings = context["settings"]
        preferences = context["preferences"]
        exact_facts = [
            self._phase7_fact(
                main,
                context["transition"],
                "live_destination_transition",
                "MainActivity.LaunchedEffect(collectorMode, currentRoute) redirects Home/ListenTogether to Screens.Library only while collectorMode is true; the exact block contains no true-to-false redirect to Screens.Home.",
            ),
            self._phase7_fact(
                main,
                context["observation"],
                "preference_observation_path",
                "MainActivity observes CollectorModeKey as Compose state and derives navigationItems/defaultOpenTab from collectorMode, so the preference value changes live without recreating the activity.",
            ),
            self._phase7_fact(
                settings,
                context["write_path"],
                "preference_write_path",
                "ContentSettings owns onCollectorModeChange and writes the live Collector Mode preference from the settings toggle.",
            ),
            self._phase7_fact(
                preferences,
                context["declaration"],
                "preference_declaration",
                "PreferenceKeys declares CollectorModeKey as the persisted Collector Mode boolean key.",
            ),
        ]

        if context["disable_redirect_present"]:
            exact_facts[0]["fact"] = (
                "MainActivity.LaunchedEffect(collectorMode, currentRoute) contains both the enabled redirect to Screens.Library and an explicit disabled-state redirect to Screens.Home."
            )

        merged = list(facts)
        seen = {
            (
                str(item.get("evidence_id", "")).upper(),
                int(item.get("line_start", 0) or 0),
                int(item.get("line_end", 0) or 0),
                str(item.get("surface", "")),
            )
            for item in merged
            if isinstance(item, dict)
        }
        for fact in exact_facts:
            key = (
                str(fact["evidence_id"]).upper(),
                int(fact["line_start"]),
                int(fact["line_end"]),
                str(fact["surface"]),
            )
            if key not in seen:
                merged.append(fact)
                seen.add(key)
        context["compiler_facts"] = exact_facts
        return merged, context

    @staticmethod
    def _runtime_crash_source_contract(
        record: EvidenceRecord,
        source_line: int,
    ) -> Optional[Dict[str, Any]]:
        """Resolve the exact null-producing Screens route access at the stack line.

        The preserved DAISY34 source crashes at MainActivity.kt:627 while mapping
        ``navigationItems`` routes. Older acceptance fixtures used a forced
        ``firstOrNull`` dereference at the same frame. Support both shapes, but
        only when one unambiguous expression is located within twelve lines of
        the captured frame.
        """

        text = ""
        path = Path(record.path)
        if path.is_file():
            try:
                text = path.read_text(encoding="utf-8")
            except (OSError, UnicodeError):
                text = ""

        if not text:
            start = max(1, source_line - 16)
            end = min(record.total_lines, source_line + 16)
            excerpt = record.excerpt(start, end)
            if excerpt:
                text = "\n" * (start - 1) + "\n".join(excerpt)
            else:
                text = "\n".join(record.lines)
                if record.source_line_start > 1:
                    text = "\n" * (record.source_line_start - 1) + text

        contracts = [
            {
                "kind": "nullable_navigation_item_map",
                "pattern": re.compile(
                    r"navigationItems\s*\.\s*map\s*\{\s*"
                    r"it\s*\.\s*route\s*\}\s*\.\s*toSet\s*\(\s*\)",
                    re.DOTALL,
                ),
                "safe_expression": (
                    "navigationItems.mapNotNull { it?.route }.toSet()"
                ),
                "root_cause": (
                    "MainActivity.kt:627 maps navigationItems and invokes "
                    "Screens.getRoute on each element. The active list contains "
                    "a null Screens entry during Collector Mode recomposition, "
                    "so navigationItems.map { it.route }.toSet() produces the "
                    "captured NullPointerException."
                ),
                "strategy": (
                    "Replace only navigationItems.map { it.route }.toSet() with "
                    "navigationItems.mapNotNull { it?.route }.toSet(), filtering "
                    "the demonstrated null entry without changing the navigation "
                    "graph, Collector Mode preference flow, or destination logic."
                ),
            },
            {
                "kind": "forced_first_or_null_route",
                "pattern": re.compile(
                    r"navigationItems\s*\.\s*firstOrNull\s*\{\s*"
                    r"it\s*\.\s*route\s*==\s*currentRoute\s*\}\s*"
                    r"!!\s*\.\s*route",
                    re.DOTALL,
                ),
                "safe_expression": (
                    "navigationItems.firstOrNull { it.route == currentRoute }?.route "
                    "?: navigationItems.firstOrNull()?.route ?: Screens.Home.route"
                ),
                "root_cause": (
                    "MainActivity.kt:627 evaluates navigationItems.firstOrNull "
                    "{ it.route == currentRoute } to null and forces the result "
                    "with !! before Screens.getRoute, producing the captured "
                    "NullPointerException during Compose recomposition."
                ),
                "strategy": (
                    "Replace only the forced firstOrNull route lookup with the "
                    "bounded null-safe matching-route, first-route, then Home "
                    "fallback."
                ),
            },
        ]

        candidates: List[tuple[int, int, int, Dict[str, Any], str]] = []
        for contract in contracts:
            for match in contract["pattern"].finditer(text):
                start_line = text.count("\n", 0, match.start()) + 1
                end_line = text.count("\n", 0, match.end()) + 1
                distance = 0 if start_line <= source_line <= end_line else min(
                    abs(source_line - start_line),
                    abs(source_line - end_line),
                )
                if distance <= 12:
                    candidates.append(
                        (distance, start_line, end_line, contract, match.group(0))
                    )

        if not candidates:
            return None
        candidates.sort(key=lambda item: (item[0], item[1], item[2], item[3]["kind"]))
        best = candidates[0]
        if len(candidates) > 1 and candidates[1][0:3] == best[0:3]:
            return None

        return {
            "contract_kind": best[3]["kind"],
            "unsafe_expression": best[4],
            "source_start_line": best[1],
            "source_end_line": best[2],
            "safe_expression": best[3]["safe_expression"],
            "root_cause": best[3]["root_cause"],
            "strategy": best[3]["strategy"],
        }

    @staticmethod
    def _resolved_record_path(
        record: EvidenceRecord,
        goal: str = "",
    ) -> Optional[Path]:
        direct = Path(record.path)
        if direct.is_file():
            return direct
        normalized_record = record.path.replace("\\", "/").lower()
        for raw_line in (goal or "").splitlines():
            candidate_text = raw_line.strip().strip("`\"'")
            if not candidate_text:
                continue
            candidate = Path(candidate_text)
            if not candidate.is_file():
                continue
            normalized_candidate = str(candidate).replace("\\", "/").lower()
            if (
                candidate.name.lower() == Path(record.path).name.lower()
                and normalized_candidate.endswith(normalized_record)
            ):
                return candidate
        return None

    @classmethod
    def _exact_source_reference(
        cls,
        record: EvidenceRecord,
        needle: str,
        claim: str,
        goal: str = "",
    ) -> Optional[Dict[str, Any]]:
        path = cls._resolved_record_path(record, goal)
        if path is None:
            return None
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            return None
        offset = text.find(needle)
        if offset < 0 or text.find(needle, offset + 1) >= 0:
            return None
        line_start = text.count("\n", 0, offset) + 1
        line_end = line_start + needle.count("\n")
        lines = text.splitlines()[line_start - 1 : line_end]
        record.add_verified_source_range(line_start, line_end, lines)
        return {
            "evidence_id": record.evidence_id,
            "line_start": line_start,
            "line_end": line_end,
            "claim": claim,
        }

    def _compile_main_screens_initialization_crash_decision(
        self,
        goal: str,
        records: List[EvidenceRecord],
        facts: List[Dict[str, Any]],
        contract: Dict[str, Any],
    ) -> Optional[Dict[str, Any]]:
        if contract.get("contract_kind") != "main_screens_initialization_cycle":
            return None
        if str(contract.get("exception_simple", "")) != "NullPointerException":
            return None
        if str(contract.get("parameter_name", "")).lower() != "screen":
            return None
        if str(contract.get("source_name", "")).lower() != "floatingnavigationtoolbar.kt":
            return None
        if int(contract.get("source_line", 0) or 0) != 251:
            return None

        by_name: Dict[str, List[EvidenceRecord]] = {}
        for record in records:
            by_name.setdefault(Path(record.path).name.lower(), []).append(record)
        main = next(iter(by_name.get("mainactivity.kt", [])), None)
        screens = next(iter(by_name.get("screens.kt", [])), None)
        toolbar_candidates = by_name.get("floatingnavigationtoolbar.kt", [])
        toolbar = next(
            (
                record for record in toolbar_candidates
                if 251 in record.runtime_source_frame_lines
            ),
            next(iter(toolbar_candidates), None),
        )
        runtime = next(
            (
                record for record in records
                if record.artifact_kind == "runtime_evidence"
                and set(record.coverage_tags).intersection(
                    {"runtime_fatal_exception", "runtime_stack_trace"}
                )
            ),
            None,
        )
        if None in (main, screens, toolbar, runtime):
            return None

        old_property = "val MainScreens = listOf(Home, Search, ListenTogether, Library)"
        new_property = (
            "val MainScreens: List<Screens>\n"
            "            get() = listOf(Home, Search, ListenTogether, Library)"
        )
        main_transition = (
            "val navigationItems = remember(listenTogetherInTopBar, collectorMode)"
        )
        main_usage = "Screens.MainScreens"
        incomplete_guard = "navigationItems.mapNotNull { it?.route }.toSet()"
        toolbar_use = "val selected = isSelected(screen)"

        try:
            main_path = self._resolved_record_path(main, goal)
            screens_path = self._resolved_record_path(screens, goal)
            toolbar_path = self._resolved_record_path(toolbar, goal)
            runtime_path = self._resolved_record_path(runtime, goal)
            if None in (main_path, screens_path, toolbar_path, runtime_path):
                return None
            main_text = main_path.read_text(encoding="utf-8")
            screens_text = screens_path.read_text(encoding="utf-8")
            toolbar_text = toolbar_path.read_text(encoding="utf-8")
            runtime_text = runtime_path.read_text(
                encoding="utf-8", errors="replace"
            )
        except OSError:
            return None

        source_compact = re.sub(r"\s+", "", screens_text)
        new_compact = re.sub(r"\s+", "", new_property)
        old_count = screens_text.count(old_property)
        new_present = new_compact in source_compact
        requires_change = old_count == 1 and not new_present
        already_fixed = old_count == 0 and new_present

        if not (
            main_transition in main_text
            and main_text.count(main_usage) >= 2
            and incomplete_guard in main_text
            and (requires_change or already_fixed)
            and toolbar_text.count(toolbar_use) == 1
            and "Parameter specified as non-null is null" in runtime_text
            and "parameter screen" in runtime_text
            and "FloatingNavigationToolbar.kt:251" in runtime_text
        ):
            return None

        references: List[Dict[str, Any]] = []
        seen = set()
        for fact in facts:
            evidence_id = str(fact.get("evidence_id", "")).strip()
            line_start = int(fact.get("line_start", 0) or 0)
            line_end = int(fact.get("line_end", 0) or 0)
            if not evidence_id or line_start <= 0 or line_end < line_start:
                continue
            key = (evidence_id.upper(), line_start, line_end)
            if key in seen:
                continue
            seen.add(key)
            references.append(
                {
                    "evidence_id": evidence_id,
                    "line_start": line_start,
                    "line_end": line_end,
                    "claim": str(fact.get("fact", ""))[:240],
                }
            )

        exact_specs = [
            (
                main,
                "                val navigationItems = remember(listenTogetherInTopBar, collectorMode) { ",
                "MainActivity rebuilds navigationItems when Collector Mode changes and later reads Screens.MainScreens for the non-Collector toolbar.",
            ),
            (
                main,
                incomplete_guard,
                "The first correction guards only route-set derivation; it does not remove the null item from navigationItems.",
            ),
            (
                screens,
                old_property if requires_change else new_property,
                (
                    "Screens.MainScreens is an eager companion property that reads "
                    "nested Screens object singletons during Screens class initialization."
                    if requires_change
                    else
                    "Screens.MainScreens now uses the exact typed computed getter, "
                    "so nested Screens singletons are read only after class initialization."
                ),
            ),
            (
                toolbar,
                toolbar_use,
                "ToolbarItemsContainer passes every item to the non-null isSelected(screen) callback at the captured frame.",
            ),
        ]
        for record, needle, claim in exact_specs:
            ref = self._exact_source_reference(record, needle, claim, goal)
            if ref is None:
                return None
            key = (
                str(ref["evidence_id"]).upper(),
                int(ref["line_start"]),
                int(ref["line_end"]),
            )
            if key not in seen:
                seen.add(key)
                references.append(ref)

        runtime_lines = runtime_text.splitlines()
        crash_index = next(
            (
                index for index, line in enumerate(runtime_lines)
                if "Parameter specified as non-null is null" in line
                and "parameter screen" in line
            ),
            -1,
        )
        toolbar_index = next(
            (
                index for index, line in enumerate(runtime_lines)
                if "ToolbarItemsContainer(FloatingNavigationToolbar.kt:251)" in line
            ),
            -1,
        )
        if crash_index < 0 or toolbar_index < 0:
            return None
        runtime_start = min(crash_index, toolbar_index) + 1
        runtime_end = max(crash_index, toolbar_index) + 1
        runtime.add_verified_source_range(
            runtime_start,
            runtime_end,
            runtime_lines[runtime_start - 1 : runtime_end],
        )
        runtime_ref = {
            "evidence_id": runtime.evidence_id,
            "line_start": runtime_start,
            "line_end": runtime_end,
            "claim": (
                "Captured Logcat proves a NullPointerException because the non-null "
                "screen callback received null at ToolbarItemsContainer, "
                "FloatingNavigationToolbar.kt:251."
            ),
        }
        key = (runtime.evidence_id.upper(), runtime_start, runtime_end)
        if key not in seen:
            references.append(runtime_ref)

        # The stack frame belongs to the toolbar, but the implementation target
        # is the exact source of the persistent null: the eager MainScreens
        # companion property in Screens.kt.
        contract["target_record_ids"] = {screens.evidence_id.upper()}

        root_cause = (
            "The captured NullPointerException at "
            "FloatingNavigationToolbarKt.ToolbarItemsContainer.screen "
            "(FloatingNavigationToolbar.kt:251) is caused by an eager JVM class-"
            "initialization cycle in Screens.MainScreens. With Collector Mode "
            "enabled at process launch, MainActivity first reads Screens.Library. "
            "Initializing that nested object initializes its Screens superclass; "
            "the Screens companion simultaneously constructs MainScreens and reads "
            "Library.INSTANCE before the in-progress Library object has assigned "
            "its INSTANCE field. MainScreens therefore permanently captures one "
            "null entry. Disabling Collector Mode switches navigationItems to "
            "Screens.MainScreens, and ToolbarItemsContainer passes that null as the "
            "non-null screen parameter. The existing mapNotNull route-set guard is "
            "incomplete because it protects only navigationItemRoutes, not the list "
            "consumed by the toolbar. Restart works because Collector Mode is then "
            "disabled and Screens.MainScreens is initialized directly rather than "
            "through the in-progress Screens.Library subclass initialization path."
        )
        task = (
            "In Screens.kt, replace exactly `" + old_property + "` with `"
            + new_property.replace("\n", " ")
            + "`. Do not modify MainActivity.kt, FloatingNavigationToolbar.kt, "
            "routes, ordering, or any unrelated source."
            if requires_change
            else ""
        )
        risk = (
            "The getter creates a four-item immutable list when MainScreens is read; "
            "the allocation is negligible and preserves the exact Home, Search, "
            "ListenTogether, Library order."
        )
        return {
            "analysis": {
                "evidence_summary": (
                    "The second runtime Logcat, MainActivity transition source, "
                    "Screens companion declaration, and toolbar frame jointly prove "
                    "an eager MainScreens initialization-cycle null."
                ),
                "evidence_references": references,
                "root_cause": [root_cause],
                "risks": [risk],
                "tradeoffs": [
                    "A computed getter removes the circular static snapshot at its "
                    "source while preserving all call sites and route ordering."
                ],
                "implementation_strategy": [
                    "Replace only the eager Screens.MainScreens companion value with "
                    "a typed computed getter so nested Screens object instances are "
                    "read after class initialization has completed."
                ],
                "assumptions": [],
                "unknowns": [],
                "confidence": "HIGH",
            },
            "plan": {
                "change_required": requires_change,
                "verification_only": already_fixed,
                "decision_reason": (
                    (
                        "Runtime and source evidence identify the eager Screens.MainScreens "
                        "property as the persistent null source; a one-property Screens.kt "
                        "correction is required."
                    )
                    if requires_change
                    else
                    (
                        "The exact computed Screens.MainScreens getter is already present. "
                        "No Kotlin edit is justified; the verified state requires a "
                        "deterministic build, artifact, preserved-runtime-evidence, "
                        "documentation, and Git-closure cycle."
                    )
                ),
                "summary": (
                    "Defer MainScreens object lookup until after class initialization."
                    if requires_change
                    else
                    "Verify and close the already-correct MainScreens source state."
                ),
                "target_evidence_ids": [screens.evidence_id],
                "implementation_tasks": [task] if requires_change else [],
                "verification_plan": [
                    "Desktop: review the one-property Screens.kt diff, run "
                    "gradlew.bat assembleArm64FossDebug, verify the expected APK, "
                    "SHA-256, archive integrity, manifest/dex, and repository scope.",
                    "Grouped device block: launch with Collector Mode enabled, disable "
                    "it live and prove Echo Music remains alive and reaches anonymous "
                    "Online Home; enable it again and prove local-first behavior returns.",
                    "Grouped device block: verify embedded local artwork, ordinary "
                    "local playback, and Dolby EAC3-JOC remain functional.",
                    "On any desktop or runtime failure, restore the pre-execution "
                    "Screens.kt and the pre-build APK before stopping."
                ],
                "rollback_plan": (
                    [
                        "Create a Git checkpoint before modification and transactionally "
                        "restore Screens.kt plus the pre-build APK if review, build, "
                        "integrity, or runtime verification fails."
                    ]
                    if requires_change
                    else []
                ),
                "risks": [risk],
                "expected_outcome": (
                    "GOAL_ACHIEVED only when the MainScreens getter builds, the APK "
                    "passes integrity checks, live disable/re-enable completes without "
                    "either NullPointerException, all playback/artwork regressions pass, "
                    "and Evaluation, Learning, documentation, and Git closure complete."
                ),
                "estimated_impact": "LOW",
            },
            "decision_guard": {
                "action": "DETERMINISTIC_MAIN_SCREENS_INIT_COMPILER",
                "compiler_version": "4.0.0",
                "preserve_compiler_references": True,
                "contract_kind": "main_screens_initialization_cycle",
                "exception": "NullPointerException",
                "failed_symbol": "FloatingNavigationToolbarKt.ToolbarItemsContainer.screen",
                "source_frame": "FloatingNavigationToolbar.kt:251",
                "target": "Screens.kt:MainScreens",
                "old_property_sha256": hashlib.sha256(
                    old_property.encode("utf-8")
                ).hexdigest().upper(),
                "source_state": (
                    "REQUIRES_CHANGE" if requires_change else "ALREADY_FIXED"
                ),
                "verified_property_sha256": hashlib.sha256(
                    (old_property if requires_change else new_property).encode("utf-8")
                ).hexdigest().upper(),
            },
        }

    def _compile_runtime_crash_decision(
        self,
        goal: str,
        records: List[EvidenceRecord],
        facts: List[Dict[str, Any]],
    ) -> Optional[Dict[str, Any]]:
        """Compile the preserved Phase-7 runtime crash without a model call."""

        if not self._is_phase7_runtime_crash_goal(goal):
            return None

        contract = self._runtime_crash_contract(records)
        second_crash = self._compile_main_screens_initialization_crash_decision(
            goal,
            records,
            facts,
            contract,
        )
        if second_crash is not None:
            return second_crash

        exception_simple = str(contract.get("exception_simple", ""))
        failed_symbol = str(contract.get("failed_symbol", ""))
        source_name = str(contract.get("source_name", ""))
        source_line = int(contract.get("source_line", 0) or 0)
        if not (
            exception_simple == "NullPointerException"
            and failed_symbol.endswith("Screens.getRoute")
            and source_name.lower() == "mainactivity.kt"
            and source_line == 627
        ):
            return None

        source_record = next(
            (
                record
                for record in records
                if Path(record.path).name.lower() == "mainactivity.kt"
                and source_line in record.runtime_source_frame_lines
            ),
            None,
        )
        if source_record is None:
            return None

        source_path = self._resolved_record_path(source_record, goal)
        source_text = ""
        source_base_line = 1
        if source_path is not None:
            try:
                source_text = source_path.read_text(encoding="utf-8")
            except (OSError, UnicodeError):
                source_text = ""
        if not source_text:
            source_text = "\n".join(source_record.lines)
            source_base_line = source_record.source_line_start

        stale_safe_expression = "navigationItems.mapNotNull { it?.route }.toSet()"
        stale_unsafe_pattern = re.compile(
            r"navigationItems\s*\.\s*map\s*\{\s*"
            r"it\s*\.\s*route\s*\}\s*\.\s*toSet\s*\(\s*\)",
            re.DOTALL,
        )
        if (
            source_text.count(stale_safe_expression) == 1
            and stale_unsafe_pattern.search(source_text) is None
        ):
            references: List[Dict[str, Any]] = []
            seen = set()
            for fact in facts:
                evidence_id = str(fact.get("evidence_id", "")).strip()
                line_start = int(fact.get("line_start", 0) or 0)
                line_end = int(fact.get("line_end", 0) or 0)
                if not evidence_id or line_start <= 0 or line_end < line_start:
                    continue
                key = (evidence_id.upper(), line_start, line_end)
                if key in seen:
                    continue
                seen.add(key)
                references.append(
                    {
                        "evidence_id": evidence_id,
                        "line_start": line_start,
                        "line_end": line_end,
                        "claim": str(fact.get("fact", ""))[:240],
                    }
                )
            safe_offset = source_text.find(stale_safe_expression)
            if safe_offset < 0:
                return None
            safe_line_start = (
                source_base_line
                + source_text.count("\n", 0, safe_offset)
            )
            safe_line_end = safe_line_start + stale_safe_expression.count("\n")
            source_record.add_verified_source_range(
                safe_line_start,
                safe_line_end,
                [stale_safe_expression],
            )
            safe_ref = {
                "evidence_id": source_record.evidence_id,
                "line_start": safe_line_start,
                "line_end": safe_line_end,
                "claim": (
                    "Current MainActivity already contains the null-safe route-set "
                    "guard, so the older line-627 crash evidence cannot justify "
                    "applying that same edit again."
                ),
            }
            safe_key = (
                str(safe_ref["evidence_id"]).upper(),
                int(safe_ref["line_start"]),
                int(safe_ref["line_end"]),
            )
            if safe_key not in seen:
                references.append(safe_ref)
            return {
                "analysis": {
                    "evidence_summary": (
                        "The preserved Logcat proves the historical MainActivity.kt:627 "
                        "Screens.getRoute crash, while the exact current source already "
                        "contains the approved mapNotNull guard."
                    ),
                    "evidence_references": references,
                    "root_cause": [
                        "This runtime evidence predates the current MainActivity source. "
                        "The demonstrated dereference is already guarded, so replaying "
                        "the same source change would be stale and unjustified."
                    ],
                    "risks": [
                        "A newer runtime defect may remain outside the historical line-627 "
                        "expression; current-device verification is still required."
                    ],
                    "tradeoffs": [
                        "Failing closed avoids duplicate source mutation and prevents an old "
                        "crash record from authorizing a new build or device run."
                    ],
                    "implementation_strategy": [
                        "Stop before planning or execution. Require runtime evidence captured "
                        "from the current guarded source before authorizing any further change."
                    ],
                    "assumptions": [],
                    "unknowns": [],
                    "confidence": "HIGH",
                },
                "plan": {
                    "change_required": False,
                    "verification_only": False,
                    "decision_reason": (
                        "The exact current source already contains the approved line-627 "
                        "null-safe guard; the supplied crash evidence is stale relative to "
                        "that source state and does not justify another edit."
                    ),
                    "summary": "Block because the supplied crash evidence predates the current guarded source.",
                    "target_evidence_ids": [],
                    "implementation_tasks": [],
                    "verification_plan": [],
                    "rollback_plan": [],
                    "risks": [
                        "The old Logcat cannot prove that the current APK is runtime-correct."
                    ],
                    "expected_outcome": (
                        "BLOCKED_STALE_EVIDENCE: no source mutation, build, APK installation, "
                        "or device verification is authorized by this historical crash record."
                    ),
                    "estimated_impact": "LOW",
                },
                "decision_guard": {
                    "action": "DETERMINISTIC_STALE_RUNTIME_EVIDENCE_BLOCK",
                    "compiler_version": "4.0.0",
                    "preserve_compiler_references": True,
                    "historical_source_frame": f"{source_name}:{source_line}",
                    "current_source_state": "SAFE_GUARD_ALREADY_PRESENT",
                },
            }

        source_contract = self._runtime_crash_source_contract(
            source_record, source_line
        )
        if source_contract is None:
            return None

        unsafe_expression = str(source_contract["unsafe_expression"])
        safe_expression = str(source_contract["safe_expression"])
        contract_kind = str(source_contract["contract_kind"])

        references: List[Dict[str, Any]] = []
        seen = set()
        for fact in facts:
            evidence_id = str(fact.get("evidence_id", "")).strip()
            line_start = int(fact.get("line_start", 0) or 0)
            line_end = int(fact.get("line_end", 0) or 0)
            if not evidence_id or line_start <= 0 or line_end < line_start:
                continue
            key = (evidence_id.upper(), line_start, line_end)
            if key in seen:
                continue
            seen.add(key)
            references.append(
                {
                    "evidence_id": evidence_id,
                    "line_start": line_start,
                    "line_end": line_end,
                    "claim": str(fact.get("fact", ""))[:240],
                }
            )

        required_surfaces = {
            "preference_declaration",
            "preference_write_path",
            "preference_observation_path",
            "navigation_graph",
            "live_destination_transition",
            "online_home_reachability",
            "runtime_fatal_exception",
            "runtime_stack_trace",
            "runtime_source_frame",
        }
        fact_surfaces = {
            str(item.get("surface", "")).strip()
            for item in facts
            if isinstance(item, dict)
        }
        if not required_surfaces.issubset(fact_surfaces):
            return None

        referenced_ids = {
            str(item["evidence_id"]).upper() for item in references
        }
        core_record_ids = {source_record.evidence_id.upper()}
        core_record_ids.update(
            record.evidence_id.upper()
            for record in records
            if set(record.coverage_tags).intersection(
                {"runtime_fatal_exception", "runtime_stack_trace"}
            )
        )
        if not core_record_ids.issubset(referenced_ids):
            return None

        if contract_kind == "nullable_navigation_item_map":
            summary = "Filter null navigation entries before collecting top-level routes."
            task = (
                "In MainActivity.kt, replace exactly "
                + unsafe_expression
                + " with "
                + safe_expression
                + ". Do not modify any other expression, file, route, or behavior."
            )
            risk = (
                "A null entry is excluded from navigation-bar route membership; "
                "all non-null route ordering and destination behavior must remain unchanged."
            )
        else:
            summary = "Make the top-level navigation route lookup null-safe."
            task = (
                "In MainActivity.kt, replace exactly "
                + unsafe_expression
                + " with "
                + safe_expression
                + ". Do not modify any other expression, file, route, or behavior."
            )
            risk = (
                "The fallback route must remain a valid top-level destination for "
                "both Collector and non-Collector navigation lists."
            )

        return {
            "analysis": {
                "evidence_summary": (
                    "The preserved Logcat and exact current source frame prove "
                    "one Screens.getRoute null dereference during Collector Mode "
                    "recomposition."
                ),
                "evidence_references": references,
                "root_cause": [str(source_contract["root_cause"])],
                "risks": [risk],
                "tradeoffs": [
                    "A one-expression null-safe correction fixes the demonstrated "
                    "crash without changing the navigation graph or preference flow."
                ],
                "implementation_strategy": [str(source_contract["strategy"])],
                "assumptions": [],
                "unknowns": [],
                "confidence": "HIGH",
            },
            "plan": {
                "change_required": True,
                "verification_only": False,
                "decision_reason": (
                    "Runtime and source evidence identify one exact null-producing "
                    "Screens.getRoute expression; a bounded MainActivity correction "
                    "is required."
                ),
                "summary": summary,
                "target_evidence_ids": [source_record.evidence_id],
                "implementation_tasks": [task],
                "verification_plan": [
                    "Desktop: review the one-expression MainActivity diff, run "
                    "gradlew.bat assembleArm64FossDebug, verify the expected APK, "
                    "SHA-256, archive integrity, manifest/dex, and repository scope.",
                    "Grouped device block: with Collector Mode enabled, disable it "
                    "live and prove Echo Music remains alive and reaches anonymous "
                    "Online Home; enable it again and prove local-first behavior returns.",
                    "Grouped device block: verify embedded local artwork, ordinary "
                    "local playback, and the verified Dolby EAC3-JOC path remain functional.",
                    "After every required check passes, complete Evaluation, Learning, "
                    "project documentation, rollback recording, and final Git closure."
                ],
                "rollback_plan": [
                    "Create a Git checkpoint before modification and restore the "
                    "single MainActivity expression plus generated artifacts if "
                    "review, build, integrity, or runtime verification fails."
                ],
                "risks": [risk],
                "expected_outcome": (
                    "GOAL_ACHIEVED only when the exact null-safe expression builds, "
                    "the verified APK passes integrity checks, live disable/re-enable "
                    "works without a crash, artwork/local/Dolby regressions pass, and "
                    "Evaluation, Learning, documentation, and Git closure complete."
                ),
                "estimated_impact": "LOW",
            },
            "decision_guard": {
                "action": "DETERMINISTIC_RUNTIME_CRASH_COMPILER",
                "compiler_version": "3.4.2",
                "preserve_compiler_references": True,
                "contract_kind": contract_kind,
                "exception": exception_simple,
                "failed_symbol": failed_symbol,
                "source_frame": f"{source_name}:{source_line}",
                "source_expression_sha256": hashlib.sha256(
                    unsafe_expression.encode("utf-8")
                ).hexdigest().upper(),
                "source_expression_lines": [
                    int(source_contract["source_start_line"]),
                    int(source_contract["source_end_line"]),
                ],
            },
        }

    def _compile_phase7_transition_decision(
        self,
        goal: str,
        records: List[EvidenceRecord],
        context: Optional[Dict[str, Any]],
    ) -> Optional[Dict[str, Any]]:
        if context is None:
            return None

        main = context["main"]
        references = [
            {
                "evidence_id": fact["evidence_id"],
                "line_start": fact["line_start"],
                "line_end": fact["line_end"],
                "claim": fact["fact"][:240],
            }
            for fact in context["compiler_facts"]
        ]

        common_verification = [
            "Desktop: verify the bounded MainActivity navigation change only, compile with gradlew.bat assembleArm64FossDebug, verify the expected APK, SHA-256, archive integrity, manifest/dex, and repository diff scope.",
            "Grouped device block: prove Collector Mode enabled remains local-first; disable it live and reach anonymous Online Home without a crash; enable it again and restore local-first behavior.",
            "Grouped device block: verify embedded local artwork, ordinary local playback, and the previously verified Dolby EAC3-JOC multichannel path remain functional.",
            "Record pass/fail evidence for every requirement, update learning/project documents only from verified evidence, and commit the verified state with rollback information.",
        ]

        if context["disable_redirect_present"]:
            return {
                "analysis": {
                    "evidence_summary": "Exact source blocks show that CollectorModeKey is persisted and observed live, and MainActivity already contains explicit enabled and disabled destination transitions.",
                    "evidence_references": references,
                    "root_cause": [
                        "No current static defect is present in LaunchedEffect(collectorMode, currentRoute): the source already redirects the enabled state to Screens.Library and the disabled state to Screens.Home."
                    ],
                    "risks": [
                        "Runtime behavior could still differ from static source because of NavController back-stack state or an installation mismatch; grouped device verification remains mandatory."
                    ],
                    "tradeoffs": [
                        "Avoiding an unnecessary source edit preserves the verified artwork, playback, and Dolby paths while requiring runtime proof before closure."
                    ],
                    "implementation_strategy": [
                        "Do not modify source; verify the existing true-to-false navigation transition through the requested desktop and grouped-device lifecycle."
                    ],
                    "assumptions": [],
                    "unknowns": [],
                    "confidence": "HIGH",
                },
                "plan": {
                    "change_required": False,
                    "verification_only": True,
                    "decision_reason": "Exact current source already implements both Collector Mode transition directions; only verification is justified.",
                    "summary": "Verify the existing live-disable navigation path without modifying Echo Music.",
                    "target_evidence_ids": [main.evidence_id],
                    "implementation_tasks": [],
                    "verification_plan": common_verification,
                    "rollback_plan": [],
                    "risks": [
                        "A stale APK or unexpected NavController runtime state could make the installed behavior differ from the inspected source."
                    ],
                    "expected_outcome": "GOAL_ACHIEVED only when desktop integrity checks and the complete grouped runtime block pass, followed by evidence-grounded Evaluation, Learning, documentation, and Git closure.",
                    "estimated_impact": "LOW",
                },
                "decision_guard": {
                    "action": "DETERMINISTIC_PHASE7_TRANSITION_COMPILER",
                    "compiler_version": "2.0.0",
                    "preserve_compiler_references": True,
                    "source_state": "ALREADY_HAS_DISABLE_TRANSITION",
                },
            }

        return {
            "analysis": {
                "evidence_summary": "Exact implementation evidence proves that CollectorModeKey is persisted and observed live, while MainActivity's transition effect handles only the enabled direction.",
                "evidence_references": references,
                "root_cause": [
                    "MainActivity.LaunchedEffect(collectorMode, currentRoute) contains only the collectorMode=true branch that redirects Screens.Home/Screens.ListenTogether to Screens.Library; it has no true-to-false branch that navigates the active stack to Screens.Home.",
                    "Therefore onCollectorModeChange(false) updates navigationItems/defaultOpenTab but leaves the current NavController destination on the collector-era stack, so anonymous Online Home is not reached as part of the live preference transition."
                ],
                "risks": [
                    "An over-broad popUpTo operation could remove unrelated destinations or saved state.",
                    "An unguarded disabled-state effect could navigate to Home during initial composition when Collector Mode was already false.",
                    "Duplicate navigation could occur if the previous Collector Mode value is not updated atomically after handling the transition."
                ],
                "tradeoffs": [
                    "A single MainActivity transition guard centralizes behavior for every CollectorModeKey writer and avoids coupling navigation to the settings screen."
                ],
                "implementation_strategy": [
                    "Track the previous collectorMode value in MainActivity so initial composition is distinct from a live true-to-false preference transition.",
                    "Preserve the existing enabled redirect and add one bounded disabled transition that navigates to Screens.Home.route while replacing the collector-era top-level stack."
                ],
                "assumptions": [],
                "unknowns": [],
                "confidence": "HIGH",
            },
            "plan": {
                "change_required": True,
                "verification_only": False,
                "decision_reason": "The exact LaunchedEffect source block proves a one-sided navigation transition; the smallest safe correction belongs only in MainActivity.kt.",
                "summary": "Add one guarded true-to-false Collector Mode navigation transition in MainActivity and preserve all existing enabled behavior.",
                "target_evidence_ids": [main.evidence_id],
                "implementation_tasks": [
                    "In MainActivity.kt, add a previousCollectorMode state adjacent to rememberPreference(CollectorModeKey) so initial composition is not treated as a live mode change.",
                    "Update LaunchedEffect(collectorMode, currentRoute): preserve the existing collectorMode=true redirect to Screens.Library.route; add a previousCollectorMode && !collectorMode branch that calls navController.navigate(Screens.Home.route) with popUpTo(navController.graph.startDestinationId) and launchSingleTop=true, then set previousCollectorMode=collectorMode."
                ],
                "verification_plan": common_verification,
                "rollback_plan": [
                    "Create a Git checkpoint before modification and restore MainActivity.kt plus generated artifacts from that checkpoint if semantic review, build, integrity checks, or grouped runtime verification fails."
                ],
                "risks": [
                    "Back-stack replacement must be bounded to the top-level collector-era stack and must not run on initial false state.",
                    "The existing collectorMode=true redirect and all unrelated navigation routes must remain byte-for-byte unchanged outside the approved block."
                ],
                "expected_outcome": "GOAL_ACHIEVED only when the bounded MainActivity correction builds successfully, the APK passes integrity and repository-scope checks, the grouped runtime block proves enabled/disabled/re-enabled behavior plus artwork/local/Dolby regressions, and Evaluation, Learning, documentation, and Git closure complete from verified evidence.",
                "estimated_impact": "MEDIUM",
            },
            "decision_guard": {
                "action": "DETERMINISTIC_PHASE7_TRANSITION_COMPILER",
                "compiler_version": "2.0.0",
                "preserve_compiler_references": True,
                "source_state": "MISSING_DISABLE_TRANSITION",
            },
        }

    def _stage_b_prompt(
        self,
        goal: str,
        investigation: Dict[str, Any],
        records: List[EvidenceRecord],
        facts: List[Dict[str, Any]],
        unknowns: List[str],
    ) -> str:
        manifest = [
            {
                "evidence_id": record.evidence_id,
                "path": record.path,
                "valid_line_start": record.source_line_start,
                "valid_line_end": record.source_line_end,
                "required": record.required_for_decision,
                "coverage": record.coverage_tags,
            }
            for record in records
        ]
        compact_goal = self._compact_goal(goal)
        compact_facts = [
            {
                "evidence_id": fact.get("evidence_id"),
                "file": fact.get("file"),
                "line_start": fact.get("line_start"),
                "line_end": fact.get("line_end"),
                "surface": fact.get("surface"),
                "fact": fact.get("fact"),
            }
            for fact in facts
        ]
        return "\n".join(
            [
                "STAGE B — EVIDENCE-GROUNDED ENGINEERING DECISION",
                "Return exactly one JSON object matching the supplied schema.",
                "",
                "OWNER GOAL",
                compact_goal,
                "",
                "INVESTIGATION SUMMARY",
                str(investigation.get("summary", "")),
                "",
                "EVIDENCE MANIFEST AND VALID CITATION BOUNDS",
                json.dumps(manifest, ensure_ascii=False, separators=(",", ":")),
                "",
                "CITATION-VALIDATED IMPLEMENTATION AND RUNTIME FACTS",
                json.dumps(compact_facts, ensure_ascii=False, separators=(",", ":")),
                "",
                "UNRESOLVED EVIDENCE QUESTIONS",
                json.dumps(unknowns, ensure_ascii=False, separators=(",", ":")),
                "",
                "DECISION RULES",
                "- Use only the validated facts above.",
                "- Reuse their evidence IDs and source-line ranges exactly.",
                "- Cite every evidence item marked required.",
                "- Demonstrate the failure path before asserting root cause.",
                "- Unknown is valid when facts are insufficient.",
                "- Propose only the smallest evidence-backed correction.",
                "- Include desktop verification, grouped device verification "
                "when required, rollback, risks, and exact expected outcome.",
                "- Never invent files, paths, facts, defects, or citations.",
                "- Keep all strings concise.",
            ]
        )

    def _stage_b_output_tokens(self, prompt: str) -> int:
        """Reserve enough bounded output for the full DECIDE JSON package.

        v1.5.7 proved that 1,200 tokens truncates both supported local models
        after they complete the reasoning work. The reserve is therefore based
        on the schema size and available context, not on the older generic
        ceiling.
        """

        input_tokens = self._estimate_tokens(prompt)
        available = self.MAX_CONTEXT_WINDOW - input_tokens - self.TOKEN_SAFETY_MARGIN
        if available < self.MAX_OUTPUT_TOKENS:
            raise RuntimeError(
                "DECIDE Stage-B preflight blocked: the validated-fact prompt "
                "does not leave the minimum 3,200-token structured-output reserve."
            )
        return min(self.MAX_STAGE_B_OUTPUT_TOKENS, max(self.MAX_OUTPUT_TOKENS, available))

    def _run_bounded_structured_request(
        self,
        *,
        prompt: str,
        response_format: Any,
        output_tokens: int,
        goal: str,
        stage: str,
        validator=None,
    ) -> Dict[str, Any]:
        primary_model = self.model_router.resolve("decision", prompt=goal)
        candidates = self._decision_model_candidates(
            primary_model=primary_model,
            goal=goal,
        )
        failures: List[str] = []
        last_validation_feedback = ""

        for attempt in range(1, self.MAX_JSON_PROTOCOL_ATTEMPTS + 1):
            model_index = min(attempt - 1, len(candidates) - 1)
            selected_model = candidates[model_index]
            request_prompt = prompt
            attempt_output_tokens = output_tokens
            if stage == "decision_synthesis" and attempt > 1:
                attempt_output_tokens = self.MAX_STAGE_B_OUTPUT_TOKENS
            if attempt > 1:
                request_prompt += (
                    "\n\nRETRY REQUIREMENT: The previous model failed "
                    "transport or validation. Return the same requested JSON "
                    "more concisely without omitting required fields."
                )
                if last_validation_feedback:
                    request_prompt += (
                        "\nVALIDATION FEEDBACK FROM THE DETERMINISTIC GATE: "
                        + last_validation_feedback
                        + "\nCorrect these exact contract violations. Do not "
                        "change valid evidence IDs or citation ranges merely "
                        "to bypass validation."
                    )

            context_window = self._choose_context_window(
                request_prompt,
                attempt_output_tokens,
            )
            input_tokens = self._estimate_tokens(request_prompt)
            if context_window is None:
                raise RuntimeError(
                    "DECIDE preflight blocked an oversized model request: "
                    f"estimated_input={input_tokens} tokens, "
                    f"output_reserve={attempt_output_tokens}, "
                    f"maximum_context={self.MAX_CONTEXT_WINDOW}."
                )

            hard_timeout, idle_timeout = self._adaptive_timeouts(
                model=selected_model,
                stage=stage,
                input_tokens=input_tokens,
                output_tokens=attempt_output_tokens,
                fallback=attempt > 1,
            )
            print(
                f"{stage}: model={selected_model}, estimated_input="
                f"{input_tokens:,} tokens, output_reserve={attempt_output_tokens}, "
                f"context={context_window}, hard_timeout={hard_timeout}s, "
                f"idle_timeout={idle_timeout}s"
            )

            try:
                response_text = self.client.structured_chat(
                    [{"role": "user", "content": request_prompt}],
                    max_tokens=attempt_output_tokens,
                    temperature=0,
                    response_format=response_format,
                    model=selected_model,
                    context_window=context_window,
                    read_timeout=hard_timeout,
                    idle_timeout=idle_timeout,
                    progress_label=stage,
                )
            except StructuredRequestTimeout as error:
                metadata = self._structured_output_metadata(self.client)
                log_path = self._write_json_protocol_failure(
                    model=selected_model,
                    attempt=attempt,
                    error=error,
                    raw_response="",
                    metadata=metadata,
                )
                self._record_model_performance(
                    model=selected_model,
                    stage=stage,
                    outcome="timeout",
                    metadata=metadata,
                    estimated_input_tokens=input_tokens,
                    requested_output_tokens=attempt_output_tokens,
                )
                failures.append(f"{error} Evidence: {log_path}")
                print(
                    f"⚠ {stage} timeout; evidence preserved at {log_path}"
                )
                unload = getattr(self.client, "unload_model", None)
                if callable(unload):
                    unload(selected_model)
                continue

            metadata = self._structured_output_metadata(self.client)
            if str(metadata.get("done_reason", "")).lower() == "length":
                error = ValueError(
                    "Model output was truncated at the requested token "
                    f"limit ({attempt_output_tokens}); no partial or nested JSON was "
                    "accepted."
                )
                log_path = self._write_json_protocol_failure(
                    model=selected_model,
                    attempt=attempt,
                    error=error,
                    raw_response=response_text,
                    metadata=metadata,
                )
                self._record_model_performance(
                    model=selected_model,
                    stage=stage,
                    outcome="output_truncated",
                    metadata=metadata,
                    estimated_input_tokens=input_tokens,
                    requested_output_tokens=attempt_output_tokens,
                )
                failures.append(f"{error} Evidence: {log_path}")
                print(f"⚠ {stage} output truncated: {log_path}")
                unload = getattr(self.client, "unload_model", None)
                if callable(unload):
                    unload(selected_model)
                continue

            try:
                response_object = self._extract_json_object(response_text)
            except ValueError as error:
                log_path = self._write_json_protocol_failure(
                    model=selected_model,
                    attempt=attempt,
                    error=error,
                    raw_response=response_text,
                    metadata=metadata,
                )
                self._record_model_performance(
                    model=selected_model,
                    stage=stage,
                    outcome="invalid_json",
                    metadata=metadata,
                    estimated_input_tokens=input_tokens,
                    requested_output_tokens=attempt_output_tokens,
                )
                failures.append(f"{error} Evidence: {log_path}")
                print(f"⚠ {stage} invalid JSON: {log_path}")
                unload = getattr(self.client, "unload_model", None)
                if callable(unload):
                    unload(selected_model)
                continue

            validation_errors = validator(response_object) if validator else []
            if validation_errors:
                last_validation_feedback = "; ".join(validation_errors)
                error = ValueError(last_validation_feedback)
                log_path = self._write_json_protocol_failure(
                    model=selected_model,
                    attempt=attempt,
                    error=error,
                    raw_response=response_text,
                    metadata=metadata,
                )
                self._record_model_performance(
                    model=selected_model,
                    stage=stage,
                    outcome="invalid_payload",
                    metadata=metadata,
                    estimated_input_tokens=input_tokens,
                    requested_output_tokens=attempt_output_tokens,
                )
                failures.append(f"{error} Evidence: {log_path}")
                print(f"⚠ {stage} validation failed: {log_path}")
                unload = getattr(self.client, "unload_model", None)
                if callable(unload):
                    unload(selected_model)
                continue

            self._record_model_performance(
                model=selected_model,
                stage=stage,
                outcome="success",
                metadata=metadata,
                estimated_input_tokens=input_tokens,
                requested_output_tokens=output_tokens,
            )
            return response_object

        raise RuntimeError(
            f"{stage} failed after {self.MAX_JSON_PROTOCOL_ATTEMPTS} "
            "bounded attempts.\n"
            + "\n".join(f"- {failure}" for failure in failures)
        )

    def request_decision_package(
        self,
        project_context: str,
        investigation: Dict[str, Any],
        goal: str,
        records: List[EvidenceRecord],
        validation_feedback: str = "",
    ) -> Dict[str, Any]:
        is_repair = bool(
            validation_feedback
            and self._last_decision_package is not None
        )

        if is_repair:
            package = json.loads(json.dumps(self._last_decision_package))
            self._canonicalize_decision_references(package, records, goal)
            deterministic_errors = self.validate_decision_package(
                package, records, goal,
            )
            if not deterministic_errors:
                print(
                    "Decision repair completed deterministically from "
                    "validated Stage-A facts."
                )
                checkpoint = self._load_decision_checkpoint(goal, records)
                checkpoint["stage_b_completed"] = True
                checkpoint["stage_b_package"] = package
                checkpoint["stage_b_factset_sha256"] = str(
                    checkpoint.get("stage_a_factset_sha256", "")
                )
                checkpoint["stage_b_validation_errors"] = []
                self._save_decision_checkpoint(goal, records, checkpoint)
                self._last_decision_package = package
                return package

            guard = package.get("decision_guard", {})
            deterministic_main_screens = (
                isinstance(guard, dict)
                and guard.get("action")
                == "DETERMINISTIC_MAIN_SCREENS_INIT_COMPILER"
            )
            if deterministic_main_screens:
                recompiled = self._compile_runtime_crash_decision(
                    goal,
                    records,
                    list(self._last_validated_facts),
                )
                if recompiled is None:
                    raise StrictPolicyViolation(
                        "Deterministic MainScreens decision repair failed closed: "
                        "the exact runtime compiler did not reproduce its package. "
                        "No model fallback was started."
                    )
                self._canonicalize_decision_references(
                    recompiled, records, goal,
                )
                recompiled_errors = self.validate_decision_package(
                    recompiled, records, goal,
                )
                if recompiled_errors:
                    raise StrictPolicyViolation(
                        "Deterministic MainScreens decision repair failed current "
                        "validation: "
                        + "; ".join(recompiled_errors)
                        + ". No model fallback was started."
                    )
                checkpoint = self._load_decision_checkpoint(goal, records)
                checkpoint["stage_b_completed"] = True
                checkpoint["stage_b_package"] = recompiled
                checkpoint["stage_b_factset_sha256"] = str(
                    checkpoint.get("stage_a_factset_sha256", "")
                )
                checkpoint["stage_b_package_sha256"] = hashlib.sha256(
                    json.dumps(
                        recompiled,
                        ensure_ascii=False,
                        sort_keys=True,
                    ).encode("utf-8")
                ).hexdigest().upper()
                checkpoint["stage_b_validation_errors"] = []
                checkpoint["decision_compiler"] = "runtime-crash-v4.0.5"
                self._save_decision_checkpoint(goal, records, checkpoint)
                self._last_decision_package = recompiled
                print(
                    "Decision repair completed by deterministic MainScreens "
                    "compiler; no model repair was called."
                )
                return recompiled

            exact_feedback = "\n".join(
                f"- {error}" for error in deterministic_errors
            )
            prompt = self.build_repair_prompt(
                goal,
                records,
                package,
                exact_feedback,
            )
            repair_tokens = self._repair_output_tokens(prompt)
            print(
                "Using compact Decision Repair Engine: requesting only "
                "remaining invalid fields."
            )
            def validate_repair_patch(payload):
                if not isinstance(payload, dict) or not payload:
                    return ["Decision repair patch must change at least one field."]
                candidate = self.apply_decision_patch(package, payload)
                self._canonicalize_decision_references(candidate, records, goal)
                return self.validate_decision_package(
                    candidate, records, goal,
                )

            patch = self._run_bounded_structured_request(
                prompt=prompt,
                response_format=self._decision_repair_schema(records),
                output_tokens=repair_tokens,
                goal=goal,
                stage="decision_repair",
                validator=validate_repair_patch,
            )
            package = self.apply_decision_patch(package, patch)
            self._canonicalize_decision_references(package, records, goal)
            checkpoint = self._load_decision_checkpoint(goal, records)
            checkpoint["stage_b_completed"] = True
            checkpoint["stage_b_package"] = package
            checkpoint["stage_b_factset_sha256"] = str(
                checkpoint.get("stage_a_factset_sha256", "")
            )
            checkpoint["stage_b_validation_errors"] = deterministic_errors
            self._save_decision_checkpoint(goal, records, checkpoint)
            self._last_decision_package = package
            return package

        batches = self._pack_stage_a_batches(goal, records)
        checkpoint = self._load_decision_checkpoint(goal, records)
        completed = checkpoint.setdefault("completed_batches", {})
        checkpoint_path = self._decision_checkpoint_path(goal, records)
        print(
            "DECIDE pipeline: "
            f"{len(records)} evidence record(s), "
            f"{len(batches)} Stage-A batch(es)."
        )
        print(f"Resumable checkpoint: {checkpoint_path}")

        all_facts: List[Dict[str, Any]] = []
        all_unknowns: List[str] = []
        stage_a_changed = False

        checkpoint_has_history = bool(completed) or bool(
            checkpoint.get("stage_b_completed")
            or checkpoint.get("stage_b_package")
        )
        phase7_deterministic = (
            self._is_phase7_transition_goal(goal)
            or self._is_phase7_runtime_crash_goal(goal)
        )

        for batch_index, batch in enumerate(batches, start=1):
            batch_key = self._batch_fingerprint(batch)
            saved = completed.get(batch_key)
            if isinstance(saved, dict):
                saved_facts = saved.get("facts")
                saved_unknowns = saved.get("unknowns")
                if isinstance(saved_facts, list) and isinstance(
                    saved_unknowns,
                    list,
                ):
                    resumed_facts, resumed_unknowns, resumed_errors = (
                        self._validate_fact_payload(
                            {
                                "facts": saved_facts,
                                "unknowns": saved_unknowns,
                            },
                            batch,
                            goal=goal,
                        )
                    )
                    if not resumed_errors:
                        all_facts.extend(resumed_facts)
                        all_unknowns.extend(resumed_unknowns)
                        print(
                            f"Stage A batch {batch_index}/{len(batches)}: "
                            "resumed from revalidated checkpoint."
                        )
                        continue

                    if phase7_deterministic:
                        recovered_payload = self._deterministic_stage_a_payload(
                            goal,
                            batch,
                            existing_facts=resumed_facts,
                            existing_unknowns=resumed_unknowns,
                        )
                        recovered_facts, recovered_unknowns, recovered_errors = (
                            self._validate_fact_payload(
                                recovered_payload,
                                batch,
                                goal=goal,
                            )
                        )
                        if not recovered_errors:
                            removed_count = max(
                                0,
                                len(saved_facts) - len(resumed_facts),
                            )
                            generated_count = max(
                                0,
                                len(recovered_facts) - len(resumed_facts),
                            )
                            stage_a_changed = True
                            completed[batch_key] = {
                                "batch_number": batch_index,
                                "record_ids": [
                                    record.evidence_id for record in batch
                                ],
                                "facts": recovered_facts,
                                "unknowns": recovered_unknowns,
                                "recovery_mode": "deterministic_fact_level",
                            }
                            self._invalidate_stage_b_checkpoint(
                                checkpoint,
                                "Stage B invalidated because Stage-A checkpoint "
                                f"batch {batch_index} was deterministically "
                                "sanitized under the current semantic contract.",
                            )
                            checkpoint_location = self._save_decision_checkpoint(
                                goal,
                                records,
                                checkpoint,
                            )
                            print(
                                f"Stage A batch {batch_index}/{len(batches)}: "
                                "recovered deterministically; "
                                f"removed {removed_count} invalid fact(s), "
                                f"generated {generated_count} exact source "
                                "fact(s), and checkpointed without a model call "
                                f"at {checkpoint_location}"
                            )
                            all_facts.extend(recovered_facts)
                            all_unknowns.extend(recovered_unknowns)
                            continue

                    if phase7_deterministic and checkpoint_has_history:
                        checkpoint.setdefault(
                            "stage_a_recovery_errors",
                            {},
                        )[batch_key] = resumed_errors
                        self._save_decision_checkpoint(
                            goal,
                            records,
                            checkpoint,
                        )
                        raise RuntimeError(
                            "Stage-A checkpoint recovery stopped before any "
                            "local-model retry. Deterministic recovery could "
                            f"not repair batch {batch_index}: "
                            + "; ".join(recovered_errors or resumed_errors)
                        )

                    del completed[batch_key]
                    stage_a_changed = True
                    self._invalidate_stage_b_checkpoint(
                        checkpoint,
                        "Stage B invalidated because a saved Stage-A batch "
                        "failed the current semantic evidence contract.",
                    )
                    self._save_decision_checkpoint(
                        goal,
                        records,
                        checkpoint,
                    )
                    print(
                        f"Stage A batch {batch_index}/{len(batches)}: "
                        "checkpoint invalidated by the current semantic "
                        "evidence contract."
                    )

            # In a resumed Phase-7 migration, an interrupted batch may have no
            # saved payload because the previous release deleted it before the
            # replacement model finished. Reconstruct it from exact source
            # anchors instead of replaying minutes of local inference.
            if phase7_deterministic:
                recovered_payload = self._deterministic_stage_a_payload(
                    goal,
                    batch,
                )
                recovered_facts, recovered_unknowns, recovered_errors = (
                    self._validate_fact_payload(
                        recovered_payload,
                        batch,
                        goal=goal,
                    )
                )
                if not recovered_errors:
                    stage_a_changed = True
                    completed[batch_key] = {
                        "batch_number": batch_index,
                        "record_ids": [record.evidence_id for record in batch],
                        "facts": recovered_facts,
                        "unknowns": recovered_unknowns,
                        "recovery_mode": "deterministic_interrupted_batch",
                    }
                    self._invalidate_stage_b_checkpoint(
                        checkpoint,
                        "Stage B invalidated because an interrupted Stage-A "
                        f"batch {batch_index} was reconstructed from exact "
                        "source anchors.",
                    )
                    checkpoint_location = self._save_decision_checkpoint(
                        goal,
                        records,
                        checkpoint,
                    )
                    print(
                        f"Stage A batch {batch_index}/{len(batches)}: "
                        "constructed deterministically from exact source "
                        "anchors and checkpointed without a model call at "
                        f"{checkpoint_location}"
                    )
                    all_facts.extend(recovered_facts)
                    all_unknowns.extend(recovered_unknowns)
                    continue
                checkpoint.setdefault(
                    "stage_a_recovery_errors",
                    {},
                )[batch_key] = recovered_errors
                self._save_decision_checkpoint(
                    goal,
                    records,
                    checkpoint,
                )
                raise RuntimeError(
                    "Stage-A deterministic recovery stopped before any local-"
                    f"model retry. Batch {batch_index} lacks an exact source "
                    "anchor under the current semantic contract: "
                    + "; ".join(recovered_errors)
                )

            prompt = self._stage_a_prompt(
                goal,
                batch,
                batch_index,
                len(batches),
            )
            def validate_stage_a(payload):
                _, _, errors = self._validate_fact_payload(
                    payload,
                    batch,
                    goal=goal,
                )
                return errors

            stage_a_output_tokens = self._stage_a_output_tokens(batch)
            payload = self._run_bounded_structured_request(
                prompt=prompt,
                response_format=self._fact_extraction_schema(batch),
                output_tokens=stage_a_output_tokens,
                goal=goal,
                stage="decision_fact_extraction",
                validator=validate_stage_a,
            )
            facts, unknowns, errors = self._validate_fact_payload(
                payload,
                batch,
                goal=goal,
            )
            if errors:
                raise RuntimeError(
                    "Stage-A validation failed after model acceptance: "
                    + "; ".join(errors)
                )

            stage_a_changed = True
            completed[batch_key] = {
                "batch_number": batch_index,
                "record_ids": [record.evidence_id for record in batch],
                "facts": facts,
                "unknowns": unknowns,
            }
            self._invalidate_stage_b_checkpoint(
                checkpoint,
                "Stage B invalidated because one or more Stage-A batches "
                "were regenerated under the current semantic contract.",
            )
            checkpoint_location = self._save_decision_checkpoint(
                goal,
                records,
                checkpoint,
            )
            print(
                f"Stage A batch {batch_index}/{len(batches)}: "
                f"validated and checkpointed at {checkpoint_location}"
            )
            all_facts.extend(facts)
            all_unknowns.extend(unknowns)

        required_surfaces = set(
            self._required_architecture_coverage(goal)
        )
        represented_surfaces = {
            str(fact.get("surface", ""))
            for fact in all_facts
        }
        missing_surfaces = sorted(
            required_surfaces - represented_surfaces
        )

        # Reconcile Stage A globally after all independently valid batches are
        # assembled. A source surface can be split across evidence windows, so
        # validating a missing fact only against one batch can reject a valid
        # exact anchor. Global reconciliation validates against the complete
        # evidence set, then persists each newly generated fact back into the
        # batch that owns its evidence record. This makes the real production
        # path deterministic regardless of evidence count or batch layout.
        if missing_surfaces and phase7_deterministic:
            existing_fact_keys = {
                (
                    str(item.get("evidence_id", "")).upper(),
                    int(item.get("line_start", 0) or 0),
                    int(item.get("line_end", 0) or 0),
                    str(item.get("surface", "")),
                )
                for item in all_facts
                if isinstance(item, dict)
            }
            reconciled_payload = self._deterministic_stage_a_payload(
                goal,
                records,
                existing_facts=all_facts,
                existing_unknowns=all_unknowns,
            )
            (
                reconciled_facts,
                reconciled_unknowns,
                reconciliation_errors,
            ) = self._validate_fact_payload(
                reconciled_payload,
                records,
                goal=goal,
            )
            if not reconciliation_errors:
                added_facts = [
                    fact
                    for fact in reconciled_facts
                    if (
                        str(fact.get("evidence_id", "")).upper(),
                        int(fact.get("line_start", 0) or 0),
                        int(fact.get("line_end", 0) or 0),
                        str(fact.get("surface", "")),
                    ) not in existing_fact_keys
                ]
                all_facts = reconciled_facts
                all_unknowns = reconciled_unknowns
                represented_surfaces = {
                    str(fact.get("surface", ""))
                    for fact in all_facts
                }

                if added_facts:
                    for fact in added_facts:
                        evidence_id = str(
                            fact.get("evidence_id", "")
                        ).upper()
                        for batch in batches:
                            if not any(
                                record.evidence_id.upper() == evidence_id
                                for record in batch
                            ):
                                continue
                            batch_key = self._batch_fingerprint(batch)
                            batch_saved = completed.get(batch_key)
                            if not isinstance(batch_saved, dict):
                                break
                            saved_facts = list(batch_saved.get("facts", []))
                            fact_key = (
                                evidence_id,
                                int(fact.get("line_start", 0) or 0),
                                int(fact.get("line_end", 0) or 0),
                                str(fact.get("surface", "")),
                            )
                            saved_keys = {
                                (
                                    str(item.get("evidence_id", "")).upper(),
                                    int(item.get("line_start", 0) or 0),
                                    int(item.get("line_end", 0) or 0),
                                    str(item.get("surface", "")),
                                )
                                for item in saved_facts
                                if isinstance(item, dict)
                            }
                            if fact_key not in saved_keys:
                                saved_facts.append(fact)
                            batch_saved["facts"] = saved_facts
                            batch_saved["unknowns"] = list(
                                batch_saved.get("unknowns", [])
                            )
                            batch_saved["recovery_mode"] = (
                                "deterministic_global_reconciliation"
                            )
                            completed[batch_key] = batch_saved
                            break

                    stage_a_changed = True
                    self._invalidate_stage_b_checkpoint(
                        checkpoint,
                        "Stage B invalidated because Stage A globally "
                        "reconciled exact source coverage across batches.",
                    )
                    checkpoint_location = self._save_decision_checkpoint(
                        goal,
                        records,
                        checkpoint,
                    )
                    for fact in added_facts:
                        print(
                            "Stage A deterministic global reconciliation: "
                            f"added {fact.get('surface')} from "
                            f"{fact.get('evidence_id')} without a model call."
                        )
                    print(
                        "Stage A global reconciliation checkpointed at "
                        f"{checkpoint_location}"
                    )
            else:
                checkpoint.setdefault(
                    "stage_a_global_reconciliation_errors",
                    reconciliation_errors,
                )
                self._save_decision_checkpoint(
                    goal,
                    records,
                    checkpoint,
                )

            missing_surfaces = sorted(
                required_surfaces - represented_surfaces
            )

        # Production fallback for environment-specific evidence windows.  The
        # Windows Echo Music repository can produce more independently packed
        # records than the synthetic fixtures.  When a required source surface
        # is still absent, scan the complete current files behind those exact
        # records and add only a bounded verified citation range.
        if missing_surfaces and phase7_deterministic:
            recovered_facts, recovery_errors = (
                self._recover_missing_surfaces_from_full_sources(
                    goal,
                    records,
                    missing_surfaces,
                    all_facts,
                )
            )
            if recovered_facts:
                all_facts.extend(recovered_facts)
                represented_surfaces.update(
                    str(fact.get("surface", ""))
                    for fact in recovered_facts
                )
                for fact in recovered_facts:
                    evidence_id = str(
                        fact.get("evidence_id", "")
                    ).upper()
                    for batch in batches:
                        if not any(
                            record.evidence_id.upper() == evidence_id
                            for record in batch
                        ):
                            continue
                        batch_key = self._batch_fingerprint(batch)
                        batch_saved = completed.get(batch_key)
                        if not isinstance(batch_saved, dict):
                            break
                        saved_facts = list(batch_saved.get("facts", []))
                        saved_key_set = {
                            (
                                str(item.get("evidence_id", "")).upper(),
                                int(item.get("line_start", 0) or 0),
                                int(item.get("line_end", 0) or 0),
                                str(item.get("surface", "")),
                            )
                            for item in saved_facts
                            if isinstance(item, dict)
                        }
                        fact_key = (
                            evidence_id,
                            int(fact.get("line_start", 0) or 0),
                            int(fact.get("line_end", 0) or 0),
                            str(fact.get("surface", "")),
                        )
                        if fact_key not in saved_key_set:
                            saved_facts.append(fact)
                        batch_saved["facts"] = saved_facts
                        batch_saved["recovery_mode"] = (
                            "deterministic_full_source_recovery"
                        )
                        completed[batch_key] = batch_saved
                        break

                stage_a_changed = True
                self._invalidate_stage_b_checkpoint(
                    checkpoint,
                    "Stage B invalidated because exact full-source recovery "
                    "added missing Stage-A architecture facts.",
                )
                checkpoint.setdefault(
                    "stage_a_full_source_recovery",
                    [],
                ).extend(
                    {
                        "surface": str(fact.get("surface", "")),
                        "evidence_id": str(fact.get("evidence_id", "")),
                        "line_start": int(fact.get("line_start", 0) or 0),
                        "line_end": int(fact.get("line_end", 0) or 0),
                    }
                    for fact in recovered_facts
                )
                checkpoint_location = self._save_decision_checkpoint(
                    goal,
                    records,
                    checkpoint,
                )
                for fact in recovered_facts:
                    print(
                        "Stage A exact full-source recovery: added "
                        f"{fact.get('surface')} from "
                        f"{fact.get('evidence_id')} without a model call."
                    )
                print(
                    "Stage A exact full-source recovery checkpointed at "
                    f"{checkpoint_location}"
                )
            if recovery_errors:
                checkpoint.setdefault(
                    "stage_a_full_source_recovery_errors",
                    recovery_errors,
                )
                self._save_decision_checkpoint(goal, records, checkpoint)

            missing_surfaces = sorted(
                required_surfaces - represented_surfaces
            )

        if missing_surfaces:
            raise RuntimeError(
                "DECIDE Stage A is incomplete after deterministic source "
                "recovery; exact implementation anchors are missing for: "
                + ", ".join(missing_surfaces)
                + ". No additional local-model retry was started."
            )

        # Deduplicate exact fact/citation repeats before final synthesis.
        unique_facts: List[Dict[str, Any]] = []
        seen_facts = set()
        for fact in all_facts:
            key = (
                str(fact.get("evidence_id")),
                int(fact.get("line_start", 0)),
                int(fact.get("line_end", 0)),
                str(fact.get("surface")),
                str(fact.get("fact")),
            )
            if key in seen_facts:
                continue
            seen_facts.add(key)
            unique_facts.append(fact)

        unique_unknowns = self._unique_strings(all_unknowns)
        unique_facts, phase7_compiler_context = (
            self._augment_phase7_compiler_facts(
                goal,
                records,
                unique_facts,
            )
        )
        self._last_validated_facts = list(unique_facts)
        current_factset_sha256 = self._factset_fingerprint(
            unique_facts,
            unique_unknowns,
        )
        checkpoint["stage_a_factset_sha256"] = current_factset_sha256

        if stage_a_changed:
            # Most changes invalidate Stage B immediately inside the batch
            # loop. Save again here so the final fact-set fingerprint survives
            # an interruption between Stage A and Stage B.
            self._invalidate_stage_b_checkpoint(
                checkpoint,
                "Stage B invalidated because the validated Stage-A fact set "
                "changed under the current semantic contract.",
            )
            self._save_decision_checkpoint(goal, records, checkpoint)

        saved_stage_b = checkpoint.get("stage_b_package")
        stage_b_factset_sha256 = str(
            checkpoint.get("stage_b_factset_sha256", "")
        )
        can_resume_stage_b = (
            checkpoint.get("stage_b_completed")
            and isinstance(saved_stage_b, dict)
            and stage_b_factset_sha256 == current_factset_sha256
        )
        if can_resume_stage_b:
            package = json.loads(json.dumps(saved_stage_b))
            self._canonicalize_decision_references(package, records, goal)
            validation_candidate = json.loads(json.dumps(package))
            resume_errors = self.validate_decision_package(
                validation_candidate, records, goal,
            )
            if not resume_errors:
                self._last_decision_package = package
                print("Stage B: resumed revalidated decision package from checkpoint.")
                return package

            self._invalidate_stage_b_checkpoint(
                checkpoint,
                "Stage B checkpoint package failed current semantic validation: "
                + "; ".join(resume_errors),
            )
            self._save_decision_checkpoint(goal, records, checkpoint)
            print(
                "Stage B: checkpoint package failed current semantic validation; "
                "discarded before deterministic recompilation. No model repair "
                "was started."
            )

        if checkpoint.get("stage_b_completed") or isinstance(saved_stage_b, dict):
            self._invalidate_stage_b_checkpoint(
                checkpoint,
                "Stage B package was rejected because its Stage-A fact-set "
                "fingerprint is missing or stale.",
            )
            self._save_decision_checkpoint(goal, records, checkpoint)
            print(
                "Stage B: stale checkpoint package discarded because the "
                "validated Stage-A fact set changed."
            )

        compiled_package = self._compile_runtime_crash_decision(
            goal,
            records,
            unique_facts,
        )
        compiler_name = "runtime-crash-v3.4.2"
        compiler_message = (
            "Stage B: compiled deterministically from captured runtime and exact "
            "source-frame evidence; no decision model or repair model was called."
        )
        if compiled_package is None:
            compiled_package = self._compile_phase7_transition_decision(
                goal,
                records,
                phase7_compiler_context,
            )
            compiler_name = "phase7-transition-v2.0.0"
            compiler_message = (
                "Stage B: compiled deterministically from exact source transition "
                "evidence; no decision model or repair model was called."
            )
        if compiled_package is not None:
            self._canonicalize_decision_references(
                compiled_package, records, goal,
            )
            compiler_errors = self.validate_decision_package(
                compiled_package, records, goal,
            )
            if compiler_errors:
                raise RuntimeError(
                    "Deterministic Phase-7 decision compiler invariant failed: "
                    + "; ".join(compiler_errors)
                )
            checkpoint["stage_b_completed"] = True
            checkpoint["stage_b_package"] = compiled_package
            checkpoint["stage_b_factset_sha256"] = current_factset_sha256
            checkpoint["stage_b_package_sha256"] = hashlib.sha256(
                json.dumps(
                    compiled_package,
                    ensure_ascii=False,
                    sort_keys=True,
                ).encode("utf-8")
            ).hexdigest().upper()
            checkpoint["stage_b_validation_errors"] = []
            checkpoint["decision_compiler"] = compiler_name
            self._save_decision_checkpoint(goal, records, checkpoint)
            self._last_decision_package = compiled_package
            print(compiler_message)
            return compiled_package

        strict_contract = deterministic_decision_contract(goal)
        if strict_contract is not None:
            raise StrictPolicyViolation(
                fail_closed_message("DECIDE", strict_contract)
            )

        synthesis_prompt = self._stage_b_prompt(
            goal,
            investigation,
            records,
            unique_facts,
            unique_unknowns,
        )
        stage_b_output_tokens = self._stage_b_output_tokens(synthesis_prompt)
        synthesis_context = self._choose_context_window(
            synthesis_prompt,
            stage_b_output_tokens,
        )
        if synthesis_context is None:
            raise RuntimeError(
                "DECIDE Stage-B preflight blocked: validated facts still "
                "exceed the maximum supported synthesis context."
            )
        print(
            "Stage B preflight: "
            f"prompt={len(synthesis_prompt):,} characters, "
            f"estimated_input={self._estimate_tokens(synthesis_prompt):,} "
            f"tokens, context={synthesis_context}."
        )

        def validate_stage_b(payload):
            errors = []
            if not isinstance(payload.get("analysis"), dict):
                errors.append("Stage B omitted analysis object.")
            if not isinstance(payload.get("plan"), dict):
                errors.append("Stage B omitted plan object.")
            return errors

        package = self._run_bounded_structured_request(
            prompt=synthesis_prompt,
            response_format=self.DECISION_JSON_SCHEMA,
            output_tokens=stage_b_output_tokens,
            goal=goal,
            stage="decision_synthesis",
            validator=validate_stage_b,
        )
        self._canonicalize_decision_references(package, records, goal)
        checkpoint["stage_b_completed"] = True
        checkpoint["stage_b_package"] = package
        checkpoint["stage_b_factset_sha256"] = current_factset_sha256
        checkpoint["stage_b_package_sha256"] = hashlib.sha256(
            json.dumps(
                package,
                ensure_ascii=False,
                sort_keys=True,
            ).encode("utf-8")
        ).hexdigest().upper()
        self._save_decision_checkpoint(goal, records, checkpoint)
        self._last_decision_package = package
        return package

    @staticmethod
    def _goal_requires_verification_cycle(goal: str) -> bool:
        lower = (goal or "").lower()
        markers = (
            "complete six-phase",
            "all six phases",
            "six-phase engineering cycle",
            "goal_achieved",
            "run phase 6",
            "\nbuild:",
            "\nverification:",
            "\nevaluation:",
            "\nlearning:",
            "success condition:",
        )
        return any(marker in lower for marker in markers)

    @staticmethod
    def _source_states(
        records: List[EvidenceRecord],
    ) -> List[Dict[str, str]]:
        return [
            {
                "relative_path": record.path,
                "content": "\n".join(record.lines),
            }
            for record in records
            if record.lines
        ]

    @staticmethod
    def _unique_strings(values: List[str]) -> List[str]:
        result: List[str] = []
        seen = set()
        for value in values:
            normalized = " ".join(str(value).strip().split())
            if not normalized:
                continue
            key = normalized.lower()
            if key in seen:
                continue
            seen.add(key)
            result.append(normalized)
        return result

    @classmethod
    def _override_false_no_change(
        cls,
        package: Dict[str, Any],
        records: List[EvidenceRecord],
        findings,
    ) -> None:
        analysis = package.setdefault("analysis", {})
        plan = package.setdefault("plan", {})

        target_records: List[EvidenceRecord] = []
        for finding in findings:
            evidence = str(finding.evidence).strip()
            matched = [
                record
                for record in records
                if evidence
                and evidence in "\n".join(record.lines)
            ]
            for record in matched:
                if record not in target_records:
                    target_records.append(record)

        if not target_records:
            target_records = [
                record
                for record in records
                if record.required_for_decision
            ] or list(records[:1])

        target_ids = [
            record.evidence_id
            for record in target_records
        ]
        finding_requirements = [
            str(finding.requirement).strip()
            for finding in findings
        ]
        recommendations = [
            str(finding.recommendation).strip()
            for finding in findings
        ]

        references = analysis.get("evidence_references", [])
        if isinstance(references, list):
            by_id = {
                record.evidence_id.upper(): record
                for record in target_records
            }
            for reference in references:
                if not isinstance(reference, dict):
                    continue
                evidence_id = str(
                    reference.get("evidence_id", "")
                ).strip().upper()
                if evidence_id in by_id:
                    reference["claim"] = (
                        "Current source contains a deterministic owner-"
                        "contract violation that requires repair: "
                        + " | ".join(finding_requirements)
                    )

        existing_summary = str(
            analysis.get("evidence_summary", "")
        ).strip()
        analysis["evidence_summary"] = (
            (existing_summary + " ").strip()
            + "Deterministic current-state review rejected the model's "
            "no-change conclusion."
        ).strip()
        analysis["root_cause"] = cls._unique_strings(
            list(analysis.get("root_cause", []))
            + [
                f"{finding.requirement} Evidence: {finding.evidence}"
                for finding in findings
            ]
        )
        analysis["risks"] = cls._unique_strings(
            list(analysis.get("risks", []))
            + [
                "Accepting the false no-change decision would leave an "
                "explicit owner constraint unsatisfied."
            ]
        )
        analysis["implementation_strategy"] = cls._unique_strings(
            list(analysis.get("implementation_strategy", []))
            + recommendations
        )
        analysis["unknowns"] = []
        analysis["confidence"] = "HIGH"

        plan["change_required"] = True
        plan["verification_only"] = False
        plan["decision_reason"] = (
            "Deterministic current-source review proved that the existing "
            "implementation violates explicit owner constraints."
        )
        plan["summary"] = (
            "Repair the existing implementation so it satisfies every "
            "explicit owner contract, then build and verify it."
        )
        plan["target_evidence_ids"] = target_ids
        plan["implementation_tasks"] = cls._unique_strings(
            [
                (
                    f"Repair {record.name}: "
                    + " | ".join(recommendations)
                )
                for record in target_records
            ]
        )
        plan["verification_plan"] = cls._unique_strings(
            list(plan.get("verification_plan", []))
            + [
                "Verify the final source satisfies every explicit owner "
                "behavior, API, privacy, and scope constraint.",
                "Run the explicitly requested desktop build.",
                "Verify all requested source, build, artifact, archive, and "
                "repository-scope evidence.",
            ]
        )
        plan["rollback_plan"] = cls._unique_strings(
            list(plan.get("rollback_plan", []))
            + [
                "Restore the verified Git checkpoint if implementation, "
                "semantic review, build, or verification fails."
            ]
        )
        plan["risks"] = cls._unique_strings(
            list(plan.get("risks", []))
            + finding_requirements
        )
        plan["expected_outcome"] = (
            "The existing contract violation is repaired and all approved "
            "desktop checks pass without unsupported runtime claims."
        )
        plan["estimated_impact"] = "LOW"
        package["decision_guard"] = {
            "action": "FALSE_NO_CHANGE_OVERRIDDEN",
            "findings": finding_requirements,
            "target_evidence_ids": target_ids,
        }

    @classmethod
    def _normalize_verification_only_no_change(
        cls,
        package: Dict[str, Any],
        records: List[EvidenceRecord],
    ) -> None:
        analysis = package.setdefault("analysis", {})
        plan = package.setdefault("plan", {})

        referenced = {
            str(item.get("evidence_id", "")).strip().upper()
            for item in analysis.get("evidence_references", [])
            if isinstance(item, dict)
        }
        targets = [
            record.evidence_id
            for record in records
            if (
                record.required_for_decision
                or record.evidence_id.upper() in referenced
            )
        ] or [record.evidence_id for record in records[:1]]

        analysis["implementation_strategy"] = cls._unique_strings(
            list(analysis.get("implementation_strategy", []))
            + [
                "Review the current source against every explicit owner "
                "constraint, run the requested desktop build, and verify all "
                "requested evidence without introducing a source edit."
            ]
        )
        if not str(analysis.get("evidence_summary", "")).strip():
            analysis["evidence_summary"] = (
                "Evidence indicates no source edit is currently required, "
                "but the owner explicitly requires a verified lifecycle."
            )
        analysis["confidence"] = (
            "HIGH"
            if str(analysis.get("confidence", "")).upper() == "HIGH"
            else "MEDIUM"
        )

        plan["change_required"] = False
        plan["verification_only"] = True
        plan["target_evidence_ids"] = targets
        plan["implementation_tasks"] = []
        plan["verification_plan"] = cls._unique_strings(
            list(plan.get("verification_plan", []))
            + [
                "Perform semantic current-state code review against every "
                "explicit owner constraint.",
                "Run the explicitly requested desktop build.",
                "Verify all requested source, build, artifact, archive, and "
                "repository-scope evidence.",
            ]
        )
        plan["rollback_plan"] = []
        if not str(plan.get("summary", "")).strip():
            plan["summary"] = (
                "Verify the existing implementation through the requested "
                "desktop lifecycle without modifying source."
            )
        if not str(plan.get("expected_outcome", "")).strip():
            plan["expected_outcome"] = (
                "Current source passes semantic review, the explicit build "
                "succeeds, and all requested desktop evidence is verified."
            )
        plan["estimated_impact"] = "LOW"
        existing_guard = package.get("decision_guard", {})
        if (
            isinstance(existing_guard, dict)
            and existing_guard.get("action")
            == "DETERMINISTIC_PHASE7_TRANSITION_COMPILER"
        ):
            existing_guard = dict(existing_guard)
            existing_guard["lifecycle_action"] = (
                "VERIFICATION_ONLY_LIFECYCLE_REQUIRED"
            )
            existing_guard["target_evidence_ids"] = targets
            package["decision_guard"] = existing_guard
        else:
            package["decision_guard"] = {
                "action": "VERIFICATION_ONLY_LIFECYCLE_REQUIRED",
                "target_evidence_ids": targets,
            }


    @staticmethod
    def _normalized_text_items(value: Any) -> List[str]:
        if not isinstance(value, list):
            return []
        return [
            " ".join(str(item).strip().split())
            for item in value
            if str(item).strip()
        ]

    @staticmethod
    def _goal_requires_proven_root_cause(goal: str) -> bool:
        lower = (goal or "").lower()
        markers = (
            "do not assume root cause",
            "precise root cause",
            "real root cause",
            "root cause is supported",
            "root cause is demonstrated",
            "root cause supported by implementation evidence",
        )
        return any(marker in lower for marker in markers)

    @staticmethod
    def _contains_speculation(text: str) -> bool:
        lower = " ".join(str(text).lower().split())
        patterns = (
            r"\bpotential(?:ly)?\b",
            r"\bpossibly\b",
            r"\bmay\b",
            r"\bmight\b",
            r"\bcould\b",
            r"\bappears?\b",
            r"\bseems?\b",
            r"\blikely\b",
            r"\bsuspect(?:ed)?\b",
            r"\bunobserved\b",
            r"\bunknown\b",
            r"\bperhaps\b",
            r"\bor blocking logic\b",
        )
        return any(re.search(pattern, lower) for pattern in patterns)

    @staticmethod
    def _code_identifiers(text: str) -> set[str]:
        generic = {
            "class", "object", "string", "boolean", "integer", "return",
            "private", "public", "internal", "override", "default",
            "current", "source", "screen", "route", "state", "value",
            "collector", "mode", "navigation", "implementation", "change",
            "project", "function", "lines", "line", "file", "logic",
        }
        identifiers = set()
        for token in re.findall(r"\b[A-Za-z_][A-Za-z0-9_$.]{3,}\b", text or ""):
            normalized = token.strip(".$")
            lower = normalized.lower()
            if lower in generic:
                continue
            if (
                "_" in normalized
                or "." in normalized
                or any(char.isupper() for char in normalized[1:])
                or normalized[:1].isupper()
            ):
                identifiers.add(lower)
        return identifiers

    @staticmethod
    def _runtime_crash_contract(
        records: List[EvidenceRecord],
    ) -> Dict[str, Any]:
        exception_pattern = re.compile(
            r"\b(?P<type>(?:java|kotlin|androidx|kotlinx)\.[A-Za-z0-9_.$]*(?:Exception|Error))\b"
        )
        failed_symbol_pattern = re.compile(
            r"(?:virtual method|method)\s+'[^']*?\b(?P<class>[A-Za-z0-9_.$]+)\.(?P<method>[A-Za-z0-9_$<>]+)\(\)'",
            re.IGNORECASE,
        )
        parameter_null_pattern = re.compile(
            r"Parameter specified as non-null is null:\s*method\s+"
            r"(?P<method>[A-Za-z0-9_.$]+),\s*parameter\s+(?P<parameter>[A-Za-z0-9_$]+)",
            re.IGNORECASE,
        )
        source_pattern = re.compile(
            r"\((?P<name>[A-Za-z0-9_.$-]+\.(?:kt|java)):(?P<line>[1-9][0-9]*)\)",
            re.IGNORECASE,
        )
        exception_type = ""
        failed_symbol = ""
        parameter_name = ""
        parameter_method = ""
        runtime_source_name = ""
        runtime_source_line = 0
        runtime_record_ids: set[str] = set()
        captured_source_refs: List[tuple[str, int]] = []

        for record in records:
            if record.artifact_kind != "runtime_evidence":
                continue
            if set(record.coverage_tags).intersection(
                {"runtime_fatal_exception", "runtime_stack_trace"}
            ):
                runtime_record_ids.add(record.evidence_id.upper())
            block = AICollaborationLayer._runtime_fatal_block(record)
            block_lines = block[2] if block is not None else list(record.lines)
            for line in block_lines:
                if not exception_type:
                    match = exception_pattern.search(line)
                    if match:
                        exception_type = match.group("type")
                if not failed_symbol:
                    match = failed_symbol_pattern.search(line)
                    if match:
                        failed_symbol = (
                            f"{match.group('class')}.{match.group('method')}"
                        )
                if not parameter_name:
                    match = parameter_null_pattern.search(line)
                    if match:
                        parameter_method = match.group("method")
                        parameter_name = match.group("parameter")
                        failed_symbol = (
                            "FloatingNavigationToolbarKt.ToolbarItemsContainer."
                            + parameter_name
                        )
                for match in source_pattern.finditer(line):
                    name = match.group("name")
                    line_number = int(match.group("line"))
                    if line_number > 0:
                        captured_source_refs.append((name, line_number))

        # Kotlin's synthetic callback frame can report MainActivity.kt:2. For
        # the second Collector Mode crash, the first actionable source frame is
        # ToolbarItemsContainer(FloatingNavigationToolbar.kt:251), where the
        # null item is passed to the non-null `screen` callback.
        preferred_refs = list(captured_source_refs)
        if parameter_name.lower() == "screen":
            toolbar_refs = [
                item for item in captured_source_refs
                if item[0].lower() == "floatingnavigationtoolbar.kt"
            ]
            preferred_refs = toolbar_refs + [
                item for item in captured_source_refs if item not in toolbar_refs
            ]

        source_record_ids: set[str] = set()
        for name, line_number in preferred_refs:
            matching = {
                record.evidence_id.upper()
                for record in records
                if Path(record.path).name.lower() == name.lower()
                and line_number in record.runtime_source_frame_lines
            }
            if matching:
                runtime_source_name = name
                runtime_source_line = line_number
                source_record_ids = matching
                break
        if not runtime_source_name and preferred_refs:
            runtime_source_name, runtime_source_line = preferred_refs[0]

        contract_kind = (
            "main_screens_initialization_cycle"
            if parameter_name.lower() == "screen"
            and runtime_source_name.lower() == "floatingnavigationtoolbar.kt"
            else "route_dereference"
        )
        target_record_ids = (
            {
                record.evidence_id.upper()
                for record in records
                if Path(record.path).name.lower() == "screens.kt"
            }
            if contract_kind == "main_screens_initialization_cycle"
            else set(source_record_ids)
        )
        return {
            "exception_type": exception_type,
            "exception_simple": exception_type.rsplit(".", 1)[-1] if exception_type else "",
            "failed_symbol": failed_symbol,
            "source_name": runtime_source_name,
            "source_line": runtime_source_line,
            "runtime_record_ids": runtime_record_ids,
            "source_record_ids": source_record_ids,
            "contract_kind": contract_kind,
            "parameter_name": parameter_name,
            "parameter_method": parameter_method,
            "target_record_ids": target_record_ids,
        }

    def _decision_quality_errors(
        self,
        package: Dict[str, Any],
        records: List[EvidenceRecord],
        goal: str,
    ) -> List[str]:
        errors: List[str] = []
        analysis = package.get("analysis", {})
        plan = package.get("plan", {})
        if not isinstance(analysis, dict) or not isinstance(plan, dict):
            return errors

        change_required = bool(plan.get("change_required", True))
        verification_only = bool(plan.get("verification_only", False))
        guard = package.get("decision_guard", {})
        stale_evidence_block = (
            isinstance(guard, dict)
            and guard.get("action") == "DETERMINISTIC_STALE_RUNTIME_EVIDENCE_BLOCK"
            and not change_required
            and not verification_only
        )
        verified_main_screens_state = (
            isinstance(guard, dict)
            and guard.get("action")
            == "DETERMINISTIC_MAIN_SCREENS_INIT_COMPILER"
            and guard.get("source_state") == "ALREADY_FIXED"
            and not change_required
            and verification_only
        )
        if self._is_phase7_runtime_crash_goal(goal):
            runtime_records = [
                record for record in records if record.artifact_kind == "runtime_evidence"
            ]
            referenced_runtime = {
                str(reference.get("evidence_id", "")).strip().upper()
                for reference in analysis.get("evidence_references", [])
                if isinstance(reference, dict)
            }
            required_runtime_ids = {
                record.evidence_id.upper()
                for record in runtime_records
                if set(record.coverage_tags).intersection(
                    {"runtime_fatal_exception", "runtime_stack_trace"}
                )
            }
            if not required_runtime_ids:
                errors.append(
                    "Runtime-crash decision gate: no captured fatal exception/stack-trace evidence was supplied."
                )
            elif not required_runtime_ids.intersection(referenced_runtime):
                errors.append(
                    "Runtime-crash decision gate: the root-cause package must cite the captured Logcat evidence."
                )
            required_source_frame_ids = {
                record.evidence_id.upper()
                for record in records
                if "runtime_source_frame" in record.coverage_tags
            }
            if not required_source_frame_ids:
                errors.append(
                    "Runtime-crash decision gate: the exact source line named by the captured stack trace was not supplied."
                )
            elif not required_source_frame_ids.intersection(referenced_runtime):
                errors.append(
                    "Runtime-crash decision gate: the root-cause package must cite the exact source line named by the captured stack trace."
                )
            if (
                (not change_required or verification_only)
                and not stale_evidence_block
                and not verified_main_screens_state
            ):
                errors.append(
                    "Runtime-crash decision gate: a verified fatal runtime failure cannot be normalized into VERIFY_ONLY or no-change."
                )
        if not change_required or verification_only:
            return errors

        root_cause = self._normalized_text_items(analysis.get("root_cause"))
        strategies = self._normalized_text_items(
            analysis.get("implementation_strategy")
        )
        analysis_risks = self._normalized_text_items(analysis.get("risks"))
        plan_risks = self._normalized_text_items(plan.get("risks"))
        assumptions = self._normalized_text_items(analysis.get("assumptions"))
        unknowns = self._normalized_text_items(analysis.get("unknowns"))
        tasks = self._normalized_text_items(plan.get("implementation_tasks"))
        confidence = str(analysis.get("confidence", "LOW")).strip().upper()
        proven_root_cause = self._goal_requires_proven_root_cause(goal)

        if not root_cause:
            errors.append(
                "Decision quality gate: a change plan requires an explicit "
                "evidence-grounded root cause."
            )
        elif any(self._contains_speculation(item) for item in root_cause):
            errors.append(
                "Decision quality gate: root cause contains speculative or "
                "alternative wording; resolve the uncertainty before planning."
            )

        if confidence == "LOW":
            errors.append(
                "Decision quality gate: LOW-confidence change decisions cannot "
                "reach owner approval."
            )
        elif proven_root_cause and confidence != "HIGH":
            errors.append(
                "Decision quality gate: this owner goal requires HIGH confidence "
                "because it explicitly requires a demonstrated root cause."
            )

        if not strategies:
            errors.append(
                "Decision quality gate: a change plan requires a concrete "
                "implementation strategy."
            )
        elif any(self._contains_speculation(item) for item in strategies):
            errors.append(
                "Decision quality gate: implementation strategy contains "
                "speculative wording."
            )

        if not analysis_risks:
            errors.append(
                "Decision quality gate: engineering analysis must identify at "
                "least one concrete regression risk for a source change."
            )
        if not plan_risks:
            errors.append(
                "Decision quality gate: implementation plan must record at "
                "least one concrete risk."
            )
        if proven_root_cause and assumptions:
            errors.append(
                "Decision quality gate: unresolved assumptions are incompatible "
                "with a demonstrated-root-cause change plan."
            )
        if proven_root_cause and unknowns:
            errors.append(
                "Decision quality gate: unresolved unknowns must be investigated "
                "before a demonstrated-root-cause change plan."
            )

        reference_identifiers: set[str] = set()
        references = analysis.get("evidence_references", [])
        if isinstance(references, list):
            for reference in references:
                if not isinstance(reference, dict):
                    continue
                reference_identifiers.update(
                    self._code_identifiers(
                        str(reference.get("verified_excerpt", ""))
                    )
                )
        root_text = " ".join(root_cause).lower()
        if root_cause and reference_identifiers and not any(
            identifier in root_text for identifier in reference_identifiers
        ):
            errors.append(
                "Decision quality gate: root cause does not name any concrete "
                "identifier from its cited implementation evidence."
            )

        if self._is_phase7_runtime_crash_goal(goal):
            contract = self._runtime_crash_contract(records)
            expected_exception = str(contract.get("exception_simple", ""))
            expected_symbol = str(contract.get("failed_symbol", ""))
            expected_source_name = str(contract.get("source_name", ""))
            expected_source_line = int(contract.get("source_line", 0) or 0)
            references = [
                item for item in analysis.get("evidence_references", [])
                if isinstance(item, dict)
            ]
            cited_excerpts = "\n".join(
                str(item.get("verified_excerpt", "")) for item in references
            )
            combined_change_text = " ".join(
                root_cause + strategies + tasks
            ).lower()

            if not expected_exception or not expected_source_name or not expected_source_line:
                errors.append(
                    "Runtime-crash semantic gate: the captured exception/source contract could not be extracted."
                )
            else:
                mentioned_exceptions = set(
                    re.findall(r"\b[A-Za-z][A-Za-z0-9_.$]*(?:Exception|Error)\b", " ".join(root_cause))
                )
                conflicting = sorted(
                    item for item in mentioned_exceptions
                    if item.rsplit(".", 1)[-1].lower() != expected_exception.lower()
                )
                if expected_exception.lower() not in root_text:
                    errors.append(
                        "Runtime-crash semantic gate: root cause must name the captured "
                        f"{expected_exception}."
                    )
                if conflicting:
                    errors.append(
                        "Runtime-crash semantic gate: root cause names an exception that conflicts with captured evidence: "
                        + ", ".join(conflicting)
                        + "."
                    )
                expected_frame = f"{expected_source_name}:{expected_source_line}"
                if expected_frame.lower() not in cited_excerpts.lower():
                    errors.append(
                        "Runtime-crash semantic gate: citations must include the exact captured source frame "
                        f"{expected_frame}."
                    )

                if expected_symbol:
                    symbol_class, _, symbol_method = expected_symbol.rpartition(".")
                    if symbol_method.lower() not in combined_change_text:
                        errors.append(
                            "Runtime-crash semantic gate: root cause/strategy/tasks must name the captured failing symbol "
                            f"{expected_symbol}."
                        )
                    if symbol_class and symbol_class.rsplit(".", 1)[-1].lower() not in combined_change_text:
                        errors.append(
                            "Runtime-crash semantic gate: root cause/strategy/tasks must bind the failing method to "
                            f"{symbol_class}."
                        )

                source_record_ids = set(contract.get("source_record_ids", set()))
                cited_source_frame = False
                for item in references:
                    evidence_id = str(item.get("evidence_id", "")).strip().upper()
                    if evidence_id not in source_record_ids:
                        continue
                    try:
                        line_start = int(item.get("line_start"))
                        line_end = int(item.get("line_end"))
                    except (TypeError, ValueError):
                        continue
                    if line_start <= expected_source_line <= line_end:
                        cited_source_frame = True
                        break
                if not cited_source_frame:
                    errors.append(
                        "Runtime-crash semantic gate: analysis must cite the exact current source line referenced by the stack."
                    )

                target_ids = {
                    str(item).strip().upper()
                    for item in plan.get("target_evidence_ids", [])
                    if str(item).strip()
                }
                expected_target_ids = set(
                    contract.get("target_record_ids", source_record_ids)
                )
                if expected_target_ids and not expected_target_ids.intersection(target_ids):
                    if contract.get("contract_kind") == "main_screens_initialization_cycle":
                        errors.append(
                            "Runtime-crash semantic gate: the implementation target must be Screens.kt, the proven source of the persistent MainScreens null."
                        )
                    else:
                        errors.append(
                            "Runtime-crash semantic gate: the implementation target must be the source record containing the captured stack line."
                        )

        allowed_by_id = {
            record.evidence_id.upper(): record
            for record in records
        }
        target_ids = [
            str(item).strip().upper()
            for item in plan.get("target_evidence_ids", [])
            if str(item).strip()
        ]
        action_pattern = re.compile(
            r"\b(add|change|clear|guard|insert|modify|move|navigate|"
            r"redirect|remove|repair|replace|set|update|wrap|call|branch)\b",
            re.IGNORECASE,
        )
        vague_patterns = (
            "remove any blocking logic",
            "stale state retention",
            "fix the issue",
            "handle correctly",
            "as needed",
            "appropriate logic",
            "re-evaluate available destinations",
        )

        for target_id in target_ids:
            record = allowed_by_id.get(target_id)
            if record is None:
                continue
            basename = Path(record.path).name.lower()
            identifiers = self._code_identifiers("\n".join(record.lines))
            addressing_tasks = [
                task for task in tasks
                if (
                    basename in task.lower()
                    or any(identifier in task.lower() for identifier in identifiers)
                )
            ]
            if not addressing_tasks:
                errors.append(
                    "Decision quality gate: target "
                    f"{record.evidence_id} ({record.path}) has no corresponding "
                    "implementation task."
                )
                continue
            concrete = any(
                action_pattern.search(task)
                and any(identifier in task.lower() for identifier in identifiers)
                and not any(phrase in task.lower() for phrase in vague_patterns)
                for task in addressing_tasks
            )
            if not concrete:
                errors.append(
                    "Decision quality gate: implementation task for "
                    f"{record.evidence_id} is vague; name the exact code symbol "
                    "and bounded operation."
                )

        return errors

    def validate_decision_package(
        self,
        package: Dict[str, Any],
        records: List[EvidenceRecord],
        goal: str,
    ) -> List[str]:
        errors: List[str] = []
        allowed_by_id = {
            record.evidence_id.upper(): record
            for record in records
        }

        analysis = package.get("analysis")
        plan = package.get("plan")

        if not isinstance(analysis, dict):
            return ["Missing analysis object."]

        if not isinstance(plan, dict):
            return ["Missing plan object."]

        references = analysis.get("evidence_references", [])
        if not isinstance(references, list) or not references:
            errors.append("At least one evidence reference is required.")
            references = []

        referenced_ids = set()
        referenced_ranges = set()

        for index, reference in enumerate(references, start=1):
            if not isinstance(reference, dict):
                errors.append(f"Evidence reference {index} is not an object.")
                continue

            evidence_id = str(reference.get("evidence_id", "")).strip().upper()
            record = allowed_by_id.get(evidence_id)

            if record is None:
                errors.append(
                    f"Evidence reference {index} uses an unknown ID: "
                    f"{evidence_id or '[empty]'}"
                )
                continue

            try:
                line_start = int(reference.get("line_start"))
                line_end = int(reference.get("line_end"))
            except (TypeError, ValueError):
                errors.append(f"Evidence reference {index} has invalid line numbers.")
                continue

            if line_start < 1 or line_end < line_start:
                errors.append(
                    f"Evidence reference {index} uses an invalid line range "
                    f"for {evidence_id}: {line_start}-{line_end}."
                )
                continue

            if not record.contains_source_range(line_start, line_end):
                errors.append(
                    f"Evidence reference {index} is outside the supplied "
                    f"source-line window for {evidence_id}: requested "
                    f"{line_start}-{line_end}, valid "
                    f"{record.source_line_start}-{record.source_line_end}."
                )
                continue

            if line_end - line_start + 1 > self.MAX_REFERENCE_LINES:
                errors.append(
                    f"Evidence reference {index} is too broad; cite no more "
                    f"than {self.MAX_REFERENCE_LINES} lines."
                )
                continue

            claim = str(reference.get("claim", "")).strip()
            if len(claim) < 10:
                errors.append(
                    f"Evidence reference {index} has no meaningful claim."
                )
                continue

            verified_lines = record.excerpt(line_start, line_end)
            if not verified_lines:
                errors.append(
                    f"Evidence reference {index} resolved to an empty excerpt."
                )
                continue

            reference["evidence_id"] = record.evidence_id
            reference["file"] = record.path
            reference["verified_excerpt"] = "\n".join(verified_lines)
            reference["verified_source_line_start"] = line_start
            reference["verified_source_line_end"] = line_end
            referenced_ids.add(record.evidence_id.upper())
            referenced_ranges.add(
                (record.evidence_id.upper(), line_start, line_end)
            )

        guard = package.get("decision_guard", {})
        compiler_exact_references = (
            isinstance(guard, dict)
            and guard.get("action") in {
                "DETERMINISTIC_MAIN_SCREENS_INIT_COMPILER",
                "DETERMINISTIC_STALE_RUNTIME_EVIDENCE_BLOCK",
            }
        )
        if self._last_validated_facts and not compiler_exact_references:
            fact_by_range = {
                (
                    str(fact.get("evidence_id", "")).upper(),
                    int(fact.get("line_start", 0)),
                    int(fact.get("line_end", 0)),
                ): fact
                for fact in self._last_validated_facts
            }
            unsupported_ranges = sorted(
                referenced_ranges - set(fact_by_range)
            )
            for evidence_id, line_start, line_end in unsupported_ranges:
                errors.append(
                    "Stage-B citation was not validated by Stage A: "
                    f"{evidence_id} {line_start}-{line_end}."
                )

            # Do not require Stage B to cite every architecture surface.
            # Stage A already proved complete coverage before synthesis. Stage B
            # is validated claim-by-claim: every cited range must be a
            # citation-validated Stage-A fact, while required evidence records
            # remain enforced below.

        change_required = plan.get("change_required")
        if not isinstance(change_required, bool):
            errors.append("plan.change_required must be true or false.")
            change_required = True

        verification_only = bool(
            plan.get("verification_only", False)
        )

        stale_evidence_block = (
            isinstance(guard, dict)
            and guard.get("action") == "DETERMINISTIC_STALE_RUNTIME_EVIDENCE_BLOCK"
            and not change_required
            and not verification_only
        )
        verified_main_screens_state = (
            isinstance(guard, dict)
            and guard.get("action")
            == "DETERMINISTIC_MAIN_SCREENS_INIT_COMPILER"
            and guard.get("source_state") == "ALREADY_FIXED"
            and not change_required
            and verification_only
        )
        if (
            not change_required
            and self._is_phase7_runtime_crash_goal(goal)
            and not stale_evidence_block
            and not verified_main_screens_state
        ):
            errors.append(
                "Runtime-crash decision gate: current captured fatal evidence requires a change decision or an explicit evidence-insufficient BLOCK, never verification-only normalization."
            )
        elif (
            not change_required
            and not stale_evidence_block
            and not verified_main_screens_state
        ):
            findings = (
                CodeReviewEngine.deterministic_contract_findings(
                    goal,
                    self._source_states(records),
                )
            )
            if findings:
                self._override_false_no_change(
                    package,
                    records,
                    findings,
                )
                analysis = package["analysis"]
                plan = package["plan"]
                change_required = True
                verification_only = False
            elif self._goal_requires_verification_cycle(goal):
                self._normalize_verification_only_no_change(
                    package,
                    records,
                )
                analysis = package["analysis"]
                plan = package["plan"]
                change_required = False
                verification_only = True

        target_ids = plan.get("target_evidence_ids", [])
        if not isinstance(target_ids, list):
            errors.append("target_evidence_ids must be a list.")
            target_ids = []

        canonical_targets: List[str] = []

        for target_id in target_ids:
            normalized_id = str(target_id).strip().upper()
            record = allowed_by_id.get(normalized_id)

            if record is None:
                errors.append(
                    "Plan target uses an unknown evidence ID: "
                    f"{normalized_id or '[empty]'}"
                )
                continue

            if (
                change_required
                and self._goal_requires_source_evidence(goal)
                and record.artifact_kind == "documentation"
            ):
                errors.append(
                    "Implementation change target cannot be project "
                    f"documentation evidence: {record.evidence_id} | "
                    f"{record.path}"
                )
                continue

            if record.path not in canonical_targets:
                canonical_targets.append(record.path)

            if normalized_id not in referenced_ids:
                errors.append(
                    "Plan target lacks a verified analysis citation: "
                    f"{record.evidence_id} | {record.path}"
                )

        if change_required:
            if not canonical_targets:
                errors.append(
                    "A change plan requires at least one evidence-backed target."
                )

            for key, label in (
                ("implementation_tasks", "implementation tasks"),
                ("verification_plan", "verification steps"),
                ("rollback_plan", "rollback steps"),
            ):
                value = plan.get(key, [])
                if not isinstance(value, list) or not value:
                    errors.append(f"A change plan requires {label}.")
        else:
            if verification_only:
                if not canonical_targets:
                    errors.append(
                        "Verification-only decisions require at least one "
                        "evidence-backed target."
                    )
                implementation_tasks = plan.get(
                    "implementation_tasks",
                    [],
                )
                if implementation_tasks:
                    errors.append(
                        "Verification-only decisions must not contain "
                        "implementation edits."
                    )
                verification_plan = plan.get(
                    "verification_plan",
                    [],
                )
                if (
                    not isinstance(verification_plan, list)
                    or not verification_plan
                ):
                    errors.append(
                        "Verification-only decisions require verification steps."
                    )
                plan["implementation_tasks"] = []
                plan["rollback_plan"] = []
            else:
                if canonical_targets:
                    errors.append(
                        "Terminal no-action decisions must not contain "
                        "target files."
                    )
                plan["target_evidence_ids"] = []
                plan["implementation_tasks"] = []
                plan["verification_plan"] = []
                plan["rollback_plan"] = []

        plan["verification_only"] = verification_only
        plan["target_files"] = canonical_targets
        errors.extend(
            self._decision_quality_errors(package, records, goal)
        )
        return errors

    def build_legacy_prompt(
        self,
        project_context: str,
        investigation: Dict[str, Any],
        goal: str,
        records: List[EvidenceRecord],
    ) -> str:
        manifest = "\n".join(
            f"- {record.evidence_id} | {record.path}"
            for record in records
        )

        return (
            self._compact_project_context(project_context)
            + "\n\n"
            + "=" * 60
            + "\nINVESTIGATION SUMMARY\n"
            + "=" * 60
            + "\n"
            + str(investigation.get("summary", ""))
            + "\n\n"
            + "=" * 60
            + "\nEVIDENCE FILES\n"
            + "=" * 60
            + "\n"
            + (manifest or "- None")
            + "\n\n"
            + "=" * 60
            + "\nSOURCE EVIDENCE\n"
            + "=" * 60
            + "\n"
            + self._numbered_evidence(records)
            + "\n\n"
            + "=" * 60
            + "\nENGINEERING TASK\n"
            + "=" * 60
            + "\n"
            + goal
            + "\n\nRules:\n"
            + "- Base claims only on supplied evidence.\n"
            + "- State when evidence is insufficient.\n"
            + "- Do not invent implementation details.\n"
            + "- Do not modify code unless explicitly requested.\n"
        )
