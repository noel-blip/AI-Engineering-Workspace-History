
import tempfile
import unittest
from pathlib import Path

import factory_v4_1_7_tokenizer_cache_closure as f


class WorkspaceDependencyOverlayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = Path(f.__file__).read_text(encoding="utf-8")

    def test_closed_dependency_keys(self):
        self.assertEqual(set(f.WORKSPACE_VISUAL_DEPENDENCIES), {"PIL", "numpy", "cv2"})

    def test_pillow_is_exact_pinned(self):
        self.assertEqual(f.WORKSPACE_VISUAL_DEPENDENCIES["PIL"], "Pillow==12.3.0")

    def test_numpy_is_exact_pinned(self):
        self.assertEqual(f.WORKSPACE_VISUAL_DEPENDENCIES["numpy"], "numpy==2.5.3")

    def test_opencv_is_exact_pinned(self):
        self.assertEqual(f.WORKSPACE_VISUAL_DEPENDENCIES["cv2"], "opencv-python-headless==5.0.0.93")

    def test_pip_install_is_target_only(self):
        section = self.source.split("def prepare_workspace_dependency_overlay",1)[1].split("def derive_expected_workspace_test_count",1)[0]
        self.assertIn('"--target", str(deps_dir)', section)
        self.assertNotIn('"--user"', section)

    def test_pip_install_forbids_source_build(self):
        section = self.source.split("def prepare_workspace_dependency_overlay",1)[1].split("def derive_expected_workspace_test_count",1)[0]
        self.assertIn('"--only-binary=:all:"', section)

    def test_pip_install_disables_dependency_resolution(self):
        section = self.source.split("def prepare_workspace_dependency_overlay",1)[1].split("def derive_expected_workspace_test_count",1)[0]
        self.assertIn('"--no-deps"', section)

    def test_overlay_is_outside_workspace(self):
        self.assertIn('run_root / "WORKSPACE_TEST_DEPS"', self.source)

    def test_overlay_env_prepends_pythonpath(self):
        self.assertIn('env["PYTHONPATH"] = str(deps_dir)', self.source)

    def test_host_environment_unchanged_required(self):
        self.assertIn("host_unchanged", self.source)
        self.assertIn("host_python_unchanged", self.source)

    def test_global_install_is_explicitly_false(self):
        self.assertIn('"global_install": False', self.source)

    def test_workspace_mutation_is_explicitly_false(self):
        self.assertIn('"workspace_mutation": False', self.source)

    def test_preserved_v412_sidecar_required(self):
        self.assertIn("Missing V4.1.2 sidecar", self.source)

    def test_preserved_failure_requires_exact_pil_signature(self):
        self.assertIn("ModuleNotFoundError: No module named 'PIL'", self.source)

    def test_preserved_failure_requires_only_failed_module(self):
        self.assertIn('len(failed) == 1 and failed[0]["name"] == "test_echo_autonomous_device.py"', self.source)

    def test_preserved_failure_requires_378_prior_tests(self):
        self.assertIn('stage.get("tests_run") == 378', self.source)

    def test_expected_count_removes_synthetic_failed_test(self):
        self.assertIn("expected = prior_tests - 1 + source_tests", self.source)

    def test_full_suite_requires_exact_derived_count(self):
        self.assertIn("tests_run == expected", self.source)

    def test_release_manifest_must_match_preserved_run(self):
        self.assertIn('verify_payload.get("manifest_sha256") != prior.get("release_manifest_sha256")', self.source)

    def test_full_suite_uses_workspace_self_test(self):
        self.assertIn('"self-test", "--start-dir"', self.source)

    def test_previous_failed_suite_is_not_rerun(self):
        main = self.source.split("def main()",1)[1]
        self.assertNotIn("run_workspace_regression(run_root, workspace_root)", main)

    def test_overlay_tree_fingerprinted(self):
        self.assertIn("_tree_fingerprint(deps_dir)", self.source)

    def test_pip_report_preserved(self):
        self.assertIn("workspace-dependency-pip-report.json", self.source)

    def test_dependency_install_has_timeout(self):
        self.assertIn('timeout=1200', self.source.split("def prepare_workspace_dependency_overlay",1)[1].split("def derive_expected_workspace_test_count",1)[0])


if __name__ == "__main__":
    unittest.main()
