import json
import unittest
from pathlib import Path


class DonorScopeTests(unittest.TestCase):
    def test_round1_mechanisms_and_deferred_scope_are_explicit(self):
        root = Path(__file__).resolve().parents[1]
        doc = json.loads((root / "docs" / "DONOR_SCOPE_AND_COMPATIBILITY.json").read_text(encoding="utf-8"))
        inscope = set(doc.get("r1_3_live_compatibility") or [])
        deferred = set(doc.get("deferred_round2_or_later") or [])
        for required in ["bounded_action_interface", "model_native_tool_protocols", "progressive_context", "durable_fresh_handoff", "independent_verifier", "claim_receipt_discipline", "adaptive_reasoning"]:
            self.assertIn(required, inscope)
        for required in ["aider_repo_map", "uiautomator2_android_ui", "semantic_memory_embeddings", "browser_control", "full_factory_controller"]:
            self.assertIn(required, deferred)


if __name__ == "__main__":
    unittest.main()
