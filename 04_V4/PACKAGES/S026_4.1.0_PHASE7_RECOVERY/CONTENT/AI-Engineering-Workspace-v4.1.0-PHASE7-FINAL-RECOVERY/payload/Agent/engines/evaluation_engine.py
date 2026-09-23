from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
import argparse
import json
import re
from types import SimpleNamespace
from typing import Any, Dict, List, Optional, Sequence


VERDICTS = {
    "GOAL_ACHIEVED",
    "PARTIALLY_ACHIEVED",
    "FAILED",
    "NEEDS_ANOTHER_CYCLE",
}

COVERAGE_STATUSES = {
    "MET",
    "NOT_MET",
    "UNKNOWN",
}

NEXT_ACTIONS = {
    "PROCEED_TO_LEARN",
    "START_ANOTHER_CYCLE",
    "STOP",
}


@dataclass
class EvaluationCriterion:
    criterion: str
    status: str
    evidence_task_ids: List[str] = field(default_factory=list)
    reason: str = ""


@dataclass
class EvaluationResult:
    verdict: str
    summary: str
    goal_coverage: List[EvaluationCriterion]
    remaining_work: List[str]
    next_action: str
    model: str
    attempts: int
    evidence_task_ids: List[str] = field(default_factory=list)
    log_path: str = ""


