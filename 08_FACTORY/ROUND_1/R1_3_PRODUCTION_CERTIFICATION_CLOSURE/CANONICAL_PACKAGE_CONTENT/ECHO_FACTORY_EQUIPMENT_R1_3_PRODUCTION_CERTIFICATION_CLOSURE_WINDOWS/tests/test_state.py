import tempfile
import unittest
from pathlib import Path

from qualifier.state import StateStore


class StateTests(unittest.TestCase):
    def test_checkpoint_roundtrip(self):
        with tempfile.TemporaryDirectory() as td:
            store = StateStore(Path(td) / "LIVE_STATUS.json")
            s = store.create("run1")
            s.set_done("m1", "A", "task", "MODELS/m1/A/task/RESULT.json", "COMPLETED_CORRECT")
            s.current_model = "m1"
            store.save(s)
            loaded = store.load()
            self.assertTrue(loaded.is_done("m1", "A", "task"))
            self.assertEqual(loaded.current_model, "m1")


if __name__ == "__main__":
    unittest.main()
