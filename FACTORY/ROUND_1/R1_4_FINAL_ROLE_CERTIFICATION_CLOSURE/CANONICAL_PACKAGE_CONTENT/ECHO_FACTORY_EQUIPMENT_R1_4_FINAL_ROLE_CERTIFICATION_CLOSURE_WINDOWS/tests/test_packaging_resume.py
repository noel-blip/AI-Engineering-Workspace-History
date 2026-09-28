import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from qualifier.engine import find_latest_incomplete, zip_run


class PackagingResumeTests(unittest.TestCase):
    def test_complete_run_without_zip_is_resumable_for_packaging_only(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            run = root / "20260920_030000"
            run.mkdir()
            (run / "LIVE_STATUS.json").write_text(json.dumps({"status": "COMPLETE"}), encoding="utf-8")
            (run / "FINAL_REPORT.md").write_text("done", encoding="utf-8")
            self.assertEqual(find_latest_incomplete(root), run)
            zpath = zip_run(run, root)
            self.assertTrue(zpath.exists())
            with zipfile.ZipFile(zpath) as z:
                self.assertIsNone(z.testzip())
            self.assertIsNone(find_latest_incomplete(root))

    def test_incomplete_run_is_resumable_even_if_no_zip(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            run = root / "20260920_031000"
            run.mkdir()
            (run / "LIVE_STATUS.json").write_text(json.dumps({"status": "FAILED_INFRA"}), encoding="utf-8")
            self.assertEqual(find_latest_incomplete(root), run)


if __name__ == "__main__":
    unittest.main()
