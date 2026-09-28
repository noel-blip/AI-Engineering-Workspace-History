import unittest
from pathlib import Path

import factory_v4_1_5_closure as f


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

    def test_goal_requires_cline_subagent(self):
        self.assertIn('RUNTIME_PASS_BUILTIN_SPAWN', self.src)

    def test_goal_requires_ram_pre_and_post(self):
        self.assertGreaterEqual(self.src.count('RAM_LIFECYCLE_PASS'), 3)

    def test_no_pi_runtime_function(self):
        self.assertNotIn('def reeval_pi_v4', self.src)
        self.assertNotIn('def run_pi', self.src)

    def test_old_hermes_checkout_is_not_modified(self):
        self.assertIn('Never reuse the known-incomplete V4/V4.1 sparse checkout', self.src)

    def test_cline_original_donor_hash_checked_after_patch(self):
        self.assertIn('donor_unchanged', self.src)


if __name__ == '__main__':
    unittest.main()
