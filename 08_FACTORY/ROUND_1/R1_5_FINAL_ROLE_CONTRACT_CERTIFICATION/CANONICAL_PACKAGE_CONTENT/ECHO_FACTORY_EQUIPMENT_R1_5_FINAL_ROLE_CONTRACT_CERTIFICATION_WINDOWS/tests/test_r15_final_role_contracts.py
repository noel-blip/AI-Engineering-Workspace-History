import json, unittest
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]

class R15FinalRoleContractTests(unittest.TestCase):
    def test_baseline_is_sealed_r14(self):
        v=json.loads((ROOT/'config/baseline_validity.json').read_text())
        self.assertEqual(v['source_round'],'R1.4')
        self.assertEqual(v['archive'],'baseline_r1_4_20260921_204145.zip')
        self.assertIn('GLOBAL:E_COEXISTENCE_ROLE_GATE',v['invalidated_reasons'])

    def test_scout_contract_retires_generic_fact_gate(self):
        src=(ROOT/'qualifier/r15.py').read_text()
        self.assertIn('three production-shaped read-only Scout tasks',src)
        self.assertNotIn('run_scout_fact_closure',src)
        validity=json.loads((ROOT/'config/baseline_validity.json').read_text())
        self.assertNotIn('fact_discipline',validity['valid_tasks']['qwen35_4b']['A_COMPAT_SPEED'])

    def test_scout_has_three_distinct_real_tasks(self):
        src=(ROOT/'qualifier/r15.py').read_text()
        for name in ['locate_player_offset','collector_route_triage','crash_evidence_handoff']:
            self.assertIn(name,src)
        self.assertIn('READ_ONLY_TOOLS',src)

    def test_scout_does_not_force_redundant_search_sequence(self):
        src=(ROOT/'qualifier/r15.py').read_text()
        self.assertIn('"required_tools":{"read_file"}',src)
        self.assertNotIn('"required_tools":{"search_text","read_file"}',src)

    def test_scout_deep_capability_has_real_budget(self):
        p=json.loads((ROOT/'config/profiles.json').read_text())
        self.assertFalse(p['ROLE_SCOUT_FAST']['think'])
        self.assertTrue(p['ROLE_SCOUT_DEEP']['think'])
        self.assertGreaterEqual(int(p['ROLE_SCOUT_DEEP']['num_predict']),2048)

    def test_implementer_is_fast_first(self):
        src=(ROOT/'qualifier/r15.py').read_text()
        self.assertIn('"ROLE_IMPLEMENT_FAST"',src)
        self.assertIn('"ROLE_IMPLEMENT_DEEP"',src)
        self.assertIn('completed fast patch was inadequate',src)
        p=json.loads((ROOT/'config/profiles.json').read_text())
        self.assertFalse(p['ROLE_IMPLEMENT_FAST']['think'])
        self.assertTrue(p['ROLE_IMPLEMENT_DEEP']['think'])

    def test_implementer_has_three_distinct_repairs(self):
        src=(ROOT/'qualifier/r15.py').read_text()
        for name in ['refund_boundary','player_offset','cache_ttl']:
            self.assertIn(name,src)

    def test_implementation_uses_handoff_and_no_repo_rediscovery(self):
        src=(ROOT/'qualifier/r15.py').read_text()
        self.assertIn('HANDOFF',src)
        self.assertIn('Do not rediscover the repository',src)
        self.assertIn('"generic_repo_rediscovery":False',src)

    def test_verification_is_deterministic_controller_work(self):
        src=(ROOT/'qualifier/r15.py').read_text()
        self.assertIn('run_visible_tests(repo)',src)
        self.assertIn('hidden_semantics',src)
        self.assertIn('"deterministic_verification":True',src)

    def test_coexistence_is_scheduler_policy_not_role_gate(self):
        policy=json.loads((ROOT/'config/certification_policy.json').read_text())
        self.assertFalse(policy['scheduler_policy']['coexistence_is_role_gate'])
        src=(ROOT/'qualifier/r15.py').read_text()
        self.assertIn('HOST_SCHEDULING_POLICY.json',src)
        self.assertIn('"role_gate":False',src)

    def test_required_roles_are_project_specific(self):
        policy=json.loads((ROOT/'config/certification_policy.json').read_text())
        self.assertEqual(set(policy['required_roles']),{'INVESTIGATOR','IMPLEMENTER','REVIEWER','CHEAP_SCOUT','VISUAL_RUNTIME'})

    def test_no_model_hunt(self):
        src=(ROOT/'qualifier/r15.py').read_text()
        self.assertNotIn('pull_streaming',src)
        self.assertTrue('R14QualifierEngine' in src)  # inherits the no-pull resolver

    def test_model_cleanup_is_terminal(self):
        src=(ROOT/'qualifier/r15.py').read_text()
        self.assertIn('final_model_cleanup',src)
        self.assertIn('unload_all_verified',src)

    def test_stop_rule_ends_round1_after_fair_contract(self):
        policy=json.loads((ROOT/'config/certification_policy.json').read_text())
        self.assertTrue(policy['stop_rule']['round1_ends_after_fair_role_contract_closure'])

    def test_donor_mechanisms_are_reused_not_rebuilt(self):
        donor=json.loads((ROOT/'docs/DONOR_SCOPE_AND_COMPATIBILITY.json').read_text())
        row=donor['r1_5_final_role_contracts']
        self.assertIn('MECHANISM_COMPATIBILITY.json',row['already_proven_mechanisms_reused'])
        self.assertIn('full multi-agent controller/nervous system',row['deferred_outside_round1'])

    def test_output_budget_exhaustion_is_nonquality_not_wrong_answer(self):
        src=(ROOT/'qualifier/r15.py').read_text()
        self.assertIn('OUTPUT_BUDGET_EXHAUSTED_BEFORE_FINAL_ACTION',src)
        self.assertIn('_output_budget_nonquality',src)

    def test_target_model_digest_mismatch_blocks_evidence_mixing(self):
        src=(ROOT/'qualifier/r15.py').read_text()
        self.assertIn('TARGET_MODEL_IDENTITY_BLOCKER.json',src)
        self.assertIn('required role model identity/digest changed since R1.4',src)

    def test_write_scope_violation_is_hard_failure_not_escalated_away(self):
        src=(ROOT/'qualifier/r15.py').read_text()
        self.assertIn('write denied',src)
        self.assertIn('fast_hard',src)

if __name__=='__main__': unittest.main()
