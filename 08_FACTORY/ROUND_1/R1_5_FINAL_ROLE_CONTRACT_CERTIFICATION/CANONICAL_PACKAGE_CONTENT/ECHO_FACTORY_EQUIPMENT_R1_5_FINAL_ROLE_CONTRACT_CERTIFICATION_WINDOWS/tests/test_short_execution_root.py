import tempfile
import unittest
from pathlib import Path

from qualifier.engine import QualifierEngine
from qualifier.tasks import TaskSpec


class ShortExecutionRootTests(unittest.TestCase):
    def test_execution_cwd_is_independent_of_long_evidence_path(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            eng = object.__new__(QualifierEngine)
            eng.work_root = base / "w"
            evidence = base
            for i in range(12):
                evidence = evidence / (f"long_evidence_{i:02d}_" + "x"*24)
            evidence.mkdir(parents=True)
            spec = TaskSpec(name="bounded_repair", stage="D_REPEATABILITY", kind="agent", profile="BOUNDED_EDIT", prompt="x")
            repo = QualifierEngine._short_execution_repo(eng, {"id":"qwen35_9b_incumbent"}, spec, evidence)
            self.assertTrue(str(repo).startswith(str(eng.work_root)))
            self.assertLess(len(str(repo)), 180)
            self.assertNotIn("very_long_evidence_component", str(repo))
            receipt = evidence / "EXECUTION_ROOT.json"
            self.assertTrue(receipt.exists())


if __name__ == "__main__":
    unittest.main()
