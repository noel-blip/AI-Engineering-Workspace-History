from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional

from support.owner_contract import (
    OwnerContractError,
    compile_owner_contract,
    is_owner_approved_contract,
)


class WorkspacePhase(Enum):
    UNDERSTAND = "UNDERSTAND"
    DECIDE = "DECIDE"
    EXECUTE = "EXECUTE"
    BUILD_VERIFY = "BUILD & VERIFY"
    EVALUATE = "EVALUATE"
    LEARN = "LEARN"
    COMPLETE = "COMPLETE"
    STOP = "STOP"


@dataclass
class FoundationCycleResult:
    outcome: str
    attempts: int = 0
    validation_errors: List[str] = field(default_factory=list)
    evidence_records: List[Any] = field(default_factory=list)
    package: Optional[Dict[str, Any]] = None


class Orchestrator:
    """Coordinates phase order, validation retries, approval, and stopping."""

    def __init__(self, max_decision_attempts: int = 2):
        self.max_decision_attempts = max(1, max_decision_attempts)
        self.reset()

    def configure(
        self,
        goal: str,
        rules: str = "",
        constraints: str = "",
        success_criteria: str = "",
    ) -> None:
        self.goal = goal
        self.rules = rules
        self.constraints = constraints
        self.success_criteria = success_criteria

    def current_phase(self) -> str:
        return self.phase.value

    def run_foundation_cycle(
        self,
        *,
        project_path: str,
        project_context: str,
        investigation_runner,
        collaboration,
        analysis_engine,
        planning_engine,
        review_engine,
    ) -> FoundationCycleResult:
        if self.phase != WorkspacePhase.UNDERSTAND:
            raise RuntimeError(
                f"Foundation cycle cannot start in {self.current_phase()}."
            )

        if is_owner_approved_contract(self.goal):
            try:
                contract = compile_owner_contract(project_path, self.goal)
            except OwnerContractError as error:
                self.stop("Owner-contract preflight blocked safely: " + str(error))
                return FoundationCycleResult(
                    outcome="BLOCKED",
                    validation_errors=[str(error)],
                )

            self.evidence = contract.evidence
            package = contract.decision_package()
            self.phase = WorkspacePhase.DECIDE
            print("\nOWNER-CONTRACT MODE")
            print("- Exact target scope compiled deterministically.")
            print("- Generic evidence ranking and DECIDE models: BYPASSED")
            for item in self.evidence.get("files", []):
                role = str(item.get("role", "evidence"))
                print(f"- {role}: {item.get('relative_path', '')}")

            self.analysis = analysis_engine.build_from_dict(
                self.goal, package.get("analysis", {})
            )
            self.plan = planning_engine.build_from_dict(
                self.goal, package.get("plan", {})
            )
            if not self.analysis.ready_for_planning:
                self.stop("Owner-contract analysis is incomplete.")
                return FoundationCycleResult(
                    outcome="BLOCKED", package=package
                )
            if not self.plan.ready_for_review:
                self.stop("Owner-contract plan is incomplete.")
                return FoundationCycleResult(
                    outcome="BLOCKED", package=package
                )
            review_engine.calculate_risk(self.plan)
            self.review = review_engine.validate(self.plan, self.analysis)
            self.review_required = bool(self.review.review_required)
            if self.review.status == "BLOCKED":
                self.stop("Review Engine blocked the owner-contract plan.")
                return FoundationCycleResult(
                    outcome="BLOCKED", package=package
                )
            self.phase = WorkspacePhase.STOP
            self.outcome = "AWAITING_APPROVAL"
            self.stop_reason = "Exact owner contract compiled and ready for execution."
            return FoundationCycleResult(
                outcome="AWAITING_APPROVAL",
                attempts=0,
                evidence_records=[],
                package=package,
            )

        self.evidence = investigation_runner(project_path, self.goal)
        required_keys = {"goal", "files", "summary", "context"}
        missing = required_keys.difference(self.evidence.keys())

        if missing:
            self.stop(
                "Investigation output is incompatible. Missing keys: "
                + ", ".join(sorted(missing))
            )
            return FoundationCycleResult(outcome="BLOCKED")

        records = collaboration.prepare_evidence(
            project_path,
            self.evidence,
            self.goal,
        )

        investigation_errors = list(
            self.evidence.get("adequacy_errors", [])
            if isinstance(self.evidence, dict)
            else []
        )
        selection_errors = collaboration.validate_evidence_adequacy(
            records,
            self.goal,
        )
        adequacy_errors = []
        for error in investigation_errors + selection_errors:
            normalized = str(error).strip()
            if normalized and normalized not in adequacy_errors:
                adequacy_errors.append(normalized)

        if adequacy_errors:
            self.stop(
                "Evidence adequacy gate blocked DECIDE: "
                + " | ".join(adequacy_errors)
            )
            return FoundationCycleResult(
                outcome="BLOCKED",
                validation_errors=adequacy_errors,
                evidence_records=records,
            )

        print("\nDecision evidence selected for Qwen:")
        for record in records:
            detail = (
                f"{record.evidence_id} | {record.path} | "
                f"source lines {record.source_line_start}-"
                f"{record.source_line_end} of {record.total_lines} | "
                f"relevance={record.relevance_score} | "
                f"coverage={','.join(record.coverage_tags) or 'supporting'} | "
                f"{record.selection_reason}"
            )
            print(f"- {detail}")

        self.phase = WorkspacePhase.DECIDE
        validation_errors: List[str] = []
        package: Optional[Dict[str, Any]] = None
        attempts = 0

        for attempts in range(1, self.max_decision_attempts + 1):
            feedback = "\n".join(f"- {error}" for error in validation_errors)

            if attempts == 1:
                print("\nGenerating evidence-grounded decision package...")
            else:
                print(
                    "\nRetrying structured decision with exact "
                    "validation feedback..."
                )

            try:
                package = collaboration.request_decision_package(
                    project_context,
                    self.evidence,
                    self.goal,
                    records,
                    feedback,
                )
            except RuntimeError as error:
                message = str(error).strip()
                self.stop(
                    "DECIDE transport/protocol blocked safely: "
                    + message
                )
                return FoundationCycleResult(
                    outcome="BLOCKED",
                    attempts=attempts,
                    validation_errors=[message],
                    evidence_records=records,
                    package=package,
                )

            validation_errors = collaboration.validate_decision_package(
                package,
                records,
                self.goal,
            )

            if not validation_errors:
                break

        if package is None or validation_errors:
            self.stop("Decision package failed evidence validation.")
            return FoundationCycleResult(
                outcome="BLOCKED",
                attempts=attempts,
                validation_errors=validation_errors,
                evidence_records=records,
                package=package,
            )

        analysis_data = package.get("analysis", {})
        plan_data = package.get("plan", {})

        self.analysis = analysis_engine.build_from_dict(
            self.goal,
            analysis_data,
        )

        change_required = bool(plan_data.get("change_required", True))
        verification_only = bool(
            plan_data.get("verification_only", False)
        )

        guard = package.get("decision_guard", {})
        if (
            isinstance(guard, dict)
            and guard.get("action") == "DETERMINISTIC_STALE_RUNTIME_EVIDENCE_BLOCK"
            and not change_required
            and not verification_only
        ):
            decision_reason = str(
                plan_data.get(
                    "decision_reason",
                    "Runtime evidence predates the current source state.",
                )
            ).strip()
            self.stop(
                "Blocked stale runtime evidence: "
                + (decision_reason or "Runtime evidence predates the current source state.")
            )
            return FoundationCycleResult(
                outcome="BLOCKED",
                attempts=attempts,
                evidence_records=records,
                package=package,
            )

        # A verified no-change decision is terminal only when the owner did
        # not request build/verification/evaluation/learning execution.
        # It does not require an implementation strategy or a plan.
        if not change_required and not verification_only:
            decision_reason = str(
                plan_data.get(
                    "decision_reason",
                    "No implementation change is justified by current evidence.",
                )
            ).strip()

            self.outcome = "VERIFIED_NO_CHANGE"
            self.stop_reason = (
                "Verified no-change: "
                + (
                    decision_reason
                    or "No implementation change is justified by current evidence."
                )
            )
            self.phase = WorkspacePhase.COMPLETE
            self.finished = True
            return FoundationCycleResult(
                outcome="NO_CHANGE",
                attempts=attempts,
                evidence_records=records,
                package=package,
            )

        # Only change-required decisions must be ready for planning.
        if not self.analysis.ready_for_planning:
            self.stop("Engineering analysis is not ready for planning.")
            return FoundationCycleResult(
                outcome="BLOCKED",
                attempts=attempts,
                evidence_records=records,
                package=package,
            )

        self.plan = planning_engine.build_from_dict(self.goal, plan_data)

        if not self.plan.ready_for_review:
            self.stop("Implementation plan is incomplete.")
            return FoundationCycleResult(
                outcome="BLOCKED",
                attempts=attempts,
                evidence_records=records,
                package=package,
            )

        review_engine.calculate_risk(self.plan)
        self.review = review_engine.validate(
            self.plan,
            self.analysis,
        )
        self.review_required = bool(self.review.review_required)

        if self.review.status == "BLOCKED":
            self.stop("Review Engine blocked the implementation plan.")
            return FoundationCycleResult(
                outcome="BLOCKED",
                attempts=attempts,
                evidence_records=records,
                package=package,
            )

        self.phase = WorkspacePhase.STOP
        self.outcome = "AWAITING_APPROVAL"
        self.stop_reason = "Awaiting Project Owner approval."

        return FoundationCycleResult(
            outcome="AWAITING_APPROVAL",
            attempts=attempts,
            evidence_records=records,
            package=package,
        )

    def approve(self, approved: bool) -> None:
        self.approved = bool(approved)

        if self.approved:
            self.outcome = "APPROVED"
            self.phase = WorkspacePhase.EXECUTE
            self.stop_reason = (
                "Plan approved. Execution queue is ready to be prepared."
            )
            self.finished = False
        else:
            self.outcome = "REJECTED"
            self.stop_reason = "Plan rejected by Project Owner."
            self.phase = WorkspacePhase.STOP
            self.finished = True

    def prepare_execution(self, execution_engine):
        if not self.approved:
            raise RuntimeError(
                "Execution queue cannot be prepared before approval."
            )

        if self.plan is None:
            self.stop("Execution queue cannot be prepared without a plan.")
            return None

        try:
            queue = execution_engine.create_queue(self.plan)
        except Exception as error:
            self.stop(f"Execution queue preparation failed: {error}")
            return None

        self.execution_queue = queue
        self.phase = WorkspacePhase.EXECUTE
        self.outcome = "EXECUTION_QUEUE_READY"
        self.stop_reason = (
            f"Execution queue prepared with {len(queue.tasks)} task(s). "
            "Awaiting desktop execution approval."
        )
        self.finished = True
        return queue

    def record_execution_status(self, status: str) -> None:
        normalized = str(status).strip().upper()

        if normalized == "COMPLETED":
            self.phase = WorkspacePhase.BUILD_VERIFY
            self.outcome = "PHASE_4_VERIFIED"
            self.stop_reason = (
                "Desktop implementation, build, artifact verification, "
                "and source verification completed successfully. "
                "Awaiting Evaluation Engine."
            )
            self.finished = True
            return

        if normalized in {
            "WAITING_FOR_ADB_ENGINE",
            "WAITING_FOR_DEVICE_VERIFICATION",
        }:
            self.phase = WorkspacePhase.BUILD_VERIFY
            self.outcome = "AWAITING_DEVICE_VERIFICATION"
            self.stop_reason = (
                "All non-device work completed. One grouped phone "
                "verification block is now required."
            )
            self.finished = False
            return

        if normalized in {"FAILED", "BLOCKED"}:
            self.phase = WorkspacePhase.STOP
            self.outcome = normalized
            self.stop_reason = (
                f"Execution stopped with status: {normalized}."
            )
            self.finished = True
            return

        self.phase = WorkspacePhase.EXECUTE
        self.outcome = normalized or "EXECUTION_PAUSED"
        self.stop_reason = (
            f"Execution paused with status: "
            f"{normalized or 'UNKNOWN'}."
        )
        self.finished = False

    def record_evaluation(self, result) -> None:
        self.evaluation = result
        verdict = str(result.verdict).strip().upper()

        if verdict == "GOAL_ACHIEVED":
            self.phase = WorkspacePhase.LEARN
            self.outcome = "GOAL_ACHIEVED"
            self.stop_reason = (
                "Phase 5 evaluation confirmed the engineering goal. "
                "Awaiting Learning Engine."
            )
            self.finished = True
            return

        if verdict in {
            "PARTIALLY_ACHIEVED",
            "NEEDS_ANOTHER_CYCLE",
        }:
            self.phase = WorkspacePhase.EVALUATE
            self.outcome = verdict
            self.stop_reason = (
                "Evaluation completed. Another engineering cycle is "
                "required before learning can finalize the task."
            )
            self.finished = True
            return

        self.phase = WorkspacePhase.STOP
        self.outcome = "FAILED"
        self.stop_reason = (
            "Evaluation concluded that the engineering goal failed."
        )
        self.finished = True

    def record_learning(self, result) -> None:
        self.learning = result

        if not getattr(result, "success", False):
            self.phase = WorkspacePhase.STOP
            self.outcome = "LEARNING_FAILED"
            self.stop_reason = (
                "Learning Engine did not preserve verified knowledge."
            )
            self.finished = True
            return

        self.phase = WorkspacePhase.COMPLETE
        self.outcome = "COMPLETE"
        self.stop_reason = (
            "All six engineering phases completed successfully. "
            "Permanent documentation and the engineering learning report "
            "were updated with verified evidence."
        )
        self.finished = True

    def stop(self, reason: str) -> None:
        self.phase = WorkspacePhase.STOP
        self.outcome = "BLOCKED"
        self.stop_reason = reason
        self.finished = True

    def build_report(self) -> Dict[str, Any]:
        self.report = {
            "goal": self.goal,
            "phase": self.current_phase(),
            "outcome": self.outcome,
            "rules": self.rules,
            "constraints": self.constraints,
            "success_criteria": self.success_criteria,
            "review_required": self.review_required,
            "approved": self.approved,
            "finished": self.finished,
            "stop_reason": self.stop_reason,
            "has_evidence": self.evidence is not None,
            "has_analysis": self.analysis is not None,
            "has_plan": self.plan is not None,
            "has_review": self.review is not None,
            "has_execution_queue": self.execution_queue is not None,
            "has_evaluation": self.evaluation is not None,
            "has_learning": self.learning is not None,
            "evaluation_verdict": (
                self.evaluation.verdict
                if self.evaluation is not None
                else ""
            ),
            "execution_task_count": (
                len(self.execution_queue.tasks)
                if self.execution_queue is not None
                else 0
            ),
        }
        return self.report

    def print_status(self) -> None:
        print("\n" + "=" * 70)
        print("AI ENGINEERING WORKSPACE — WORKFLOW STATUS")
        print("=" * 70)
        print(f"Current Phase : {self.current_phase()}")
        print(f"Outcome       : {self.outcome}")
        print(f"Goal          : {self.goal}")
        print(f"Evidence      : {'Loaded' if self.evidence else 'Missing'}")
        print(f"Analysis      : {'Ready' if self.analysis else 'Missing'}")
        print(f"Plan          : {'Ready' if self.plan else 'Missing'}")
        print(f"Review        : {'Ready' if self.review else 'Missing'}")
        print(
            "Execution Q.  : "
            + (
                f"{len(self.execution_queue.tasks)} task(s)"
                if self.execution_queue is not None
                else "Missing"
            )
        )
        print(
            "Evaluation    : "
            + (
                self.evaluation.verdict
                if self.evaluation is not None
                else "Missing"
            )
        )
        print(
            "Learning      : "
            + (
                "Complete"
                if self.learning is not None
                and getattr(self.learning, "success", False)
                else "Missing"
            )
        )
        print(f"Review Needed : {self.review_required}")
        print(f"Approved      : {self.approved}")
        print(f"Outcome Reason: {self.stop_reason or 'None'}")
        print("=" * 70)

    def reset(self) -> None:
        self.goal = ""
        self.rules = ""
        self.constraints = ""
        self.success_criteria = ""
        self.phase = WorkspacePhase.UNDERSTAND
        self.outcome = "IN_PROGRESS"
        self.evidence: Optional[Dict[str, Any]] = None
        self.analysis = None
        self.plan = None
        self.review = None
        self.execution_queue = None
        self.evaluation = None
        self.learning = None
        self.review_required = False
        self.approved = False
        self.finished = False
        self.stop_reason = ""
        self.report: Dict[str, Any] = {}
