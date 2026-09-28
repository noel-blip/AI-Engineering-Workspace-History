import json
import tempfile
import unittest
from pathlib import Path

from qualifier.report import build_role_scorecards, select_finalists
from qualifier.util import atomic_write_json


class ReportTests(unittest.TestCase):
    def test_nonvision_model_cannot_be_visual_finalist(self):
        with tempfile.TemporaryDirectory() as td:
            run = Path(td)
            model_dir = run / "MODELS" / "m1"
            # fact passes
            atomic_write_json(model_dir / "A_COMPAT_SPEED" / "fact_discipline" / "RESULT.json", {
                "task_name": "fact_discipline", "base_task_name": "fact_discipline", "stage": "A_COMPAT_SPEED",
                "evaluation": {"quality_score": 100, "evaluation_status": "COMPLETED_CORRECT", "hard_model_failure": False},
                "execution": {"final": {"timings": {"wall_s": 1.0}}}
            })
            # vision explicitly N/A
            atomic_write_json(model_dir / "B_CAPABILITY" / "vision" / "RESULT.json", {
                "task_name": "vision", "base_task_name": "vision", "stage": "B_CAPABILITY",
                "evaluation": {"quality_score": None, "evaluation_status": "NOT_APPLICABLE", "hard_model_failure": False}
            })
            cards = build_role_scorecards(run, [{"id": "m1", "model": "text:1b", "size_bytes": 1, "capabilities": ["completion"]}])
            self.assertIsNone(cards["m1"]["role_scores"]["VISUAL_RUNTIME"]["quality_score"])
            finalists = select_finalists(cards)
            self.assertNotIn("m1", finalists["VISUAL_RUNTIME"])


if __name__ == "__main__":
    unittest.main()
