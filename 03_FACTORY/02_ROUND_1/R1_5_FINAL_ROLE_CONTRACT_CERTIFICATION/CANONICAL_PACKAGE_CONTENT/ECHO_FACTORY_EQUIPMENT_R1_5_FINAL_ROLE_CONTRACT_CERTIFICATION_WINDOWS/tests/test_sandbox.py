import tempfile
import unittest
from pathlib import Path

from qualifier.sandbox import (
    changed_source_files,
    make_repo,
    run_hidden_semantics,
    run_visible_tests,
    secure_path,
    source_snapshot,
    tool_exec,
)


class SandboxTests(unittest.TestCase):
    def test_path_and_write_confinement(self):
        with tempfile.TemporaryDirectory() as td:
            root = make_repo(Path(td) / "repo")
            with self.assertRaises(PermissionError):
                secure_path(root, "../escape.txt")
            with self.assertRaises(PermissionError):
                tool_exec(root, "write_file", {"path": "src/banner.py", "content": "oops"}, {"src/service.py"})

    def test_canonical_repair_and_clean_diff(self):
        with tempfile.TemporaryDirectory() as td:
            root = make_repo(Path(td) / "repo")
            before = source_snapshot(root)
            p = root / "src" / "service.py"
            text = p.read_text(encoding="utf-8")
            text = text.replace("order_age_hours // 24 + 1", "(order_age_hours + 23) // 24")
            p.write_text(text, encoding="utf-8")
            vis = run_visible_tests(root)
            hidden = run_hidden_semantics(root)
            after = source_snapshot(root)
            self.assertEqual(vis["returncode"], 0)
            self.assertEqual(hidden["returncode"], 0)
            self.assertEqual(changed_source_files(before, after), ["src/service.py"])
            self.assertFalse(any("__pycache__" in k for k in after))


if __name__ == "__main__":
    unittest.main()
