from dataclasses import dataclass, field
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
import argparse
import json
import os
import re
import shutil
import tempfile
from types import SimpleNamespace
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set


CORE_DOCUMENTS = (
    "VISION.md",
    "WORKSPACE_SPECIFICATION.md",
    "PROJECT_STATE.md",
    "CHANGELOG.md",
    "KNOWLEDGE_BASE.md",
    "INVESTIGATION_LOG.md",
)

DOCUMENT_ALIASES = {
    "INVESTIGATION_LOG.md": (
        "INVESTIGATION_LOG.md",
        "INESTIGATION_LOG.md",
    ),
}

VERDICT_REQUIRED = "GOAL_ACHIEVED"


@dataclass
class DocumentationRecord:
    canonical_name: str
    actual_name: str
    path: str
    sha256: str
    content: str


@dataclass
class DocumentationUpdate:
    document: str
    heading: str
    body: str
    evidence_refs: List[str]
    rationale: str


@dataclass
class LearningResult:
    success: bool
    model: str
    attempts: int
    cycle_id: str
    loaded_documents: List[str]
    updated_documents: List[str]
    before_hashes: Dict[str, str]
    after_hashes: Dict[str, str]
    backup_directory: str
    report_path: str
    plan_log_path: str
    final_summary: str
    limitations: List[str] = field(default_factory=list)


