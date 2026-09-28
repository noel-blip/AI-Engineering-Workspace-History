import tempfile
import unittest
from pathlib import Path

from qualifier.report import build_final_certification, build_role_scorecards, select_finalists
from qualifier.util import atomic_write_json


def write_result(root: Path, mid: str, stage: str, name: str, score, status="COMPLETED_CORRECT", hard=False, elapsed=5.0):
    atomic_write_json(root / "MODELS" / mid / stage / name / "RESULT.json", {
        "task_name": name,
        "base_task_name": name,
        "stage": stage,
        "elapsed_s": elapsed,
        "evaluation": {"quality_score": score, "evaluation_status": status, "hard_model_failure": hard},
        "execution": {"final": {"timings": {"wall_s": elapsed}}},
    })


class ReportTests(unittest.TestCase):
    def test_nonvision_model_cannot_be_visual_finalist(self):
        with tempfile.TemporaryDirectory() as td:
            run = Path(td)
            write_result(run, "m1", "A_COMPAT_SPEED", "fact_discipline", 100)
            write_result(run, "m1", "B_CAPABILITY", "vision", None, status="NOT_APPLICABLE")
            cards = build_role_scorecards(run, [{"id": "m1", "model": "text:1b", "size_bytes": 1, "capabilities": ["completion"]}])
            self.assertIsNone(cards["m1"]["role_scores"]["VISUAL_RUNTIME"]["quality_score"])
            self.assertNotIn("m1", select_finalists(cards)["VISUAL_RUNTIME"])

    def test_cheap_scout_is_a_real_resource_gate_not_tiebreaker(self):
        with tempfile.TemporaryDirectory() as td:
            run = Path(td)
            for mid, size, latency in [("small", 3 * 1024**3, 8.0), ("large", 8 * 1024**3, 4.0)]:
                for task in ["fact_discipline", "structured_output", "tool_smoke", "tool_dependency"]:
                    write_result(run, mid, "A_COMPAT_SPEED", task, 100, elapsed=latency)
                write_result(run, mid, "A_COMPAT_SPEED", "latency_smoke", 100, elapsed=latency)
            plan = [
                {"id": "small", "model": "small:4b", "size_bytes": 3 * 1024**3, "capabilities": ["completion", "tools"]},
                {"id": "large", "model": "large:12b", "size_bytes": 8 * 1024**3, "capabilities": ["completion", "tools"]},
            ]
            cards = build_role_scorecards(run, plan)
            self.assertTrue(cards["small"]["cheap_scout_gate"]["pass"])
            self.assertFalse(cards["large"]["cheap_scout_gate"]["pass"])
            finalists = select_finalists(cards)
            self.assertIn("small", finalists["CHEAP_SCOUT"])
            self.assertNotIn("large", finalists["CHEAP_SCOUT"])

    def test_final_goal_requires_roles_repeatability_coexistence_cleanup_and_no_infra(self):
        with tempfile.TemporaryDirectory() as td:
            run = Path(td)
            (run / "PROVENANCE").mkdir(parents=True)
            (run / "PROVENANCE" / "PACKAGE_IDENTITY.json").write_text("{}")
            (run / "PROVENANCE" / "SOURCE_MANIFEST.json").write_text("{}")
            roles = ["INVESTIGATOR", "IMPLEMENTER", "REVIEWER", "CHEAP_SCOUT", "VISUAL_RUNTIME", "GENERAL_FALLBACK"]
            role_scores = {r: {"quality_score": 100, "required_unavailable": [], "required_not_perfect": [], "hard_failure": False} for r in roles}
            cards = {
                "m": {
                    "model": "mock:4b", "size_bytes": 3 * 1024**3, "warm_latency_smoke_s": 5,
                    "cheap_scout_gate": {"pass": True}, "unresolved_infra": [], "role_scores": role_scores,
                }
            }
            finalists = {r: ["m"] for r in roles}
            repeat_tasks = {
                "INVESTIGATOR": "investigation", "IMPLEMENTER": "bounded_repair", "REVIEWER": "adversarial_review",
                "CHEAP_SCOUT": "tool_dependency", "VISUAL_RUNTIME": "vision", "GENERAL_FALLBACK": "bounded_repair",
            }
            repeat = {f"m:{t}": {"operationally_stable": True} for t in set(repeat_tasks.values())}
            coexist = {"models": {"m": {"pass": True}}}
            plan = [{"id": "m", "model": "mock:4b"}]
            cert = build_final_certification(run, plan, cards, finalists, repeat, coexist, {"pass": True, "remaining_models": []})
            self.assertTrue(cert["ROUND1_PRODUCTION_GRADE_PASSED"])
            cert2 = build_final_certification(run, plan, cards, finalists, repeat, coexist, {"pass": False, "remaining_models": ["mock:4b"]})
            self.assertFalse(cert2["ROUND1_PRODUCTION_GRADE_PASSED"])

    def test_repeatability_reranks_stable_candidate(self):
        cards = {
            "fast_unstable": {
                "model": "a", "size_bytes": 1, "warm_latency_smoke_s": 2, "cheap_scout_gate": {"pass": True},
                "role_scores": {r: {"quality_score": 100, "hard_failure": False, "required_unavailable": []} for r in ["INVESTIGATOR","IMPLEMENTER","REVIEWER","CHEAP_SCOUT","VISUAL_RUNTIME","GENERAL_FALLBACK"]},
            },
            "stable": {
                "model": "b", "size_bytes": 1, "warm_latency_smoke_s": 3, "cheap_scout_gate": {"pass": True},
                "role_scores": {r: {"quality_score": 95, "hard_failure": False, "required_unavailable": []} for r in ["INVESTIGATOR","IMPLEMENTER","REVIEWER","CHEAP_SCOUT","VISUAL_RUNTIME","GENERAL_FALLBACK"]},
            },
        }
        repeat = {
            "fast_unstable:bounded_repair": {"operationally_stable": False},
            "stable:bounded_repair": {"operationally_stable": True},
            "fast_unstable:investigation": {"operationally_stable": False},
            "stable:investigation": {"operationally_stable": True},
            "fast_unstable:adversarial_review": {"operationally_stable": False},
            "stable:adversarial_review": {"operationally_stable": True},
            "fast_unstable:tool_dependency": {"operationally_stable": False},
            "stable:tool_dependency": {"operationally_stable": True},
            "fast_unstable:vision": {"operationally_stable": False},
            "stable:vision": {"operationally_stable": True},
        }
        finalists = select_finalists(cards, max_per_role=2, repeatability=repeat)
        self.assertEqual(finalists["IMPLEMENTER"][0], "stable")

    def test_unstable_finalist_is_not_called_certified_secondary(self):
        with tempfile.TemporaryDirectory() as td:
            run = Path(td)
            (run / "PROVENANCE").mkdir(parents=True)
            (run / "PROVENANCE" / "PACKAGE_IDENTITY.json").write_text("{}")
            (run / "PROVENANCE" / "SOURCE_MANIFEST.json").write_text("{}")
            roles = ["INVESTIGATOR", "IMPLEMENTER", "REVIEWER", "CHEAP_SCOUT", "VISUAL_RUNTIME", "GENERAL_FALLBACK"]
            perfect = {r: {"quality_score": 100, "required_unavailable": [], "required_not_perfect": [], "hard_failure": False} for r in roles}
            cards = {
                "primary": {"model": "primary:4b", "size_bytes": 3 * 1024**3, "cheap_scout_gate": {"pass": True}, "unresolved_infra": [], "role_scores": perfect},
                "unstable": {"model": "unstable:4b", "size_bytes": 3 * 1024**3, "cheap_scout_gate": {"pass": True}, "unresolved_infra": [], "role_scores": perfect},
            }
            finalists = {r: ["primary", "unstable"] for r in roles}
            repeat_tasks = {"investigation", "bounded_repair", "adversarial_review", "tool_dependency", "vision"}
            repeat = {}
            for task in repeat_tasks:
                repeat[f"primary:{task}"] = {"operationally_stable": True}
                repeat[f"unstable:{task}"] = {"operationally_stable": False}
            coexist = {"models": {"primary": {"pass": True}, "unstable": {"pass": True}}}
            plan = [{"id": "primary", "model": "primary:4b"}, {"id": "unstable", "model": "unstable:4b"}]
            cert = build_final_certification(run, plan, cards, finalists, repeat, coexist, {"pass": True, "remaining_models": []})
            self.assertEqual(cert["candidate_classifications"]["primary"]["classification"], "CERTIFIED_PRIMARY")
            self.assertNotEqual(cert["candidate_classifications"]["unstable"]["classification"], "CERTIFIED_SECONDARY")


if __name__ == "__main__":
    unittest.main()
