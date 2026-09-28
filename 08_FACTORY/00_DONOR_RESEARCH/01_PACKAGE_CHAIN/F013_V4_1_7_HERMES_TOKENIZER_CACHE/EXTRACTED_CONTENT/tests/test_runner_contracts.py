import ast
import unittest
from pathlib import Path

import factory_v4_1_7_tokenizer_cache_closure as f


class RunnerContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root=Path(f.__file__).resolve().parent
        cls.source=(cls.root/'factory_v4_1_7_tokenizer_cache_closure.py').read_text(encoding='utf-8')
        cls.cmd=(cls.root/'RUN_FACTORY_V4_1_7.cmd').read_text(encoding='utf-8')

    def test_python_source_parses(self):
        ast.parse(self.source)

    def test_no_shell_true(self):
        self.assertNotIn('shell=True', self.source)

    def test_no_powershell_in_launcher(self):
        self.assertNotIn('powershell', self.cmd.lower())

    def test_success_opens_explorer_selecting_zip(self):
        self.assertIn('explorer.exe /select,"%RETURN_ZIP%"', self.cmd)

    def test_success_closes_after_visible_delay(self):
        self.assertIn('timeout /t 3 /nobreak >nul', self.cmd)
        self.assertIn('exit /b 0', self.cmd)

    def test_failure_pauses(self):
        self.assertIn('pause', self.cmd.lower())

    def test_failure_opens_factory_root(self):
        self.assertIn('explorer.exe "%FACTORY_ROOT%"', self.cmd)

    def test_latest_run_marker_written(self):
        self.assertIn('LATEST_FACTORY_V4_1_7_RUN.txt', self.source)

    def test_workspace_complete_self_test_invoked(self):
        self.assertIn('"self-test", "--start-dir"', self.source)

    def test_workspace_release_verify_invoked(self):
        self.assertIn('"verify-release", "--root"', self.source)

    def test_python_bytecode_disabled_for_workspace_suite(self):
        self.assertIn('PYTHONDONTWRITEBYTECODE', self.source)

    def test_process_tree_job_object_present(self):
        self.assertIn('JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE', self.source)

    def test_timeout_terminates_tree(self):
        self.assertIn('process tree terminated', self.source)

    def test_preserved_v416_sidecar_is_required(self):
        self.assertIn('Missing V4.1.6 sidecar', self.source)

    def test_return_sidecar_external(self):
        self.assertIn('V417_RETURN_NAME + ".sha256"', self.source)

    def test_preserved_v412_sidecar_required_for_439_gate(self):
        self.assertIn('Missing V4.1.2 sidecar', self.source)

    def test_return_packages_generated_adapter_source(self):
        self.assertIn('adapter_files = [', self.source)
        self.assertIn('(run_root / "ADAPTERS").rglob("*")', self.source)


if __name__ == '__main__':
    unittest.main()
