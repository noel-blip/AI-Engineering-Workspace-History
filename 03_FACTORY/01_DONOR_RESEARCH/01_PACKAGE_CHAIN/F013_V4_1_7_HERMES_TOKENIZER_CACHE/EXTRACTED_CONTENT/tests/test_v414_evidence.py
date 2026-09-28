
import json
import tempfile
import unittest
import zipfile
import hashlib
from pathlib import Path

import factory_v4_1_7_tokenizer_cache_closure as f


class V414EvidenceTests(unittest.TestCase):
    def make_zip(self, root: Path, *, tamper=False):
        zpath = root / "RETURN_TO_CHATGPT_FACTORY_V4_1_4.zip"
        before = {
            "echo_music": {"head": "a", "status_sha256": "b"},
            "workspace": {"fingerprint": "c"},
        }
        result = {
            "schema": "echo-factory-v4.1.4-crlf-evidence-parser-resume",
            "status": "INCOMPLETE",
            "GOAL_ACHIEVED": False,
            "protected_unchanged": True,
            "stages": {
                "workspace_full_regression": {
                    "classification": "WORKSPACE_FULL_REGRESSION_PASS_ISOLATED_DEPS",
                    "tests_run": 439,
                    "expected_tests": 439,
                    "suite_exit": 0,
                    "failed_modules": [],
                },
                "hermes_offline_probe": {
                    "classification": "OFFLINE_PROBE_FAIL",
                    "exit_code": 1,
                },
                "cline_agents_squad": {
                    "classification": "RUNTIME_FAIL",
                    "runtime_executed": True,
                    "child_session_started": True,
                    "handoff_roundtrip": True,
                    "handoff_traversal_rejected": True,
                    "child_secret_verified": False,
                },
                "ram_pre_cline": {"classification": "RAM_LIFECYCLE_PASS"},
                "ram_post_cline": {"classification": "RAM_LIFECYCLE_PASS"},
            },
        }
        members = {
            "RESULT.json": json.dumps(result).encode(),
            "SUMMARY.txt": b"Installed Workspace regression: WORKSPACE_FULL_REGRESSION_PASS_ISOLATED_DEPS (439 tests)\n",
            "PROTECTED_BEFORE.json": json.dumps(before).encode(),
            "PROTECTED_AFTER.json": json.dumps(before if not tamper else {"x": 1}).encode(),
            "EVIDENCE/cline-subagent.stdout.txt": b"SUBAGENT_STARTED:abc\nSUBAGENT_STATUS:running\n",
            "EVIDENCE/cline-subagent.stderr.txt": b"SUBAGENT_TIMEOUT\n",
            "EVIDENCE/hermes-probe.stderr.txt": b"import asyncio\nimport _overlapped\nOSError: [WinError 10106] provider failed\n",
        }
        manifest = {k: hashlib.sha256(v).hexdigest() for k, v in members.items()}
        members["EVIDENCE_MANIFEST.json"] = json.dumps(manifest).encode()
        with zipfile.ZipFile(zpath, "w") as z:
            for k, v in members.items():
                z.writestr(k, v)
        side = root / (zpath.name + ".sha256")
        side.write_text(f"{f.sha256_file(zpath)}  {zpath.name}\n", encoding="ascii")
        return zpath, side

    def test_certifies_exact_preserved_blockers(self):
        with tempfile.TemporaryDirectory() as td:
            z, s = self.make_zip(Path(td))
            r = f.certify_preserved_v414_runtime_blockers(z, s)
            self.assertEqual(r["classification"], "V414_TWO_RUNTIME_BLOCKERS_CERTIFIED")
            self.assertTrue(all(r["checks"].values()))

    def test_rejects_protected_mismatch(self):
        with tempfile.TemporaryDirectory() as td:
            z, s = self.make_zip(Path(td), tamper=True)
            r = f.certify_preserved_v414_runtime_blockers(z, s)
            self.assertEqual(r["classification"], "V414_EVIDENCE_FAIL")

    def test_preserved_agents_squad_is_partial_not_pass(self):
        with tempfile.TemporaryDirectory() as td:
            z, s = self.make_zip(Path(td))
            r = f.certify_preserved_v414_runtime_blockers(z, s)
            self.assertEqual(
                r["cline_agents_squad_preserved"]["classification"],
                "PARTIAL_RUNTIME_PRESERVED",
            )
            self.assertEqual(
                r["cline_agents_squad_preserved"]["background_child_completion"],
                "UNRESOLVED",
            )


if __name__ == "__main__":
    unittest.main()
