from dataclasses import dataclass, field


@dataclass
class ReviewResult:

    risk_score: int = 0

    risk_level: str = "LOW"

    review_required: bool = False

    status: str = "APPROVED"

    findings: list = field(default_factory=list)

    recommendations: list = field(default_factory=list)

    blocked_reasons: list = field(default_factory=list)


class ReviewEngine:

    def __init__(self):

        self.result = ReviewResult()


    # ------------------------------------------
    # Reset
    # ------------------------------------------

    def reset(self):

        self.result = ReviewResult()


    # ------------------------------------------
    # Add Finding
    # ------------------------------------------

    def add_finding(

        self,
        text

    ):

        self.result.findings.append(text)


    # ------------------------------------------
    # Add Recommendation
    # ------------------------------------------

    def add_recommendation(

        self,
        text

    ):

        self.result.recommendations.append(text)


    # ------------------------------------------
    # Add Block Reason
    # ------------------------------------------

    def block(

        self,
        reason

    ):

        self.result.blocked_reasons.append(reason)

        self.result.status = "BLOCKED"


    # ------------------------------------------
    # Risk Score
    # ------------------------------------------

    def calculate_risk(

        self,
        plan

    ):

        self.reset()

        score = 0

        file_count = len(plan.target_files)

        task_count = len(plan.implementation_tasks)
        verification_only = bool(
            getattr(plan, "verification_only", False)
        )


        # ------------------------------------------
        # Files Modified
        # ------------------------------------------

        if file_count <= 2:

            score += 10

        elif file_count <= 5:

            score += 25

        else:

            score += 45


        # ------------------------------------------
        # Tasks
        # ------------------------------------------

        if task_count <= 3:

            score += 10

        elif task_count <= 8:

            score += 20

        else:

            score += 35


        # ------------------------------------------
        # Rollback
        # ------------------------------------------

        if len(plan.rollback_plan) == 0 and not verification_only:

            score += 25

            self.add_finding(

                "No rollback strategy defined."

            )


        # ------------------------------------------
        # Verification
        # ------------------------------------------

        if len(plan.verification_plan) == 0:

            score += 20

            self.add_finding(

                "No verification strategy defined."

            )


        self.result.risk_score = score


        # ------------------------------------------
        # Risk Level
        # ------------------------------------------

        if score < 30:

            self.result.risk_level = "LOW"

            self.result.review_required = False

        elif score < 70:

            self.result.risk_level = "MEDIUM"

            self.result.review_required = True

        else:

            self.result.risk_level = "HIGH"

            self.result.review_required = True


        return self.result


    # ------------------------------------------
    # Validate Plan
    # ------------------------------------------

    def validate(

        self,
        plan,
        analysis=None,

    ):

        if not plan.ready_for_review:

            self.block(

                "Implementation plan is incomplete."

            )


        if len(plan.target_files) == 0:

            self.block(

                "No target files selected."

            )


        verification_only = bool(
            getattr(plan, "verification_only", False)
        )

        if (
            len(plan.implementation_tasks) == 0
            and not verification_only
        ):

            self.block(

                "No implementation tasks defined."

            )

        if (
            verification_only
            and len(plan.verification_plan) == 0
        ):

            self.block(

                "Verification-only plan has no verification steps."

            )

        if analysis is not None and not verification_only:

            confidence = str(
                getattr(analysis, "confidence", "LOW")
            ).upper()

            if confidence == "LOW":

                self.block(

                    "LOW-confidence change decisions cannot reach owner approval."

                )

            if not list(getattr(analysis, "root_cause", []) or []):

                self.block(

                    "Change decision has no explicit root cause."

                )

            if not list(getattr(analysis, "risks", []) or []):

                self.block(

                    "Change analysis has no recorded regression risk."

                )

            if list(getattr(analysis, "assumptions", []) or []):

                self.block(

                    "Change decision still contains unresolved assumptions."

                )

            if list(getattr(analysis, "unknowns", []) or []):

                self.block(

                    "Change decision still contains unresolved unknowns."

                )

            if not list(getattr(plan, "risks", []) or []):

                self.block(

                    "Change plan has no recorded implementation risk."

                )


        if self.result.status != "BLOCKED":

            self.result.status = "APPROVED"


        return self.result


    # ------------------------------------------
    # Generate Review Report
    # ------------------------------------------

    def generate_report(self):

        report = []

        report.append("=" * 70)
        report.append("ENGINEERING REVIEW")
        report.append("=" * 70)

        report.append("")
        report.append("STATUS")
        report.append("-" * 70)
        report.append(self.result.status)

        report.append("")
        report.append("RISK SCORE")
        report.append("-" * 70)
        report.append(str(self.result.risk_score))

        report.append("")
        report.append("RISK LEVEL")
        report.append("-" * 70)
        report.append(self.result.risk_level)

        report.append("")
        report.append("ENGINEERING REVIEW REQUIRED")
        report.append("-" * 70)
        report.append(str(self.result.review_required))

        report.append("")
        report.append("FINDINGS")
        report.append("-" * 70)

        if self.result.findings:

            for finding in self.result.findings:

                report.append(f"- {finding}")

        else:

            report.append("- None")


        report.append("")
        report.append("RECOMMENDATIONS")
        report.append("-" * 70)

        if self.result.recommendations:

            for recommendation in self.result.recommendations:

                report.append(f"- {recommendation}")

        else:

            report.append("- None")


        report.append("")
        report.append("BLOCKED REASONS")
        report.append("-" * 70)

        if self.result.blocked_reasons:

            for reason in self.result.blocked_reasons:

                report.append(f"- {reason}")

        else:

            report.append("- None")


        report.append("")
        report.append("FINAL DECISION")
        report.append("-" * 70)

        if self.result.status == "APPROVED":

            if self.result.review_required:

                report.append(
                    "Proceed after engineering review."
                )

            else:

                report.append(
                    "Proceed directly to approval gate."
                )

        elif self.result.status == "BLOCKED":

            report.append(
                "Execution blocked until issues are resolved."
            )

        else:

            report.append(
                "Plan requires further engineering changes."
            )

        return "\n".join(report)


    # ------------------------------------------
    # Print Report
    # ------------------------------------------

    def print_report(self):

        print(

            self.generate_report()

        )


    # ------------------------------------------
    # Export Report
    # ------------------------------------------

    def export_report(

        self,
        filepath

    ):

        with open(

            filepath,

            "w",

            encoding="utf-8"

        ) as file:

            file.write(

                self.generate_report()

            )


    # ------------------------------------------
    # Get Result
    # ------------------------------------------

    def get_result(self):

        return self.result