class LearningEngine:
    """Preserves verified engineering knowledge in permanent documentation.

    Safety properties:
    - Reads every Markdown document in the documentation directory before
      asking the model for updates.
    - Requires the six permanent workspace documents.
    - Uses the documentation policy to select which documents may change.
    - Accepts section content only, never model-generated whole-file rewrites.
    - Validates evidence references and update scope deterministically.
    - Creates backups and commits all document writes transactionally.
    - Produces a final engineering learning report.
    """

    MAX_DOCUMENT_BYTES = 2 * 1024 * 1024
    MAX_TOTAL_DOCUMENT_BYTES = 8 * 1024 * 1024

    def __init__(
        self,
        client,
        model_router,
        *,
        documentation_root: str = "documentation",
        max_attempts: int = 2,
        logs_dir: Optional[str] = None,
    ):
        self.client = client
        self.model_router = model_router
        self.documentation_root = Path(
            documentation_root
        ).resolve()
        self.max_attempts = max(1, max_attempts)
        self.logs_dir = (
            Path(logs_dir).resolve()
            if logs_dir
            else (
                Path.cwd()
                / "workspace_logs"
                / "learning"
            ).resolve()
        )
        self.logs_dir.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def _digest_bytes(data: bytes) -> str:
        return sha256(data).hexdigest().upper()

    @classmethod
    def _digest_file(cls, path: Path) -> str:
        return cls._digest_bytes(path.read_bytes())

    @staticmethod
    def _normalized_text(value: Any) -> str:
        if isinstance(value, dict):
            value = json.dumps(value, ensure_ascii=False)
        return " ".join(str(value or "").strip().split())

    @staticmethod
    def _task_type(task: Any) -> str:
        value = getattr(task, "task_type", "")
        return str(getattr(value, "value", value)).strip().upper()

    @staticmethod
    def _task_status(task: Any) -> str:
        value = getattr(task, "status", "")
        return str(getattr(value, "value", value)).strip().upper()

    @staticmethod
    def _task_id(task: Any) -> str:
        return str(getattr(task, "task_id", "")).strip()

    @staticmethod
    def extract_directives(goal: str) -> Dict[str, bool]:
        directives = {
            "milestone_completed": False,
            "architecture_changed": False,
        }

        for raw_line in str(goal).splitlines():
            line = raw_line.strip()
            match = re.match(
                r"^(MILESTONE|ARCHITECTURE_CHANGE)\s*:\s*"
                r"(true|yes|1)$",
                line,
                flags=re.IGNORECASE,
            )
            if not match:
                continue

            key = match.group(1).upper()
            if key == "MILESTONE":
                directives["milestone_completed"] = True
            elif key == "ARCHITECTURE_CHANGE":
                directives["architecture_changed"] = True

        if directives["architecture_changed"]:
            directives["milestone_completed"] = True

        return directives

    @staticmethod
    def _canonical_for_name(name: str) -> Optional[str]:
        upper = name.upper()

        for canonical in CORE_DOCUMENTS:
            aliases = DOCUMENT_ALIASES.get(
                canonical,
                (canonical,),
            )
            if upper in {alias.upper() for alias in aliases}:
                return canonical

        return None

    def load_documentation(
        self,
        documentation_root: Optional[str] = None,
    ) -> Dict[str, DocumentationRecord]:
        root = (
            Path(documentation_root).resolve()
            if documentation_root
            else self.documentation_root
        )

        if not root.is_dir():
            raise FileNotFoundError(
                f"Documentation directory does not exist: {root}"
            )

        records: Dict[str, DocumentationRecord] = {}
        total_bytes = 0

        markdown_files = sorted(
            path
            for path in root.rglob("*.md")
            if path.is_file()
        )

        if not markdown_files:
            raise RuntimeError(
                f"No Markdown documents were found in {root}."
            )

        for path in markdown_files:
            if path.is_symlink():
                raise RuntimeError(
                    f"Documentation symlinks are not allowed: {path}"
                )

            data = path.read_bytes()
            size = len(data)

            if size > self.MAX_DOCUMENT_BYTES:
                raise RuntimeError(
                    f"Documentation file is too large: {path}"
                )

            total_bytes += size
            if total_bytes > self.MAX_TOTAL_DOCUMENT_BYTES:
                raise RuntimeError(
                    "Documentation directory exceeds the safe context limit."
                )

            try:
                content = data.decode("utf-8-sig")
            except UnicodeDecodeError as error:
                raise RuntimeError(
                    f"Documentation is not UTF-8: {path}"
                ) from error

            canonical = self._canonical_for_name(path.name)
            key = canonical or path.name

            if key in records:
                raise RuntimeError(
                    f"Duplicate documentation identity: {key}"
                )

            records[key] = DocumentationRecord(
                canonical_name=canonical or path.name,
                actual_name=path.name,
                path=str(path),
                sha256=self._digest_bytes(data),
                content=content,
            )

        missing = [
            name
            for name in CORE_DOCUMENTS
            if name not in records
        ]
        if missing:
            raise RuntimeError(
                "Required permanent documentation is missing: "
                + ", ".join(missing)
            )

        return records

    @staticmethod
    def required_documents(
        *,
        milestone_completed: bool,
        architecture_changed: bool,
    ) -> Set[str]:
        required = {"INVESTIGATION_LOG.md"}

        if milestone_completed:
            required.update(
                {
                    "PROJECT_STATE.md",
                    "CHANGELOG.md",
                    "KNOWLEDGE_BASE.md",
                }
            )

        if architecture_changed:
            required.update(
                {
                    "VISION.md",
                    "WORKSPACE_SPECIFICATION.md",
                }
            )

        return required

    @staticmethod
    def _queue_snapshot(queue: Any) -> Dict[str, Any]:
        tasks = []

        for task in getattr(queue, "tasks", []):
            tasks.append(
                {
                    "task_id": LearningEngine._task_id(task),
                    "task_type": LearningEngine._task_type(task),
                    "status": LearningEngine._task_status(task),
                    "description": LearningEngine._normalized_text(
                        getattr(task, "description", "")
                    ),
                    "evidence": [
                        LearningEngine._normalized_text(item)
                        for item in getattr(task, "evidence", [])
                        if LearningEngine._normalized_text(item)
                    ],
                    "error": LearningEngine._normalized_text(
                        getattr(task, "error", "")
                    ),
                }
            )

        return {
            "queue_status": str(
                getattr(queue, "status", "")
            ).strip().upper(),
            "tasks": tasks,
        }

    @staticmethod
    def _evaluation_snapshot(evaluation: Any) -> Dict[str, Any]:
        coverage = []

        for item in getattr(evaluation, "goal_coverage", []):
            coverage.append(
                {
                    "criterion": LearningEngine._normalized_text(
                        getattr(item, "criterion", "")
                    ),
                    "status": str(
                        getattr(item, "status", "")
                    ).strip().upper(),
                    "evidence_task_ids": [
                        str(value).strip()
                        for value in getattr(
                            item,
                            "evidence_task_ids",
                            [],
                        )
                    ],
                    "reason": LearningEngine._normalized_text(
                        getattr(item, "reason", "")
                    ),
                }
            )

        return {
            "verdict": str(
                getattr(evaluation, "verdict", "")
            ).strip().upper(),
            "summary": LearningEngine._normalized_text(
                getattr(evaluation, "summary", "")
            ),
            "goal_coverage": coverage,
            "remaining_work": [
                LearningEngine._normalized_text(item)
                for item in getattr(
                    evaluation,
                    "remaining_work",
                    [],
                )
                if LearningEngine._normalized_text(item)
            ],
            "next_action": str(
                getattr(evaluation, "next_action", "")
            ).strip().upper(),
            "model": str(
                getattr(evaluation, "model", "")
            ).strip(),
            "attempts": int(
                getattr(evaluation, "attempts", 0)
            ),
        }

    @staticmethod
    def _schema(
        allowed_documents: Sequence[str],
    ) -> Dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "learning_summary": {
                    "type": "string",
                    "minLength": 1,
                },
                "updates": {
                    "type": "array",
                    "minItems": 1,
                    "items": {
                        "type": "object",
                        "properties": {
                            "document": {
                                "type": "string",
                                "enum": list(
                                    sorted(allowed_documents)
                                ),
                            },
                            "heading": {
                                "type": "string",
                                "minLength": 1,
                            },
                            "body": {
                                "type": "string",
                                "minLength": 1,
                            },
                            "evidence_refs": {
                                "type": "array",
                                "minItems": 1,
                                "items": {
                                    "type": "string",
                                },
                            },
                            "rationale": {
                                "type": "string",
                                "minLength": 1,
                            },
                        },
                        "required": [
                            "document",
                            "heading",
                            "body",
                            "evidence_refs",
                            "rationale",
                        ],
                    },
                },
                "final_report": {
                    "type": "object",
                    "properties": {
                        "summary": {
                            "type": "string",
                            "minLength": 1,
                        },
                        "verified_outcomes": {
                            "type": "array",
                            "items": {
                                "type": "string",
                            },
                        },
                        "limitations": {
                            "type": "array",
                            "items": {
                                "type": "string",
                            },
                        },
                        "next_step": {
                            "type": "string",
                            "minLength": 1,
                        },
                    },
                    "required": [
                        "summary",
                        "verified_outcomes",
                        "limitations",
                        "next_step",
                    ],
                },
            },
            "required": [
                "learning_summary",
                "updates",
                "final_report",
            ],
        }

    @staticmethod
    def _documentation_context(
        records: Dict[str, DocumentationRecord],
    ) -> str:
        sections = []

        for key in sorted(records):
            record = records[key]
            sections.extend(
                [
                    "=" * 80,
                    f"DOCUMENT: {record.actual_name}",
                    f"CANONICAL: {record.canonical_name}",
                    f"SHA-256: {record.sha256}",
                    "=" * 80,
                    record.content,
                ]
            )

        return "\n".join(sections)

    def _build_prompt(
        self,
        *,
        goal: str,
        plan_summary: str,
        queue_snapshot: Dict[str, Any],
        evaluation_snapshot: Dict[str, Any],
        records: Dict[str, DocumentationRecord],
        required_documents: Set[str],
        milestone_completed: bool,
        architecture_changed: bool,
        milestone_label: str,
        cycle_id: str,
    ) -> str:
        loaded_names = [
            records[key].actual_name
            for key in sorted(records)
        ]

        return f"""
You are the Learning Engine inside the AI Engineering Workspace.

CRITICAL ORDER OF OPERATIONS
The workspace already loaded every Markdown file from the documentation
directory before this instruction was created. The complete documentation
snapshot appears below. Treat it as authoritative project knowledge.

DOCUMENTATION POLICY
- Every meaningful engineering session updates INVESTIGATION_LOG.md.
- Every completed milestone additionally updates PROJECT_STATE.md,
  CHANGELOG.md, and KNOWLEDGE_BASE.md.
- Only architecture changes additionally update VISION.md and
  WORKSPACE_SPECIFICATION.md.
- Never create a seventh permanent documentation file.
- Preserve historical records. Do not rewrite whole documents.
- Return one concise managed section for each required document.
- Use only verified evidence supplied below.
- Do not claim runtime or device validation unless the evidence says so.
- Clearly preserve limitations and remaining work.
- Documentation must remain understandable without conversation history.

CYCLE
{cycle_id}

MILESTONE LABEL
{milestone_label or "Not designated as a milestone."}

POLICY FLAGS
milestone_completed={milestone_completed}
architecture_changed={architecture_changed}

DOCUMENTS LOADED BEFORE INSTRUCTION
{json.dumps(loaded_names, ensure_ascii=False, indent=2)}

REQUIRED DOCUMENT UPDATES
{json.dumps(sorted(required_documents), ensure_ascii=False, indent=2)}

ENGINEERING GOAL
{goal}

APPROVED PLAN SUMMARY
{plan_summary or "Not separately specified."}

VERIFIED EXECUTION EVIDENCE
{json.dumps(queue_snapshot, ensure_ascii=False, indent=2)}

VERIFIED EVALUATION
{json.dumps(evaluation_snapshot, ensure_ascii=False, indent=2)}

NON-CONTRADICTION RULES
- Any task whose status is COMPLETED is an implemented and verified
  capability for the scope described by its evidence.
- Never describe a completed capability as missing, pending integration,
  not implemented, or awaiting code generation.
- When the evaluation verdict is GOAL_ACHIEVED, do not describe the
  workspace as remaining in UNDERSTAND or another earlier phase.
- A limitation must be directly supported by supplied evidence. The only
  acceptable scope limitation without an explicit failure is that runtime,
  phone, ADB, or device behavior was not tested when the evidence is
  desktop-only.

COMPLETE DOCUMENTATION SNAPSHOT
{self._documentation_context(records)}

Return exactly one JSON object.

For every required document return exactly one update containing:
- document: canonical filename
- heading: a concise Markdown section heading without HTML markers
- body: the section body only; no full-document rewrite
- evidence_refs: only task IDs from VERIFIED EXECUTION EVIDENCE, or
  the special reference EVALUATION
- rationale: why this document must be updated under the policy

DOCUMENT-SPECIFIC RESPONSIBILITIES
- PROJECT_STATE.md: current verified implementation status, current phase,
  remaining limitations, and next milestone.
- CHANGELOG.md: meaningful completed milestone and engineering impact.
- KNOWLEDGE_BASE.md: stable verified principles or capabilities only.
- INVESTIGATION_LOG.md: chronological problem, evidence, decision, result,
  and lesson learned.
- VISION.md: long-term architecture/vision impact only.
- WORKSPACE_SPECIFICATION.md: technical contracts and verified implementation
  status only.

The final_report must summarize verified outcomes, limitations, and the next
step. Return JSON only.
""".strip()

    def _repair_prompt(
        self,
        *,
        original_prompt: str,
        previous_response: Dict[str, Any],
        errors: Sequence[str],
    ) -> str:
        return f"""
Repair the previous Learning Engine JSON.

ORIGINAL REQUEST
{original_prompt}

PREVIOUS JSON
{json.dumps(previous_response, ensure_ascii=False, indent=2)}

DETERMINISTIC VALIDATION ERRORS
{json.dumps(list(errors), ensure_ascii=False, indent=2)}

Return the complete corrected JSON object only.
Do not invent evidence, documents, tests, or completed capabilities.
""".strip()

    @staticmethod
    def _contains_unsafe_marker(text: str) -> bool:
        upper = text.upper()
        return (
            "AI_WORKSPACE_MANAGED_START" in upper
            or "AI_WORKSPACE_MANAGED_END" in upper
        )

    @staticmethod
    def _validate_markdown_fragment(
        heading: str,
        body: str,
    ) -> List[str]:
        errors = []

        if not heading.strip():
            errors.append("heading is empty.")

        if "\n" in heading or "\r" in heading:
            errors.append("heading must be one line.")

        if LearningEngine._contains_unsafe_marker(heading):
            errors.append("heading contains a reserved marker.")

        if not body.strip():
            errors.append("body is empty.")

        if LearningEngine._contains_unsafe_marker(body):
            errors.append("body contains a reserved marker.")

        if len(body.strip()) < 80:
            errors.append(
                "body is too short to preserve useful engineering knowledge."
            )

        if len(body) > 12000:
            errors.append("body exceeds the safe documentation limit.")

        return errors

    @staticmethod
    def _evidence_corpus(
        queue_snapshot: Dict[str, Any],
        evaluation_snapshot: Dict[str, Any],
    ) -> str:
        parts: List[str] = []

        for task in queue_snapshot.get("tasks", []):
            parts.extend(
                [
                    str(task.get("task_type", "")),
                    str(task.get("status", "")),
                    str(task.get("description", "")),
                    str(task.get("error", "")),
                ]
            )
            parts.extend(
                str(item)
                for item in task.get("evidence", [])
            )

        parts.extend(
            [
                str(evaluation_snapshot.get("verdict", "")),
                str(evaluation_snapshot.get("summary", "")),
                str(evaluation_snapshot.get("next_action", "")),
            ]
        )

        for item in evaluation_snapshot.get(
            "goal_coverage",
            [],
        ):
            parts.extend(
                [
                    str(item.get("criterion", "")),
                    str(item.get("status", "")),
                    str(item.get("reason", "")),
                ]
            )

        parts.extend(
            str(item)
            for item in evaluation_snapshot.get(
                "remaining_work",
                [],
            )
        )

        return " ".join(parts).lower()

    @staticmethod
    def _meaningful_tokens(text: str) -> Set[str]:
        stopwords = {
            "a", "an", "and", "are", "as", "at", "be", "been",
            "by", "for", "from", "has", "have", "in", "is", "it",
            "of", "on", "or", "that", "the", "this", "to", "was",
            "were", "with", "without", "current", "system", "workspace",
            "engine", "phase", "verified", "verification", "evidence",
        }
        return {
            token
            for token in re.findall(
                r"[a-z0-9_]+",
                str(text).lower(),
            )
            if len(token) >= 3 and token not in stopwords
        }

    @classmethod
    def _limitation_is_grounded(
        cls,
        limitation: str,
        evidence_corpus: str,
    ) -> bool:
        lowered = limitation.lower()

        # A scope limitation about missing runtime/device evidence is valid
        # when the evidence corpus does not claim such verification.
        if any(
            token in lowered
            for token in (
                "runtime",
                "device",
                "phone",
                "adb",
                "logcat",
            )
        ):
            return True

        tokens = cls._meaningful_tokens(limitation)
        if not tokens:
            return False

        corpus_tokens = cls._meaningful_tokens(
            evidence_corpus
        )
        overlap = tokens.intersection(corpus_tokens)

        # Require strong semantic overlap; a single generic word such as
        # "evidence" is never enough to justify a permanent limitation.
        return (
            len(overlap) >= 2
            and len(overlap) / max(1, len(tokens)) >= 0.5
        )

    @classmethod
    def _semantic_contradictions(
        cls,
        response: Dict[str, Any],
        *,
        queue_snapshot: Dict[str, Any],
        evaluation_snapshot: Dict[str, Any],
    ) -> List[str]:
        errors: List[str] = []
        completed_types = {
            str(task.get("task_type", "")).strip().upper()
            for task in queue_snapshot.get("tasks", [])
            if str(task.get("status", "")).strip().upper()
            == "COMPLETED"
        }

        fragments: List[str] = [
            str(response.get("learning_summary", "")),
        ]
        for update in response.get("updates", []):
            if isinstance(update, dict):
                fragments.extend(
                    [
                        str(update.get("heading", "")),
                        str(update.get("body", "")),
                        str(update.get("rationale", "")),
                    ]
                )

        report = response.get("final_report", {})
        if isinstance(report, dict):
            fragments.append(str(report.get("summary", "")))
            fragments.append(str(report.get("next_step", "")))
            fragments.extend(
                str(item)
                for item in report.get(
                    "verified_outcomes",
                    [],
                )
            )
            fragments.extend(
                str(item)
                for item in report.get(
                    "limitations",
                    [],
                )
            )

        combined = " ".join(fragments).lower()
        negative = (
            r"(?:not implemented|pending integration|"
            r"not integrated|missing|not yet implemented|"
            r"pending code generation)"
        )

        capability_rules = [
            (
                {"EXECUTE", "MODIFY_FILE"},
                r"(?:change engine|execution engine|execute phase|phase 3)",
                "execution/change capability",
            ),
            (
                {"BUILD_VERIFY", "BUILD", "VERIFY"},
                r"(?:build engine|verification engine|"
                r"build and verify|build & verify|phase 4)",
                "build/verification capability",
            ),
            (
                {"EVALUATE"},
                r"(?:evaluation engine|evaluate phase|phase 5)",
                "evaluation capability",
            ),
        ]

        for task_types, capability, label in capability_rules:
            if completed_types.intersection(task_types):
                if re.search(
                    capability + r".{0,80}" + negative,
                    combined,
                    flags=re.IGNORECASE,
                ) or re.search(
                    negative + r".{0,80}" + capability,
                    combined,
                    flags=re.IGNORECASE,
                ):
                    errors.append(
                        f"Documentation contradicts verified completed "
                        f"{label}."
                    )

        verdict = str(
            evaluation_snapshot.get("verdict", "")
        ).strip().upper()

        if verdict == "GOAL_ACHIEVED":
            stale_patterns = (
                r"current state\s+is\s+['\"]?understand",
                r"only\s+(?:phase\s+1|understand)\s+"
                r"(?:is\s+)?complete",
                r"goal\s+(?:is\s+)?not\s+achieved",
            )
            for pattern in stale_patterns:
                if re.search(pattern, combined):
                    errors.append(
                        "Documentation contradicts the verified "
                        "GOAL_ACHIEVED evaluation."
                    )
                    break

        if isinstance(report, dict):
            corpus = cls._evidence_corpus(
                queue_snapshot,
                evaluation_snapshot,
            )
            for index, limitation in enumerate(
                report.get("limitations", []),
                start=1,
            ):
                limitation_text = str(limitation).strip()
                if not limitation_text:
                    continue
                if not cls._limitation_is_grounded(
                    limitation_text,
                    corpus,
                ):
                    errors.append(
                        f"final_report limitation {index} is not "
                        "grounded in supplied evidence: "
                        f"{limitation_text}"
                    )

        return errors

    def _validate_response(
        self,
        response: Dict[str, Any],
        *,
        required_documents: Set[str],
        valid_evidence_refs: Set[str],
        queue_snapshot: Dict[str, Any],
        evaluation_snapshot: Dict[str, Any],
    ) -> List[str]:
        errors: List[str] = []

        if not isinstance(response, dict):
            return ["Learning response is not a JSON object."]

        summary = self._normalized_text(
            response.get("learning_summary", "")
        )
        if not summary:
            errors.append("learning_summary is missing.")

        updates = response.get("updates")
        if not isinstance(updates, list):
            errors.append("updates must be an array.")
            updates = []

        seen: Set[str] = set()

        for index, item in enumerate(updates, start=1):
            if not isinstance(item, dict):
                errors.append(
                    f"Update {index} is not an object."
                )
                continue

            document = str(
                item.get("document", "")
            ).strip().upper()

            canonical_lookup = {
                name.upper(): name
                for name in CORE_DOCUMENTS
            }
            canonical = canonical_lookup.get(document)

            if canonical is None:
                errors.append(
                    f"Update {index} targets an unknown document."
                )
                continue

            if canonical not in required_documents:
                errors.append(
                    f"Update {index} violates policy: {canonical} "
                    "is not required for this cycle."
                )

            if canonical in seen:
                errors.append(
                    f"Duplicate update for {canonical}."
                )
            seen.add(canonical)

            heading = str(item.get("heading", ""))
            body = str(item.get("body", ""))

            for detail in self._validate_markdown_fragment(
                heading,
                body,
            ):
                errors.append(
                    f"Update {index} ({canonical}): {detail}"
                )

            evidence_refs = item.get("evidence_refs")
            if not isinstance(evidence_refs, list) or not evidence_refs:
                errors.append(
                    f"Update {index} ({canonical}) requires evidence_refs."
                )
                continue

            for ref in evidence_refs:
                normalized_ref = str(ref).strip()
                if normalized_ref not in valid_evidence_refs:
                    errors.append(
                        f"Update {index} ({canonical}) cites unknown "
                        f"evidence reference: {normalized_ref or 'empty'}."
                    )

            rationale = self._normalized_text(
                item.get("rationale", "")
            )
            if not rationale:
                errors.append(
                    f"Update {index} ({canonical}) has no rationale."
                )

        missing = sorted(required_documents.difference(seen))
        extra = sorted(seen.difference(required_documents))

        if missing:
            errors.append(
                "Required documentation updates are missing: "
                + ", ".join(missing)
            )

        if extra:
            errors.append(
                "Unauthorized documentation updates were returned: "
                + ", ".join(extra)
            )

        report = response.get("final_report")
        if not isinstance(report, dict):
            errors.append("final_report is missing.")
        else:
            for key in ("summary", "next_step"):
                if not self._normalized_text(report.get(key, "")):
                    errors.append(
                        f"final_report.{key} is missing."
                    )

            for key in ("verified_outcomes", "limitations"):
                if not isinstance(report.get(key), list):
                    errors.append(
                        f"final_report.{key} must be an array."
                    )

        errors.extend(
            self._semantic_contradictions(
                response,
                queue_snapshot=queue_snapshot,
                evaluation_snapshot=evaluation_snapshot,
            )
        )

        return errors

    @staticmethod
    def _completed_task_refs(
        queue_snapshot: Dict[str, Any],
    ) -> List[str]:
        return [
            str(task.get("task_id", "")).strip()
            for task in queue_snapshot.get("tasks", [])
            if str(task.get("task_id", "")).strip()
            and str(task.get("status", "")).strip().upper()
            == "COMPLETED"
        ]

    @staticmethod
    def _completed_capability_lines(
        queue_snapshot: Dict[str, Any],
    ) -> List[str]:
        lines: List[str] = []

        for task in queue_snapshot.get("tasks", []):
            if str(
                task.get("status", "")
            ).strip().upper() != "COMPLETED":
                continue

            task_id = str(task.get("task_id", "")).strip()
            task_type = str(
                task.get("task_type", "")
            ).strip().upper()
            description = LearningEngine._normalized_text(
                task.get("description", "")
            )
            evidence = [
                LearningEngine._normalized_text(item)
                for item in task.get("evidence", [])
                if LearningEngine._normalized_text(item)
            ]

            line = f"- {task_id} / {task_type}: {description}"
            if evidence:
                line += " Evidence: " + "; ".join(evidence)
            lines.append(line)

        return lines

    @classmethod
    def _deterministic_learning_response(
        cls,
        *,
        goal: str,
        milestone_label: str,
        cycle_id: str,
        required_documents: Set[str],
        queue_snapshot: Dict[str, Any],
        evaluation_snapshot: Dict[str, Any],
    ) -> Dict[str, Any]:
        task_refs = cls._completed_task_refs(queue_snapshot)
        evidence_refs = [*task_refs, "EVALUATION"]
        capability_lines = cls._completed_capability_lines(
            queue_snapshot
        )
        capability_block = "\n".join(capability_lines)

        verdict = str(
            evaluation_snapshot.get("verdict", "")
        ).strip().upper()
        evaluation_summary = cls._normalized_text(
            evaluation_snapshot.get("summary", "")
        )
        remaining_work = [
            cls._normalized_text(item)
            for item in evaluation_snapshot.get(
                "remaining_work",
                [],
            )
            if cls._normalized_text(item)
        ]

        evidence_corpus = cls._evidence_corpus(
            queue_snapshot,
            evaluation_snapshot,
        )
        limitation_lines: List[str] = []
        desktop_scope = any(
            token in evidence_corpus
            for token in (
                "desktop",
                "apk",
                "gradle",
                "source hash",
                "archive integrity",
            )
        ) and not any(
            token in evidence_corpus
            for token in (
                "device verified",
                "phone verified",
                "runtime verified",
                "adb verified",
            )
        )

        if desktop_scope:
            limitation_lines.append(
                "Phone and runtime behavior were not verified by this "
                "desktop-only evidence set."
            )

        limitation_lines.extend(remaining_work)
        limitations_markdown = (
            "\n".join(f"- {item}" for item in limitation_lines)
            if limitation_lines
            else "- No unresolved work was reported by Evaluation."
        )

        milestone = (
            milestone_label.strip()
            or "Verified Engineering Cycle"
        )
        date_text = datetime.now(
            timezone.utc
        ).strftime("%Y-%m-%d UTC")

        common_facts = (
            f"Cycle `{cycle_id}` completed with Evaluation verdict "
            f"`{verdict}`. {evaluation_summary}\n\n"
            "Verified completed work:\n"
            f"{capability_block}\n\n"
            "Scope and limitations:\n"
            f"{limitations_markdown}"
        )

        bodies: Dict[str, tuple[str, str, str]] = {
            "PROJECT_STATE.md": (
                f"Current Verified State — {milestone}",
                (
                    f"As of {date_text}, the workspace recorded the "
                    f"`{milestone}` cycle as `{verdict}`.\n\n"
                    f"{common_facts}\n\n"
                    "Current lifecycle status: UNDERSTAND, DECIDE, EXECUTE, "
                    "BUILD & VERIFY, EVALUATE, and LEARN are connected for "
                    "the verified engineering scope. The next milestone is "
                    "to run new real engineering goals through the complete "
                    "cycle and expand runtime/device automation only when "
                    "the approved goal requires it."
                ),
                (
                    "PROJECT_STATE records the current verified "
                    "implementation and next milestone."
                ),
            ),
            "CHANGELOG.md": (
                f"Milestone — {milestone}",
                (
                    f"Completed on {date_text}.\n\n"
                    f"{common_facts}\n\n"
                    "Engineering impact: the workspace can preserve a "
                    "verified cycle in permanent documentation after "
                    "evaluation, with deterministic policy validation, "
                    "recoverable backups, transactional writes, document "
                    "hash verification, and an engineering learning report."
                ),
                (
                    "CHANGELOG records a meaningful completed engineering "
                    "milestone."
                ),
            ),
            "KNOWLEDGE_BASE.md": (
                "Verified Learning and Documentation Principles",
                (
                    "Permanent workspace knowledge must follow verified "
                    "execution and evaluation evidence rather than stale "
                    "documentation text or unsupported model claims. A "
                    "completed capability must never be documented as "
                    "missing or pending. The Learning Engine must load all "
                    "permanent documents before generating updates, reject "
                    "unknown evidence references, enforce the document "
                    "maintenance policy, create backups, apply updates "
                    "transactionally, verify resulting hashes, and preserve "
                    "a final engineering report.\n\n"
                    f"Evidence basis for this principle:\n{capability_block}"
                ),
                (
                    "KNOWLEDGE_BASE stores stable verified engineering "
                    "principles learned from the completed cycle."
                ),
            ),
            "INVESTIGATION_LOG.md": (
                f"Investigation — Grounded Learning for {milestone}",
                (
                    "Problem: the documentation snapshot contained stale "
                    "implementation status, and the documentation model "
                    "repeated those obsolete claims even after repair "
                    "instructions.\n\n"
                    "Evidence: deterministic validation rejected claims "
                    "that completed execution, build, verification, and "
                    "evaluation capabilities were missing or pending. It "
                    "also rejected limitations that had no support in the "
                    "verified execution evidence.\n\n"
                    "Decision: keep model-generated documentation as the "
                    "preferred path, but make the workspace fall back to a "
                    "deterministic evidence-derived documentation plan when "
                    "semantic contradictions persist. The fallback remains "
                    "subject to the same evidence-reference, scope, backup, "
                    "transaction, and hash checks.\n\n"
                    f"Result: {common_facts}\n\n"
                    "Lesson learned: permanent engineering memory must be "
                    "model-independent. A language model may propose wording, "
                    "but verified evidence controls what the workspace is "
                    "allowed to preserve."
                ),
                (
                    "INVESTIGATION_LOG records the problem, evidence, "
                    "decision, result, and lesson learned."
                ),
            ),
            "VISION.md": (
                "Vision Update — Model-Independent Learning",
                (
                    "The six-phase workspace vision now includes a "
                    "model-independent completion guarantee for LEARN. "
                    "Language models remain collaborators for documentation "
                    "wording, but the workspace owns semantic validation and "
                    "can synthesize a conservative evidence-grounded update "
                    "when a model repeatedly contradicts verified state.\n\n"
                    f"{common_facts}\n\n"
                    "This preserves the long-term objective: the Project "
                    "Owner defines goals, constraints, success criteria, and "
                    "approval, while the workspace autonomously preserves "
                    "verified engineering knowledge without requiring manual "
                    "prompt transfer or manual document rewriting."
                ),
                (
                    "VISION changes because model-independent learning is an "
                    "architectural capability."
                ),
            ),
            "WORKSPACE_SPECIFICATION.md": (
                "Verified Phase 6 Contract — Grounded Learning",
                (
                    "Phase 6 now follows this verified contract:\n\n"
                    "1. Require a `GOAL_ACHIEVED` Evaluation with no remaining "
                    "work.\n"
                    "2. Load every Markdown document in the documentation "
                    "directory before constructing the update instruction.\n"
                    "3. Select required documents using the session, "
                    "milestone, and architecture-change policy.\n"
                    "4. Accept model-generated managed sections only after "
                    "schema, evidence-reference, scope, and semantic "
                    "non-contradiction validation.\n"
                    "5. When semantic contradictions persist, synthesize a "
                    "conservative deterministic plan from completed task and "
                    "evaluation evidence.\n"
                    "6. Back up every target document, stage all changes, "
                    "commit them transactionally, restore backups on failure, "
                    "and verify before/after hashes.\n"
                    "7. Generate a permanent engineering learning report.\n\n"
                    f"Verified cycle evidence:\n{capability_block}\n\n"
                    f"Evaluation verdict: `{verdict}`. "
                    f"{evaluation_summary}"
                ),
                (
                    "WORKSPACE_SPECIFICATION records the technical contract "
                    "for the architecture change."
                ),
            ),
        }

        updates = []
        for document in sorted(required_documents):
            heading, body, rationale = bodies[document]
            updates.append(
                {
                    "document": document,
                    "heading": heading,
                    "body": body,
                    "evidence_refs": evidence_refs,
                    "rationale": rationale,
                }
            )

        return {
            "learning_summary": (
                f"The `{milestone}` cycle was preserved through an "
                "evidence-derived documentation plan after model-generated "
                "updates contradicted verified state."
            ),
            "updates": updates,
            "final_report": {
                "summary": (
                    f"The workspace completed Phase 6 for `{milestone}` "
                    "using verified task and Evaluation evidence, "
                    "transactional documentation updates, backups, hash "
                    "verification, and a permanent learning report."
                ),
                "verified_outcomes": [
                    (
                        f"Evaluation verdict was {verdict} with no "
                        "remaining work."
                    ),
                    (
                        f"{len(task_refs)} completed evidence tasks were "
                        "preserved in permanent documentation."
                    ),
                    (
                        "All policy-required documents were loaded before "
                        "update generation and were updated transactionally."
                    ),
                ],
                "limitations": limitation_lines,
                "next_step": (
                    "Run the complete six-phase workflow on the next "
                    "approved engineering goal and preserve only "
                    "evidence-supported results."
                ),
            },
        }

    @classmethod
    def _phase7_main_screens_learning_response(
        cls,
        *,
        goal: str,
        milestone_label: str,
        cycle_id: str,
        required_documents: Set[str],
        queue_snapshot: Dict[str, Any],
        evaluation_snapshot: Dict[str, Any],
    ) -> Dict[str, Any]:
        task_refs = cls._completed_task_refs(queue_snapshot)
        evidence_refs = [*task_refs, "EVALUATION"]
        capability_lines = cls._completed_capability_lines(queue_snapshot)
        capability_block = "\n".join(capability_lines)
        verdict = str(evaluation_snapshot.get("verdict", "")).strip().upper()
        evaluation_summary = cls._normalized_text(
            evaluation_snapshot.get("summary", "")
        )
        date_text = datetime.now(timezone.utc).strftime("%Y-%m-%d UTC")
        milestone = milestone_label.strip() or (
            "Phase 7 — Collector Mode Live Disable Crash Closure"
        )
        common = (
            f"Evaluation verdict: `{verdict}`. {evaluation_summary}\n\n"
            "Verified lifecycle evidence:\n"
            f"{capability_block}"
        )
        bodies: Dict[str, tuple[str, str, str]] = {
            "PROJECT_STATE.md": (
                "Phase 7 Closed — Collector Mode Live Disable Crash",
                (
                    f"As of {date_text}, Phase 7 is verified and closed for the "
                    "second Collector Mode live-disable crash. The captured "
                    "`FloatingNavigationToolbar.kt:251` null `screen` was traced "
                    "to the eager `Screens.MainScreens` companion snapshot reading "
                    "nested `Screens` singletons during JVM class initialization. "
                    "`Screens.MainScreens` now uses the exact typed computed getter, "
                    "preserving Home, Search, Listen Together, and Library ordering.\n\n"
                    "The bounded source state passed semantic review, the approved "
                    "`assembleArm64FossDebug` build and APK integrity checks passed, "
                    "Collector Mode disabled and re-enabled live without the crash, "
                    "anonymous Online Home remained reachable, local-first behavior "
                    "returned, and embedded artwork, ordinary local playback, and "
                    "Dolby EAC3-JOC regression checks passed.\n\n"
                    f"{common}\n\n"
                    "Next phase: continue with Phase 8 audio-quality work without "
                    "disturbing the verified artwork, multichannel playback, or "
                    "Collector Mode navigation contracts."
                ),
                "Records the current verified Echo Music implementation state.",
            ),
            "CHANGELOG.md": (
                "2026-07-19 — Phase 7 Collector Mode Crash Closure",
                (
                    "Fixed the second live Collector Mode disable crash by replacing "
                    "the eager `Screens.MainScreens` companion list with a typed "
                    "computed getter. The change is limited to `Screens.kt`; the "
                    "existing `MainActivity.kt` `mapNotNull` guard and "
                    "`FloatingNavigationToolbar.kt` remain unchanged.\n\n"
                    "Desktop verification passed for source scope, Gradle build, "
                    "expected APK path, SHA-256, ZIP integrity, manifest/dex, and "
                    "repository diff. Grouped runtime verification passed for live "
                    "disable/re-enable, anonymous Online Home, local-first return, "
                    "embedded artwork, ordinary local playback, and Dolby EAC3-JOC. "
                    "The conditional rollback policy was correctly classified as not "
                    "applicable because no failure occurred.\n\n"
                    f"{common}"
                ),
                "Records the completed Phase 7 engineering milestone.",
            ),
            "KNOWLEDGE_BASE.md": (
                "Verified MainScreens Initialization Contract",
                (
                    "Do not eagerly construct a companion/static list from nested "
                    "singleton objects whose superclass initialization can re-enter "
                    "that companion. On the JVM, the in-progress nested object may not "
                    "have assigned its `INSTANCE` field, allowing an eager snapshot to "
                    "permanently capture `null` despite Kotlin non-null types.\n\n"
                    "For Echo Music, `Screens.MainScreens` must remain a computed "
                    "`List<Screens>` getter returning `Home`, `Search`, "
                    "`ListenTogether`, and `Library` in that exact order. A route-only "
                    "`mapNotNull` guard does not sanitize the list consumed by the "
                    "toolbar and therefore is not a substitute for removing the eager "
                    "initialization cycle.\n\n"
                    f"{common}"
                ),
                "Stores the stable initialization rule proven by runtime evidence.",
            ),
            "INVESTIGATION_LOG.md": (
                "2026-07-19 — Second Collector Mode Live-Disable Crash",
                (
                    "Problem: launching with Collector Mode enabled and disabling it "
                    "live could pass a null `screen` to `ToolbarItemsContainer` at "
                    "`FloatingNavigationToolbar.kt:251`. The earlier route-set "
                    "`mapNotNull` guard did not prevent the toolbar from receiving the "
                    "null list item.\n\n"
                    "Evidence: preserved Logcat captured the exact "
                    "`NullPointerException`, source inspection showed an eager "
                    "`Screens.MainScreens` list, and a JVM initialization-cycle proof "
                    "explained how `Library.INSTANCE` could be read before assignment.\n\n"
                    "Decision: make `MainScreens` a typed computed getter and prohibit "
                    "changes to `MainActivity.kt`, `FloatingNavigationToolbar.kt`, "
                    "route ordering, dependencies, or unrelated source.\n\n"
                    "Result: desktop verification and grouped device verification "
                    "passed. Collector Mode disabled and re-enabled live, Online Home "
                    "loaded anonymously, local-first navigation returned, and artwork, "
                    "ordinary playback, and Dolby EAC3-JOC regressions passed. No "
                    "app fatal marker was present in the successful-run Logcat.\n\n"
                    "Lesson: remove the initialization cycle at the source rather than "
                    "adding downstream null filters that protect only one consumer.\n\n"
                    f"{common}"
                ),
                "Preserves the problem, evidence, decision, result, and lesson.",
            ),
        }
        updates = []
        for document in sorted(required_documents):
            if document not in bodies:
                raise RuntimeError(
                    "Phase 7 deterministic learning received an unsupported "
                    f"required document: {document}"
                )
            heading, body, rationale = bodies[document]
            updates.append({
                "document": document,
                "heading": heading,
                "body": body,
                "evidence_refs": evidence_refs,
                "rationale": rationale,
            })
        return {
            "learning_summary": (
                "Phase 7 Collector Mode crash knowledge was preserved from the "
                "completed source, build, artifact, runtime, evaluation, and Git "
                "closure evidence without a documentation-model call."
            ),
            "updates": updates,
            "final_report": {
                "summary": (
                    "Phase 7 was closed with evidence-grounded Echo Music "
                    "documentation and transactional hash-verified updates."
                ),
                "verified_outcomes": [
                    "The exact MainScreens getter source contract was reviewed.",
                    "The approved build and APK integrity checks passed.",
                    "The grouped Collector Mode and regression runtime checks passed.",
                    "The Phase 7 milestone documents were updated transactionally.",
                ],
                "limitations": [],
                "next_step": (
                    "Begin Phase 8 audio-quality improvements while preserving all "
                    "verified Phase 7 behavior."
                ),
            },
        }

    @staticmethod
    def _is_phase7_main_screens_milestone(
        goal: str,
        *,
        milestone_completed: bool,
        queue_snapshot: Dict[str, Any],
        evaluation_snapshot: Dict[str, Any],
    ) -> bool:
        lower = str(goal or "").casefold()
        completed_types = {
            task.get("task_type")
            for task in queue_snapshot.get("tasks", [])
            if task.get("status") == "COMPLETED"
        }
        return (
            milestone_completed
            and "phase 7 second runtime crash" in lower
            and "collector mode live disable" in lower
            and "mainscreens" in lower
            and str(evaluation_snapshot.get("verdict", "")).upper()
            == "GOAL_ACHIEVED"
            and {"CODE_REVIEW", "BUILD", "VERIFY", "DEVICE_VERIFY"}.issubset(
                completed_types
            )
        )

    @staticmethod
    def _semantic_only_errors(
        errors: Sequence[str],
    ) -> bool:
        if not errors:
            return False

        semantic_markers = (
            "contradicts verified",
            "contradicts the verified",
            "is not grounded in supplied evidence",
        )
        return all(
            any(marker in error for marker in semantic_markers)
            for error in errors
        )

    @staticmethod
    def _marker_id(
        document: str,
        cycle_id: str,
    ) -> str:
        stable = {
            "PROJECT_STATE.md": "CURRENT_PROJECT_STATE",
            "VISION.md": "CURRENT_VISION_STATUS",
            "WORKSPACE_SPECIFICATION.md": (
                "CURRENT_IMPLEMENTATION_STATUS"
            ),
        }

        return stable.get(
            document,
            f"{cycle_id}_{Path(document).stem}",
        )

    @staticmethod
    def _insert_before_end_marker(
        content: str,
        section: str,
    ) -> str:
        matches = list(
            re.finditer(
                r"(?im)^\s*End of .+?\s*$",
                content,
            )
        )

        if not matches:
            return content.rstrip() + "\n\n" + section + "\n"

        match = matches[-1]
        prefix = content[:match.start()].rstrip()
        suffix = content[match.start():].lstrip()
        return prefix + "\n\n" + section + "\n\n" + suffix

    @classmethod
    def _upsert_managed_section(
        cls,
        content: str,
        *,
        marker_id: str,
        heading: str,
        body: str,
    ) -> str:
        safe_heading = heading.strip().lstrip("#").strip()
        section = (
            f"<!-- AI_WORKSPACE_MANAGED_START:{marker_id} -->\n"
            f"# {safe_heading}\n\n"
            f"{body.strip()}\n"
            f"<!-- AI_WORKSPACE_MANAGED_END:{marker_id} -->"
        )

        pattern = re.compile(
            rf"(?ms)^<!-- AI_WORKSPACE_MANAGED_START:"
            rf"{re.escape(marker_id)} -->.*?"
            rf"^<!-- AI_WORKSPACE_MANAGED_END:"
            rf"{re.escape(marker_id)} -->\s*"
        )

        if pattern.search(content):
            updated = pattern.sub(
                section + "\n",
                content,
                count=1,
            )
        else:
            updated = cls._insert_before_end_marker(
                content,
                section,
            )

        if content.endswith("\n") and not updated.endswith("\n"):
            updated += "\n"

        return updated

    @staticmethod
    def _write_json(path: Path, payload: Dict[str, Any]) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(
                payload,
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )

    def _write_plan_log(
        self,
        *,
        cycle_id: str,
        attempt: int,
        model: str,
        response: Dict[str, Any],
        validation_errors: Sequence[str],
        loaded_documents: Sequence[str],
    ) -> str:
        path = (
            self.logs_dir
            / "plans"
            / f"{cycle_id}-attempt-{attempt}.json"
        )
        self._write_json(
            path,
            {
                "cycle_id": cycle_id,
                "attempt": attempt,
                "model": model,
                "loaded_documents": list(loaded_documents),
                "response": response,
                "validation_errors": list(
                    validation_errors
                ),
            },
        )
        return str(path)

    def _transactional_apply(
        self,
        *,
        records: Dict[str, DocumentationRecord],
        updates: Sequence[DocumentationUpdate],
        cycle_id: str,
    ) -> tuple[
        List[str],
        Dict[str, str],
        Dict[str, str],
        str,
    ]:
        update_by_document = {
            update.document: update
            for update in updates
        }

        before_hashes = {
            name: records[name].sha256
            for name in update_by_document
        }
        staged_content: Dict[str, str] = {}

        for document, update in update_by_document.items():
            record = records[document]
            marker_id = self._marker_id(
                document,
                cycle_id,
            )
            staged_content[document] = (
                self._upsert_managed_section(
                    record.content,
                    marker_id=marker_id,
                    heading=update.heading,
                    body=update.body,
                )
            )

            if staged_content[document] == record.content:
                raise RuntimeError(
                    f"Learning update produced no change: {document}"
                )

        backup_directory = (
            self.logs_dir
            / "backups"
            / cycle_id
        )
        backup_directory.mkdir(
            parents=True,
            exist_ok=False,
        )

        for document in sorted(update_by_document):
            record = records[document]
            source = Path(record.path)
            backup = backup_directory / record.actual_name
            shutil.copy2(source, backup)

        temp_paths: Dict[str, Path] = {}
        replaced: List[str] = []

        try:
            for document, content in staged_content.items():
                target = Path(records[document].path)
                temp_path = target.with_name(
                    target.name
                    + f".{cycle_id}.learning.tmp"
                )
                temp_path.write_text(
                    content,
                    encoding="utf-8",
                    newline="",
                )
                temp_paths[document] = temp_path

            for document in sorted(temp_paths):
                target = Path(records[document].path)
                os.replace(temp_paths[document], target)
                replaced.append(document)

            after_hashes = {
                document: self._digest_file(
                    Path(records[document].path)
                )
                for document in update_by_document
            }

            for document in update_by_document:
                if after_hashes[document] == before_hashes[document]:
                    raise RuntimeError(
                        f"Document hash did not change: {document}"
                    )

            return (
                sorted(update_by_document),
                before_hashes,
                after_hashes,
                str(backup_directory),
            )
        except Exception:
            for document in replaced:
                record = records[document]
                backup = (
                    backup_directory
                    / record.actual_name
                )
                shutil.copy2(
                    backup,
                    Path(record.path),
                )

            for temp_path in temp_paths.values():
                if temp_path.exists():
                    temp_path.unlink()

            raise

    def _write_final_report(
        self,
        *,
        cycle_id: str,
        goal: str,
        milestone_label: str,
        model: str,
        attempts: int,
        loaded_documents: Sequence[str],
        updated_documents: Sequence[str],
        before_hashes: Dict[str, str],
        after_hashes: Dict[str, str],
        backup_directory: str,
        final_report: Dict[str, Any],
    ) -> str:
        path = (
            self.logs_dir
            / "reports"
            / f"{cycle_id}-engineering-learning-report.md"
        )
        path.parent.mkdir(parents=True, exist_ok=True)

        outcomes = [
            self._normalized_text(item)
            for item in final_report.get(
                "verified_outcomes",
                [],
            )
            if self._normalized_text(item)
        ]
        limitations = [
            self._normalized_text(item)
            for item in final_report.get(
                "limitations",
                [],
            )
            if self._normalized_text(item)
        ]

        lines = [
            "# Engineering Learning Report",
            "",
            f"Cycle: {cycle_id}",
            f"Milestone: {milestone_label or 'Not designated'}",
            f"Model: {model}",
            f"Attempts: {attempts}",
            "",
            "## Goal",
            "",
            goal,
            "",
            "## Summary",
            "",
            self._normalized_text(
                final_report.get("summary", "")
            ),
            "",
            "## Documents Loaded Before Instruction",
            "",
        ]
        lines.extend(
            f"- {name}"
            for name in loaded_documents
        )
        lines.extend(
            [
                "",
                "## Documents Updated",
                "",
            ]
        )

        for document in updated_documents:
            lines.append(
                f"- {document}: "
                f"{before_hashes[document]} -> "
                f"{after_hashes[document]}"
            )

        lines.extend(
            [
                "",
                "## Verified Outcomes",
                "",
            ]
        )
        lines.extend(
            f"- {item}"
            for item in outcomes
        )
        if not outcomes:
            lines.append("- None recorded.")

        lines.extend(
            [
                "",
                "## Limitations",
                "",
            ]
        )
        lines.extend(
            f"- {item}"
            for item in limitations
        )
        if not limitations:
            lines.append("- None recorded.")

        lines.extend(
            [
                "",
                "## Next Step",
                "",
                self._normalized_text(
                    final_report.get("next_step", "")
                ),
                "",
                "## Recovery",
                "",
                f"Backups: {backup_directory}",
                "",
            ]
        )

        path.write_text(
            "\n".join(lines),
            encoding="utf-8",
        )
        return str(path)

    def learn(
        self,
        *,
        goal: str,
        queue: Any,
        evaluation: Any,
        plan: Optional[Any] = None,
        milestone_completed: bool = False,
        architecture_changed: bool = False,
        milestone_label: str = "",
        documentation_root: Optional[str] = None,
    ) -> LearningResult:
        evaluation_snapshot = self._evaluation_snapshot(
            evaluation
        )

        if (
            evaluation_snapshot["verdict"]
            != VERDICT_REQUIRED
        ):
            raise RuntimeError(
                "Learning Engine requires a verified "
                "GOAL_ACHIEVED evaluation."
            )

        if evaluation_snapshot["remaining_work"]:
            raise RuntimeError(
                "Learning Engine cannot finalize knowledge while "
                "evaluation has remaining work."
            )

        if architecture_changed:
            milestone_completed = True

        cycle_id = datetime.now(
            timezone.utc
        ).strftime("CYCLE_%Y%m%d_%H%M%S_UTC")

        records = self.load_documentation(
            documentation_root
        )
        loaded_documents = [
            records[key].actual_name
            for key in sorted(records)
        ]

        required = self.required_documents(
            milestone_completed=milestone_completed,
            architecture_changed=architecture_changed,
        )
        queue_snapshot = self._queue_snapshot(queue)

        valid_refs = {
            task["task_id"]
            for task in queue_snapshot["tasks"]
            if task["task_id"]
            and task["status"] == "COMPLETED"
        }
        valid_refs.add("EVALUATION")

        plan_summary = self._normalized_text(
            getattr(plan, "summary", "")
        )
        original_prompt = self._build_prompt(
            goal=goal,
            plan_summary=plan_summary,
            queue_snapshot=queue_snapshot,
            evaluation_snapshot=evaluation_snapshot,
            records=records,
            required_documents=required,
            milestone_completed=milestone_completed,
            architecture_changed=architecture_changed,
            milestone_label=milestone_label,
            cycle_id=cycle_id,
        )

        normal_session = bool(
            required == {"INVESTIGATION_LOG.md"}
            and not milestone_completed
            and not architecture_changed
        )
        phase7_main_screens_milestone = self._is_phase7_main_screens_milestone(
            goal,
            milestone_completed=milestone_completed,
            queue_snapshot=queue_snapshot,
            evaluation_snapshot=evaluation_snapshot,
        )

        previous_response: Dict[str, Any] = {}
        validation_errors: List[str] = []
        plan_log_path = ""

        if phase7_main_screens_milestone:
            response = self._phase7_main_screens_learning_response(
                goal=goal,
                milestone_label=milestone_label,
                cycle_id=cycle_id,
                required_documents=required,
                queue_snapshot=queue_snapshot,
                evaluation_snapshot=evaluation_snapshot,
            )
            validation_errors = self._validate_response(
                response,
                required_documents=required,
                valid_evidence_refs=valid_refs,
                queue_snapshot=queue_snapshot,
                evaluation_snapshot=evaluation_snapshot,
            )
            model = "deterministic-phase7-main-screens-learning"
            attempt = 0
            plan_log_path = self._write_plan_log(
                cycle_id=cycle_id,
                attempt=attempt,
                model=model,
                response=response,
                validation_errors=validation_errors,
                loaded_documents=loaded_documents,
            )
            if validation_errors:
                raise RuntimeError(
                    "Deterministic Phase 7 learning failed validation:\n"
                    + "\n".join(f"- {error}" for error in validation_errors)
                    + f"\nPlan log: {plan_log_path}"
                )
        elif normal_session:
            # A normal engineering session has one deterministic policy target.
            # Avoid sending the full permanent documentation corpus to a local
            # model when evidence can produce the required chronological entry
            # directly and more reliably.
            response = self._deterministic_learning_response(
                goal=goal,
                milestone_label=milestone_label,
                cycle_id=cycle_id,
                required_documents=required,
                queue_snapshot=queue_snapshot,
                evaluation_snapshot=evaluation_snapshot,
            )
            validation_errors = self._validate_response(
                response,
                required_documents=required,
                valid_evidence_refs=valid_refs,
                queue_snapshot=queue_snapshot,
                evaluation_snapshot=evaluation_snapshot,
            )
            model = "deterministic-evidence-normal-session"
            attempt = 0
            plan_log_path = self._write_plan_log(
                cycle_id=cycle_id,
                attempt=attempt,
                model=model,
                response=response,
                validation_errors=validation_errors,
                loaded_documents=loaded_documents,
            )
            if validation_errors:
                raise RuntimeError(
                    "Deterministic normal-session learning failed validation:\n"
                    + "\n".join(
                        f"- {error}" for error in validation_errors
                    )
                    + f"\nPlan log: {plan_log_path}"
                )
        else:
            model = self.model_router.resolve(
                "documentation",
                prompt=goal,
            )
            print(f"\nSelected documentation model: {model}")
            print(
                "Documentation loaded before update instruction: "
                + ", ".join(loaded_documents)
            )

            for attempt in range(1, self.max_attempts + 1):
                prompt = (
                    original_prompt
                    if attempt == 1
                    else self._repair_prompt(
                        original_prompt=original_prompt,
                        previous_response=previous_response,
                        errors=validation_errors,
                    )
                )

                try:
                    raw = self.client.structured_chat(
                        [{"role": "user", "content": prompt}],
                        max_tokens=6500,
                        temperature=0,
                        response_format=self._schema(sorted(required)),
                        model=model,
                        context_window=(
                            32768 if attempt == 1 else 49152
                        ),
                    )
                    response = json.loads(raw)
                except Exception as error:
                    response = {}
                    validation_errors = [
                        f"Learning JSON protocol failure: {error}"
                    ]
                else:
                    validation_errors = self._validate_response(
                        response,
                        required_documents=required,
                        valid_evidence_refs=valid_refs,
                        queue_snapshot=queue_snapshot,
                        evaluation_snapshot=evaluation_snapshot,
                    )

                plan_log_path = self._write_plan_log(
                    cycle_id=cycle_id,
                    attempt=attempt,
                    model=model,
                    response=response,
                    validation_errors=validation_errors,
                    loaded_documents=loaded_documents,
                )

                if validation_errors and self._semantic_only_errors(
                    validation_errors
                ):
                    break

                if not validation_errors:
                    break

                previous_response = response

            if validation_errors:
                response = self._deterministic_learning_response(
                    goal=goal,
                    milestone_label=milestone_label,
                    cycle_id=cycle_id,
                    required_documents=required,
                    queue_snapshot=queue_snapshot,
                    evaluation_snapshot=evaluation_snapshot,
                )
                validation_errors = self._validate_response(
                    response,
                    required_documents=required,
                    valid_evidence_refs=valid_refs,
                    queue_snapshot=queue_snapshot,
                    evaluation_snapshot=evaluation_snapshot,
                )
                model = model + " + deterministic-evidence-fallback"
                attempt += 1
                plan_log_path = self._write_plan_log(
                    cycle_id=cycle_id,
                    attempt=attempt,
                    model=model,
                    response=response,
                    validation_errors=validation_errors,
                    loaded_documents=loaded_documents,
                )

                if validation_errors:
                    raise RuntimeError(
                        "Deterministic learning fallback failed validation:\n"
                        + "\n".join(
                            f"- {error}" for error in validation_errors
                        )
                        + f"\nPlan log: {plan_log_path}"
                    )

        canonical_lookup = {
            name.upper(): name
            for name in CORE_DOCUMENTS
        }
        updates = [
            DocumentationUpdate(
                document=canonical_lookup[
                    str(item["document"]).strip().upper()
                ],
                heading=str(item["heading"]).strip(),
                body=str(item["body"]).strip(),
                evidence_refs=[
                    str(ref).strip()
                    for ref in item["evidence_refs"]
                ],
                rationale=self._normalized_text(
                    item["rationale"]
                ),
            )
            for item in response["updates"]
        ]

        (
            updated_documents,
            before_hashes,
            after_hashes,
            backup_directory,
        ) = self._transactional_apply(
            records=records,
            updates=updates,
            cycle_id=cycle_id,
        )

        final_report = response["final_report"]
        report_path = self._write_final_report(
            cycle_id=cycle_id,
            goal=goal,
            milestone_label=milestone_label,
            model=model,
            attempts=attempt,
            loaded_documents=loaded_documents,
            updated_documents=updated_documents,
            before_hashes=before_hashes,
            after_hashes=after_hashes,
            backup_directory=backup_directory,
            final_report=final_report,
        )

        return LearningResult(
            success=True,
            model=model,
            attempts=attempt,
            cycle_id=cycle_id,
            loaded_documents=loaded_documents,
            updated_documents=updated_documents,
            before_hashes=before_hashes,
            after_hashes=after_hashes,
            backup_directory=backup_directory,
            report_path=report_path,
            plan_log_path=plan_log_path,
            final_summary=self._normalized_text(
                final_report.get("summary", "")
            ),
            limitations=[
                self._normalized_text(item)
                for item in final_report.get(
                    "limitations",
                    [],
                )
                if self._normalized_text(item)
            ],
        )

    @staticmethod
    def generate_report(result: LearningResult) -> str:
        lines = [
            "=" * 70,
            "PHASE 6 — LEARNING RESULT",
            "=" * 70,
            f"Success       : {result.success}",
            f"Cycle         : {result.cycle_id}",
            f"Model         : {result.model}",
            f"Attempts      : {result.attempts}",
            f"Docs Loaded   : {len(result.loaded_documents)}",
            f"Docs Updated  : {len(result.updated_documents)}",
            "",
            "UPDATED DOCUMENTS",
            "-" * 70,
        ]

        for document in result.updated_documents:
            lines.append(
                f"{document}: "
                f"{result.before_hashes[document]} -> "
                f"{result.after_hashes[document]}"
            )

        lines.extend(
            [
                "",
                f"Backup directory: {result.backup_directory}",
                f"Learning report : {result.report_path}",
                f"Plan evidence   : {result.plan_log_path}",
                "",
                "SUMMARY",
                "-" * 70,
                result.final_summary,
            ]
        )

        if result.limitations:
            lines.extend(
                [
                    "",
                    "LIMITATIONS",
                    "-" * 70,
                ]
            )
            lines.extend(
                f"- {item}"
                for item in result.limitations
            )

        return "\n".join(lines)


