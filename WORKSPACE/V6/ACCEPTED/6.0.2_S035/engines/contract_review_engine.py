from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
from typing import Any, Dict, List, Sequence

from support.execution_contract import ExecutionContract
from support.workspace_paths import LOGS_ROOT


@dataclass
class ContractReviewFinding:
    severity: str
    requirement: str
    evidence: str
    recommendation: str


@dataclass
class ContractReviewResult:
    approved: bool
    status: str
    summary: str
    findings: List[ContractReviewFinding] = field(default_factory=list)
    model: str = ""
    attempts: int = 0
    log_path: str = ""


class ContractReviewEngine:
    """Complete-context semantic review for immutable execution contracts.

    The model receives every final target file and every fully hashed supporting
    source selected by the contract. It may approve or block. It cannot generate,
    edit, or repair source code.
    """

    MAX_ATTEMPTS = 2
    CONTEXT_WINDOW = 32768
    MAX_OUTPUT_TOKENS = 2200

    def __init__(
        self,
        client: Any,
        model_router: Any,
        *,
        project_root: str,
        contract: ExecutionContract,
        logs_dir: str | None = None,
    ) -> None:
        self.client = client
        self.model_router = model_router
        self.project_root = Path(project_root).resolve()
        self.contract = contract
        self.logs_dir = (
            Path(logs_dir).resolve()
            if logs_dir
            else (LOGS_ROOT / "contract_review").resolve()
        )
        self.logs_dir.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def _digest(data: bytes) -> str:
        return sha256(data).hexdigest().upper()

    @staticmethod
    def _schema() -> Dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "status": {"type": "string", "enum": ["APPROVED", "BLOCKED"]},
                "summary": {"type": "string", "minLength": 1},
                "findings": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "severity": {
                                "type": "string",
                                "enum": ["LOW", "MEDIUM", "HIGH"],
                            },
                            "requirement": {"type": "string", "minLength": 1},
                            "evidence_path": {"type": "string", "minLength": 1},
                            "evidence_excerpt": {"type": "string", "minLength": 1},
                            "recommendation": {"type": "string", "minLength": 1},
                        },
                        "required": [
                            "severity",
                            "requirement",
                            "evidence_path",
                            "evidence_excerpt",
                            "recommendation",
                        ],
                    },
                },
            },
            "required": ["status", "summary", "findings"],
        }

    def _resolve(self, relative_path: str) -> Path:
        candidate = (self.project_root / relative_path).resolve()
        try:
            candidate.relative_to(self.project_root)
        except ValueError as error:
            raise RuntimeError(
                f"Review path escapes project root: {relative_path}"
            ) from error
        return candidate

    def _deterministic_precheck(
        self,
        applied_changes: Sequence[Dict[str, Any]],
    ) -> tuple[List[ContractReviewFinding], Dict[str, str]]:
        expected = {item.relative_path: item for item in self.contract.operations}
        actual: Dict[str, Dict[str, Any]] = {}
        findings: List[ContractReviewFinding] = []
        corpora: Dict[str, str] = {}

        for raw in applied_changes:
            if not isinstance(raw, dict):
                continue
            path = str(raw.get("relative_path", "")).strip().replace("\\", "/")
            if not path:
                continue
            if path in actual:
                findings.append(
                    ContractReviewFinding(
                        "HIGH",
                        "Each target must have exactly one final applied state.",
                        path,
                        "Remove duplicate mutation records; no repair chain is permitted.",
                    )
                )
                continue
            actual[path] = raw

        expected_paths = set(expected)
        actual_paths = set(actual)
        for path in sorted(actual_paths - expected_paths):
            findings.append(
                ContractReviewFinding(
                    "HIGH",
                    "No file outside the immutable target set may change.",
                    path,
                    "Rollback the unauthorized change.",
                )
            )
        for path in sorted(expected_paths - actual_paths):
            findings.append(
                ContractReviewFinding(
                    "HIGH",
                    "Every immutable target must be applied exactly once.",
                    path,
                    "Stop; the transaction is incomplete.",
                )
            )

        for path, operation in expected.items():
            raw = actual.get(path)
            if raw is None:
                continue
            new_text = str(raw.get("new_text", ""))
            old_text = str(raw.get("old_text", ""))
            corpora[path] = new_text
            actual_after = self._digest(new_text.encode("utf-8"))
            if actual_after != operation.expected_after_sha256:
                findings.append(
                    ContractReviewFinding(
                        "HIGH",
                        f"Final content hash must match the approved contract for {path}.",
                        actual_after,
                        "Rollback; the applied file is not the owner-approved final content.",
                    )
                )
            if operation.operation == "create_file" and old_text:
                findings.append(
                    ContractReviewFinding(
                        "HIGH",
                        f"{path} must be created from an absent state.",
                        old_text[:240],
                        "Stop because the create precondition drifted.",
                    )
                )
            if operation.operation == "replace_file":
                actual_before = self._digest(old_text.encode("utf-8"))
                if actual_before != operation.expected_before_sha256:
                    findings.append(
                        ContractReviewFinding(
                            "HIGH",
                            f"Recorded prior source hash must match the approved baseline for {path}.",
                            actual_before,
                            "Rollback; review is not grounded in the approved baseline.",
                        )
                    )

        for item in self.contract.evidence_files:
            path = self._resolve(item.relative_path)
            if not path.is_file():
                findings.append(
                    ContractReviewFinding(
                        "HIGH",
                        f"Supporting evidence must still exist: {item.relative_path}.",
                        item.relative_path,
                        "Stop because review evidence disappeared after preflight.",
                    )
                )
                continue
            data = path.read_bytes()
            actual_hash = self._digest(data)
            if actual_hash != item.sha256:
                findings.append(
                    ContractReviewFinding(
                        "HIGH",
                        f"Supporting evidence must remain unchanged: {item.relative_path}.",
                        actual_hash,
                        "Rollback because the evidence changed during execution.",
                    )
                )
                continue
            corpora[item.relative_path] = data.decode("utf-8")

        return findings, corpora

    def _review_document(
        self,
        *,
        task_description: str,
        applied_changes: Sequence[Dict[str, Any]],
        corpora: Dict[str, str],
    ) -> Dict[str, Any]:
        targets = []
        by_path = {
            str(item.get("relative_path", "")).strip().replace("\\", "/"): item
            for item in applied_changes
            if isinstance(item, dict)
        }
        for operation in self.contract.operations:
            raw = by_path[operation.relative_path]
            targets.append(
                {
                    "path": operation.relative_path,
                    "operation": operation.operation,
                    "before_sha256": operation.expected_before_sha256,
                    "after_sha256": operation.expected_after_sha256,
                    "before_text": str(raw.get("old_text", "")),
                    "final_text": str(raw.get("new_text", "")),
                }
            )
        evidence = [
            {
                "path": item.relative_path,
                "role": item.role,
                "sha256": item.sha256,
                "complete_text": corpora[item.relative_path],
            }
            for item in self.contract.evidence_files
        ]
        return {
            "contract": {
                "id": self.contract.contract_id,
                "sha256": self.contract.contract_sha256,
                "risk": self.contract.risk,
                "goal": self.contract.goal,
                "desktop_verification": list(self.contract.desktop_verification),
                "device_verification": list(self.contract.device_verification),
                "success_condition": self.contract.success_condition,
            },
            "task": task_description,
            "complete_targets": targets,
            "complete_supporting_evidence": evidence,
        }

    @staticmethod
    def _prompt(document: Dict[str, Any], feedback: Sequence[str]) -> str:
        return (
            "You are the semantic Code Review gate in an evidence-first engineering "
            "workspace. The implementation is already fixed by an immutable owner "
            "contract. You may only APPROVE or BLOCK; never propose or perform an "
            "automatic repair.\n\n"
            "Review the complete final target files against the complete supporting "
            "source evidence, the owner goal, framework/API usage, data flow, null and "
            "failure behavior, privacy, scope, and every verification criterion. Do not "
            "approve merely because hashes match or code looks plausible. Reject invented "
            "APIs, missing integration, incorrect call sites, unsupported assumptions, or "
            "unrelated behavior.\n\n"
            "For each finding, evidence_path must name one supplied file and "
            "evidence_excerpt must be an exact non-empty excerpt copied from that file. "
            "APPROVED is valid only when there are no MEDIUM or HIGH findings. Return JSON only.\n\n"
            "REVIEW PACKAGE\n"
            + json.dumps(document, ensure_ascii=False, indent=2)
            + "\n\nPREVIOUS VALIDATION FEEDBACK\n"
            + json.dumps(list(feedback), ensure_ascii=False, indent=2)
        )

    @staticmethod
    def _extract_object(raw: str) -> Dict[str, Any]:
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
        raise ValueError("Contract review response contained no JSON object.")

    @staticmethod
    def _validate(
        response: Dict[str, Any],
        corpora: Dict[str, str],
    ) -> List[str]:
        errors: List[str] = []
        status = str(response.get("status", "")).strip().upper()
        if status not in {"APPROVED", "BLOCKED"}:
            errors.append("status must be APPROVED or BLOCKED.")
        if not str(response.get("summary", "")).strip():
            errors.append("summary is missing.")
        findings = response.get("findings")
        if not isinstance(findings, list):
            errors.append("findings must be a list.")
            findings = []
        blocking = False
        for index, finding in enumerate(findings, start=1):
            if not isinstance(finding, dict):
                errors.append(f"finding {index} must be an object.")
                continue
            severity = str(finding.get("severity", "")).strip().upper()
            if severity not in {"LOW", "MEDIUM", "HIGH"}:
                errors.append(f"finding {index} severity is invalid.")
            if severity in {"MEDIUM", "HIGH"}:
                blocking = True
            path = str(finding.get("evidence_path", "")).strip().replace("\\", "/")
            excerpt = str(finding.get("evidence_excerpt", "")).strip()
            if path not in corpora:
                errors.append(f"finding {index} evidence_path is not supplied evidence.")
            elif not excerpt or excerpt not in corpora[path]:
                errors.append(f"finding {index} evidence_excerpt is not exact source text.")
            for key in ("requirement", "recommendation"):
                if not str(finding.get(key, "")).strip():
                    errors.append(f"finding {index} is missing {key}.")
        if status == "APPROVED" and blocking:
            errors.append("APPROVED contradicts blocking findings.")
        if status == "BLOCKED" and not findings:
            errors.append("BLOCKED requires at least one grounded finding.")
        return errors

    def _write_log(
        self,
        *,
        attempt: int,
        model: str,
        document: Dict[str, Any],
        response: Dict[str, Any],
        errors: Sequence[str],
    ) -> str:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-%f-UTC")
        path = self.logs_dir / f"{stamp}-{self.contract.contract_id}-attempt-{attempt}.json"
        serialized_document = json.dumps(document, ensure_ascii=False, sort_keys=True)
        path.write_text(
            json.dumps(
                {
                    "contract_id": self.contract.contract_id,
                    "contract_sha256": self.contract.contract_sha256,
                    "attempt": attempt,
                    "model": model,
                    "review_document_sha256": self._digest(
                        serialized_document.encode("utf-8")
                    ),
                    "review_document_characters": len(serialized_document),
                    "response": response,
                    "validation_errors": list(errors),
                },
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        return str(path)

    def review(
        self,
        *,
        goal: str,
        task_description: str,
        applied_changes: Sequence[Dict[str, Any]],
    ) -> ContractReviewResult:
        del goal  # The canonical goal is already bound to the immutable contract.
        deterministic, corpora = self._deterministic_precheck(applied_changes)
        if deterministic:
            return ContractReviewResult(
                approved=False,
                status="BLOCKED",
                summary="Immutable contract pre-review checks failed.",
                findings=deterministic,
                model="deterministic-contract-precheck",
                attempts=0,
            )

        document = self._review_document(
            task_description=task_description,
            applied_changes=applied_changes,
            corpora=corpora,
        )
        model = self.model_router.resolve(
            "code_review",
            prompt=self.contract.goal,
        )
        feedback: List[str] = []
        last_log = ""
        last_errors: List[str] = []
        for attempt in range(1, self.MAX_ATTEMPTS + 1):
            prompt = self._prompt(document, feedback)
            try:
                raw = self.client.structured_chat(
                    [{"role": "user", "content": prompt}],
                    max_tokens=self.MAX_OUTPUT_TOKENS,
                    temperature=0,
                    response_format=self._schema(),
                    model=model,
                    context_window=self.CONTEXT_WINDOW,
                )
                response = self._extract_object(raw)
                last_errors = self._validate(response, corpora)
            except Exception as error:  # fail closed on model/protocol errors
                response = {}
                last_errors = [f"{type(error).__name__}: {error}"]
            last_log = self._write_log(
                attempt=attempt,
                model=model,
                document=document,
                response=response,
                errors=last_errors,
            )
            if not last_errors:
                findings = [
                    ContractReviewFinding(
                        severity=str(item["severity"]).strip().upper(),
                        requirement=str(item["requirement"]).strip(),
                        evidence=(
                            str(item["evidence_path"]).strip().replace("\\", "/")
                            + " | "
                            + str(item["evidence_excerpt"]).strip()
                        ),
                        recommendation=str(item["recommendation"]).strip(),
                    )
                    for item in response.get("findings", [])
                ]
                status = str(response["status"]).strip().upper()
                return ContractReviewResult(
                    approved=status == "APPROVED",
                    status=status,
                    summary=str(response["summary"]).strip(),
                    findings=findings,
                    model=model,
                    attempts=attempt,
                    log_path=last_log,
                )
            feedback = list(last_errors)

        return ContractReviewResult(
            approved=False,
            status="BLOCKED",
            summary="Complete-context semantic review did not produce a validated result.",
            findings=[
                ContractReviewFinding(
                    "HIGH",
                    "Obtain one grounded semantic review of the complete contract package.",
                    "; ".join(last_errors) or "No valid response",
                    "Inspect the review log. Do not mutate or auto-repair source.",
                )
            ],
            model=model,
            attempts=self.MAX_ATTEMPTS,
            log_path=last_log,
        )

    @staticmethod
    def generate_report(result: ContractReviewResult) -> str:
        lines = [
            "=" * 70,
            "IMMUTABLE CONTRACT CODE REVIEW",
            "=" * 70,
            f"Status   : {result.status}",
            f"Model    : {result.model}",
            f"Attempts : {result.attempts}",
            f"Summary  : {result.summary}",
        ]
        if result.log_path:
            lines.append(f"Log      : {result.log_path}")
        if result.findings:
            lines.extend(["", "FINDINGS", "-" * 70])
            for finding in result.findings:
                lines.extend(
                    [
                        f"[{finding.severity}] {finding.requirement}",
                        f"Evidence: {finding.evidence}",
                        f"Action  : {finding.recommendation}",
                    ]
                )
        return "\n".join(lines)
