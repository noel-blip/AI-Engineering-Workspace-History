import tempfile
import unittest
from pathlib import Path

from qualifier.console import OperatorConsole
from qualifier.engine import QualifierEngine
from qualifier.state import StateStore
from qualifier.tasks import stage_b_tasks


class FakeClient:
    def supervised_chat(self, **kwargs):
        return {
            "transport_status": "COMPLETED",
            "final": {
                "message": {"content": '{"release":"R8","protected_tests":439,"runtime_verified":false}'},
                "timings": {"prompt_tok_s": 10, "prompt_eval_count": 50},
                "resource_summary": {"max_memory_load_percent": 96},
            },
        }


class ContextCoverageTests(unittest.TestCase):
    def test_resource_ceiling_after_small_tier_scores_coverage_not_100(self):
        package_root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as td:
            run = Path(td) / "run"; run.mkdir()
            store = StateStore(run / "LIVE_STATUS.json"); state = store.create("run")
            engine = QualifierEngine(package_root, run, store, state, OperatorConsole())
            engine.client = FakeClient()
            spec = next(x for x in stage_b_tasks() if x.name == "context_progressive")
            result = engine._run_context_progressive(
                {"id": "m", "model": "mock", "capabilities": ["completion"]}, spec, run / "ctx"
            )
            self.assertEqual(result["evaluation"]["evaluation_status"], "RESOURCE_CEILING")
            self.assertEqual(result["evaluation"]["quality_score"], 33)
            self.assertEqual(result["evaluation"]["certified_through_tier"], "small")


if __name__ == "__main__":
    unittest.main()