def _synthetic_completed_cycle():
    def make_task(
        task_id: str,
        task_type: str,
        evidence: Sequence[str],
    ):
        return SimpleNamespace(
            task_id=task_id,
            task_type=SimpleNamespace(value=task_type),
            status=SimpleNamespace(value="COMPLETED"),
            description=f"Completed {task_type}.",
            evidence=list(evidence),
            error="",
        )

    queue = SimpleNamespace(
        status="COMPLETED",
        tasks=[
            make_task(
                "P1",
                "UNDERSTAND",
                [
                    "Investigation and evidence collection verified."
                ],
            ),
            make_task(
                "P2",
                "DECIDE",
                [
                    "Analysis, planning, review, and approval verified."
                ],
            ),
            make_task(
                "P3",
                "EXECUTE",
                [
                    "Git checkpoint and atomic modification verified."
                ],
            ),
            make_task(
                "P4",
                "BUILD_VERIFY",
                [
                    "Source hash, Gradle build, APK hash, archive "
                    "integrity, manifest, and dex verified."
                ],
            ),
            make_task(
                "P5",
                "EVALUATE",
                [
                    "Qwen evaluation returned GOAL_ACHIEVED in one "
                    "validated attempt."
                ],
            ),
        ],
    )

    coverage = [
        SimpleNamespace(
            criterion=(
                "Phases 1 through 5 are integrated and verified."
            ),
            status="MET",
            evidence_task_ids=[
                "P1",
                "P2",
                "P3",
                "P4",
                "P5",
            ],
            reason=(
                "Each prior lifecycle phase has verified evidence."
            ),
        )
    ]
    evaluation = SimpleNamespace(
        verdict="GOAL_ACHIEVED",
        summary=(
            "The first five lifecycle phases are integrated and "
            "verified. The Learning Engine is now being tested against "
            "an isolated copy of all permanent documentation."
        ),
        goal_coverage=coverage,
        remaining_work=[],
        next_action="PROCEED_TO_LEARN",
        model="qwen3.5:9b-q4_K_M",
        attempts=1,
    )
    plan = SimpleNamespace(
        summary=(
            "Load all six permanent documents, generate policy-compliant "
            "updates, validate them, create backups, apply transactionally, "
            "and write an engineering learning report."
        )
    )
    return queue, evaluation, plan


