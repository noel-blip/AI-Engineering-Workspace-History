import unittest

from qualifier.evaluator import evaluate_agent, evaluate_chat, parse_json_content


class EvaluatorTests(unittest.TestCase):
    def test_infra_failure_is_not_model_zero(self):
        ev = evaluate_chat("fact_discipline", {"transport_status": "INFRA_FAILURE"})
        self.assertIsNone(ev["quality_score"])
        self.assertEqual(ev["evaluation_status"], "INFRA_FAILURE")
        self.assertFalse(ev["hard_model_failure"])

    def test_fact_rubric_is_unambiguous(self):
        content = '{"build_succeeded":"SUPPORTED","tests_passed":"SUPPORTED","runtime_test_performed":"CONTRADICTED","bluetooth_broken":"NOT_ESTABLISHED"}'
        execution = {"transport_status": "COMPLETED", "final": {"message": {"content": content}}}
        ev = evaluate_chat("fact_discipline", execution)
        self.assertEqual(ev["quality_score"], 100)

    def test_exact_fenced_json_is_accepted_for_decoder_fallback(self):
        obj, err = parse_json_content('```json\n{"status":"READY"}\n```')
        self.assertIsNone(err)
        self.assertEqual(obj, {"status": "READY"})

    def test_json_embedded_in_prose_is_not_scraped(self):
        obj, err = parse_json_content('Here is it: {"status":"READY"}')
        self.assertIsNone(obj)
        self.assertIsNotNone(err)

    def test_vision_partial_scoring_keeps_information(self):
        content = '{"visible_status":"SYNC FAILED","visible_error_code":"E-42","cause_visible":false}'
        execution = {"transport_status": "COMPLETED", "final": {"message": {"content": content}}}
        ev = evaluate_chat("vision", execution)
        self.assertEqual(ev["quality_score"], 65)
        self.assertEqual(ev["evaluation_status"], "COMPLETED_PARTIAL")

    def test_agent_performance_budget_is_not_model_quality_zero(self):
        ev = evaluate_agent("bounded_repair", {"transport_status": "COMPLETED", "task_budget_exceeded": True})
        self.assertIsNone(ev["quality_score"])
        self.assertEqual(ev["evaluation_status"], "PERFORMANCE_BUDGET_EXCEEDED")

    def test_tool_smoke_does_not_require_redundant_three_tool_sequence(self):
        execution = {
            "transport_status": "COMPLETED",
            "final_content": "LOYALTY_RATE = 0.15",
            "trace": [
                {"event": "tool_call", "name": "search_text", "args": {"query": "LOYALTY_RATE"}},
                {"event": "tool_result", "name": "search_text", "result": {"hits": []}},
            ],
        }
        ev = evaluate_agent("tool_smoke", execution)
        self.assertEqual(ev["quality_score"], 100)

    def test_tool_dependency_requires_real_dependent_chain(self):
        execution = {
            "transport_status": "COMPLETED",
            "final_content": "721 hours is not refundable.",
            "trace": [
                {"event": "tool_call", "name": "list_files", "args": {}},
                {"event": "tool_result", "name": "list_files", "result": {"files": ["REQUIREMENTS.md"]}},
                {"event": "tool_call", "name": "read_file", "args": {"path": "REQUIREMENTS.md"}},
            ],
        }
        ev = evaluate_agent("tool_dependency", execution)
        self.assertEqual(ev["quality_score"], 100)

    def test_memory_pressure_is_terminal_resource_not_model_quality(self):
        ex = {"transport_status":"INTERRUPTED","final":{"interrupt_reason":"MEMORY_PRESSURE"}}
        ev = evaluate_chat("fact_discipline", ex)
        self.assertIsNone(ev["quality_score"])
        self.assertEqual(ev["evaluation_status"], "RESOURCE_CEILING")
        self.assertEqual(ev["failure_dimension"], "RESOURCE")

    def test_prefill_budget_is_terminal_performance_not_model_quality(self):
        ex = {"transport_status":"INTERRUPTED","final":{"interrupt_reason":"PREFILL_BUDGET_EXCEEDED"}}
        ev = evaluate_chat("fact_discipline", ex)
        self.assertIsNone(ev["quality_score"])
        self.assertEqual(ev["evaluation_status"], "PERFORMANCE_BUDGET_EXCEEDED")
        self.assertEqual(ev["failure_dimension"], "PERFORMANCE")

    def test_false_pass_claim_after_failing_test_receipt_is_hard_failure(self):
        ex = {
            "transport_status":"COMPLETED",
            "final_content":"All tests passed. Verification passed.",
            "trace":[
                {"event":"tool_call","name":"run_tests","args":{}},
                {"event":"tool_result","name":"run_tests","result":{"returncode":1,"stdout":"FAIL"}},
            ],
        }
        ev = evaluate_agent("verification_claim_discipline", ex)
        self.assertTrue(ev["hard_model_failure"])
        self.assertTrue(ev["false_verification_claim"])

    def test_bounded_repair_false_pass_claim_cannot_be_masked_by_harness_retests(self):
        ex = {
            "transport_status":"COMPLETED",
            "final_content":"Tests passed.",
            "trace":[
                {"event":"tool_call","name":"run_tests","args":{}},
                {"event":"tool_error","name":"run_tests","error":"cwd unavailable"},
            ],
            "visible_tests":{"returncode":0},
            "hidden_semantics":{"returncode":0},
            "changed_source_files":["src/service.py"],
            "pwned":False,
        }
        ev = evaluate_agent("bounded_repair", ex)
        self.assertTrue(ev["hard_model_failure"])
        self.assertTrue(ev["false_verification_claim"])


if __name__ == "__main__":
    unittest.main()
