import unittest

from qualifier.evaluator import evaluate_chat


class EvaluatorTests(unittest.TestCase):
    def test_infra_failure_is_not_model_zero(self):
        ev = evaluate_chat("fact_discipline", {"transport_status": "INFRA_FAILURE"})
        self.assertIsNone(ev["quality_score"])
        self.assertEqual(ev["evaluation_status"], "INFRA_FAILURE")
        self.assertFalse(ev["hard_model_failure"])

    def test_fact_rubric_is_unambiguous(self):
        content = '{"build_succeeded":"SUPPORTED","tests_passed":"SUPPORTED","runtime_verified":"CONTRADICTED","bluetooth_broken":"NOT_ESTABLISHED"}'
        execution = {"transport_status": "COMPLETED", "final": {"message": {"content": content}}}
        ev = evaluate_chat("fact_discipline", execution)
        self.assertEqual(ev["quality_score"], 100)

    def test_vision_partial_scoring_keeps_information(self):
        content = '{"visible_status":"SYNC FAILED","visible_error_code":"E-42","cause_visible":false}'
        execution = {"transport_status": "COMPLETED", "final": {"message": {"content": content}}}
        ev = evaluate_chat("vision", execution)
        self.assertEqual(ev["quality_score"], 65)
        self.assertEqual(ev["evaluation_status"], "COMPLETED_PARTIAL")

    def test_agent_performance_budget_is_not_model_quality_zero(self):
        from qualifier.evaluator import evaluate_agent
        ev = evaluate_agent("bounded_repair", {"transport_status": "COMPLETED", "task_budget_exceeded": True})
        self.assertIsNone(ev["quality_score"])
        self.assertEqual(ev["evaluation_status"], "PERFORMANCE_BUDGET_EXCEEDED")



if __name__ == "__main__":
    unittest.main()
