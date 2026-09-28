import hashlib
import json
import os
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from support.source_finder import read_file as read_source_file
from engines.code_review_engine import CodeReviewEngine


@dataclass
class EvidenceRecord:
    evidence_id: str
    name: str
    path: str
    lines: List[str]
    total_lines: int
    required_for_decision: bool = False
    selection_reason: str = "supporting"

    @property
    def truncated(self) -> bool:
        return len(self.lines) < self.total_lines


@dataclass
class DecisionAttempt:
    attempt_number: int
    package: Optional[Dict[str, Any]] = None
    validation_errors: List[str] = field(default_factory=list)


class AICollaborationLayer:
    """Creates and verifies structured AI outputs from project evidence."""

    MAX_DECISION_FILES = 2
    PRIMARY_FILE_MAX_LINES = 500
    SECONDARY_FILE_MAX_LINES = 250
    PROJECT_CONTEXT_MAX_CHARS = 8000
    MAX_OUTPUT_TOKENS = 2200
    MAX_REPAIR_OUTPUT_TOKENS = 1000
    MAX_JSON_PROTOCOL_ATTEMPTS = 2

    # The observed failure consumed 4065 prompt tokens and stopped after
    # 31 output tokens: exactly a 4096-token context boundary. Reserve an
    # explicit context window instead of relying on Ollama's model default.
    DECISION_CONTEXT_WINDOW = 8192
    JSON_PROTOCOL_RETRY_CONTEXT_WINDOW = 12288
    JSON_PROTOCOL_RETRY_TOKENS = 2600
    REPAIR_CONTEXT_LINES = 5
    REPAIR_FALLBACK_LINES = 80
    MAX_REFERENCE_LINES = 100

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
        """Classify an explicitly named file by how the owner referenced it.

        A source named in a change/investigation sentence is required
        decision evidence. A file named only inside verification/build
        acceptance criteria is not forced into the decision citation set.
        Ambiguous explicit references remain required conservatively.
        """

        contexts = cls._filename_context_lines(
            goal,
            filename,
        )
        if not contexts:
            return False

        for context in contexts:
            words = set(
                context.replace(":", " ")
                .replace(",", " ")
                .replace(".", " ")
                .replace("(", " ")
                .replace(")", " ")
                .split()
            )
            if words.intersection(
                cls.DECISION_CONTEXT_TERMS
            ):
                return True

        verification_only = all(
            any(
                term in context
                for term in cls.VERIFICATION_CONTEXT_TERMS
            )
            for context in contexts
        )
        if verification_only:
            return False

        return True

    def __init__(self, client, model_router):
        self.client = client
        self.model_router = model_router
        self._last_decision_package: Optional[Dict[str, Any]] = None

    @staticmethod
    def _extract_json_object(text: str) -> Dict[str, Any]:
        decoder = json.JSONDecoder()

        for index, character in enumerate(text):
            if character != "{":
                continue

            try:
                value, _ = decoder.raw_decode(text[index:])
            except json.JSONDecodeError:
                continue

            if isinstance(value, dict):
                return value

        raise ValueError("The model response did not contain a valid JSON object.")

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
        return os.path.relpath(
            os.path.abspath(filepath),
            os.path.abspath(project_path),
        ).replace("\\", "/")

    def prepare_evidence(
        self,
        project_path: str,
        investigation: Dict[str, Any],
        goal: str,
    ) -> List[EvidenceRecord]:
        # A decision repair package belongs only to one owner request.
        self._last_decision_package = None
        files = list(investigation.get("files", []))
        goal_lower = goal.lower()

        explicitly_named = [
            file_info
            for file_info in files
            if str(file_info.get("name", "")).lower() in goal_lower
        ]
        decision_named = [
            file_info
            for file_info in explicitly_named
            if self._is_decision_file_reference(
                goal,
                str(file_info.get("name", "")),
            )
        ]

        # When an explicit decision source exists, do not spend the limited
        # decision-evidence slots on files mentioned only as later build or
        # artifact acceptance criteria. If no decision source can be
        # classified, retain the conservative previous behavior.
        selected = (
            decision_named
            or explicitly_named
            or files[: self.MAX_DECISION_FILES]
        )
        selected = selected[: self.MAX_DECISION_FILES]

        decision_paths = {
            str(file_info.get("path", ""))
            for file_info in decision_named
        }
        explicit_paths = {
            str(file_info.get("path", ""))
            for file_info in explicitly_named
        }

        records: List[EvidenceRecord] = []

        for index, file_info in enumerate(selected, start=1):
            filepath = str(file_info.get("path", ""))
            content = read_source_file(filepath) or ""
            all_lines = content.splitlines()

            line_limit = (
                self.PRIMARY_FILE_MAX_LINES
                if index == 1
                else self.SECONDARY_FILE_MAX_LINES
            )

            required_for_decision = (
                filepath in decision_paths
                or (
                    not decision_paths
                    and filepath in explicit_paths
                )
            )
            selection_reason = (
                "explicit_decision_source"
                if filepath in decision_paths
                else (
                    "explicit_reference"
                    if filepath in explicit_paths
                    else "ranked_supporting_evidence"
                )
            )

            records.append(
                EvidenceRecord(
                    evidence_id=f"E{index}",
                    name=str(
                        file_info.get(
                            "name",
                            os.path.basename(filepath),
                        )
                    ),
                    path=self._project_relative_path(
                        project_path,
                        filepath,
                    ),
                    lines=all_lines[:line_limit],
                    total_lines=len(all_lines),
                    required_for_decision=required_for_decision,
                    selection_reason=selection_reason,
                )
            )

        return records

    def _compact_project_context(self, project_context: str) -> str:
        if len(project_context) <= self.PROJECT_CONTEXT_MAX_CHARS:
            return project_context

        return (
            project_context[: self.PROJECT_CONTEXT_MAX_CHARS]
            + "\n\n[Project documentation context truncated by the workspace.]"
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

            for line_number, line in enumerate(record.lines, start=1):
                sections.append(f"L{line_number:04d} | {line}")

            if record.truncated:
                sections.append(
                    "[Evidence truncated by the workspace: "
                    f"showing {len(record.lines)} of {record.total_lines} lines.]"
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
                + (
                    "REQUIRED DECISION EVIDENCE"
                    if record.required_for_decision
                    else "SUPPORTING EVIDENCE"
                )
            )
            for record in records
        )

        prompt = (
            self._compact_project_context(project_context)
            + "\n\n"
            + "=" * 60
            + "\nINVESTIGATION SUMMARY\n"
            + "=" * 60
            + "\n"
            + str(investigation.get("summary", ""))
            + "\n\n"
            + "=" * 60
            + "\nDECISION EVIDENCE MANIFEST\n"
            + "=" * 60
            + "\n"
            + (manifest or "- None")
            + "\n\n"
            + "=" * 60
            + "\nLINE-NUMBERED SOURCE EVIDENCE\n"
            + "=" * 60
            + "\n"
            + self._numbered_evidence(records)
            + "\n\n"
            + "=" * 60
            + "\nENGINEERING TASK\n"
            + "=" * 60
            + "\n"
            + goal
        )

        prompt += r'''

Return exactly one JSON object. Do not use Markdown fences.

Schema:
{
  "analysis": {
    "evidence_summary": "string",
    "evidence_references": [
      {
        "evidence_id": "E1",
        "line_start": 1,
        "line_end": 5,
        "claim": "fact supported by those lines"
      }
    ],
    "root_cause": ["string"],
    "risks": ["string"],
    "tradeoffs": ["string"],
    "implementation_strategy": ["string"],
    "assumptions": ["string"],
    "unknowns": ["string"],
    "confidence": "LOW|MEDIUM|HIGH"
  },
  "plan": {
    "change_required": false,
    "verification_only": false,
    "decision_reason": "string",
    "summary": "string",
    "target_evidence_ids": [],
    "implementation_tasks": [],
    "verification_plan": [],
    "rollback_plan": [],
    "risks": [],
    "expected_outcome": "string",
    "estimated_impact": "LOW|MEDIUM|HIGH"
  }
}

Rules:
- Use only supplied project documentation and source evidence.
- Refer to source files only by evidence IDs such as E1 or E2.
- Cite valid line ranges from the line-numbered evidence.
- Do not reconstruct or invent paths.
- Unknown is acceptable; never invent project facts.
- If no defect or required change is established, set change_required to false.
- Set verification_only to true when the owner explicitly requires a build,
  verification, evaluation, learning, or a complete six-phase cycle even
  though no source edit appears necessary.
- A terminal no-action decision has no targets or execution steps.
- A verification-only decision may keep evidence-backed targets and
  verification steps but must not invent implementation edits.
- A change plan must use only supplied evidence IDs as targets.
- Every target evidence ID must also have a valid analysis citation.
- Cite every item marked REQUIRED DECISION EVIDENCE.
- Supporting evidence may be omitted when it is not needed for the decision.
- A change plan requires implementation, verification, and rollback steps.
- Keep the JSON concise.
'''

        if validation_feedback:
            prompt += (
                "\nThe previous response failed workspace validation. "
                "Correct only these issues:\n"
                + validation_feedback
            )

        return prompt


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

                if (
                    line_start < 1
                    or line_end < line_start
                    or line_start > len(record.lines)
                ):
                    continue

                line_end = min(line_end, len(record.lines))
                context_start = max(
                    1,
                    line_start - self.REPAIR_CONTEXT_LINES,
                )
                context_end = min(
                    len(record.lines),
                    line_end + self.REPAIR_CONTEXT_LINES,
                )
                ranges_by_id[evidence_id].append(
                    (context_start, context_end)
                )

        for evidence_id, record in allowed_by_id.items():
            if (
                record.required_for_decision
                and not ranges_by_id[evidence_id]
            ):
                fallback_end = min(
                    len(record.lines),
                    self.REPAIR_FALLBACK_LINES,
                )
                if fallback_end:
                    ranges_by_id[evidence_id].append(
                        (1, fallback_end)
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

            for line_start, line_end in merged_ranges:
                sections.append(f"[Lines {line_start}-{line_end}]")
                for line_number in range(line_start, line_end + 1):
                    sections.append(
                        f"L{line_number:04d} | "
                        f"{record.lines[line_number - 1]}"
                    )

        if sections:
            return "\n".join(sections)

        for record in records:
            fallback_end = min(
                len(record.lines),
                self.REPAIR_FALLBACK_LINES,
            )
            if not fallback_end:
                continue

            sections.append(
                "\n"
                + "=" * 60
                + f"\n{record.evidence_id} | {record.path}\n"
                + "=" * 60
            )
            for line_number in range(1, fallback_end + 1):
                sections.append(
                    f"L{line_number:04d} | "
                    f"{record.lines[line_number - 1]}"
                )

        return "\n".join(sections)


    def build_repair_prompt(
        self,
        goal: str,
        records: List[EvidenceRecord],
        previous_package: Dict[str, Any],
        validation_feedback: str,
    ) -> str:
        compact_evidence = self._build_repair_evidence(
            records,
            goal,
            previous_package,
        )
        allowed_ids = ", ".join(record.evidence_id for record in records)

        return (
            "Repair only the invalid fields in the previous engineering "
            "decision. Do not regenerate the full decision package.\n\n"
            "ENGINEERING TASK\n"
            + goal
            + "\n\nVALIDATION FAILURES\n"
            + validation_feedback
            + "\n\nALLOWED EVIDENCE IDS\n"
            + allowed_ids
            + "\n\nPREVIOUS JSON\n"
            + json.dumps(
                previous_package,
                ensure_ascii=False,
                separators=(",", ":"),
            )
            + "\n\nCOMPACT SOURCE EVIDENCE\n"
            + compact_evidence
            + """

Return exactly one JSON patch object using this schema:
{
  "analysis": {
    "evidence_references": [
      {
        "evidence_id": "E1",
        "line_start": 1,
        "line_end": 5,
        "claim": "fact supported by those lines"
      }
    ]
  },
  "plan": {
    "change_required": false,
    "verification_only": false,
    "decision_reason": "string",
    "summary": "string",
    "target_evidence_ids": [],
    "implementation_tasks": [],
    "verification_plan": [],
    "rollback_plan": [],
    "risks": [],
    "expected_outcome": "string",
    "estimated_impact": "LOW|MEDIUM|HIGH"
  }
}

Rules:
- Return only the patch object, not the complete previous package.
- Use only the allowed evidence IDs listed above.
- Correct the listed validation failures.
- Do not invent files, paths, evidence IDs, defects, or project facts.
- For a terminal no-action decision, change_required and verification_only
  must both be false and all target, implementation, verification, and
  rollback arrays must be empty.
- For verification-only work, change_required must be false,
  verification_only must be true, target IDs must be evidence-backed,
  implementation_tasks must be empty, and verification_plan must be non-empty.
- Preserve valid information by omitting unrelated fields from the patch.
- Keep the patch concise.
"""
        )

    @staticmethod
    def apply_decision_patch(
        previous_package: Dict[str, Any],
        patch: Dict[str, Any],
    ) -> Dict[str, Any]:
        merged = json.loads(json.dumps(previous_package))

        allowed_analysis_fields = {"evidence_references"}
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
            prompt = self.build_repair_prompt(
                goal,
                records,
                self._last_decision_package,
                validation_feedback,
            )
            max_tokens = self.MAX_REPAIR_OUTPUT_TOKENS
            print(
                "Using Patch Engine v0.1: requesting only invalid "
                "decision fields."
            )
        else:
            prompt = self.build_decision_prompt(
                project_context,
                investigation,
                goal,
                records,
                validation_feedback,
            )
            max_tokens = self.MAX_OUTPUT_TOKENS

        primary_model = self.model_router.resolve(
            "decision",
            prompt=goal,
        )
        candidates = self._decision_model_candidates(
            primary_model=primary_model,
            goal=goal,
        )

        protocol_failures: List[str] = []
        response_object: Optional[Dict[str, Any]] = None

        for protocol_attempt in range(
            1,
            self.MAX_JSON_PROTOCOL_ATTEMPTS + 1,
        ):
            previous_metadata = (
                self._structured_output_metadata(
                    self.client
                )
                if protocol_attempt > 1
                else {}
            )
            previous_done_reason = str(
                previous_metadata.get("done_reason") or ""
            ).strip().lower()

            if protocol_attempt == 1:
                selected_model = candidates[0]
                request_prompt = prompt
                request_tokens = max_tokens
                request_context = self.DECISION_CONTEXT_WINDOW
                print(
                    f"Selected decision model: "
                    f"{selected_model}"
                )
                print(
                    "Decision context window: "
                    f"{request_context} tokens"
                )
            else:
                # A length failure with prompt+output at the context boundary
                # is not a model-quality failure. Retry the same faster model
                # with a larger context instead of loading the 14B fallback.
                if previous_done_reason == "length":
                    selected_model = candidates[0]
                    retry_reason = "expanded context"
                else:
                    model_index = min(
                        1,
                        len(candidates) - 1,
                    )
                    selected_model = candidates[model_index]
                    retry_reason = "fallback model"

                request_prompt = (
                    self._json_protocol_retry_prompt(
                        prompt,
                        previous_error=(
                            protocol_failures[-1]
                            if protocol_failures
                            else "invalid JSON"
                        ),
                        previous_metadata=previous_metadata,
                    )
                )
                request_tokens = max(
                    max_tokens,
                    self.JSON_PROTOCOL_RETRY_TOKENS,
                )
                request_context = (
                    self.JSON_PROTOCOL_RETRY_CONTEXT_WINDOW
                )
                print(
                    "Retrying malformed decision JSON using "
                    f"{retry_reason}: {selected_model}"
                )
                print(
                    "Decision retry context window: "
                    f"{request_context} tokens"
                )

            response_text = self.client.structured_chat(
                [
                    {
                        "role": "user",
                        "content": request_prompt,
                    }
                ],
                max_tokens=request_tokens,
                temperature=0,
                response_format={"type": "json_object"},
                model=selected_model,
                context_window=request_context,
            )

            try:
                response_object = (
                    self._extract_json_object(
                        response_text
                    )
                )
                break
            except ValueError as error:
                metadata = (
                    self._structured_output_metadata(
                        self.client
                    )
                )
                log_path = (
                    self._write_json_protocol_failure(
                        model=selected_model,
                        attempt=protocol_attempt,
                        error=error,
                        raw_response=response_text,
                        metadata=metadata,
                    )
                )
                protocol_failures.append(
                    f"{error} Evidence: {log_path}"
                )

                done_reason = str(
                    metadata.get("done_reason") or "unknown"
                )
                prompt_tokens = metadata.get(
                    "prompt_eval_count"
                )
                output_tokens = metadata.get("eval_count")
                requested_ctx = metadata.get(
                    "requested_num_ctx"
                )
                print(
                    "⚠ Decision model returned malformed JSON "
                    f"(done_reason={done_reason}, "
                    f"prompt_tokens={prompt_tokens}, "
                    f"output_tokens={output_tokens}, "
                    f"num_ctx={requested_ctx})."
                )
                print(
                    f"Raw response evidence: {log_path}"
                )

                if (
                    protocol_attempt
                    < self.MAX_JSON_PROTOCOL_ATTEMPTS
                ):
                    unload = getattr(
                        self.client,
                        "unload_model",
                        None,
                    )
                    if callable(unload):
                        unload(selected_model)
                    continue

        if response_object is None:
            raise RuntimeError(
                "Decision JSON protocol failed after "
                f"{self.MAX_JSON_PROTOCOL_ATTEMPTS} attempts.\n"
                + "\n".join(
                    f"- {failure}"
                    for failure in protocol_failures
                )
            )

        if is_repair:
            package = self.apply_decision_patch(
                self._last_decision_package,
                response_object,
            )
        else:
            package = response_object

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
        package["decision_guard"] = {
            "action": "VERIFICATION_ONLY_LIFECYCLE_REQUIRED",
            "target_evidence_ids": targets,
        }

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

            if line_start > len(record.lines):
                errors.append(
                    f"Evidence reference {index} starts beyond available "
                    f"evidence for {evidence_id}: {line_start}."
                )
                continue

            # Small model overshoots are normalized deterministically instead
            # of spending another full inference on a one-line boundary error.
            if line_end > len(record.lines):
                line_end = len(record.lines)
                reference["line_end"] = line_end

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

            reference["evidence_id"] = record.evidence_id
            reference["file"] = record.path
            reference["verified_excerpt"] = "\n".join(
                record.lines[line_start - 1 : line_end]
            )
            referenced_ids.add(record.evidence_id.upper())

        required_records = [
            record
            for record in records
            if record.required_for_decision
        ]

        for record in required_records:
            if record.evidence_id.upper() not in referenced_ids:
                errors.append(
                    "Required decision evidence was not cited: "
                    f"{record.evidence_id} | {record.path}"
                )

        change_required = plan.get("change_required")
        if not isinstance(change_required, bool):
            errors.append("plan.change_required must be true or false.")
            change_required = True

        verification_only = bool(
            plan.get("verification_only", False)
        )

        if not change_required:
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
