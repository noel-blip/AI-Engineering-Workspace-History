from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class EngineeringAnalysis:
    goal: str
    evidence_summary: str = ""
    root_cause: List[str] = field(default_factory=list)
    risks: List[str] = field(default_factory=list)
    tradeoffs: List[str] = field(default_factory=list)
    implementation_strategy: List[str] = field(default_factory=list)
    assumptions: List[str] = field(default_factory=list)
    unknowns: List[str] = field(default_factory=list)
    confidence: str = "LOW"
    ready_for_planning: bool = False


class EngineeringAnalysisEngine:
    def __init__(self):
        self.analysis: Optional[EngineeringAnalysis] = None

    def begin(self, goal, evidence_summary):
        self.analysis = EngineeringAnalysis(
            goal=goal,
            evidence_summary=evidence_summary,
        )
        return self.analysis

    def build_from_dict(
        self,
        goal: str,
        data: Dict[str, Any],
    ) -> EngineeringAnalysis:
        analysis = self.begin(
            goal,
            str(data.get("evidence_summary", "")).strip(),
        )

        for item in data.get("root_cause", []):
            self.add_root_cause(str(item))
        for item in data.get("risks", []):
            self.add_risk(str(item))
        for item in data.get("tradeoffs", []):
            self.add_tradeoff(str(item))
        for item in data.get("implementation_strategy", []):
            self.add_strategy(str(item))
        for item in data.get("assumptions", []):
            self.add_assumption(str(item))
        for item in data.get("unknowns", []):
            self.add_unknown(str(item))

        self.set_confidence(str(data.get("confidence", "LOW")))
        self.evaluate()
        return analysis

    def add_root_cause(self, text):
        if self.analysis:
            self.analysis.root_cause.append(text)

    def add_risk(self, text):
        if self.analysis:
            self.analysis.risks.append(text)

    def add_tradeoff(self, text):
        if self.analysis:
            self.analysis.tradeoffs.append(text)

    def add_strategy(self, text):
        if self.analysis:
            self.analysis.implementation_strategy.append(text)

    def add_assumption(self, text):
        if self.analysis:
            self.analysis.assumptions.append(text)

    def add_unknown(self, text):
        if self.analysis:
            self.analysis.unknowns.append(text)

    def set_confidence(self, level):
        if self.analysis:
            level = level.upper()
            if level not in {"LOW", "MEDIUM", "HIGH"}:
                level = "LOW"
            self.analysis.confidence = level

    def evaluate(self):
        if not self.analysis:
            return False

        ready = bool(
            self.analysis.evidence_summary
            and self.analysis.implementation_strategy
        )

        self.analysis.ready_for_planning = ready
        return ready

    def get_analysis(self):
        return self.analysis

    def reset(self):
        self.analysis = None

    def generate_report(self):
        if not self.analysis:
            return "No analysis initialized."

        report = []
        report.append("=" * 70)
        report.append("ENGINEERING ANALYSIS")
        report.append("=" * 70)

        sections = [
            ("GOAL", [self.analysis.goal]),
            ("EVIDENCE SUMMARY", [self.analysis.evidence_summary]),
            ("ROOT CAUSE ANALYSIS", self.analysis.root_cause),
            ("RISK ANALYSIS", self.analysis.risks),
            ("TRADE-OFF ANALYSIS", self.analysis.tradeoffs),
            ("IMPLEMENTATION STRATEGY", self.analysis.implementation_strategy),
            ("ASSUMPTIONS", self.analysis.assumptions),
            ("UNKNOWNS", self.analysis.unknowns),
            ("CONFIDENCE", [self.analysis.confidence]),
            ("READY FOR PLANNING", [str(self.analysis.ready_for_planning)]),
        ]

        for title, items in sections:
            report.extend(["", title, "-" * 70])
            if items:
                if title in {
                    "GOAL",
                    "EVIDENCE SUMMARY",
                    "CONFIDENCE",
                    "READY FOR PLANNING",
                }:
                    report.extend(items)
                else:
                    report.extend(f"- {item}" for item in items)
            else:
                report.append("- None")

        return "\n".join(report)

    def print_report(self):
        print(self.generate_report())
