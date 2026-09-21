from __future__ import annotations

import contextlib
import io
import tempfile
import time
import unittest
from pathlib import Path

from workspace.self_test import run_isolated_suite


class IsolatedSelfTestRunnerTests(unittest.TestCase):
    def _write(self, root: Path, name: str, source: str) -> None:
        (root / name).write_text(source, encoding="utf-8")

    def test_modules_are_isolated_from_interpreter_global_state(self):
        with tempfile.TemporaryDirectory() as temp:
            tests = Path(temp) / "tests"
            tests.mkdir()
            self._write(
                tests,
                "test_a_mutates.py",
                "import socket, subprocess, sys, unittest\n"
                "class A(unittest.TestCase):\n"
                "    def test_mutate(self):\n"
                "        socket.setdefaulttimeout(123)\n"
                "        subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(3)'])\n"
                "        self.assertEqual(socket.getdefaulttimeout(), 123)\n",
            )
            self._write(
                tests,
                "test_b_requires_clean.py",
                "import socket, unittest\n"
                "class B(unittest.TestCase):\n"
                "    def test_clean(self):\n"
                "        self.assertIsNone(socket.getdefaulttimeout())\n",
            )
            output = io.StringIO()
            started = time.monotonic()
            with contextlib.redirect_stdout(output):
                result = run_isolated_suite(root=Path(temp), start_dir=tests, module_timeout_seconds=10)
            self.assertLess(time.monotonic() - started, 2.0, output.getvalue())
            self.assertEqual(result, 0, output.getvalue())
            self.assertIn("Ran 2 tests", output.getvalue())

    def test_failed_module_returns_nonzero_and_aggregates_remaining_modules(self):
        with tempfile.TemporaryDirectory() as temp:
            tests = Path(temp) / "tests"
            tests.mkdir()
            self._write(
                tests,
                "test_a_fail.py",
                "import unittest\n"
                "class A(unittest.TestCase):\n"
                "    def test_fail(self): self.fail('expected')\n",
            )
            self._write(
                tests,
                "test_b_pass.py",
                "import unittest\n"
                "class B(unittest.TestCase):\n"
                "    def test_pass(self): self.assertTrue(True)\n",
            )
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                result = run_isolated_suite(root=Path(temp), start_dir=tests, module_timeout_seconds=10)
            self.assertEqual(result, 1)
            self.assertIn("Ran 2 tests", output.getvalue())
            self.assertIn("FAILED (modules=1)", output.getvalue())

    def test_module_timeout_is_bounded_and_reported(self):
        with tempfile.TemporaryDirectory() as temp:
            tests = Path(temp) / "tests"
            tests.mkdir()
            self._write(
                tests,
                "test_hang.py",
                "import time, unittest\n"
                "class A(unittest.TestCase):\n"
                "    def test_hang(self): time.sleep(30)\n",
            )
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                result = run_isolated_suite(root=Path(temp), start_dir=tests, module_timeout_seconds=0.2)
            self.assertEqual(result, 1)
            self.assertIn("MODULE TIMEOUT", output.getvalue())
            self.assertIn("timeouts=1", output.getvalue())


if __name__ == "__main__":
    unittest.main()
