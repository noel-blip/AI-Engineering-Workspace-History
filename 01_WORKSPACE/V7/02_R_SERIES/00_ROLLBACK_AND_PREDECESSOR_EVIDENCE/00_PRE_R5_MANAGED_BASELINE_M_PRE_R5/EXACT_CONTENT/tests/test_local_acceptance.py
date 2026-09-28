from __future__ import annotations

import json
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from workspace.errors import ProviderProtocolError
from workspace.local_acceptance import validate_local_models


class _EchoModelHandler(BaseHTTPRequestHandler):
    requested_models = []
    requests = []
    bad_model = None

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        request = json.loads(self.rfile.read(length).decode("utf-8"))
        requested = request["model"]
        type(self).requests.append(request)
        if request.get("think") is not False or "think" in request.get("options", {}):
            self.send_response(422)
            self.end_headers()
            return
        type(self).requested_models.append(requested)
        actual = "unexpected" if requested == type(self).bad_model else requested
        user_payload = json.loads(request["messages"][1]["content"])
        if "expected_payload" in user_payload:
            payload = user_payload["expected_payload"]
        elif "final_targets" in user_payload and "review_rules" in user_payload:
            payload = {"approved": True, "findings": [], "fact_ids": []}
        else:
            self.send_response(422)
            self.end_headers()
            return
        content = json.dumps(payload, separators=(",", ":"))
        body = json.dumps({
            "model": actual,
            "done": True,
            "message": {"role": "assistant", "content": content},
        }).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format, *args):
        return


