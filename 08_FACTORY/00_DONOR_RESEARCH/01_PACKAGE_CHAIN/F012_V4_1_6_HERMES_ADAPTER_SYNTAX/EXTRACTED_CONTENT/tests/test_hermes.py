
import ast
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import factory_v4_1_6_closure as f


OFFICIAL_PROBE_SNIPPET = """import os
with __import__('tempfile').TemporaryDirectory(prefix='delegate-schema-') as home:
    os.environ.clear()
    os.environ.update(HOME=home, HERMES_HOME=home, PATH="/usr/bin:/bin", HERMES_PLATFORM="cli")
"""


class HermesTests(unittest.TestCase):
    def test_sparse_patterns_include_root_python(self):
        self.assertIn("/*.py", f.HERMES_SPARSE_PATTERNS)

    def test_sparse_patterns_include_tools(self):
        self.assertIn("/tools/**", f.HERMES_SPARSE_PATTERNS)

    def test_sparse_patterns_include_agent(self):
        self.assertIn("/agent/**", f.HERMES_SPARSE_PATTERNS)

    def test_sparse_patterns_include_hermes_cli(self):
        self.assertIn("/hermes_cli/**", f.HERMES_SPARSE_PATTERNS)

    def test_sparse_patterns_include_probe(self):
        self.assertIn("/evals/delegation_group_schema/**", f.HERMES_SPARSE_PATTERNS)

    def test_required_paths_include_model_tools(self):
        self.assertIn("model_tools.py", f.HERMES_REQUIRED_PATHS)

    def test_required_paths_include_delegate_tool(self):
        self.assertIn("tools/delegate_tool.py", f.HERMES_REQUIRED_PATHS)

    def test_required_paths_include_probe(self):
        self.assertIn("evals/delegation_group_schema/probe.py", f.HERMES_REQUIRED_PATHS)

    def test_module_not_found_parser(self):
        s = "Traceback\nModuleNotFoundError: No module named 'yaml'\n"
        self.assertEqual(f._module_not_found(s), "yaml")

    def test_module_not_found_parser_nested_returns_root(self):
        s = "ModuleNotFoundError: No module named 'ruamel.yaml'"
        self.assertEqual(f._module_not_found(s), "ruamel")

    def test_unknown_dependency_not_allowlisted(self):
        self.assertNotIn("totally_unknown_package", f.HERMES_DEPENDENCY_ALLOWLIST)

    def test_allowlist_maps_yaml_exactly(self):
        self.assertEqual(f.HERMES_DEPENDENCY_ALLOWLIST["yaml"], "pyyaml==6.0.3")

    def test_incomplete_checkout_detection(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "model_tools.py").write_text("")
            self.assertFalse(f.paths_present(root, f.HERMES_REQUIRED_PATHS))

    def test_windows_probe_adapter_preserves_donor(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            official = td / "probe.py"
            adapted = td / "adapted.py"
            diff = td / "adapter.diff"
            official.write_text(OFFICIAL_PROBE_SNIPPET, encoding="utf-8")
            before = official.read_bytes()
            r = f.patch_hermes_probe_for_windows(official, adapted, diff)
            self.assertTrue(r["donor_unchanged"])
            self.assertEqual(official.read_bytes(), before)

    def test_windows_probe_adapter_has_exact_one_anchor(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            official = td / "probe.py"
            official.write_text(OFFICIAL_PROBE_SNIPPET, encoding="utf-8")
            r = f.patch_hermes_probe_for_windows(
                official, td / "adapted.py", td / "adapter.diff"
            )
            self.assertEqual(r["exact_anchor_replacements"], 1)

    def test_windows_probe_adapter_preserves_systemroot(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            official = td / "probe.py"
            adapted = td / "adapted.py"
            official.write_text(OFFICIAL_PROBE_SNIPPET, encoding="utf-8")
            r = f.patch_hermes_probe_for_windows(
                official, adapted, td / "adapter.diff"
            )
            self.assertTrue(r["preserves_windows_bootstrap_environment"])
            text = adapted.read_text(encoding="utf-8")
            self.assertIn("SystemRoot", text)
            self.assertIn("windir", text)

    def test_windows_probe_adapter_keeps_fresh_home(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            official = td / "probe.py"
            adapted = td / "adapted.py"
            official.write_text(OFFICIAL_PROBE_SNIPPET, encoding="utf-8")
            r = f.patch_hermes_probe_for_windows(
                official, adapted, td / "adapter.diff"
            )
            self.assertTrue(r["fresh_home_preserved"])
            text = adapted.read_text(encoding="utf-8")
            self.assertIn("HOME=home", text)
            self.assertIn("HERMES_HOME=home", text)

    def test_windows_probe_adapter_rejects_missing_anchor(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            official = td / "probe.py"
            official.write_text("print('no anchor')\n", encoding="utf-8")
            with self.assertRaises(RuntimeError):
                f.patch_hermes_probe_for_windows(
                    official, td / "adapted.py", td / "adapter.diff"
                )

    def test_hermes_pass_classification_is_offline_only(self):
        src = Path(f.__file__).read_text(encoding="utf-8")
        self.assertIn("OFFLINE_PROBE_PASS_WINDOWS_ADAPTER", src)
        self.assertIn('"runtime_delegation_claim": False', src)
        self.assertIn('"model_calls": 0', src)

    def test_windows_asyncio_preflight_is_required(self):
        src = Path(f.__file__).read_text(encoding="utf-8")
        section = src.split("def hermes_probe", 1)[1].split("def ", 1)[0]
        self.assertIn("_windows_asyncio_minimized_env_probe", section)
        self.assertIn("WINDOWS_ASYNCIO_ENV_OK", src)


    def test_windows_probe_adapter_inserted_block_has_no_literal_backslash_n(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            official = td / "probe.py"
            adapted = td / "adapted.py"
            official.write_text(OFFICIAL_PROBE_SNIPPET, encoding="utf-8")
            r = f.patch_hermes_probe_for_windows(official, adapted, td / "adapter.diff")
            self.assertFalse(r["literal_backslash_n_in_inserted_block"])

    def test_windows_probe_adapter_ast_parses(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            official = td / "probe.py"
            adapted = td / "adapted.py"
            official.write_text(OFFICIAL_PROBE_SNIPPET, encoding="utf-8")
            r = f.patch_hermes_probe_for_windows(official, adapted, td / "adapter.diff")
            self.assertTrue(r["ast_parse_pass"])
            ast.parse(adapted.read_text(encoding="utf-8"))

    def test_windows_probe_adapter_py_compile_passes(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            official = td / "probe.py"
            adapted = td / "adapted.py"
            evidence = td / "evidence"
            evidence.mkdir()
            official.write_text(OFFICIAL_PROBE_SNIPPET, encoding="utf-8")
            f.patch_hermes_probe_for_windows(official, adapted, td / "adapter.diff")
            rec = f._compile_python_file(adapted, evidence)
            self.assertEqual(rec["classification"], "PY_COMPILE_PASS")

    def test_hermes_probe_requires_compile_before_windows_env_preflight(self):
        src = Path(f.__file__).read_text(encoding="utf-8")
        section = src.split("def hermes_probe", 1)[1].split("WORKSPACE_REQUIRED_MARKERS", 1)[0]
        self.assertLess(section.index("_compile_python_file(adapted_probe"), section.index("_windows_asyncio_minimized_env_probe"))

    def test_hermes_probe_compile_failure_blocks_execution(self):
        src = Path(f.__file__).read_text(encoding="utf-8")
        self.assertIn('"classification": "WINDOWS_ADAPTER_COMPILE_FAIL"', src)

if __name__ == "__main__":
    unittest.main()
