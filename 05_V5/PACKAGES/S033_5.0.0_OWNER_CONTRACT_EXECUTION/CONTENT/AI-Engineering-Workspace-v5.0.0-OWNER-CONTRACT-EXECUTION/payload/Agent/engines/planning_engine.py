from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class ImplementationPlan:
    goal: str
    summary: str = ""
    target_files: List[str] = field(default_factory=list)
    implementation_tasks: List[Any] = field(default_factory=list)
    verification_plan: List[str] = field(default_factory=list)
    rollback_plan: List[str] = field(default_factory=list)
    risks: List[str] = field(default_factory=list)
    expected_outcome: str = ""
    estimated_impact: str = "UNKNOWN"
    change_required: bool = True
    verification_only: bool = False
    ready_for_review: bool = False


class PlanningEngine:
    def __init__(self):
        self.plan: Optional[ImplementationPlan] = None

    def begin(self, goal, summary=""):
        self.plan = ImplementationPlan(goal=goal, summary=summary)
        return self.plan

    def build_from_dict(
        self,
        goal: str,
        data: Dict[str, Any],
    ) -> ImplementationPlan:
        plan = self.begin(goal, str(data.get("summary", "")).strip())
        plan.change_required = bool(
            data.get("change_required", True)
        )
        plan.verification_only = bool(
            data.get("verification_only", False)
        )

        for item in data.get("target_files", []):
            self.add_target_file(str(item))
        for item in data.get("implementation_tasks", []):
            self.add_task(item)
        for item in data.get("verification_plan", []):
            self.add_verification_step(str(item))
        for item in data.get("rollback_plan", []):
            self.add_rollback_step(str(item))
        for item in data.get("risks", []):
            self.add_risk(str(item))

        self.set_expected_outcome(str(data.get("expected_outcome", "")).strip())
        self.set_estimated_impact(str(data.get("estimated_impact", "UNKNOWN")))
        self.evaluate()
        return plan

    def _require_plan(self) -> ImplementationPlan:
        if self.plan is None:
            raise RuntimeError("Planning Engine has not been initialized.")
        return self.plan

    def add_target_file(self, filepath):
        plan = self._require_plan()
        if filepath not in plan.target_files:
            plan.target_files.append(filepath)

    def add_task(self, task):
        if isinstance(task, dict):
            normalized = dict(task)
            normalized["description"] = str(
                normalized.get("description", "")
            ).strip()
            if not normalized["description"]:
                return
            self._require_plan().implementation_tasks.append(normalized)
            return
        text = str(task).strip()
        if text:
            self._require_plan().implementation_tasks.append(text)

    def set_expected_outcome(self, text):
        self._require_plan().expected_outcome = text

    def get_plan(self):
        return self.plan

    def add_verification_step(self, step):
        self._require_plan().verification_plan.append(step)

    def add_rollback_step(self, step):
        self._require_plan().rollback_plan.append(step)

    def add_risk(self, risk):
        self._require_plan().risks.append(risk)

    def set_estimated_impact(self, impact):
        impact = impact.upper()
        if impact not in {"LOW", "MEDIUM", "HIGH"}:
            impact = "UNKNOWN"
        self._require_plan().estimated_impact = impact

    def evaluate(self):
        plan = self._require_plan()
        if plan.verification_only:
            plan.ready_for_review = bool(
                not plan.change_required
                and plan.target_files
                and not plan.implementation_tasks
                and plan.verification_plan
                and plan.expected_outcome
            )
        else:
            plan.ready_for_review = bool(
                plan.change_required
                and plan.target_files
                and plan.implementation_tasks
                and plan.verification_plan
                and plan.rollback_plan
            )
        return plan.ready_for_review

    def reset(self):
        self.plan = None

    def generate_report(self):
        plan = self._require_plan()
        report = ["=" * 70, "IMPLEMENTATION PLAN", "=" * 70]

        sections = [
            ("GOAL", [plan.goal]),
            ("SUMMARY", [plan.summary] if plan.summary else []),
            (
                "EXECUTION MODE",
                [
                    "VERIFY_ONLY"
                    if plan.verification_only
                    else "CHANGE"
                ],
            ),
            ("TARGET FILES", plan.target_files),
            ("IMPLEMENTATION TASKS", plan.implementation_tasks),
            ("EXPECTED OUTCOME", [plan.expected_outcome] if plan.expected_outcome else []),
            ("VERIFICATION PLAN", plan.verification_plan),
            ("ROLLBACK PLAN", plan.rollback_plan),
            ("RISKS", plan.risks),
            ("ESTIMATED IMPACT", [plan.estimated_impact]),
            ("READY FOR REVIEW", [str(plan.ready_for_review)]),
        ]

        scalar_sections = {
            "GOAL",
            "SUMMARY",
            "EXECUTION MODE",
            "EXPECTED OUTCOME",
            "ESTIMATED IMPACT",
            "READY FOR REVIEW",
        }

        for title, items in sections:
            report.extend(["", title, "-" * 70])
            if items:
                if title in scalar_sections:
                    report.extend(items)
                else:
                    for item in items:
                        if isinstance(item, dict):
                            report.append(
                                "- " + str(
                                    item.get("description")
                                    or item.get("summary")
                                    or item.get("action")
                                    or item
                                )
                            )
                        else:
                            report.append(f"- {item}")
            else:
                report.append("- None")

        return "\n".join(report)

    def print_report(self):
        print(self.generate_report())

    def export_report(self, filepath):
        with open(filepath, "w", encoding="utf-8") as file:
            file.write(self.generate_report())