class LocalModelAcceptanceTests(unittest.TestCase):
    def _config(self, root: Path, port: int) -> Path:
        path = root / "config.json"
        path.write_text(json.dumps({
            "runtime_root": "runtime",
            "providers": [
                {
                    "id": "analysis-review",
                    "type": "ollama",
                    "base_url": f"http://127.0.0.1:{port}",
                    "models": {
                        "selection": "analysis-model",
                        "facts": "analysis-model",
                        "decision": "analysis-model",
                        "review": "analysis-model",
                    },
                    "high_risk_allowed": True,
                    "allow_sensitive_payload": True,
                },
                {
                    "id": "implementation",
                    "type": "ollama",
                    "base_url": f"http://127.0.0.1:{port}",
                    "models": {"implementation": "implementation-model"},
                    "high_risk_allowed": True,
                    "allow_sensitive_payload": True,
                },
            ],
            "routes": {
                "selection": ["analysis-review"],
                "facts": ["analysis-review"],
                "decision": ["analysis-review"],
                "implementation": ["implementation"],
                "review": ["analysis-review"],
            },
        }))
        return path

    def test_every_unique_model_and_production_fact_route_are_checked(self):
        _EchoModelHandler.requested_models = []
        _EchoModelHandler.requests = []
        _EchoModelHandler.bad_model = None
        server = ThreadingHTTPServer(("127.0.0.1", 0), _EchoModelHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                result = validate_local_models(self._config(root, server.server_port), root / "out")
            self.assertEqual(result["status"], "PASS")
            self.assertEqual(result["model_count"], 2)
            self.assertEqual(result["schema"], "workspace-v7-local-model-acceptance-14")
            self.assertEqual(result["fact_record_cap"], 80)
            self.assertEqual(result["fact_output_max_items"], 6)
            self.assertEqual(result["fact_claim_max_chars"], 360)
            self.assertEqual(result["fact_num_predict"], 1024)
            self.assertEqual(result["decision_fact_max_items"], 24)
            self.assertEqual(result["decision_num_ctx"], 8192)
            self.assertEqual(result["decision_num_predict"], 1024)
            self.assertEqual(result["implementation_num_ctx"], 8192)
            self.assertEqual(result["implementation_num_predict"], 768)
            self.assertEqual(result["implementation_request_max_bytes"], 24 * 1024)
            self.assertEqual(result["decision_request_max_bytes"], 14 * 1024)
            self.assertEqual(result["decision_prompt_projection"], ["fact_id", "path", "claim"])
            self.assertEqual(
                result["deterministic_decision_semantics"],
                [
                    "closed_status_enum",
                    "closed_fact_id_enum",
                    "closed_target_path_enum",
                    "nonempty_blockers_when_blocked",
                    "empty_blockers_when_ready",
                    "single_exact_error_protocol_repair",
                    "capacity_safe_compact_fact_projection",
                    "format_schema_not_duplicated_in_prompt",
                ],
            )
            self.assertEqual(
                result["deterministic_implementation_semantics"],
                [
                    "closed_exact_target_path_enum",
                    "closed_action_enum",
                    "closed_fact_id_enum",
                    "closed_change_object_keys",
                    "bounded_numbered_source_excerpts",
                    "controller_sealed_line_region_hashes",
                    "deterministic_owner_adopt_without_model_generation",
                    "nonretryable_generation_length_exhaustion",
                    "single_exact_error_protocol_repair",
                ],
            )
            self.assertEqual(result["structured_thinking"], "disabled")
            self.assertEqual(
                result["deterministic_fact_semantics"],
                [
                    "ascending_record_range",
                    "non_blank_claim",
                    "unique_fact_identity",
                    "single_exact_error_protocol_repair",
                ],
            )
            self.assertEqual(
                result["deterministic_review_semantics"],
                [
                    "candidate_authored_paths_only",
                    "adopt_hash_only_context",
                    "root_fact_ids_derived_only_from_finding_fact_ids",
                    "diff_presence_contradiction_rejected",
                    "single_bounded_semantic_retry",
                    "generic_review_route_probe_before_install",
                    "exact_guarded_production_replay_is_controller_deterministic",
                    "stochastic_review_bypassed_only_for_exact_sealed_policy",
                    "normal_candidates_still_require_independent_model_review",
                ],
            )
            self.assertTrue(all(item["think"] is False for item in result["models"]))
            self.assertEqual(result["probe_count"], 5)
            self.assertEqual(result["probe_execution_policy"], "grouped_by_model_without_return_switch")
            self.assertEqual(
                [item["probe_schema"] for item in result["models"]],
                [
                    "owner-authorized-adopt-decision",
                    "production-sized-bounded-decision",
                    "production-sized-fact-extraction",
                    "generic-candidate-review-route",
                    "bounded-line-edit-implementation",
                ],
            )
            review_result = next(item for item in result["models"] if item["probe_schema"] == "generic-candidate-review-route")
            self.assertEqual(review_result["probe_scope"], "generic_non_guarded_candidate")
            self.assertFalse(review_result["exact_guarded_task_model_approval_required"])
            review_requests = [
                json.loads(request["messages"][1]["content"])
                for request in _EchoModelHandler.requests
                if "final_targets" in json.loads(request["messages"][1]["content"])
            ]
            self.assertEqual(len(review_requests), 1)
            self.assertNotEqual(
                review_requests[0].get("owner_goal"),
                "Reconcile the exact current dirty Echo Music baseline into one verified clean Git commit before Phase 8.",
            )
            self.assertEqual(
                _EchoModelHandler.requested_models,
                ["analysis-model", "analysis-model", "analysis-model", "analysis-model", "implementation-model"],
            )
            implementation_request = _EchoModelHandler.requests[-1]
            self.assertEqual(implementation_request["options"]["num_ctx"], 8192)
            self.assertEqual(implementation_request["options"]["num_predict"], 768)
            implementation_item = implementation_request["format"]["properties"]["changes"]["items"]
            self.assertEqual(
                implementation_item["properties"]["path"]["enum"],
                ["main.txt"],
            )
            self.assertEqual(
                implementation_item["properties"]["rationale_fact_ids"]["items"]["enum"],
                ["fact-1"],
            )
            self.assertFalse(implementation_item["additionalProperties"])
            self.assertIn("line_edits", implementation_item["required"])
            self.assertNotIn("replacement_text", implementation_item["properties"])
            line_edit_item = implementation_item["properties"]["line_edits"]["items"]
            self.assertEqual(
                set(line_edit_item["required"]),
                {"start_line", "end_line", "replacement_text"},
            )
            self.assertNotIn("expected_region_sha256", line_edit_item["properties"])
            decision_requests = [
                request for request in _EchoModelHandler.requests
                if json.loads(request["messages"][1]["content"]).get("facts")
                and request["options"].get("num_predict") == 1024
            ]
            self.assertEqual(len(decision_requests), 1)
            self.assertEqual(decision_requests[0]["options"]["num_ctx"], 8192)
            self.assertEqual(decision_requests[0]["options"]["num_predict"], 1024)
            self.assertLessEqual(
                len(json.dumps(decision_requests[0], separators=(",", ":")).encode("utf-8")),
                14 * 1024,
            )
            production_decision = next(
                item for item in result["models"]
                if item["probe_schema"] == "production-sized-bounded-decision"
            )
            self.assertLessEqual(production_decision["request_bytes"], 14 * 1024)
            self.assertEqual(production_decision["request_max_bytes"], 14 * 1024)
        finally:
            server.shutdown()
            server.server_close()


    def test_production_probes_complete_before_switching_to_implementation_model(self):
        _EchoModelHandler.requested_models = []
        _EchoModelHandler.requests = []
        _EchoModelHandler.bad_model = None
        server = ThreadingHTTPServer(("127.0.0.1", 0), _EchoModelHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                result = validate_local_models(self._config(root, server.server_port), root / "out")
            self.assertEqual(result["status"], "PASS")
            self.assertEqual(result["probe_execution_policy"], "grouped_by_model_without_return_switch")
            self.assertEqual(
                _EchoModelHandler.requested_models,
                ["analysis-model", "analysis-model", "analysis-model", "analysis-model", "implementation-model"],
            )
            self.assertNotIn(
                ["analysis-model", "implementation-model", "analysis-model"],
                [_EchoModelHandler.requested_models[index:index + 3] for index in range(2)],
            )
        finally:
            server.shutdown()
            server.server_close()

    def test_exact_guarded_task_is_not_sent_to_stochastic_review_acceptance(self):
        _EchoModelHandler.requested_models = []
        _EchoModelHandler.requests = []
        _EchoModelHandler.bad_model = None
        server = ThreadingHTTPServer(("127.0.0.1", 0), _EchoModelHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                result = validate_local_models(self._config(root, server.server_port), root / "out")
            self.assertEqual(result["status"], "PASS")
            review_payloads = [
                json.loads(request["messages"][1]["content"])
                for request in _EchoModelHandler.requests
                if "review_rules" in json.loads(request["messages"][1]["content"])
            ]
            self.assertEqual(len(review_payloads), 1)
            self.assertIn("Preserve three exact owner-byte ADOPT targets", review_payloads[0]["owner_goal"])
            self.assertNotIn(
                "Reconcile the exact current dirty Echo Music baseline",
                review_payloads[0]["owner_goal"],
            )
        finally:
            server.shutdown()
            server.server_close()

    def test_model_identity_mismatch_blocks_acceptance(self):
        _EchoModelHandler.requested_models = []
        _EchoModelHandler.requests = []
        _EchoModelHandler.bad_model = "implementation-model"
        server = ThreadingHTTPServer(("127.0.0.1", 0), _EchoModelHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with tempfile.TemporaryDirectory() as temp, self.assertRaises(ProviderProtocolError):
                root = Path(temp)
                validate_local_models(self._config(root, server.server_port), root / "out")
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()
