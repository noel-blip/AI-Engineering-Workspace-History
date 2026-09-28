
import inspect
import unittest

import factory_v4_1_7_tokenizer_cache_closure as f


class V416EvidenceTests(unittest.TestCase):
    def test_v416_is_preserved_input_and_v417_is_output(self):
        self.assertEqual(f.V416_RETURN_NAME, "RETURN_TO_CHATGPT_FACTORY_V4_1_6.zip")
        self.assertEqual(f.V417_RETURN_NAME, "RETURN_TO_CHATGPT_FACTORY_V4_1_7.zip")

    def test_certifier_requires_exact_schema(self):
        src = inspect.getsource(f.certify_preserved_v416)
        self.assertIn("echo-factory-v4.1.6-hermes-adapter-syntax-closure", src)

    def test_certifier_requires_package_133(self):
        src = inspect.getsource(f.certify_preserved_v416)
        self.assertIn('"tests_run") == 133', src)

    def test_certifier_requires_439_workspace_pass(self):
        src = inspect.getsource(f.certify_preserved_v416)
        self.assertIn('workspace.get("tests_run") == 439', src)
        self.assertIn('workspace.get("expected_tests") == 439', src)

    def test_certifier_requires_exact_tiktoken_failure_signature(self):
        src = inspect.getsource(f.certify_preserved_v416)
        self.assertIn('tiktoken.get_encoding("o200k_base")', src)
        self.assertIn("TIKTOKEN_O200K_URL", src)
        self.assertIn("Offline schema probe forbids network access", src)

    def test_certifier_requires_adapter_compile_and_windows_preflight(self):
        src = inspect.getsource(f.certify_preserved_v416)
        self.assertIn("PY_COMPILE_PASS", src)
        self.assertIn('windows_env_preflight', src)

    def test_certifier_preserves_cline_runtime_pass(self):
        src = inspect.getsource(f.certify_preserved_v416)
        self.assertIn("RUNTIME_PASS_PRESERVED_EVIDENCE", src)
        self.assertIn("cline_builtin_spawn", src)

    def test_main_uses_v416_certifier(self):
        src = inspect.getsource(f.main)
        self.assertIn("certify_preserved_v416", src)
        self.assertIn("V416_TOKENIZER_CACHE_BLOCKER_CERTIFIED", src)

    def test_main_does_not_rerun_cline(self):
        src = inspect.getsource(f.main)
        self.assertNotIn("cline_builtin_spawn_probe(", src)
        self.assertNotIn("cline_subagent_probe(", src)

    def test_goal_requires_tokenizer_offline_cache(self):
        src = inspect.getsource(f.main)
        self.assertIn("tokenizer_ok", src)
        self.assertIn("TOKENIZER_OFFLINE_CACHE_PASS", src)


if __name__ == "__main__":
    unittest.main()
