from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional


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

        if not records:
            self.stop("No readable decision evidence was selected.")
            return FoundationCycleResult(
                outcome="BLOCKED",
                evidence_records=records,
            )

        print("\nDecision evidence selected for Qwen:")
        for record in records:
            detail = (
                f"{record.evidence_id} | {record.path} | "
                f"{len(record.lines)} line(s)"
            )
            if record.truncated:
                detail += f" of {record.total_lines}"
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

            package = collaboration.request_decision_package(
                project_context,
                self.evidence,
                self.goal,
                records,
                feedback,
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

        if not self.analysis.ready_for_planning:
            self.stop("Engineering analysis is not ready for planning.")
            return FoundationCycleResult(
                outcome="BLOCKED",
                attempts=attempts,
                evidence_records=records,
                package=package,
            )

        if not bool(plan_data.get("change_required", True)):
            self.stop_reason = (
                "No implementation change is justified by current evidence."
            )
            self.phase = WorkspacePhase.STOP
            self.finished = True
            return FoundationCycleResult(
                outcome="NO_CHANGE",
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
        self.review = review_engine.validate(self.plan)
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
            self.stop_reason = (
                "Plan approved. Execution is intentionally unavailable "
                "in the v1.0 Foundation vertical slice."
            )
        else:
            self.stop_reason = "Plan rejected by Project Owner."

        self.phase = WorkspacePhase.STOP
        self.finished = True

    def stop(self, reason: str) -> None:
        self.phase = WorkspacePhase.STOP
        self.stop_reason = reason
        self.finished = True

    def build_report(self) -> Dict[str, Any]:
        self.report = {
            "goal": self.goal,
            "phase": self.current_phase(),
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
        }
        return self.report

    def print_status(self) -> None:
        print("\n" + "=" * 70)
        print("AI ENGINEERING WORKSPACE — WORKFLOW STATUS")
        print("=" * 70)
        print(f"Current Phase : {self.current_phase()}")
        print(f"Goal          : {self.goal}")
        print(f"Evidence      : {'Loaded' if self.evidence else 'Missing'}")
        print(f"Analysis      : {'Ready' if self.analysis else 'Missing'}")
        print(f"Plan          : {'Ready' if self.plan else 'Missing'}")
        print(f"Review        : {'Ready' if self.review else 'Missing'}")
        print(f"Review Needed : {self.review_required}")
        print(f"Approved      : {self.approved}")
        print(f"Stop Reason   : {self.stop_reason or 'None'}")
        print("=" * 70)

    def reset(self) -> None:
        self.goal = ""
        self.rules = ""
        self.constraints = ""
        self.success_criteria = ""
        self.phase = WorkspacePhase.UNDERSTAND
        self.evidence: Optional[Dict[str, Any]] = None
        self.analysis = None
        self.plan = None
        self.review = None
        self.review_required = False
        self.approved = False
        self.finished = False
        self.stop_reason = ""
        self.report: Dict[str, Any] = {}
