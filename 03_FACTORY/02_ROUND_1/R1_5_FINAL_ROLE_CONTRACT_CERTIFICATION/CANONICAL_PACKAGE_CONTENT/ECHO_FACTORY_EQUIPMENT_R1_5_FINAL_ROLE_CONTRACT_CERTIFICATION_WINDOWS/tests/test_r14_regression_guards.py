import json, unittest
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]

class R14RegressionGuardTests(unittest.TestCase):
    def test_r14_source_history_is_preserved(self):
        self.assertTrue((ROOT/'qualifier/r14.py').is_file())

    def test_r14_fixed_window_evidence_is_not_deleted(self):
        validity=json.loads((ROOT/'config/baseline_validity.json').read_text())
        self.assertIn('COEXISTENCE_SUMMARY.json', validity['global_artifacts'])

    def test_general_fallback_is_not_required_human_style_role(self):
        policy=json.loads((ROOT/'config/certification_policy.json').read_text())
        self.assertNotIn('GENERAL_FALLBACK',policy['required_roles'])

    def test_existing_protocol_and_supervision_closures_remain(self):
        protocol=(ROOT/'qualifier/protocol.py').read_text()
        ollama=(ROOT/'qualifier/ollama.py').read_text()
        engine=(ROOT/'qualifier/engine.py').read_text()
        self.assertIn('fenced_json',protocol)
        self.assertIn('mistral_args',protocol)
        self.assertIn('PREFILL_BUDGET',ollama)
        self.assertIn('capability_escalation_incomplete',engine)

    def test_verified_cleanup_remains_in_base_engine(self):
        engine=(ROOT/'qualifier/engine.py').read_text()
        self.assertIn('final_model_cleanup',engine)
        self.assertIn('unload_all_verified',engine)

if __name__=='__main__': unittest.main()
