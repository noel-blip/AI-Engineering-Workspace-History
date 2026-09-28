import json, tempfile, unittest
from pathlib import Path

from qualifier.report import build_final_certification

ROOT=Path(__file__).resolve().parents[1]

class R14FinalClosureTests(unittest.TestCase):
    def test_fast_structured_deep_budget_preserves_capability(self):
        p=json.loads((ROOT/'config/profiles.json').read_text())['FAST_STRUCTURED']
        self.assertTrue(p['deep_think'])
        self.assertGreaterEqual(p['deep_num_predict'],512)
        self.assertGreaterEqual(p['deep_num_ctx'],p['num_ctx'])

    def test_role_shaped_implementation_profiles_split_reasoning(self):
        p=json.loads((ROOT/'config/profiles.json').read_text())
        self.assertTrue(p['ROLE_IMPLEMENT_DECIDE']['think'])
        self.assertFalse(p['ROLE_IMPLEMENT_VERIFY']['think'])
        self.assertGreater(p['ROLE_IMPLEMENT_DECIDE']['num_predict'],p['ROLE_IMPLEMENT_VERIFY']['num_predict'])

    def test_final_closure_has_no_model_hunt(self):
        src=(ROOT/'qualifier/r14.py').read_text()
        self.assertIn('MODEL_NOT_INSTALLED_FINAL_CLOSURE_NO_PULL',src)
        self.assertNotIn('pull_streaming',src)

    def test_r13_baseline_invalidates_only_known_material_measurements(self):
        v=json.loads((ROOT/'config/baseline_validity.json').read_text())
        self.assertEqual(v['source_round'],'R1.3')
        self.assertIn('qwen35_4b:A_COMPAT_SPEED:fact_discipline',v['invalidated_reasons'])
        self.assertIn('qwen35_9b_incumbent:D_REPEATABILITY:bounded_repair',v['invalidated_reasons'])
        self.assertIn('GLOBAL:E_COEXISTENCE',v['invalidated_reasons'])
        self.assertNotIn('fact_discipline',v['valid_tasks']['qwen35_4b']['A_COMPAT_SPEED'])

    def test_coexistence_is_fixed_window_and_continuous_pressure(self):
        src=(ROOT/'qualifier/r14.py').read_text()
        self.assertIn('"--seconds",str(window)',src)
        self.assertIn('while work.poll() is None',src)
        self.assertNotIn('STOP_WORKLOAD.flag',src)
        self.assertIn('model_active_fraction',src)

    def test_implementer_uses_upstream_handoff_not_generic_rediscovery(self):
        src=(ROOT/'qualifier/r14.py').read_text()
        self.assertIn('IMPLEMENTATION_HANDOFF.json',src)
        self.assertIn('generic_repo_rediscovery',src)
        self.assertIn('_tool_schema("write_file")',src)
        self.assertIn('_tool_schema("run_tests")',src)

    def test_general_fallback_not_required_role(self):
        policy=json.loads((ROOT/'config/certification_policy.json').read_text())
        self.assertNotIn('GENERAL_FALLBACK',policy['required_roles'])
        self.assertIn('GENERAL_FALLBACK',policy['advisory_routing_capabilities'])

    def test_round1_stop_rule_is_explicit(self):
        policy=json.loads((ROOT/'config/certification_policy.json').read_text())
        self.assertTrue(policy['stop_rule']['no_more_round1_qualifier_revision_after_fair_role_closure'])

    def test_deep_runtime_failure_is_not_collapsed_to_fast_wrong_quality(self):
        src=(ROOT/'qualifier/engine.py').read_text()
        self.assertIn('capability_escalation_incomplete',src)
        self.assertIn('DEEP_PATH_INCOMPLETE',src)

    def test_goal_uses_policy_required_roles_not_every_reported_role(self):
        src=(ROOT/'qualifier/report.py').read_text()
        self.assertIn('required_roles=list(policy.get("required_roles") or ROLE_TASKS.keys())',src)

    def test_certification_can_pass_without_general_fallback_when_policy_excludes_it(self):
        # This is a unit test of the stop-gate semantics, not model evidence.
        with tempfile.TemporaryDirectory() as td:
            run=Path(td)
            (run/'PROVENANCE').mkdir()
            (run/'PROVENANCE/PACKAGE_IDENTITY.json').write_text('{}')
            (run/'PROVENANCE/SOURCE_MANIFEST.json').write_text('{}')
            (run/'BASELINE_IMPORT_RECEIPT.json').write_text(json.dumps({'pass':True}))
            roles=['INVESTIGATOR','IMPLEMENTER','REVIEWER','CHEAP_SCOUT','VISUAL_RUNTIME','GENERAL_FALLBACK']
            role_scores={r:{'quality_score':100,'required_unavailable':[],'required_not_perfect':[],'hard_failure':False} for r in roles}
            cards={'m':{'model':'m','size_bytes':1,'unresolved_infra':[],'resource_ceilings':[],'performance_ceilings':[], 'cheap_scout_gate':{'pass':True},'context_certified_through':'large','context_coverage_score':100,'role_scores':role_scores,'base_results':{}}}
            finalists={r:['m'] for r in roles}
            repeat={
              'm:investigation':{'operationally_stable':True},
              'm:bounded_repair':{'operationally_stable':True},
              'm:adversarial_review':{'operationally_stable':True},
              'm:tool_dependency':{'operationally_stable':True},
              'm:vision':{'operationally_stable':True},
            }
            co={'status':'COMPLETED','models':{'m':{'pass':True}}}
            policy={'required_roles':['INVESTIGATOR','IMPLEMENTER','REVIEWER','CHEAP_SCOUT','VISUAL_RUNTIME'],'role_quality_minimum':85,'context_role_minimum':{}}
            cert=build_final_certification(run,[{'id':'m','model':'m'}],cards,finalists,repeat,co,{'pass':True,'remaining_models':[]},mechanism_compatibility={'pass':True},policy=policy)
            self.assertTrue(cert['ROUND1_PRODUCTION_GRADE_PASSED'])

if __name__=='__main__': unittest.main()
