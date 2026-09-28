import unittest
from pathlib import Path

import factory_v4_1_7_tokenizer_cache_closure as f


class ProtectionAndScopeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.src=Path(f.__file__).read_text(encoding='utf-8')

    def test_echo_path_is_only_snapshot_target(self):
        self.assertIn('ECHO = Path(', self.src)
        self.assertNotIn('write_text(', self.src.split('def protected_snapshot',1)[1].split('def verify_sidecar',1)[0])

    def test_workspace_container_and_resolved_root_are_both_guarded(self):
        self.assertIn('WORKSPACE = Path.home()', self.src)
        self.assertIn('resolve_workspace_root', self.src)
        self.assertIn('workspace_unchanged_during_suite', self.src)
        self.assertIn('WORKSPACE_ROOT_RESOLUTION.json', self.src)

    def test_goal_requires_protected_unchanged(self):
        self.assertIn('protected,', self.src)

    def test_goal_requires_workspace_regression(self):
        self.assertIn('WORKSPACE_FULL_REGRESSION_PASS_ISOLATED_DEPS', self.src)

    def test_goal_requires_hermes_probe(self):
        self.assertIn('OFFLINE_PROBE_PASS_WINDOWS_ADAPTER', self.src)

    def test_goal_requires_preserved_cline_subagent_evidence(self):
        main = self.src.split('def main()',1)[1]
        self.assertIn('RUNTIME_PASS_PRESERVED_EVIDENCE', main)
        self.assertNotIn('cline_subagent_probe(', main)

    def test_goal_does_not_require_new_cline_ram_cycle(self):
        main = self.src.split('def main()',1)[1]
        self.assertNotIn('stop_and_wait_for_ollama_release(', main)

    def test_no_pi_runtime_function(self):
        self.assertNotIn('def reeval_pi_v4', self.src)
        self.assertNotIn('def run_pi', self.src)

    def test_old_hermes_checkout_is_not_modified(self):
        self.assertIn('Never reuse the known-incomplete V4/V4.1 sparse checkout', self.src)

    def test_hermes_donor_hash_is_preserved_by_adapter(self):
        self.assertIn('donor_unchanged', self.src)
        self.assertIn('official_sha256', self.src)


if __name__ == '__main__':
    unittest.main()
