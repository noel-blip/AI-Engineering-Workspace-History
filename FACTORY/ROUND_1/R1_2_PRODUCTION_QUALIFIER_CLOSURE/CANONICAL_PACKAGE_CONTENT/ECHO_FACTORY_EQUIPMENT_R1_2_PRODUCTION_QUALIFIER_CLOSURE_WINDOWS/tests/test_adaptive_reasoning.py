import tempfile
import unittest
from pathlib import Path

from qualifier.console import OperatorConsole
from qualifier.engine import QualifierEngine
from qualifier.state import StateStore
from qualifier.tasks import TaskSpec


class FakeEngine(QualifierEngine):
    def _execute_task_once(self, c, spec, evidence_dir, profile_override=None, path_label=None):
        if profile_override is None:
            return {
                "execution": {"transport_status": "COMPLETED"},
                "evaluation": {"quality_score": 50, "evaluation_status": "COMPLETED_PARTIAL", "hard_model_failure": False},
            }
        return {
            "execution": {"transport_status": "COMPLETED"},
            "evaluation": {"quality_score": 100, "evaluation_status": "COMPLETED_CORRECT", "hard_model_failure": False},
        }


class AdaptiveReasoningTests(unittest.TestCase):
    def test_completed_weak_fast_path_can_escalate_to_thinking(self):
        package_root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as td:
            run = Path(td) / "run"; run.mkdir()
            store = StateStore(run / "LIVE_STATUS.json"); state = store.create("run")
            engine = FakeEngine(package_root, run, store, state, OperatorConsole())
            spec = TaskSpec(
                name="adaptive_test", stage="TEST", kind="chat", profile="REVIEW", prompt="x",
                adaptive_reasoning=True, escalation_threshold=100,
            )
            result = engine.run_task(
                {"id": "m", "model": "mock", "capabilities": ["completion", "thinking"]}, spec
            )
            self.assertEqual(result["evaluation"]["quality_score"], 100)
            self.assertEqual(result["adaptive_reasoning"]["selected_path"], "DEEP_PATH")
            self.assertIs(engine._deep_profile("REVIEW")["think"], True)

    def test_no_thinking_capability_is_not_invented(self):
        package_root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as td:
            run = Path(td) / "run"; run.mkdir()
            store = StateStore(run / "LIVE_STATUS.json"); state = store.create("run")
            engine = FakeEngine(package_root, run, store, state, OperatorConsole())
            spec = TaskSpec(name="adaptive_test", stage="TEST", kind="chat", profile="REVIEW", prompt="x", adaptive_reasoning=True)
            result = engine.run_task({"id": "m", "model": "mock", "capabilities": ["completion"]}, spec)
            self.assertEqual(result["evaluation"]["quality_score"], 50)
            self.assertEqual(result["adaptive_reasoning"]["selected_path"], "FAST_PATH")


if __name__ == "__main__":
    unittest.main()
