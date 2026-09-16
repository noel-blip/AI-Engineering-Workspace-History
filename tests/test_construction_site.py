from __future__ import annotations

import unittest
from pathlib import Path

from workspace.construction_site import _friendly_line, _last_failure_payload, _plain_failure_lines


class ConstructionSiteTests(unittest.TestCase):
    def test_raw_test_module_is_translated_into_visible_work(self):
        seen = set()
        message = _friendly_line("offline", "===== test_build_apk_faults.py =====", seen)
        self.assertIn("stale, broken, fake", message)
        self.assertNotIn("test_build_apk_faults", message)
        self.assertIsNone(_friendly_line("offline", "test_wrong_version_code_blocks ... ok", seen))

    def test_real_model_acceptance_is_explained_without_engine_names(self):
        seen = set()
        message = _friendly_line(
            "models",
            "[LOCAL_MODEL_ACCEPTANCE] production decision probe started: model=qwen2.5-coder:14b; facts=24",
            seen,
        )
        self.assertIn("real-sized evidence packet", message)
        self.assertNotIn("qwen", message.casefold())
        self.assertNotIn("facts=24", message)

    def test_owner_launcher_enters_one_construction_site_session(self):
        root = Path(__file__).resolve().parents[1]
        launcher = (root / "RUN_OWNER_ACCEPTANCE_INSTALL_AND_RESUME_BASELINE.cmd").read_text(encoding="ascii")
        session = (root / "workspace" / "construction_site.py").read_text(encoding="utf-8")
        self.assertIn("workspace.construction_site", launcher)
        self.assertIn("pause", launcher.casefold())
        self.assertNotIn("RUN_OFFLINE_ACCEPTANCE.cmd", launcher)
        self.assertIn("CHECKING THE TOOLBOX", session)
        self.assertIn("WAKING THE TWO LOCAL WORKERS", session)
        self.assertIn("BUILDING A FRESH WORKSPACE TOOLBOX", session)
        self.assertIn("LOOKING AT THE REAL ECHO MUSIC WORKSITE", session)
        self.assertIn("CLEARING ANY FAILED OR INCOMPLETE PLANNING DRAFT", session)
        self.assertIn("RESUMING THE REAL JOB", session)
        self.assertIn("Technical session log", session)
        self.assertIn("now - last_visible >= 30.0", session)


    def test_stage_failure_parser_surfaces_the_exact_recovery_blocker(self):
        raw = """
noise before
{
  "code": "CONTRACT_INVALID",
  "details": {
    "first_protocol_error_exists": false,
    "retry_boundary_error_exists": false
  },
  "message": "Failed-DECIDE recovery evidence is incomplete.",
  "success": false,
  "verdict": "BLOCKED_CONTRACT_INVALID"
}
"""
        payload = _last_failure_payload(raw)
        self.assertEqual(payload["code"], "CONTRACT_INVALID")
        lines = _plain_failure_lines("recovery", payload)
        joined = "\n".join(lines)
        self.assertIn("old planning receipts", joined)
        self.assertIn("Nothing was archived or cleared", joined)
        self.assertIn("first_protocol_error_exists=False", joined)
        self.assertIn("Technical blocker: CONTRACT_INVALID", joined)

    def test_recovery_failure_view_surfaces_legacy_attempt_identity(self):
        payload = {
            "code": "CONTRACT_INVALID",
            "message": "Failed-DECIDE recovery does not match the exact owner-checklist retry failure.",
            "details": {
                "first_protocol_error_exists": False,
                "retry_boundary_error_exists": False,
                "state_attempt_present": False,
                "state_attempt": None,
                "required_request_bytes": 15550,
                "required_max_request_bytes": 14336,
                "required_request_sha256_any": ["3ff87d1b", "7095139b"],
            },
        }
        joined = "\n".join(_plain_failure_lines("recovery", payload))
        self.assertIn("state_attempt_present=False", joined)
        self.assertIn("required_request_bytes=15550", joined)
        self.assertIn("required_request_sha256_any=['3ff87d1b', '7095139b']", joined)

    def test_live_worksite_translates_validated_model_response_without_model_name(self):
        source = (Path(__file__).resolve().parents[1] / "workspace" / "live_progress.py").read_text(encoding="utf-8")
        self.assertIn('if action_key == "validated response"', source)
        self.assertIn("structured draft passed the first safety check", source)

    def test_retry_capacity_stop_is_described_after_first_draft(self):
        source = (Path(__file__).resolve().parents[1] / "workspace" / "live_progress.py").read_text(encoding="utf-8")
        self.assertIn("while preparing the single correction retry", source)
        self.assertIn("The first planner draft was preserved", source)


if __name__ == "__main__":
    unittest.main()
