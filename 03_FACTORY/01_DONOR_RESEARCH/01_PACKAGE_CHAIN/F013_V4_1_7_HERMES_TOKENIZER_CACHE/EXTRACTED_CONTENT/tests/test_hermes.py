
import ast
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import factory_v4_1_7_tokenizer_cache_closure as f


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


    def test_tiktoken_is_exactly_pinned(self):
        self.assertEqual(f.TIKTOKEN_VERSION, "0.14.0")
        self.assertEqual(f.HERMES_DEPENDENCY_ALLOWLIST["tiktoken"], "tiktoken==0.14.0")

    def test_o200k_source_url_is_exact(self):
        self.assertEqual(
            f.TIKTOKEN_O200K_URL,
            "https://openaipublic.blob.core.windows.net/encodings/o200k_base.tiktoken",
        )

    def test_o200k_expected_hash_is_exact(self):
        self.assertEqual(
            f.TIKTOKEN_O200K_SHA256,
            "446a9538cb6c348e3516120d7c08b09f57c36495e2acfffe59a5bf8b0cfb1a2d",
        )

    def test_o200k_cache_key_matches_sha1_url(self):
        import hashlib
        self.assertEqual(
            hashlib.sha1(f.TIKTOKEN_O200K_URL.encode("utf-8")).hexdigest(),
            f.TIKTOKEN_O200K_CACHE_KEY,
        )

    def test_windows_adapter_redirects_userprofile(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            official = td / "probe.py"
            adapted = td / "adapted.py"
            official.write_text(OFFICIAL_PROBE_SNIPPET, encoding="utf-8")
            r = f.patch_hermes_probe_for_windows(official, adapted, td / "adapter.diff")
            self.assertTrue(r["fresh_home_preserved"])
            text = adapted.read_text(encoding="utf-8")
            self.assertIn("USERPROFILE=home", text)

    def test_windows_adapter_redirects_appdata(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            official = td / "probe.py"
            adapted = td / "adapted.py"
            official.write_text(OFFICIAL_PROBE_SNIPPET, encoding="utf-8")
            f.patch_hermes_probe_for_windows(official, adapted, td / "adapter.diff")
            text = adapted.read_text(encoding="utf-8")
            self.assertIn("APPDATA=str(roaming)", text)
            self.assertIn("LOCALAPPDATA=str(local)", text)

    def test_tokenizer_cache_uses_run_local_temp(self):
        src = Path(f.__file__).read_text(encoding="utf-8")
        section = src.split("def prepare_tiktoken_offline_cache", 1)[1].split("def _windows_asyncio_minimized_env_probe", 1)[0]
        self.assertIn('temp_root = run_root / "HERMES_TEMP"', section)
        self.assertIn('"data-gym-cache"', section)

    def test_tokenizer_cache_removes_env_override_before_preflight(self):
        src = Path(f.__file__).read_text(encoding="utf-8")
        section = src.split("def prepare_tiktoken_offline_cache", 1)[1].split("def _windows_asyncio_minimized_env_probe", 1)[0]
        self.assertIn('env.pop("TIKTOKEN_CACHE_DIR", None)', section)
        self.assertIn('env.pop("DATA_GYM_CACHE_DIR", None)', section)

    def test_tokenizer_preflight_forbids_network(self):
        src = Path(f.__file__).read_text(encoding="utf-8")
        section = src.split("def prepare_tiktoken_offline_cache", 1)[1].split("def _windows_asyncio_minimized_env_probe", 1)[0]
        self.assertIn("socket.socket.connect = deny_network", section)
        self.assertIn("TIKTOKEN_OFFLINE_CACHE_OK", section)

    def test_tokenizer_fixture_fetch_has_three_attempts(self):
        src = Path(f.__file__).read_text(encoding="utf-8")
        section = src.split("def _download_exact_asset", 1)[1].split("def prepare_tiktoken_offline_cache", 1)[0]
        self.assertIn("for attempt in range(1, 4)", section)

    def test_tokenizer_fixture_hash_mismatch_is_blocking(self):
        src = Path(f.__file__).read_text(encoding="utf-8")
        section = src.split("def _download_exact_asset", 1)[1].split("def prepare_tiktoken_offline_cache", 1)[0]
        self.assertIn("TOKENIZER_FIXTURE_HASH_MISMATCH", section)

    def test_hermes_probe_requires_tokenizer_cache_before_adapter_execution(self):
        src = Path(f.__file__).read_text(encoding="utf-8")
        section = src.split("def hermes_probe", 1)[1].split("WORKSPACE_REQUIRED_MARKERS", 1)[0]
        self.assertLess(section.index("prepare_tiktoken_offline_cache"), section.index("patch_hermes_probe_for_windows"))

    def test_hermes_probe_requires_tokenizer_offline_cache_pass(self):
        src = Path(f.__file__).read_text(encoding="utf-8")
        section = src.split("def hermes_probe", 1)[1].split("WORKSPACE_REQUIRED_MARKERS", 1)[0]
        self.assertIn('"classification") != "TOKENIZER_OFFLINE_CACHE_PASS"', section)

    def test_windows_preflight_requires_fresh_home(self):
        src = Path(f.__file__).read_text(encoding="utf-8")
        self.assertIn("WINDOWS_FRESH_HOME_OK", src)
        self.assertIn("Path.home().resolve() == profile.resolve()", src)

    def test_httpx_is_preflighted_for_complete_tool_discovery(self):
        src = Path(f.__file__).read_text(encoding="utf-8")
        section = src.split("def hermes_probe", 1)[1].split("WORKSPACE_REQUIRED_MARKERS", 1)[0]
        self.assertIn('import httpx', section)
        self.assertIn('"httpx[socks]==0.28.1"', section)


    def test_tokenizer_preflight_asserts_run_local_temp(self):
        src = Path(f.__file__).read_text(encoding="utf-8")
        section = src.split("def prepare_tiktoken_offline_cache", 1)[1].split("def _windows_asyncio_minimized_env_probe", 1)[0]
        self.assertIn("FACTORY_EXPECTED_TEMP", section)
        self.assertIn("tempfile.gettempdir()", section)
        self.assertIn("TIKTOKEN_CACHE_TEMP_OK", section)


if __name__ == "__main__":
    unittest.main()