class EvaluationEngine:
    """Evaluates whether verified engineering evidence achieved the goal.

    The model performs semantic goal evaluation. Deterministic validation
    prevents verdicts that contradict execution and verification state.
    """

    def __init__(
        self,
        client,
        model_router,
        *,
        max_attempts: int = 2,
        logs_dir: Optional[str] = None,
        prefer_deterministic_when_fully_verified: bool = True,
    ):
        self.client = client
        self.model_router = model_router
        self.max_attempts = max(1, max_attempts)
        self.prefer_deterministic_when_fully_verified = bool(
            prefer_deterministic_when_fully_verified
        )
        self.logs_dir = (
            Path(logs_dir).resolve()
            if logs_dir
            else (
                Path.cwd()
                / "workspace_logs"
                / "evaluation"
            ).resolve()
        )
        self.logs_dir.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def _task_type(task: Any) -> str:
        value = getattr(task, "task_type", "")
        return str(getattr(value, "value", value)).strip().upper()

    @staticmethod
    def _task_status(task: Any) -> str:
        value = getattr(task, "status", "")
        return str(getattr(value, "value", value)).strip().upper()

    @staticmethod
    def _normalized_text(value: Any) -> str:
        if isinstance(value, dict):
            preferred = (
                value.get("description")
                or value.get("summary")
                or value.get("action")
            )
            if preferred:
                value = preferred
            else:
                value = json.dumps(value, ensure_ascii=False)

        return " ".join(str(value or "").strip().split())

    @staticmethod
    def _schema() -> Dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "verdict": {
                    "type": "string",
                    "enum": sorted(VERDICTS),
                },
                "summary": {
                    "type": "string",
                    "minLength": 1,
                },
                "goal_coverage": {
                    "type": "array",
                    "minItems": 1,
                    "items": {
                        "type": "object",
                        "properties": {
                            "criterion": {
                                "type": "string",
                                "minLength": 1,
                            },
                            "status": {
                                "type": "string",
                                "enum": sorted(COVERAGE_STATUSES),
                            },
                            "evidence_task_ids": {
                                "type": "array",
                                "items": {
                                    "type": "string",
                                },
                            },
                            "reason": {
                                "type": "string",
                                "minLength": 1,
                            },
                        },
                        "required": [
                            "criterion",
                            "status",
                            "evidence_task_ids",
                            "reason",
                        ],
                    },
                },
                "remaining_work": {
                    "type": "array",
                    "items": {
                        "type": "string",
                    },
                },
                "next_action": {
                    "type": "string",
                    "enum": sorted(NEXT_ACTIONS),
                },
            },
            "required": [
                "verdict",
                "summary",
                "goal_coverage",
                "remaining_work",
                "next_action",
            ],
        }

    @staticmethod
    def _compact_payload(payload: Dict[str, Any]) -> Dict[str, Any]:
        result: Dict[str, Any] = {}
        for key in (
            "applied_changes",
            "repair_changes",
            "review_result",
            "reviewed_sources",
            "build_result",
            "verification_result",
            "requirements",
        ):
            value = payload.get(key)
            if value is None:
                continue
            # The semantic evaluator needs actual changed code and verified
            # results, but not unlimited historical context.
            encoded = json.dumps(value, ensure_ascii=False)
            if len(encoded) > 20000:
                result[key] = {
                    "truncated": True,
                    "preview": encoded[:20000],
                }
            else:
                result[key] = value
        return result

    def _queue_snapshot(self, queue: Any) -> Dict[str, Any]:
        tasks = []

        for task in getattr(queue, "tasks", []):
            payload = getattr(task, "payload", {}) or {}
            tasks.append(
                {
                    "task_id": str(
                        getattr(task, "task_id", "")
                    ).strip(),
                    "task_type": self._task_type(task),
                    "status": self._task_status(task),
                    "description": self._normalized_text(
                        getattr(task, "description", "")
                    ),
                    "targets": [
                        self._normalized_text(item)
                        for item in getattr(task, "targets", [])
                        if self._normalized_text(item)
                    ],
                    "evidence": [
                        self._normalized_text(item)
                        for item in getattr(task, "evidence", [])
                        if self._normalized_text(item)
                    ],
                    "error": self._normalized_text(
                        getattr(task, "error", "")
                    ),
                    "requires_phone": bool(
                        getattr(task, "requires_phone", False)
                    ),
                    "verified_payload": self._compact_payload(payload),
                }
            )

        return {
            "queue_status": str(
                getattr(queue, "status", "")
            ).strip().upper(),
            "cycle_count": int(getattr(queue, "cycle_count", 1)),
            "rollback_performed": bool(
                getattr(queue, "rollback_performed", False)
            ),
            "tasks": tasks,
        }

    @staticmethod
    def _deterministic_state(
        snapshot: Dict[str, Any],
    ) -> Dict[str, Any]:
        tasks = snapshot["tasks"]
        task_ids = {
            task["task_id"]
            for task in tasks
            if task["task_id"]
        }
        completed = {
            task["task_id"]
            for task in tasks
            if task["status"] == "COMPLETED"
        }
        failed = [
            task
            for task in tasks
            if task["status"] in {"FAILED", "BLOCKED"}
        ]
        incomplete = [
            task
            for task in tasks
            if task["status"] != "COMPLETED"
        ]

        return {
            "task_ids": task_ids,
            "completed_task_ids": completed,
            "failed_tasks": failed,
            "incomplete_tasks": incomplete,
            "all_completed": bool(tasks) and not incomplete,
            "has_completed_modify": any(
                task["task_type"] == "MODIFY_FILE"
                and task["status"] == "COMPLETED"
                for task in tasks
            ),
            "has_completed_build": any(
                task["task_type"] == "BUILD"
                and task["status"] == "COMPLETED"
                for task in tasks
            ),
            "has_completed_verify": any(
                task["task_type"] == "VERIFY"
                and task["status"] == "COMPLETED"
                for task in tasks
            ),
            "has_completed_code_review": any(
                task["task_type"] == "CODE_REVIEW"
                and task["status"] == "COMPLETED"
                and bool(
                    task.get("verified_payload", {})
                    .get("review_result", {})
                    .get("approved")
                )
                for task in tasks
            ),
            "has_completed_device_verify": any(
                task["task_type"] == "DEVICE_VERIFY"
                and task["status"] == "COMPLETED"
                for task in tasks
            ),
            "has_reviewed_source_state": any(
                task["task_type"] == "CODE_REVIEW"
                and task["status"] == "COMPLETED"
                and bool(
                    task.get("verified_payload", {})
                    .get("reviewed_sources", [])
                )
                for task in tasks
            ),
            "has_applied_source_changes": any(
                bool(
                    task.get("verified_payload", {}).get(
                        "applied_changes",
                        [],
                    )
                )
                or bool(
                    task.get("verified_payload", {}).get(
                        "repair_changes",
                        [],
                    )
                )
                for task in tasks
            ),
            "rollback_performed": bool(
                snapshot.get("rollback_performed", False)
            ),
        }

    def _build_prompt(
        self,
        *,
        goal: str,
        expected_outcome: str,
        success_criteria: str,
        plan_summary: str,
        snapshot: Dict[str, Any],
    ) -> str:
        return f"""
You are the Evaluation Engine inside an AI engineering workspace.

Determine whether the approved engineering goal was actually achieved.
Use only the supplied verified execution evidence. Do not infer runtime,
device, UI, audio, or behavioral success unless that evidence is present.

GOAL
{goal}

EXPECTED OUTCOME
{expected_outcome or "Not separately specified."}

SUCCESS CRITERIA
{success_criteria or "Use the explicit goal and approved plan."}

APPROVED PLAN SUMMARY
{plan_summary or "Not separately specified."}

VERIFIED EXECUTION SNAPSHOT
{json.dumps(snapshot, ensure_ascii=False, indent=2)}

Return exactly one JSON object with:
- verdict: GOAL_ACHIEVED, PARTIALLY_ACHIEVED, FAILED, or NEEDS_ANOTHER_CYCLE
- summary: concise evidence-grounded conclusion
- goal_coverage: each important goal criterion with:
  - criterion
  - status: MET, NOT_MET, or UNKNOWN
  - evidence_task_ids: only task IDs from the supplied snapshot
  - reason
- remaining_work: unresolved work only
- next_action:
  - PROCEED_TO_LEARN only when the goal is achieved
  - START_ANOTHER_CYCLE when more engineering is needed
  - STOP when evidence shows failure that should not automatically continue

Rules:
- Completed build evidence alone does not prove runtime behavior.
- A desktop-only goal may be achieved without device evidence.
- GOAL_ACHIEVED requires every listed criterion to be MET.
- GOAL_ACHIEVED requires no remaining work.
- Cite task IDs for every evidence-backed criterion.
- Never invent files, tests, hashes, logs, artifacts, or task IDs.
- Return JSON only.
""".strip()

    def _repair_prompt(
        self,
        *,
        original_prompt: str,
        previous_response: Dict[str, Any],
        errors: Sequence[str],
    ) -> str:
        return f"""
Repair the previous Evaluation Engine JSON.

ORIGINAL EVALUATION REQUEST
{original_prompt}

PREVIOUS JSON
{json.dumps(previous_response, ensure_ascii=False, indent=2)}

DETERMINISTIC VALIDATION ERRORS
{json.dumps(list(errors), ensure_ascii=False, indent=2)}

Return the complete corrected JSON object only.
Do not weaken evidence requirements and do not invent task IDs.
""".strip()

    def _validate(
        self,
        response: Dict[str, Any],
        deterministic: Dict[str, Any],
    ) -> List[str]:
        errors: List[str] = []

        if not isinstance(response, dict):
            return ["Evaluation response is not a JSON object."]

        verdict = str(response.get("verdict", "")).strip().upper()
        if verdict not in VERDICTS:
            errors.append(f"Invalid verdict: {verdict or 'missing'}.")

        summary = self._normalized_text(response.get("summary", ""))
        if not summary:
            errors.append("Evaluation summary is missing.")

        coverage = response.get("goal_coverage")
        if not isinstance(coverage, list) or not coverage:
            errors.append("goal_coverage must contain at least one criterion.")
            coverage = []

        valid_task_ids = deterministic["task_ids"]
        completed_task_ids = deterministic["completed_task_ids"]
        normalized_statuses = []
        cited_task_ids = set()

        for index, item in enumerate(coverage, start=1):
            if not isinstance(item, dict):
                errors.append(
                    f"Goal coverage item {index} is not an object."
                )
                continue

            criterion = self._normalized_text(
                item.get("criterion", "")
            )
            status = str(
                item.get("status", "")
            ).strip().upper()
            reason = self._normalized_text(
                item.get("reason", "")
            )
            evidence_ids = item.get("evidence_task_ids", [])

            if not criterion:
                errors.append(
                    f"Goal coverage item {index} has no criterion."
                )

            if status not in COVERAGE_STATUSES:
                errors.append(
                    f"Goal coverage item {index} has invalid status."
                )
            else:
                normalized_statuses.append(status)

            if not reason:
                errors.append(
                    f"Goal coverage item {index} has no reason."
                )

            if not isinstance(evidence_ids, list):
                errors.append(
                    f"Goal coverage item {index} has invalid evidence_task_ids."
                )
                continue

            for task_id in evidence_ids:
                normalized_id = str(task_id).strip()
                if normalized_id not in valid_task_ids:
                    errors.append(
                        f"Goal coverage item {index} cites unknown "
                        f"task ID: {normalized_id or 'empty'}."
                    )
                    continue

                cited_task_ids.add(normalized_id)

                if (
                    status == "MET"
                    and normalized_id not in completed_task_ids
                ):
                    errors.append(
                        f"Goal coverage item {index} marks MET using "
                        f"incomplete task {normalized_id}."
                    )

            if status in {"MET", "NOT_MET"} and not evidence_ids:
                errors.append(
                    f"Goal coverage item {index} requires evidence task IDs."
                )

        remaining = response.get("remaining_work")
        if not isinstance(remaining, list):
            errors.append("remaining_work must be an array.")
            remaining = []

        remaining = [
            self._normalized_text(item)
            for item in remaining
            if self._normalized_text(item)
        ]

        next_action = str(
            response.get("next_action", "")
        ).strip().upper()
        if next_action not in NEXT_ACTIONS:
            errors.append(
                f"Invalid next_action: {next_action or 'missing'}."
            )

        all_met = bool(normalized_statuses) and all(
            status == "MET"
            for status in normalized_statuses
        )
        any_met = any(
            status == "MET"
            for status in normalized_statuses
        )
        any_not_met = any(
            status in {"NOT_MET", "UNKNOWN"}
            for status in normalized_statuses
        )

        if verdict == "GOAL_ACHIEVED":
            if not deterministic["all_completed"]:
                errors.append(
                    "GOAL_ACHIEVED contradicts incomplete execution tasks."
                )
            if deterministic["failed_tasks"]:
                errors.append(
                    "GOAL_ACHIEVED contradicts failed or blocked tasks."
                )
            if not deterministic["has_completed_verify"]:
                errors.append(
                    "GOAL_ACHIEVED requires a completed VERIFY task."
                )
            if not deterministic["has_completed_code_review"]:
                errors.append(
                    "GOAL_ACHIEVED requires an approved semantic CODE_REVIEW task."
                )
            if deterministic["rollback_performed"]:
                errors.append(
                    "GOAL_ACHIEVED contradicts a rolled-back execution cycle."
                )
            if not all_met:
                errors.append(
                    "GOAL_ACHIEVED requires every criterion to be MET."
                )
            if remaining:
                errors.append(
                    "GOAL_ACHIEVED cannot contain remaining work."
                )
            if next_action != "PROCEED_TO_LEARN":
                errors.append(
                    "GOAL_ACHIEVED must proceed to LEARN."
                )

        if verdict == "PARTIALLY_ACHIEVED":
            if not any_met or not any_not_met:
                errors.append(
                    "PARTIALLY_ACHIEVED requires both met and unresolved criteria."
                )
            if not remaining:
                errors.append(
                    "PARTIALLY_ACHIEVED requires remaining work."
                )
            if next_action != "START_ANOTHER_CYCLE":
                errors.append(
                    "PARTIALLY_ACHIEVED must start another cycle."
                )

        if verdict == "NEEDS_ANOTHER_CYCLE":
            if not remaining:
                errors.append(
                    "NEEDS_ANOTHER_CYCLE requires remaining work."
                )
            if next_action != "START_ANOTHER_CYCLE":
                errors.append(
                    "NEEDS_ANOTHER_CYCLE must start another cycle."
                )

        if verdict == "FAILED":
            if not deterministic["failed_tasks"] and not any_not_met:
                errors.append(
                    "FAILED requires failed tasks or unmet goal criteria."
                )
            if next_action not in {"STOP", "START_ANOTHER_CYCLE"}:
                errors.append(
                    "FAILED requires STOP or START_ANOTHER_CYCLE."
                )

        if (
            deterministic["all_completed"]
            and not deterministic["failed_tasks"]
            and all_met
            and verdict != "GOAL_ACHIEVED"
        ):
            errors.append(
                "All verified tasks and criteria are complete; verdict "
                "must be GOAL_ACHIEVED."
            )

        return errors

    def _write_attempt_log(
        self,
        *,
        attempt: int,
        model: str,
        response: Dict[str, Any],
        validation_errors: Sequence[str],
    ) -> str:
        timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        path = self.logs_dir / (
            f"{timestamp}-evaluation-attempt-{attempt}.json"
        )
        path.write_text(
            json.dumps(
                {
                    "attempt": attempt,
                    "model": model,
                    "response": response,
                    "validation_errors": list(validation_errors),
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        return str(path)

    def _deterministic_success_result(
        self,
        *,
        snapshot: Dict[str, Any],
        deterministic: Dict[str, Any],
    ) -> EvaluationResult:
        tasks = snapshot["tasks"]
        by_type: Dict[str, List[str]] = {}
        for task in tasks:
            if task["status"] != "COMPLETED":
                continue
            by_type.setdefault(task["task_type"], []).append(task["task_id"])

        criteria = [
            EvaluationCriterion(
                criterion=(
                    "The current or repaired source implementation matches the "
                    "approved behavior, API, privacy, and scope constraints."
                ),
                status="MET",
                evidence_task_ids=[
                    *by_type.get("MODIFY_FILE", []),
                    *by_type.get("CODE_REVIEW", []),
                ],
                reason=(
                    "The focused semantic review approved the final source state; "
                    "any required repair was preserved as structured evidence."
                ),
            ),
            EvaluationCriterion(
                criterion="The explicitly approved project build succeeds.",
                status="MET",
                evidence_task_ids=by_type.get("BUILD", []),
                reason=(
                    "The approved Gradle task completed with recorded build and "
                    "artifact evidence."
                ),
            ),
            EvaluationCriterion(
                criterion=(
                    "Source hashes, change scope, build log, artifact hash, "
                    "archive integrity, and APK structure are verified."
                ),
                status="MET",
                evidence_task_ids=by_type.get("VERIFY", []),
                reason=(
                    "The deterministic verification task completed with no "
                    "failed checks."
                ),
            ),
        ]
        if by_type.get("DEVICE_VERIFY"):
            criteria.append(
                EvaluationCriterion(
                    criterion=(
                        "The approved grouped device/runtime behavior and "
                        "regression checks are verified."
                    ),
                    status="MET",
                    evidence_task_ids=by_type.get("DEVICE_VERIFY", []),
                    reason=(
                        "The grouped device task completed with preserved or live "
                        "runtime evidence, no accepted fatal crash, and every "
                        "applicable owner-observed requirement passing."
                    ),
                )
            )

        cited = sorted(
            {
                task_id
                for criterion in criteria
                for task_id in criterion.evidence_task_ids
                if task_id
            }
        )
        result = EvaluationResult(
            verdict="GOAL_ACHIEVED",
            summary=(
                (
                    "All approved desktop and grouped runtime engineering tasks "
                    "completed. The final source state passed semantic review, "
                    "the explicit build succeeded, deterministic source/artifact/"
                    "scope verification passed, and the approved device behavior "
                    "and regression checks passed."
                )
                if by_type.get("DEVICE_VERIFY")
                else
                (
                    "All approved desktop engineering tasks completed. The final "
                    "source state passed semantic review, the explicit build succeeded, "
                    "and deterministic source/artifact/scope verification passed."
                )
            ),
            goal_coverage=criteria,
            remaining_work=[],
            next_action="PROCEED_TO_LEARN",
            model="deterministic-evidence-evaluator",
            attempts=0,
            evidence_task_ids=cited,
        )
        result.log_path = self._write_attempt_log(
            attempt=0,
            model=result.model,
            response={
                "verdict": result.verdict,
                "summary": result.summary,
                "goal_coverage": [
                    {
                        "criterion": item.criterion,
                        "status": item.status,
                        "evidence_task_ids": item.evidence_task_ids,
                        "reason": item.reason,
                    }
                    for item in result.goal_coverage
                ],
                "remaining_work": [],
                "next_action": result.next_action,
            },
            validation_errors=[],
        )
        return result

    def evaluate(
        self,
        *,
        goal: str,
        queue: Any,
        plan: Optional[Any] = None,
        success_criteria: str = "",
    ) -> EvaluationResult:
        snapshot = self._queue_snapshot(queue)
        deterministic = self._deterministic_state(snapshot)

        verification_only = bool(
            getattr(plan, "verification_only", False)
        )
        source_contract_verified = bool(
            deterministic["has_completed_modify"]
            or deterministic["has_applied_source_changes"]
            or (
                verification_only
                and deterministic["has_reviewed_source_state"]
            )
        )
        fully_verified = bool(
            deterministic["all_completed"]
            and not deterministic["failed_tasks"]
            and source_contract_verified
            and deterministic["has_completed_build"]
            and deterministic["has_completed_verify"]
            and deterministic["has_completed_code_review"]
            and not deterministic["rollback_performed"]
        )
        if (
            self.prefer_deterministic_when_fully_verified
            and fully_verified
        ):
            return self._deterministic_success_result(
                snapshot=snapshot,
                deterministic=deterministic,
            )

        expected_outcome = self._normalized_text(
            getattr(plan, "expected_outcome", "")
        )
        plan_summary = self._normalized_text(
            getattr(plan, "summary", "")
        )

        original_prompt = self._build_prompt(
            goal=goal,
            expected_outcome=expected_outcome,
            success_criteria=success_criteria,
            plan_summary=plan_summary,
            snapshot=snapshot,
        )

        model = self.model_router.resolve(
            "evaluation",
            prompt=goal,
        )
        print(f"\nSelected evaluation model: {model}")

        previous_response: Dict[str, Any] = {}
        validation_errors: List[str] = []
        attempt_log = ""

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
                    max_tokens=2600,
                    temperature=0,
                    response_format=self._schema(),
                    model=model,
                    context_window=(8192 if attempt == 1 else 12288),
                )
                response = json.loads(raw)
            except Exception as error:
                response = {}
                validation_errors = [
                    f"Evaluation JSON protocol failure: {error}"
                ]
            else:
                validation_errors = self._validate(
                    response,
                    deterministic,
                )

            attempt_log = self._write_attempt_log(
                attempt=attempt,
                model=model,
                response=response,
                validation_errors=validation_errors,
            )

            if not validation_errors:
                coverage = [
                    EvaluationCriterion(
                        criterion=self._normalized_text(
                            item["criterion"]
                        ),
                        status=str(
                            item["status"]
                        ).strip().upper(),
                        evidence_task_ids=[
                            str(task_id).strip()
                            for task_id in item.get(
                                "evidence_task_ids",
                                [],
                            )
                        ],
                        reason=self._normalized_text(
                            item["reason"]
                        ),
                    )
                    for item in response["goal_coverage"]
                ]
                cited = sorted(
                    {
                        task_id
                        for item in coverage
                        for task_id in item.evidence_task_ids
                    }
                )

                return EvaluationResult(
                    verdict=str(
                        response["verdict"]
                    ).strip().upper(),
                    summary=self._normalized_text(
                        response["summary"]
                    ),
                    goal_coverage=coverage,
                    remaining_work=[
                        self._normalized_text(item)
                        for item in response["remaining_work"]
                        if self._normalized_text(item)
                    ],
                    next_action=str(
                        response["next_action"]
                    ).strip().upper(),
                    model=model,
                    attempts=attempt,
                    evidence_task_ids=cited,
                    log_path=attempt_log,
                )

            previous_response = response

        raise RuntimeError(
            "Evaluation failed deterministic validation:\n"
            + "\n".join(
                f"- {error}"
                for error in validation_errors
            )
            + f"\nAttempt log: {attempt_log}"
        )

    @staticmethod
    def generate_report(result: EvaluationResult) -> str:
        lines = [
            "=" * 70,
            "PHASE 5 — EVALUATION RESULT",
            "=" * 70,
            f"Verdict     : {result.verdict}",
            f"Next Action : {result.next_action}",
            f"Model       : {result.model}",
            f"Attempts    : {result.attempts}",
            "",
            "SUMMARY",
            "-" * 70,
            result.summary,
            "",
            "GOAL COVERAGE",
            "-" * 70,
        ]

        for item in result.goal_coverage:
            evidence = (
                ", ".join(item.evidence_task_ids)
                or "None"
            )
            lines.extend(
                [
                    f"[{item.status}] {item.criterion}",
                    f"Evidence: {evidence}",
                    f"Reason  : {item.reason}",
                ]
            )

        lines.extend(
            [
                "",
                "REMAINING WORK",
                "-" * 70,
            ]
        )

        if result.remaining_work:
            lines.extend(
                f"- {item}"
                for item in result.remaining_work
            )
        else:
            lines.append("- None")

        lines.extend(
            [
                "",
                f"Evaluation log: {result.log_path}",
            ]
        )
        return "\n".join(lines)


def _live_smoke_test() -> int:
    from integrations.model_router import ModelRouter
    from integrations.openwebui_client import OpenWebUIClient

    with open("config.json", "r", encoding="utf-8") as file:
        config = json.load(file)

    router = ModelRouter()
    client = OpenWebUIClient(
        base_url=config["base_url"],
        email=config["email"],
        password=config["password"],
    )
    client.authenticate()

    task = lambda task_id, task_type, evidence: SimpleNamespace(
        task_id=task_id,
        task_type=SimpleNamespace(value=task_type),
        status=SimpleNamespace(value="COMPLETED"),
        description=f"Completed {task_type.lower()} task.",
        evidence=evidence,
        error="",
        requires_phone=False,
    )

    queue = SimpleNamespace(
        status="COMPLETED",
        tasks=[
            task(
                "T001",
                "READ_SOURCE",
                ["Verified current source hash."],
            ),
            task(
                "T002",
                "GIT_CHECKPOINT",
                ["Created verified checkpoint."],
            ),
            task(
                "T003",
                "MODIFY_FILE",
                ["Applied one validated source change."],
            ),
            task(
                "T004",
                "BUILD",
                [
                    "Gradle exit code 0.",
                    "APK generated and SHA-256 recorded.",
                ],
            ),
            task(
                "T005",
                "VERIFY",
                [
                    "Source hash matched.",
                    "BUILD SUCCESSFUL.",
                    "APK hash and structure verified.",
                ],
            ),
        ],
    )
    plan = SimpleNamespace(
        summary=(
            "Apply one small source change and verify the desktop build."
        ),
        expected_outcome=(
            "The source modification exists and the APK is verified."
        ),
    )

    engine = EvaluationEngine(client, router)

    try:
        result = engine.evaluate(
            goal=(
                "Apply one small source change and complete desktop-only "
                "source, build, artifact, and hash verification."
            ),
            queue=queue,
            plan=plan,
            success_criteria=(
                "All five tasks must complete and desktop verification "
                "must pass."
            ),
        )
        print()
        print(engine.generate_report(result))
        return 0 if result.verdict == "GOAL_ACHIEVED" else 1
    finally:
        client.unload_all_models()


def _main() -> int:
    parser = argparse.ArgumentParser(
        description="AI Engineering Workspace Evaluation Engine"
    )
    parser.add_argument(
        "--live-smoke-test",
        action="store_true",
        help=(
            "Run one live Qwen evaluation against a completed synthetic "
            "engineering evidence set."
        ),
    )
    args = parser.parse_args()

    if args.live_smoke_test:
        return _live_smoke_test()

    parser.error("Use --live-smoke-test.")
    return 2


if __name__ == "__main__":
    raise SystemExit(_main())
