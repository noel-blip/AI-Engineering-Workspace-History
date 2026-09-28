import inspect
import unittest
from pathlib import Path

import factory_v4_1_7_tokenizer_cache_closure as f


class V415EvidenceTests(unittest.TestCase):
    def test_v415_return_name_is_preserved_input_not_output(self):
        self.assertEqual(f.V415_RETURN_NAME, "RETURN_TO_CHATGPT_FACTORY_V4_1_5.zip")
        self.assertEqual(f.V416_RETURN_NAME, "RETURN_TO_CHATGPT_FACTORY_V4_1_6.zip")

    def test_v415_certifier_requires_builtin_spawn_runtime_pass(self):
        src = inspect.getsource(f.certify_preserved_v415)
        self.assertIn("RUNTIME_PASS_BUILTIN_SPAWN", src)
        self.assertIn("createSpawnAgentTool", src)
        self.assertIn("TOOL_EXEC:spawn_probe.txt", src)
        self.assertIn("SUBAGENT_ENDED:completed", src)

    def test_v415_certifier_requires_exact_439_workspace_pass(self):
        src = inspect.getsource(f.certify_preserved_v415)
        self.assertIn('workspace.get("tests_run") == 439', src)
        self.assertIn('workspace.get("expected_tests") == 439', src)

    def test_v415_certifier_requires_exact_protected_state(self):
        src = inspect.getsource(f.certify_preserved_v415)
        self.assertIn("before == after", src)
        self.assertIn('result.get("protected_unchanged") is True', src)

    def test_v415_certifier_requires_hermes_adapter_syntax_blocker(self):
        src = inspect.getsource(f.certify_preserved_v415)
        self.assertIn("IndentationError", src)
        self.assertIn("expected an indented block", src)
        self.assertIn('hermes.get("model_calls") == 0', src)

    def test_main_does_not_rerun_cline_runtime(self):
        src = inspect.getsource(f.main)
        self.assertNotIn("cline_subagent_probe(", src)
        self.assertNotIn("prepare_cline_runtime(", src)
        self.assertIn("certify_preserved_v416", src)

    def test_main_requires_439_again_before_hermes(self):
        src = inspect.getsource(f.main)
        self.assertLess(src.index("run_workspace_regression_with_overlay"), src.index("ensure_hermes_probe_checkout"))
        self.assertIn('workspace_reg.get("tests_run") == 439', src)

    def test_goal_requires_preserved_cline_pass_not_live_rerun(self):
        src = inspect.getsource(f.main)
        self.assertIn("RUNTIME_PASS_PRESERVED_EVIDENCE", src)


if __name__ == "__main__":
    unittest.main()
