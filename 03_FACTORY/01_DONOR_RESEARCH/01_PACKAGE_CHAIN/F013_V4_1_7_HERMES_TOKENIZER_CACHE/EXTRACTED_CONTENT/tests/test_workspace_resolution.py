
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import factory_v4_1_7_tokenizer_cache_closure as f


class WorkspaceResolutionTests(unittest.TestCase):
    def make_shape(self, root: Path):
        (root / "workspace").mkdir(parents=True)
        (root / "tests").mkdir()
        for rel in ("main.py", "workspace/self_test.py", "workspace/release_verify.py"):
            p = root / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text("# x\n", encoding="utf-8")
        (root / "RELEASE_MANIFEST.json").write_text(
            json.dumps({"schema": "workspace-v7-release-manifest-1", "release_id": "R"}),
            encoding="utf-8",
        )
        (root / "WORKSPACE_STATUS.json").write_text(
            json.dumps({"schema": "workspace-v7-status-2", "release_id": "R", "offline_test_count": 999}),
            encoding="utf-8",
        )

    def test_shape_requires_main(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            self.make_shape(root)
            (root / "main.py").unlink()
            self.assertFalse(f._has_workspace_shape(root))

    def test_shape_requires_tests(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            self.make_shape(root)
            (root / "tests").rmdir()
            self.assertFalse(f._has_workspace_shape(root))

    def test_shape_accepts_complete_release(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            self.make_shape(root)
            self.assertTrue(f._has_workspace_shape(root))

    def test_scanner_finds_nested_release_not_container(self):
        with tempfile.TemporaryDirectory() as d:
            base = Path(d) / "Agent"
            release = base / "installed" / "workspace-v7"
            release.mkdir(parents=True)
            self.make_shape(release)
            found = f._scan_workspace_roots(base, 5)
            self.assertEqual(found, [release.resolve()])

    def test_scanner_prunes_runtime_copy(self):
        with tempfile.TemporaryDirectory() as d:
            base = Path(d)
            release = base / "current"
            release.mkdir()
            self.make_shape(release)
            nested = release / "runtime" / "fake"
            nested.mkdir(parents=True)
            self.make_shape(nested)
            found = f._scan_workspace_roots(base, 5)
            self.assertEqual(found, [release.resolve()])

    def test_rank_prefers_generated_runtime_activity(self):
        a = {"activity": {"file_count_capped": 1, "latest_mtime": 100.0}, "under_agent_container": False, "status_mtime": 1, "depth_from_search_parent": 3}
        b = {"activity": {"file_count_capped": 0, "latest_mtime": 0.0}, "under_agent_container": True, "status_mtime": 999, "depth_from_search_parent": 1}
        self.assertGreater(f._candidate_rank(a), f._candidate_rank(b))

    def test_rank_prefers_newer_runtime_when_both_active(self):
        a = {"activity": {"file_count_capped": 1, "latest_mtime": 200.0}, "under_agent_container": False, "status_mtime": 1, "depth_from_search_parent": 3}
        b = {"activity": {"file_count_capped": 1, "latest_mtime": 100.0}, "under_agent_container": True, "status_mtime": 999, "depth_from_search_parent": 1}
        self.assertGreater(f._candidate_rank(a), f._candidate_rank(b))

    def test_candidate_metadata_reads_protocol_schemas(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            self.make_shape(root)
            rec = f._candidate_metadata(root)
            self.assertEqual(rec["manifest_schema"], "workspace-v7-release-manifest-1")
            self.assertEqual(rec["status_schema"], "workspace-v7-status-2")

    def test_run_workspace_regression_accepts_explicit_root_parameter(self):
        import inspect
        sig = inspect.signature(f.run_workspace_regression)
        self.assertIn("workspace_root", sig.parameters)

    def test_no_hardcoded_username_drive_required_for_workspace(self):
        src = Path(f.__file__).read_text(encoding="utf-8")
        self.assertNotIn(r'C:\Users\91939\Documents\Evidence Collection on Agent\Agent', src)

    def test_resolution_receipt_is_mandatory_in_main(self):
        src = Path(f.__file__).read_text(encoding="utf-8")
        self.assertIn("WORKSPACE_ROOT_RESOLUTION.json", src)
        self.assertIn("WORKSPACE_ROOT_RESOLVED", src)

    def test_ambiguous_verified_roots_fail_closed(self):
        src = Path(f.__file__).read_text(encoding="utf-8")
        self.assertIn("Multiple verified Workspace candidates have an identical active-installation rank.", src)


if __name__ == "__main__":
    unittest.main()
