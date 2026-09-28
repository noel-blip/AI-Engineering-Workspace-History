import json
import os
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from source_finder import read_file as read_source_file


@dataclass
class EvidenceRecord:
    evidence_id: str
    name: str
    path: str
    lines: List[str]
    total_lines: int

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
    PRIMARY_FILE_MAX_LINES = 1200
    SECONDARY_FILE_MAX_LINES = 400
    PROJECT_CONTEXT_MAX_CHARS = 14000
    MAX_OUTPUT_TOKENS = 1400

    def __init__(self, client):
        self.client = client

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
        files = list(investigation.get("files", []))
        goal_lower = goal.lower()

        explicitly_named = [
            file_info
            for file_info in files
            if str(file_info.get("name", "")).lower() in goal_lower
        ]

        selected = explicitly_named or files[: self.MAX_DECISION_FILES]
        selected = selected[: self.MAX_DECISION_FILES]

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

            records.append(
                EvidenceRecord(
                    evidence_id=f"E{index}",
                    name=str(file_info.get("name", os.path.basename(filepath))),
                    path=self._project_relative_path(project_path, filepath),
                    lines=all_lines[:line_limit],
                    total_lines=len(all_lines),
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
            f"- {record.evidence_id} | {record.path}"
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
- A no-change decision must have no targets or implementation tasks.
- A change plan must use only supplied evidence IDs as targets.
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

    def request_decision_package(
        self,
        project_context: str,
        investigation: Dict[str, Any],
        goal: str,
        records: List[EvidenceRecord],
        validation_feedback: str = "",
    ) -> Dict[str, Any]:
        prompt = self.build_decision_prompt(
            project_context,
            investigation,
            goal,
            records,
            validation_feedback,
        )

        response_text = self.client.stream_chat(
            [{"role": "user", "content": prompt}],
            print_output=False,
            max_tokens=self.MAX_OUTPUT_TOKENS,
            temperature=0,
        )

        return self._extract_json_object(response_text)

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

            if (
                line_start < 1
                or line_end < line_start
                or line_end > len(record.lines)
            ):
                errors.append(
                    f"Evidence reference {index} uses an invalid line range "
                    f"for {evidence_id}: {line_start}-{line_end}."
                )
                continue

            if line_end - line_start > 30:
                errors.append(
                    f"Evidence reference {index} is too broad; "
                    "cite no more than 31 lines."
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

        goal_lower = goal.lower()
        requested_records = [
            record
            for record in records
            if record.name.lower() in goal_lower
        ]

        for record in requested_records:
            if record.evidence_id.upper() not in referenced_ids:
                errors.append(
                    "The requested evidence file was not cited: "
                    f"{record.evidence_id} | {record.path}"
                )

        change_required = plan.get("change_required")
        if not isinstance(change_required, bool):
            errors.append("plan.change_required must be true or false.")
            change_required = True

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
            if canonical_targets:
                errors.append("No-change decisions must not contain target files.")

            plan["target_evidence_ids"] = []
            plan["implementation_tasks"] = []
            plan["verification_plan"] = []
            plan["rollback_plan"] = []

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