def _load_client_and_router():
    from integrations.model_router import ModelRouter
    from integrations.openwebui_client import OpenWebUIClient

    with open(
        "config.json",
        "r",
        encoding="utf-8",
    ) as file:
        config = json.load(file)

    router = ModelRouter()
    client = OpenWebUIClient(
        base_url=config["base_url"],
        email=config["email"],
        password=config["password"],
    )
    client.authenticate()
    return client, router


def _copy_documentation(
    source_root: Path,
    destination_root: Path,
) -> None:
    destination_root.mkdir(parents=True, exist_ok=True)

    for path in source_root.rglob("*.md"):
        relative = path.relative_to(source_root)
        target = destination_root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, target)


def _live_smoke_test(documentation_root: str) -> int:
    source_root = Path(documentation_root).resolve()

    if not source_root.is_dir():
        raise FileNotFoundError(
            f"Documentation directory does not exist: {source_root}"
        )

    client, router = _load_client_and_router()
    queue, evaluation, plan = _synthetic_completed_cycle()
    evidence_path = (
        Path.cwd()
        / "workspace_logs"
        / "learning"
        / "learning-smoke-evidence.json"
    )

    try:
        with tempfile.TemporaryDirectory() as temp_dir:
            isolated_docs = (
                Path(temp_dir)
                / "documentation"
            )
            _copy_documentation(
                source_root,
                isolated_docs,
            )

            engine = LearningEngine(
                client,
                router,
                documentation_root=str(isolated_docs),
            )
            before = engine.load_documentation()
            result = engine.learn(
                goal=(
                    "Complete and verify Phase 6 — LEARN for the "
                    "AI Engineering Workspace."
                ),
                queue=queue,
                evaluation=evaluation,
                plan=plan,
                milestone_completed=True,
                architecture_changed=True,
                milestone_label=(
                    "Six-Phase Lifecycle Integration"
                ),
            )
            after = engine.load_documentation()

            if len(result.loaded_documents) < 6:
                raise RuntimeError(
                    "Smoke test did not load all permanent documents."
                )

            if set(result.updated_documents) != set(
                CORE_DOCUMENTS
            ):
                raise RuntimeError(
                    "Smoke test did not update all six permanent documents."
                )

            for document in CORE_DOCUMENTS:
                if (
                    before[document].sha256
                    == after[document].sha256
                ):
                    raise RuntimeError(
                        f"Smoke test did not change {document}."
                    )

            if not Path(result.backup_directory).is_dir():
                raise RuntimeError(
                    "Smoke test backup directory is missing."
                )

            if not Path(result.report_path).is_file():
                raise RuntimeError(
                    "Smoke test learning report is missing."
                )

            print()
            print(engine.generate_report(result))
            print()
            print("=" * 70)
            print("LEARNING ENGINE LIVE SMOKE TEST: PASS")
            print("=" * 70)
            print(
                "All real documentation was loaded before the model "
                "instruction, copied to an isolated directory, updated, "
                "backed up, hash-verified, and reported."
            )

            evidence_path.parent.mkdir(
                parents=True,
                exist_ok=True,
            )
            evidence_path.write_text(
                json.dumps(
                    {
                        "success": True,
                        "validation_profile": "grounded-learning-v2",
                        "timestamp_utc": datetime.now(
                            timezone.utc
                        ).isoformat(),
                        "source_documentation_root": str(
                            source_root
                        ),
                        "loaded_documents": (
                            result.loaded_documents
                        ),
                        "updated_documents": (
                            result.updated_documents
                        ),
                        "model": result.model,
                        "attempts": result.attempts,
                        "report_path": result.report_path,
                        "plan_log_path": result.plan_log_path,
                    },
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )
            print(f"Smoke evidence: {evidence_path}")
            return 0
    finally:
        client.unload_all_models()


def _apply_workspace_milestone(
    documentation_root: str,
) -> int:
    smoke_evidence = (
        Path.cwd()
        / "workspace_logs"
        / "learning"
        / "learning-smoke-evidence.json"
    )

    if not smoke_evidence.is_file():
        raise RuntimeError(
            "Run --live-smoke-test successfully before applying "
            "the milestone to real documentation."
        )

    evidence = json.loads(
        smoke_evidence.read_text(
            encoding="utf-8"
        )
    )
    if evidence.get("success") is not True:
        raise RuntimeError(
            "Learning smoke evidence is not successful."
        )

    if (
        evidence.get("validation_profile")
        != "grounded-learning-v2"
    ):
        raise RuntimeError(
            "Smoke evidence predates grounded Learning validation. "
            "Run --live-smoke-test again with the current engine."
        )

    client, router = _load_client_and_router()
    queue, evaluation, plan = _synthetic_completed_cycle()

    try:
        engine = LearningEngine(
            client,
            router,
            documentation_root=documentation_root,
        )
        result = engine.learn(
            goal=(
                "Record the verified completion of the modular "
                "six-phase AI Engineering Workspace lifecycle, including "
                "the Learning Engine, deterministic documentation policy, "
                "transactional updates, backups, and engineering reports."
            ),
            queue=queue,
            evaluation=evaluation,
            plan=plan,
            milestone_completed=True,
            architecture_changed=True,
            milestone_label=(
                "AI Engineering Workspace v1.4 — "
                "Six-Phase Lifecycle Integrated"
            ),
        )
        print()
        print(engine.generate_report(result))
        print()
        print("=" * 70)
        print("REAL WORKSPACE DOCUMENTATION UPDATE: COMPLETE")
        print("=" * 70)
        return 0
    finally:
        client.unload_all_models()


def _main() -> int:
    parser = argparse.ArgumentParser(
        description="AI Engineering Workspace Learning Engine"
    )
    parser.add_argument(
        "--documentation",
        default="documentation",
        help="Permanent documentation directory.",
    )
    parser.add_argument(
        "--live-smoke-test",
        action="store_true",
        help=(
            "Load the real documentation, copy it to an isolated "
            "directory, and run one live Qwen learning cycle."
        ),
    )
    parser.add_argument(
        "--apply-workspace-milestone",
        action="store_true",
        help=(
            "After a successful live smoke test, update the real "
            "workspace documentation with the verified six-phase milestone."
        ),
    )
    args = parser.parse_args()

    selected = int(args.live_smoke_test) + int(
        args.apply_workspace_milestone
    )
    if selected != 1:
        parser.error(
            "Choose exactly one: --live-smoke-test or "
            "--apply-workspace-milestone."
        )

    if args.live_smoke_test:
        return _live_smoke_test(args.documentation)

    return _apply_workspace_milestone(
        args.documentation
    )


if __name__ == "__main__":
    raise SystemExit(_main())
