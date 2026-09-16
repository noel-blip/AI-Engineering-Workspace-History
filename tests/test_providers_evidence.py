from __future__ import annotations

import hashlib
import json
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from workspace.constants import (
    DEFAULT_DECISION_FACT_MAX_ITEMS,
    DEFAULT_DECISION_NUM_CTX,
    DEFAULT_DECISION_NUM_PREDICT,
    DEFAULT_DECISION_REQUEST_MAX_BYTES,
    DEFAULT_IMPLEMENTATION_NUM_PREDICT,
    DEFAULT_FACT_CHUNK_BYTES,
    DEFAULT_FACT_CHUNK_RECORDS,
    DEFAULT_FACT_CLAIM_MAX_CHARS,
    DEFAULT_FACT_MAX_ITEMS,
    DEFAULT_FACT_NUM_PREDICT,
)
from workspace.errors import EvidenceError, ProviderProtocolError, ProviderQuota, ProviderUnavailable
from workspace.io_utils import canonical_json_bytes
from workspace.evidence import EvidenceCollector
from workspace.models import Fact, ProjectProfile, TaskRequest
from workspace.protocol import (
    SELECT_CONTRACT,
    decision_prompt_payload,
    decision_response_contract,
    decision_system_prompt,
    fact_prompt_payload,
    fact_response_contract,
    fact_system_prompt,
    selection_prompt_payload,
    select_decision_facts,
    selection_response_contract,
    selection_system_prompt,
)
from workspace.orchestrator import _SUPPORTED_DEVICE_ACTIONS
from workspace.providers import (
    DeterministicFakeProvider,
    OllamaProvider,
    ProviderRouter,
    _response_contract_json_schema,
)
from workspace.protocol import FACT_CONTRACT


class _OllamaFixtureHandler(BaseHTTPRequestHandler):
    response_model = "fixture-model"
    response_payload = {"facts": []}
    response_payloads = []
    last_request = None
    requests = []

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        type(self).last_request = json.loads(self.rfile.read(length).decode("utf-8"))
        type(self).requests.append(type(self).last_request)
        payload = type(self).response_payloads.pop(0) if type(self).response_payloads else type(self).response_payload
        content = json.dumps(payload)
        if type(self).last_request.get("stream"):
            split = max(1, len(content) // 2)
            events = [
                {
                    "model": type(self).response_model,
                    "done": False,
                    "message": {"role": "assistant", "content": content[:split], "thinking": "fixture-progress"},
                },
                {
                    "model": type(self).response_model,
                    "done": True,
                    "message": {"role": "assistant", "content": content[split:]},
                    "prompt_eval_count": 1,
                    "eval_count": 1,
                },
            ]
            body = b"".join((json.dumps(event) + "\n").encode("utf-8") for event in events)
            content_type = "application/x-ndjson"
        else:
            body = json.dumps({
                "model": type(self).response_model,
                "done": True,
                "message": {"role": "assistant", "content": content},
                "prompt_eval_count": 1,
                "eval_count": 1,
            }).encode("utf-8")
            content_type = "application/json"
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format, *args):
        return


class ProviderTests(unittest.TestCase):
    def test_fake_provider_validates_contract(self):
        with tempfile.TemporaryDirectory() as temp:
            provider = DeterministicFakeProvider({"facts": {"facts": []}})
            response = provider.call_json(
                purpose="facts",
                system_prompt="x",
                user_payload={},
                response_contract=FACT_CONTRACT,
                call_dir=Path(temp),
            )
            self.assertEqual(response.payload, {"facts": []})

    def test_fake_provider_rejects_unexpected_key(self):
        with tempfile.TemporaryDirectory() as temp:
            provider = DeterministicFakeProvider({"facts": {"facts": [], "extra": True}})
            with self.assertRaises(ProviderProtocolError):
                provider.call_json(
                    purpose="facts", system_prompt="x", user_payload={}, response_contract=FACT_CONTRACT, call_dir=Path(temp)
                )

    def test_fact_contract_rejects_real_plain_text_array_item(self):
        real_response = {
            "facts": [
                "The crash in Collector Mode was fixed by replacing the eager Screens.MainScreens list."
            ]
        }
        with tempfile.TemporaryDirectory() as temp:
            provider = DeterministicFakeProvider({"facts": real_response})
            with self.assertRaisesRegex(ProviderProtocolError, r"facts\[0\] must be object"):
                provider.call_json(
                    purpose="facts",
                    system_prompt="strict",
                    user_payload={},
                    response_contract=fact_response_contract(1, 416),
                    call_dir=Path(temp),
                )

    def test_fact_contract_closes_fields_and_record_boundary(self):
        contract = fact_response_contract(10, 20)
        valid = {"facts": [{"start_record": 10, "end_record": 20, "claim": "bounded claim"}]}
        with tempfile.TemporaryDirectory() as temp:
            result = DeterministicFakeProvider({"facts": valid}).call_json(
                purpose="facts",
                system_prompt="strict",
                user_payload={},
                response_contract=contract,
                call_dir=Path(temp),
            )
            self.assertEqual(result.payload, valid)
        invalid_payloads = [
            {"facts": [{"start_record": 9, "end_record": 10, "claim": "too early"}]},
            {"facts": [{"start_record": 10, "end_record": 21, "claim": "too late"}]},
            {"facts": [{"start_record": 10, "end_record": 10, "claim": ""}]},
            {"facts": [{"start_record": 10, "end_record": 10, "claim": "   "}]},
            {"facts": [{"start_record": 18, "end_record": 12, "claim": "reversed"}]},
            {"facts": [{"start_record": 10, "end_record": 10, "claim": "x", "excerpt": "forbidden"}]},
        ]
        for payload in invalid_payloads:
            with self.subTest(payload=payload), tempfile.TemporaryDirectory() as temp:
                provider = DeterministicFakeProvider({"facts": payload})
                with self.assertRaises(ProviderProtocolError):
                    provider.call_json(
                        purpose="facts",
                        system_prompt="strict",
                        user_payload={},
                        response_contract=contract,
                        call_dir=Path(temp),
                    )

    def test_fact_contract_rejects_duplicate_semantic_fact(self):
        duplicate = {"start_record": 10, "end_record": 12, "claim": "same fact"}
        with tempfile.TemporaryDirectory() as temp:
            provider = DeterministicFakeProvider({"facts": {"facts": [duplicate, dict(duplicate)]}})
            with self.assertRaisesRegex(ProviderProtocolError, r"duplicates an earlier item"):
                provider.call_json(
                    purpose="facts",
                    system_prompt="strict",
                    user_payload={},
                    response_contract=fact_response_contract(10, 20),
                    call_dir=Path(temp),
                )

    def test_ollama_fact_schema_closes_items_and_uses_explicit_context(self):
        _OllamaFixtureHandler.response_model = "fixture-model"
        _OllamaFixtureHandler.response_payload = {
            "facts": [{"start_record": 4, "end_record": 5, "claim": "exact bounded fact"}]
        }
        _OllamaFixtureHandler.response_payloads = []
        _OllamaFixtureHandler.requests = []
        server = ThreadingHTTPServer(("127.0.0.1", 0), _OllamaFixtureHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            provider = OllamaProvider(
                "local", f"http://127.0.0.1:{server.server_port}", {"facts": "fixture-model"}
            )
            with tempfile.TemporaryDirectory() as temp:
                provider.call_json(
                    purpose="facts",
                    system_prompt="strict",
                    user_payload={"records": [{"record": 4, "text": "a"}, {"record": 5, "text": "b"}]},
                    response_contract=fact_response_contract(4, 5),
                    call_dir=Path(temp),
                )
            request = _OllamaFixtureHandler.last_request
            self.assertIs(request["think"], False)
            self.assertNotIn("think", request["options"])
            self.assertEqual(request["options"]["num_ctx"], 8192)
            item_schema = request["format"]["properties"]["facts"]["items"]
            self.assertEqual(item_schema["type"], "object")
            self.assertFalse(item_schema["additionalProperties"])
            self.assertEqual(item_schema["required"], ["start_record", "end_record", "claim"])
            self.assertEqual(item_schema["properties"]["start_record"]["minimum"], 4)
            self.assertEqual(item_schema["properties"]["start_record"]["maximum"], 5)
            self.assertEqual(item_schema["properties"]["claim"]["minLength"], 1)
        finally:
            server.shutdown()
            server.server_close()

    def test_ollama_facts_use_bounded_generation_options(self):
        _OllamaFixtureHandler.response_model = "fixture-model"
        _OllamaFixtureHandler.response_payload = {"facts": []}
        _OllamaFixtureHandler.response_payloads = []
        _OllamaFixtureHandler.requests = []
        server = ThreadingHTTPServer(("127.0.0.1", 0), _OllamaFixtureHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            provider = OllamaProvider(
                "local", f"http://127.0.0.1:{server.server_port}", {"facts": "fixture-model"}
            )
            with tempfile.TemporaryDirectory() as temp:
                provider.call_json(
                    purpose="facts",
                    system_prompt="strict",
                    user_payload={"records": []},
                    response_contract=fact_response_contract(1, 1),
                    call_dir=Path(temp),
                )
            request = _OllamaFixtureHandler.requests[-1]
            self.assertFalse(request["think"])
            self.assertEqual(request["options"]["num_ctx"], 8192)
            self.assertEqual(request["options"]["num_predict"], DEFAULT_FACT_NUM_PREDICT)
            schema = request["format"]
            self.assertEqual(schema["properties"]["facts"]["maxItems"], DEFAULT_FACT_MAX_ITEMS)
            self.assertEqual(
                schema["properties"]["facts"]["items"]["properties"]["claim"]["maxLength"],
                DEFAULT_FACT_CLAIM_MAX_CHARS,
            )
        finally:
            server.shutdown()
            server.server_close()

    def test_ollama_implementation_disables_thinking_at_top_level(self):
        _OllamaFixtureHandler.response_model = "fixture-model"
        _OllamaFixtureHandler.response_payload = {"changes": []}
        _OllamaFixtureHandler.response_payloads = []
        _OllamaFixtureHandler.requests = []
        server = ThreadingHTTPServer(("127.0.0.1", 0), _OllamaFixtureHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            provider = OllamaProvider(
                "local", f"http://127.0.0.1:{server.server_port}", {"implementation": "fixture-model"},
                high_risk_allowed=True,
            )
            with tempfile.TemporaryDirectory() as temp:
                provider.call_json(
                    purpose="implementation",
                    system_prompt="Return the contracted changes object.",
                    user_payload={"expected": {"changes": []}},
                    response_contract={
                        "required": ["changes"],
                        "allowed": ["changes"],
                        "types": {"changes": "array"},
                    },
                    call_dir=Path(temp),
                )
            request = _OllamaFixtureHandler.last_request
            self.assertIs(request["think"], False)
            self.assertNotIn("think", request["options"])
            self.assertEqual(
                request["options"],
                {
                    "temperature": 0,
                    "num_ctx": DEFAULT_DECISION_NUM_CTX,
                    "num_predict": DEFAULT_IMPLEMENTATION_NUM_PREDICT,
                },
            )
        finally:
            server.shutdown()
            server.server_close()

    def test_ollama_fact_protocol_retry_repairs_real_plain_text_shape(self):
        _OllamaFixtureHandler.response_model = "fixture-model"
        _OllamaFixtureHandler.response_payloads = [
            {"facts": ["plain prose instead of a fact object"]},
            {"facts": [{"start_record": 1, "end_record": 1, "claim": "repaired"}]},
        ]
        _OllamaFixtureHandler.requests = []
        server = ThreadingHTTPServer(("127.0.0.1", 0), _OllamaFixtureHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            provider = OllamaProvider(
                "local", f"http://127.0.0.1:{server.server_port}", {"facts": "fixture-model"}
            )
            with tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                result = provider.call_json(
                    purpose="facts",
                    system_prompt="strict",
                    user_payload={"records": [{"record": 1, "text": "x"}]},
                    response_contract=fact_response_contract(1, 1),
                    call_dir=root,
                )
                self.assertEqual(result.payload["facts"][0]["claim"], "repaired")
                self.assertEqual(len(_OllamaFixtureHandler.requests), 2)
                self.assertTrue((root / "protocol-error.json").is_file())
                self.assertTrue((root / "retry-2" / "response-envelope.raw.ndjson").is_file())
        finally:
            server.shutdown()
            server.server_close()

    def test_ollama_fact_protocol_retry_repairs_real_reversed_range(self):
        real_bad = {
            "facts": [
                {"start_record": 1050, "end_record": 1056, "claim": "BottomSheetPlayer route guard."},
                {"start_record": 1089, "end_record": 1070, "claim": "Bottom inset box styling."},
            ]
        }
        repaired = {
            "facts": [
                {"start_record": 1050, "end_record": 1056, "claim": "BottomSheetPlayer route guard."},
                {"start_record": 1058, "end_record": 1070, "claim": "Bottom inset box styling."},
            ]
        }
        _OllamaFixtureHandler.response_model = "fixture-model"
        _OllamaFixtureHandler.response_payloads = [real_bad, repaired]
        _OllamaFixtureHandler.requests = []
        server = ThreadingHTTPServer(("127.0.0.1", 0), _OllamaFixtureHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            provider = OllamaProvider(
                "local", f"http://127.0.0.1:{server.server_port}", {"facts": "fixture-model"}
            )
            with tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                result = provider.call_json(
                    purpose="facts",
                    system_prompt="strict",
                    user_payload={"records": [{"record": value, "text": "x"} for value in range(1050, 1120)]},
                    response_contract=fact_response_contract(1050, 1119),
                    call_dir=root,
                )
                self.assertEqual(result.payload, repaired)
                self.assertEqual(len(_OllamaFixtureHandler.requests), 2)
                repair_prompt = _OllamaFixtureHandler.requests[1]["messages"][0]["content"]
                self.assertIn(
                    "facts[1].start_record must be less than or equal to facts[1].end_record",
                    repair_prompt,
                )
                summary = json.loads((root / "attempt-summary.json").read_text())
                self.assertEqual([item["status"] for item in summary["attempts"]], [
                    "BLOCKED_PROVIDER_PROTOCOL", "PASS"
                ])
                self.assertTrue((root / "response-envelope.raw.ndjson").is_file())
                self.assertTrue((root / "retry-2" / "response-envelope.raw.ndjson").is_file())
        finally:
            server.shutdown()
            server.server_close()

    def test_ollama_fact_protocol_repeated_reversed_range_fails_closed(self):
        bad = {"facts": [{"start_record": 1089, "end_record": 1070, "claim": "bad range"}]}
        _OllamaFixtureHandler.response_model = "fixture-model"
        _OllamaFixtureHandler.response_payloads = [bad, bad]
        _OllamaFixtureHandler.requests = []
        server = ThreadingHTTPServer(("127.0.0.1", 0), _OllamaFixtureHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            provider = OllamaProvider(
                "local", f"http://127.0.0.1:{server.server_port}", {"facts": "fixture-model"}
            )
            with tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                with self.assertRaisesRegex(ProviderProtocolError, r"start_record must be less than or equal") as caught:
                    provider.call_json(
                        purpose="facts",
                        system_prompt="strict",
                        user_payload={"records": [{"record": value, "text": "x"} for value in range(1050, 1120)]},
                        response_contract=fact_response_contract(1050, 1119),
                        call_dir=root,
                    )
                self.assertEqual(len(caught.exception.details["attempts"]), 2)
                self.assertEqual(len(_OllamaFixtureHandler.requests), 2)
                self.assertTrue((root / "response-envelope.raw.ndjson").is_file())
                self.assertTrue((root / "retry-2" / "response-envelope.raw.ndjson").is_file())
                summary = json.loads((root / "attempt-summary.json").read_text())
                self.assertEqual(summary["status"], "BLOCKED_PROVIDER_PROTOCOL")
        finally:
            server.shutdown()
            server.server_close()

    def test_ollama_provider_round_trip_and_preserves_local_payload(self):
        _OllamaFixtureHandler.response_model = "fixture-model"
        _OllamaFixtureHandler.response_payload = {"facts": []}
        _OllamaFixtureHandler.last_request = None
        _OllamaFixtureHandler.requests = []
        _OllamaFixtureHandler.response_payloads = []
        server = ThreadingHTTPServer(("127.0.0.1", 0), _OllamaFixtureHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            provider = OllamaProvider(
                "local", f"http://127.0.0.1:{server.server_port}", {"facts": "fixture-model"},
                high_risk_allowed=True, allow_sensitive_payload=True,
            )
            with tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                result = provider.call_json(
                    purpose="facts", system_prompt="strict", user_payload={"source": "complete-local-evidence"},
                    response_contract=FACT_CONTRACT, call_dir=root,
                )
                self.assertEqual(result.actual_model, "fixture-model")
                self.assertIn("complete-local-evidence", _OllamaFixtureHandler.last_request["messages"][1]["content"])
                schema = _OllamaFixtureHandler.last_request["format"]
                self.assertEqual(schema["type"], "object")
                self.assertEqual(schema["required"], ["facts"])
                self.assertFalse(schema["additionalProperties"])
                self.assertEqual(schema["properties"]["facts"]["type"], "array")
                self.assertIn("exact JSON schema", _OllamaFixtureHandler.last_request["messages"][0]["content"])
                self.assertTrue(_OllamaFixtureHandler.last_request["stream"])
                self.assertTrue((root / "response-envelope.raw.ndjson").is_file())
                self.assertTrue((root / "response-content.txt").is_file())
                summary = json.loads((root / "attempt-summary.json").read_text())
                self.assertEqual(summary["status"], "PASS")
                envelope = json.loads((root / "response-envelope.json").read_text())
                self.assertTrue(envelope["stream"])
                self.assertEqual(envelope["requested_model"], "fixture-model")
                self.assertEqual(envelope["purpose"], "facts")
                self.assertEqual(envelope["event_count"], 2)
        finally:
            server.shutdown()
            server.server_close()

    def test_ollama_protocol_retry_recovers_once(self):
        _OllamaFixtureHandler.response_model = "fixture-model"
        _OllamaFixtureHandler.response_payload = {"facts": []}
        _OllamaFixtureHandler.response_payloads = [
            {"expected_payload": {"facts": []}},
            {"facts": []},
        ]
        _OllamaFixtureHandler.requests = []
        server = ThreadingHTTPServer(("127.0.0.1", 0), _OllamaFixtureHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            provider = OllamaProvider(
                "local", f"http://127.0.0.1:{server.server_port}", {"facts": "fixture-model"}
            )
            with tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                result = provider.call_json(
                    purpose="facts", system_prompt="strict", user_payload={},
                    response_contract=FACT_CONTRACT, call_dir=root,
                )
                self.assertEqual(result.payload, {"facts": []})
                self.assertEqual(len(_OllamaFixtureHandler.requests), 2)
                self.assertTrue((root / "protocol-error.json").is_file())
                self.assertTrue((root / "retry-2" / "response-envelope.raw.ndjson").is_file())
                summary = json.loads((root / "attempt-summary.json").read_text())
                self.assertEqual([item["status"] for item in summary["attempts"]], [
                    "BLOCKED_PROVIDER_PROTOCOL", "PASS"
                ])
        finally:
            server.shutdown()
            server.server_close()

    def test_ollama_protocol_failure_preserves_both_raw_attempts(self):
        _OllamaFixtureHandler.response_model = "fixture-model"
        _OllamaFixtureHandler.response_payloads = [
            {"expected_payload": {"facts": []}},
            {"still_wrong": []},
        ]
        _OllamaFixtureHandler.requests = []
        server = ThreadingHTTPServer(("127.0.0.1", 0), _OllamaFixtureHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            provider = OllamaProvider(
                "local", f"http://127.0.0.1:{server.server_port}", {"facts": "fixture-model"}
            )
            with tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                with self.assertRaises(ProviderProtocolError) as caught:
                    provider.call_json(
                        purpose="facts", system_prompt="strict", user_payload={},
                        response_contract=FACT_CONTRACT, call_dir=root,
                    )
                self.assertEqual(len(caught.exception.details["attempts"]), 2)
                self.assertTrue((root / "response-envelope.raw.ndjson").is_file())
                self.assertTrue((root / "response-content.txt").is_file())
                self.assertTrue((root / "retry-2" / "response-envelope.raw.ndjson").is_file())
                self.assertTrue((root / "retry-2" / "response-content.txt").is_file())
                summary = json.loads((root / "attempt-summary.json").read_text())
                self.assertEqual(summary["status"], "BLOCKED_PROVIDER_PROTOCOL")
        finally:
            server.shutdown()
            server.server_close()

    def test_ollama_actual_model_mismatch_blocks(self):
        _OllamaFixtureHandler.response_model = "different-model"
        _OllamaFixtureHandler.response_payload = {"facts": []}
        _OllamaFixtureHandler.response_payloads = []
        _OllamaFixtureHandler.requests = []
        server = ThreadingHTTPServer(("127.0.0.1", 0), _OllamaFixtureHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            provider = OllamaProvider(
                "local", f"http://127.0.0.1:{server.server_port}", {"facts": "expected-model"}
            )
            with tempfile.TemporaryDirectory() as temp, self.assertRaises(ProviderProtocolError):
                provider.call_json(
                    purpose="facts", system_prompt="x", user_payload={}, response_contract=FACT_CONTRACT,
                    call_dir=Path(temp),
                )
        finally:
            server.shutdown()
            server.server_close()

    def test_ollama_high_risk_requires_explicit_local_approval(self):
        provider = OllamaProvider(
            "local", "http://127.0.0.1:9", {"implementation": "m"}, high_risk_allowed=False
        )
        with tempfile.TemporaryDirectory() as temp, self.assertRaises(ProviderUnavailable):
            provider.call_json(
                purpose="implementation", system_prompt="x", user_payload={},
                response_contract={"required": [], "allowed": []}, call_dir=Path(temp),
            )

    def test_router_falls_back_after_quota(self):
        class QuotaProvider:
            provider_id = "quota"
            def call_json(self, **kwargs):
                raise ProviderQuota("quota")
        good = DeterministicFakeProvider({"facts": {"facts": []}})
        good.provider_id = "good"
        router = ProviderRouter([QuotaProvider(), good], {"facts": ["quota", "good"]})
        with tempfile.TemporaryDirectory() as temp:
            result = router.call_json(
                purpose="facts", system_prompt="x", user_payload={}, response_contract=FACT_CONTRACT, call_dir=Path(temp)
            )
        self.assertEqual(result.provider_id, "good")

    def test_router_reports_all_quota(self):
        class QuotaProvider:
            def __init__(self, provider_id): self.provider_id = provider_id
            def call_json(self, **kwargs): raise ProviderQuota("quota")
        router = ProviderRouter([QuotaProvider("a"), QuotaProvider("b")], {"facts": ["a", "b"]})
        with tempfile.TemporaryDirectory() as temp, self.assertRaises(ProviderQuota):
            router.call_json(purpose="facts", system_prompt="x", user_payload={}, response_contract=FACT_CONTRACT, call_dir=Path(temp))




    def test_decision_contract_rejects_empty_blockers_unknown_fact_ids_and_untyped_checks(self):
        contract = decision_response_contract(
            ["fact-1", "fact-2"],
            ["src/Adopted.kt", "src/Main.kt"],
            ["PROJECT_STATE.md"],
            ["launch_activity", "manual_observation"],
        )
        valid = {
            "status": "READY_FOR_IMPLEMENTATION",
            "target_paths": ["src/Adopted.kt", "src/Main.kt"],
            "approved_paths": ["src/Adopted.kt", "src/Main.kt"],
            "risks": ["Preserve adopted bytes."],
            "desktop_checks": ["Run the exact build."],
            "device_steps": [],
            "documentation_targets": [],
            "goal_achieved_condition": ["Every deterministic gate passes."],
            "fact_ids": ["fact-1"],
            "blockers": [],
        }
        with tempfile.TemporaryDirectory() as temp:
            response = DeterministicFakeProvider({"decision": valid}).call_json(
                purpose="decision",
                system_prompt="strict",
                user_payload={},
                response_contract=contract,
                call_dir=Path(temp),
            )
            self.assertEqual(response.payload, valid)
        invalid = [
            {**valid, "status": "BLOCKED_MISSING_EVIDENCE", "target_paths": [], "approved_paths": [], "blockers": []},
            {**valid, "blockers": ["not allowed while ready"]},
            {**valid, "fact_ids": ["invented-fact"]},
            {**valid, "target_paths": ["src/Unknown.kt"]},
            {**valid, "desktop_checks": [{"description": "wrong shape"}]},
        ]
        for payload in invalid:
            with self.subTest(payload=payload), tempfile.TemporaryDirectory() as temp:
                with self.assertRaises(ProviderProtocolError):
                    DeterministicFakeProvider({"decision": payload}).call_json(
                        purpose="decision",
                        system_prompt="strict",
                        user_payload={},
                        response_contract=contract,
                        call_dir=Path(temp),
                    )

    def test_ollama_decision_uses_explicit_context_output_bound_and_repairs_empty_blockers(self):
        valid = {
            "status": "READY_FOR_IMPLEMENTATION",
            "target_paths": ["src/Adopted.kt", "src/Main.kt"],
            "approved_paths": ["src/Adopted.kt", "src/Main.kt"],
            "risks": ["Preserve adopted bytes."],
            "desktop_checks": ["Run the exact build."],
            "device_steps": [],
            "documentation_targets": [],
            "goal_achieved_condition": ["Every deterministic gate passes."],
            "fact_ids": ["fact-1"],
            "blockers": [],
        }
        _OllamaFixtureHandler.response_model = "fixture-model"
        _OllamaFixtureHandler.response_payloads = [
            {**valid, "status": "BLOCKED_MISSING_EVIDENCE", "target_paths": [], "approved_paths": [], "blockers": []},
            valid,
        ]
        _OllamaFixtureHandler.requests = []
        server = ThreadingHTTPServer(("127.0.0.1", 0), _OllamaFixtureHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            provider = OllamaProvider(
                "local",
                f"http://127.0.0.1:{server.server_port}",
                {"decision": "fixture-model"},
                high_risk_allowed=True,
                allow_sensitive_payload=True,
            )
            with tempfile.TemporaryDirectory() as temp:
                result = provider.call_json(
                    purpose="decision",
                    system_prompt="strict",
                    user_payload={"facts": [{"fact_id": "fact-1", "claim": "bounded"}]},
                    response_contract=decision_response_contract(
                        ["fact-1"],
                        ["src/Adopted.kt", "src/Main.kt"],
                        [],
                        ["launch_activity"],
                    ),
                    call_dir=Path(temp),
                )
            self.assertEqual(result.payload, valid)
            self.assertEqual(len(_OllamaFixtureHandler.requests), 2)
            first = _OllamaFixtureHandler.requests[0]
            second = _OllamaFixtureHandler.requests[1]
            self.assertEqual(first["options"]["num_ctx"], DEFAULT_DECISION_NUM_CTX)
            self.assertEqual(first["options"]["num_predict"], DEFAULT_DECISION_NUM_PREDICT)
            self.assertEqual(first["format"]["properties"]["status"]["enum"], [
                "READY_FOR_IMPLEMENTATION", "BLOCKED_MISSING_EVIDENCE"
            ])
            self.assertIn("blockers", first["format"]["required"])
            self.assertEqual(first["format"]["properties"]["desktop_checks"]["items"]["type"], "string")
            self.assertIn("must contain at least 1 items", second["messages"][0]["content"])
        finally:
            server.shutdown()
            server.server_close()

    def test_ollama_decision_request_over_capacity_boundary_fails_before_transport(self):
        provider = OllamaProvider(
            "local",
            "http://127.0.0.1:9",
            {"decision": "fixture-model"},
            high_risk_allowed=True,
            allow_sensitive_payload=True,
        )
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            with self.assertRaises(ProviderProtocolError):
                provider.call_json(
                    purpose="decision",
                    system_prompt="strict",
                    user_payload={"facts": [{"fact_id": "fact-1", "path": "src/Main.kt", "claim": "x" * (20 * 1024)}]},
                    response_contract=decision_response_contract(
                        ["fact-1"],
                        ["src/Main.kt"],
                        [],
                        ["launch_activity"],
                    ),
                    call_dir=root,
                )
            boundary = json.loads((root / "request-boundary-error.json").read_text(encoding="utf-8"))
            self.assertEqual(boundary["kind"], "request_too_large")
            self.assertEqual(boundary["max_request_bytes"], DEFAULT_DECISION_REQUEST_MAX_BYTES)
            self.assertGreater(boundary["request_bytes"], DEFAULT_DECISION_REQUEST_MAX_BYTES)

    def test_real_post_rejection_packet_keeps_owner_success_once_and_fits_boundary(self):
        replay_path = Path(__file__).resolve().parents[1] / "GATE4_DECISION_DUPLICATED_SUCCESS_REAL_EVIDENCE_REPLAY.json"
        replay = json.loads(replay_path.read_text(encoding="utf-8"))
        task = TaskRequest(**replay["replay"]["task_request"])
        profile = ProjectProfile(**replay["replay"]["project_profile"])
        manifest = replay["replay"]["manifest"]
        facts = [Fact(**item) for item in replay["replay"]["decision_facts"]]
        document_paths = {item.replace("\\", "/") for item in profile.document_paths}
        build_wrapper = profile.build_wrapper.replace("\\", "/") if profile.build_wrapper else None
        selected_paths = [item["relative_path"].replace("\\", "/") for item in manifest["selected"]]
        allowed_targets = [
            item for item in selected_paths
            if item != build_wrapper and (item not in document_paths or task.allow_project_documentation)
        ]
        contract = decision_response_contract(
            [fact.fact_id for fact in facts],
            allowed_targets,
            sorted(document_paths),
            sorted(_SUPPORTED_DEVICE_ACTIONS),
            task.success_criteria,
        )
        schema = _response_contract_json_schema(contract)
        system_prompt = (
            decision_system_prompt().rstrip()
            + "\n\nReturn exactly one JSON object matching the supplied response schema. "
              "Do not add prose, markdown, code fences, or wrapper objects."
        )
        compact_user = decision_prompt_payload(task, profile, manifest, facts)
        self.assertNotIn("success", compact_user)
        self.assertTrue(compact_user["owner_success_criteria_in_schema"])
        self.assertEqual(compact_user["owner_success_criteria_count"], len(task.success_criteria))

        def request_bytes(user_payload):
            return canonical_json_bytes({
                "model": replay["replay"]["model"],
                "think": False,
                "stream": True,
                "format": schema,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
                ],
                "options": {
                    "temperature": 0,
                    "num_ctx": DEFAULT_DECISION_NUM_CTX,
                    "num_predict": DEFAULT_DECISION_NUM_PREDICT,
                },
            })

        old_rules = [
            item for item in compact_user["rules"]
            if not item.startswith("Copy every exact owner success criterion")
        ]
        # Preserve the exact historical insertion order because the user message is a
        # JSON string inside the canonical outer request. This reproduces the real hash.
        duplicated_user = {
            "goal": compact_user["goal"],
            "owner_adopt_existing_paths": compact_user["owner_adopt_existing_paths"],
            "forbidden_scope": compact_user["forbidden_scope"],
            "success": task.success_criteria,
            "require_device": compact_user["require_device"],
            "allow_project_documentation": compact_user["allow_project_documentation"],
            "controller_verified_baseline": compact_user["controller_verified_baseline"],
            "build": compact_user["build"],
            "missing_roles": compact_user["missing_roles"],
            "facts": compact_user["facts"],
            "rules": old_rules,
        }
        old_bytes = request_bytes(duplicated_user)
        new_bytes = request_bytes(compact_user)
        self.assertEqual(len(old_bytes), replay["input_evidence"]["observed_request_bytes"])
        self.assertEqual(hashlib.sha256(old_bytes).hexdigest(), replay["input_evidence"]["observed_request_sha256"])
        self.assertEqual(len(new_bytes), replay["correction"]["corrected_request_bytes"])
        self.assertEqual(hashlib.sha256(new_bytes).hexdigest(), replay["correction"]["corrected_request_sha256"])
        self.assertLessEqual(len(new_bytes), DEFAULT_DECISION_REQUEST_MAX_BYTES)
        self.assertEqual(
            DEFAULT_DECISION_REQUEST_MAX_BYTES - len(new_bytes),
            replay["correction"]["remaining_margin_bytes"],
        )
        goal_schema = schema["properties"]["goal_achieved_condition"]["items"]
        self.assertEqual(goal_schema["enum"], task.success_criteria)

    def test_real_gate4_decision_workload_is_capacity_safe_without_losing_controller_required_evidence(self):
        replay_path = Path(__file__).resolve().parents[1] / "GATE4_DECISION_EMPTY_BLOCKERS_REAL_EVIDENCE_REPLAY.json"
        replay = json.loads(replay_path.read_text(encoding="utf-8"))
        request = TaskRequest(**replay["task_request"])
        profile = ProjectProfile(**replay["project_profile"])
        facts = [Fact(**item) for item in replay["facts"]]
        selected = select_decision_facts(
            request,
            profile,
            replay["selection_manifest"],
            facts,
        )
        self.assertEqual(len(selected), DEFAULT_DECISION_FACT_MAX_ITEMS)
        selected_ids = {fact.fact_id for fact in selected}
        self.assertTrue(set(replay["capacity_safe_required_fact_ids"]).issubset(selected_ids))

        path_by_key = {
            item["key"]: item["relative_path"].replace("\\", "/")
            for item in replay["selection_manifest"]["selected"]
        }
        covered_paths = {path_by_key[fact.file_key] for fact in selected}
        expected_direct_coverage = set(request.adopt_existing_paths)
        expected_direct_coverage.add(profile.build_wrapper)
        self.assertTrue(expected_direct_coverage.issubset(covered_paths))

        payload = decision_prompt_payload(request, profile, replay["selection_manifest"], selected)
        self.assertEqual(
            set(payload),
            {
                "goal",
                "owner_adopt_existing_paths",
                "forbidden_scope",
                "owner_success_criteria_in_schema",
                "owner_success_criteria_count",
                "require_device",
                "allow_project_documentation",
                "controller_verified_baseline",
                "build",
                "missing_roles",
                "facts",
                "rules",
            },
        )
        self.assertTrue(all(set(item) == {"fact_id", "path", "claim"} for item in payload["facts"]))
        self.assertNotIn("baseline_guards", payload)
        self.assertNotIn("evidence_manifest", payload)
        self.assertLess(len(canonical_json_bytes(payload)), 12 * 1024)
        self.assertLess(len(canonical_json_bytes(payload)), replay["original_decision_request_bytes"] // 6)

        selected_paths = [
            item["relative_path"].replace("\\", "/")
            for item in replay["selection_manifest"]["selected"]
        ]
        document_paths = set(profile.document_paths)
        allowed_targets = [
            path for path in selected_paths
            if path != profile.build_wrapper and path not in document_paths
        ]
        valid_response = {
            "status": "READY_FOR_IMPLEMENTATION",
            "target_paths": list(request.adopt_existing_paths) + [
                "app/src/main/kotlin/com/music/echo/MainActivity.kt"
            ],
            "approved_paths": list(request.adopt_existing_paths) + [
                "app/src/main/kotlin/com/music/echo/MainActivity.kt"
            ],
            "risks": ["Preserve adopted bytes and remove only the temporary diagnostic."],
            "desktop_checks": ["Run the configured build and verify the expected APK."],
            "device_steps": [],
            "documentation_targets": [],
            "goal_achieved_condition": ["Every deterministic gate passes."],
            "fact_ids": [replay["capacity_safe_required_fact_ids"][0]],
            "blockers": [],
        }
        _OllamaFixtureHandler.response_model = "fixture-model"
        _OllamaFixtureHandler.response_payload = valid_response
        _OllamaFixtureHandler.response_payloads = []
        _OllamaFixtureHandler.requests = []
        server = ThreadingHTTPServer(("127.0.0.1", 0), _OllamaFixtureHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            provider = OllamaProvider(
                "local",
                f"http://127.0.0.1:{server.server_port}",
                {"decision": "fixture-model"},
                high_risk_allowed=True,
                allow_sensitive_payload=True,
            )
            with tempfile.TemporaryDirectory() as temp:
                provider.call_json(
                    purpose="decision",
                    system_prompt=decision_system_prompt(),
                    user_payload=payload,
                    response_contract=decision_response_contract(
                        [fact.fact_id for fact in selected],
                        allowed_targets,
                        sorted(document_paths),
                        ["launch_activity", "manual_observation"],
                    ),
                    call_dir=Path(temp),
                )
                request_bytes = (Path(temp) / "request.raw.json").read_bytes()
            self.assertLessEqual(len(request_bytes), DEFAULT_DECISION_REQUEST_MAX_BYTES)
            request_json = json.loads(request_bytes)
            self.assertEqual(request_json["options"]["num_ctx"], DEFAULT_DECISION_NUM_CTX)
            self.assertEqual(request_json["options"]["num_predict"], DEFAULT_DECISION_NUM_PREDICT)
            self.assertIn("format", request_json)
            self.assertNotIn(
                "The response must validate against this exact JSON schema",
                request_json["messages"][0]["content"],
            )
        finally:
            server.shutdown()
            server.server_close()



class SelectionProtocolTests(unittest.TestCase):
    def test_selector_cannot_author_free_form_missing_evidence(self):
        self.assertEqual(SELECT_CONTRACT["required"], ["selected_keys", "reasoning_summary"])
        self.assertNotIn("missing_evidence", SELECT_CONTRACT["allowed"])
        self.assertNotIn("missing_evidence", SELECT_CONTRACT["types"])
        self.assertIn("controller-owned", selection_system_prompt())

    def test_score_reasons_copied_as_missing_evidence_are_rejected(self):
        provider = DeterministicFakeProvider({
            "selection": {
                "selected_keys": ["abc"],
                "reasoning_summary": "fixture",
                "missing_evidence": ["content:all", "path:music"],
            }
        })
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaises(ProviderProtocolError):
                provider.call_json(
                    purpose="selection",
                    system_prompt=selection_system_prompt(),
                    user_payload={"candidates": []},
                    response_contract=SELECT_CONTRACT,
                    call_dir=Path(temp),
                )

    def test_real_truncated_evidence_key_is_rejected_by_closed_selection_contract(self):
        exact_key = "1bc71be09f40cc4e"
        provider = DeterministicFakeProvider({
            "selection": {
                "selected_keys": ["09f40cc4e"],
                "reasoning_summary": "copied only a suffix of EnumDialog.kt key",
            }
        })
        with tempfile.TemporaryDirectory() as temp, self.assertRaises(ProviderProtocolError):
            provider.call_json(
                purpose="selection",
                system_prompt=selection_system_prompt(),
                user_payload={"candidates": [{"key": exact_key}]},
                response_contract=selection_response_contract([exact_key]),
                call_dir=Path(temp),
            )

    def test_ollama_schema_closes_selected_keys_over_exact_candidate_enum(self):
        exact_keys = ["1bc71be09f40cc4e", "1563d5b8888f9585"]
        _OllamaFixtureHandler.response_model = "fixture-model"
        _OllamaFixtureHandler.response_payload = {
            "selected_keys": [exact_keys[1]],
            "reasoning_summary": "exact fixture",
        }
        _OllamaFixtureHandler.response_payloads = []
        _OllamaFixtureHandler.requests = []
        server = ThreadingHTTPServer(("127.0.0.1", 0), _OllamaFixtureHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            provider = OllamaProvider(
                "local", f"http://127.0.0.1:{server.server_port}", {"selection": "fixture-model"}
            )
            with tempfile.TemporaryDirectory() as temp:
                provider.call_json(
                    purpose="selection",
                    system_prompt=selection_system_prompt(),
                    user_payload={"candidates": []},
                    response_contract=selection_response_contract(exact_keys),
                    call_dir=Path(temp),
                )
            self.assertEqual(_OllamaFixtureHandler.last_request["options"]["num_ctx"], 8192)
            selected_schema = _OllamaFixtureHandler.last_request["format"]["properties"]["selected_keys"]
            self.assertEqual(selected_schema["items"]["enum"], exact_keys)
            self.assertEqual(selected_schema["minItems"], 1)
            self.assertTrue(selected_schema["uniqueItems"])
        finally:
            server.shutdown()
            server.server_close()

class EvidenceTests(unittest.TestCase):
    def _profile_request(self, root: Path, **request_overrides):
        profile = ProjectProfile(
            project_id="p",
            project_root=str(root),
            project_type="generic-git",
            source_roots=["src"],
            document_paths=[],
            include_extensions=[".kt", ".txt"],
            exclude_globs=["00_REFERENCE/**"],
        )
        values = dict(
            task_id="t",
            project_id="p",
            goal="scanner metadata UI",
            requested_roles=["scanner", "ui"],
            forbidden_scope=["secret"],
            success_criteria=["works"],
        )
        values.update(request_overrides)
        request = TaskRequest(**values)
        return profile, request

    def test_android_activity_and_gradle_wrapper_satisfy_ui_and_build_roles(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "src").mkdir()
            (root / "src" / "MainActivity.kt").write_text("class MainActivity\n")
            (root / "gradlew.bat").write_text("@echo off\r\n")
            profile = ProjectProfile(
                project_id="p",
                project_root=str(root),
                project_type="android-existing",
                source_roots=["src", "gradlew.bat"],
                document_paths=[],
                include_extensions=[".kt", "gradlew.bat"],
                exclude_globs=[],
                build_wrapper="gradlew.bat",
            )
            request = TaskRequest(
                task_id="t",
                project_id="p",
                goal="verify Android UI build",
                requested_roles=["ui", "build"],
                forbidden_scope=[],
                success_criteria=["works"],
                required_file_sha256={"src/MainActivity.kt": "0" * 64},
            )
            collector = EvidenceCollector(profile, request, root / "task")
            records = collector.build_inventory()
            roles = {item.relative_path: item.role for item in records}
            self.assertEqual(roles["src/MainActivity.kt"], "ui")
            self.assertEqual(roles["gradlew.bat"], "build")
            manifest = collector.complete_selection([])
            self.assertEqual({item.role for item in manifest.selected}, {"ui", "build"})

    def test_inventory_stays_inside_configured_roots(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "src").mkdir()
            (root / "src" / "Scanner.kt").write_text("class Scanner\n")
            (root / "00_REFERENCE").mkdir()
            (root / "00_REFERENCE" / "Huge.kt").write_text("class Huge\n")
            profile, request = self._profile_request(root, requested_roles=["scanner"])
            collector = EvidenceCollector(profile, request, root / "task")
            paths = [item.relative_path for item in collector.build_inventory()]
            self.assertIn("src/Scanner.kt", paths)
            self.assertNotIn("00_REFERENCE/Huge.kt", paths)

    def test_complete_selection_adds_missing_role(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "src").mkdir()
            (root / "src" / "Scanner.kt").write_text("class Scanner\n")
            (root / "src" / "PlayerScreen.kt").write_text("class PlayerScreen\n")
            profile, request = self._profile_request(root)
            collector = EvidenceCollector(profile, request, root / "task")
            records = collector.build_inventory()
            scanner = next(item for item in records if item.role == "scanner")
            manifest = collector.complete_selection([scanner.key])
            roles = {item.role for item in manifest.selected}
            self.assertEqual(roles, {"scanner", "ui"})

    def test_candidate_shortlist_pins_guarded_owner_paths_outside_score_cutoff(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "src").mkdir()
            for index in range(50):
                (root / "src" / f"HighlyRelevant{index:02d}.kt").write_text(
                    "class HighlyRelevant scanner metadata ui " + ("goal " * 30) + "\n"
                )
            guarded = root / "src" / "GuardedTarget.kt"
            guarded.write_text("class GuardedTarget\n")
            profile, request = self._profile_request(
                root,
                requested_roles=["source"],
                required_file_sha256={"src/GuardedTarget.kt": "0" * 64},
            )
            collector = EvidenceCollector(profile, request, root / "task")
            collector.build_inventory()
            candidates = collector.candidate_index(limit=12, per_role=1)
            paths = [item.relative_path for item in candidates]
            self.assertIn("src/GuardedTarget.kt", paths)
            self.assertLessEqual(len(candidates), 12)

    def test_complete_selection_adds_controller_required_owner_paths(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "src").mkdir()
            (root / "src" / "Selected.kt").write_text("class Selected\n")
            (root / "src" / "Guarded.kt").write_text("class Guarded\n")
            (root / "src" / "Adopted.kt").write_text("class Adopted\n")
            profile, request = self._profile_request(
                root,
                requested_roles=["source"],
                required_file_sha256={"src/Guarded.kt": "0" * 64},
                adopt_existing_paths=["src/Adopted.kt"],
            )
            collector = EvidenceCollector(profile, request, root / "task")
            records = collector.build_inventory()
            selected = next(item for item in records if item.relative_path == "src/Selected.kt")
            manifest = collector.complete_selection([selected.key])
            paths = {item.relative_path for item in manifest.selected}
            self.assertTrue({"src/Selected.kt", "src/Guarded.kt", "src/Adopted.kt"}.issubset(paths))
            reasons = {entry["path"]: entry["reason"] for entry in manifest.additions}
            self.assertEqual(reasons["src/Guarded.kt"], "controller-required-path")
            self.assertEqual(reasons["src/Adopted.kt"], "controller-required-path")

    def test_guarded_selection_does_not_expand_symbol_neighbors(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "src").mkdir()
            (root / "src" / "Guarded.kt").write_text(
                "class Guarded { val direct: DirectDependency? = null }\n"
            )
            (root / "src" / "DirectDependency.kt").write_text(
                "class DirectDependency { val transitive: TransitiveDependency? = null }\n"
            )
            (root / "src" / "TransitiveDependency.kt").write_text("class TransitiveDependency\n")
            (root / "src" / "BroadSelected.kt").write_text(
                "class BroadSelected { val unrelated: UnrelatedDependency? = null }\n"
            )
            (root / "src" / "UnrelatedDependency.kt").write_text("class UnrelatedDependency\n")
            profile, request = self._profile_request(
                root,
                requested_roles=["source"],
                required_file_sha256={"src/Guarded.kt": "0" * 64},
                max_selected_files=5,
            )
            collector = EvidenceCollector(profile, request, root / "task")
            records = collector.build_inventory()
            broad = next(item for item in records if item.relative_path == "src/BroadSelected.kt")
            manifest = collector.complete_selection([broad.key])
            paths = {item.relative_path for item in manifest.selected}
            self.assertEqual(paths, {"src/BroadSelected.kt", "src/Guarded.kt"})
            self.assertNotIn("src/DirectDependency.kt", paths)
            self.assertNotIn("src/TransitiveDependency.kt", paths)
            self.assertNotIn("src/UnrelatedDependency.kt", paths)

    def test_guarded_selection_does_not_expand_twenty_four_unrelated_model_seeds(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "src").mkdir()
            (root / "src" / "Guarded.kt").write_text(
                "class Guarded { val direct: GuardedDependency? = null }\n"
            )
            (root / "src" / "GuardedDependency.kt").write_text("class GuardedDependency\n")
            selected_paths = []
            for index in range(24):
                dependency = f"BroadDependency{index:02d}"
                path = root / "src" / f"BroadSelected{index:02d}.kt"
                path.write_text(f"class BroadSelected{index:02d} {{ val dependency: {dependency}? = null }}\n")
                (root / "src" / f"{dependency}.kt").write_text(f"class {dependency}\n")
                selected_paths.append(path.relative_to(root).as_posix())
            profile, request = self._profile_request(
                root,
                requested_roles=["source"],
                required_file_sha256={"src/Guarded.kt": "0" * 64},
                max_selected_files=30,
            )
            collector = EvidenceCollector(profile, request, root / "task")
            records = collector.build_inventory()
            by_path = {item.relative_path: item for item in records}
            manifest = collector.complete_selection([by_path[path].key for path in selected_paths])
            paths = {item.relative_path for item in manifest.selected}
            self.assertEqual(len(paths), 25)
            self.assertIn("src/Guarded.kt", paths)
            self.assertNotIn("src/GuardedDependency.kt", paths)
            self.assertFalse(any("BroadDependency" in path for path in paths))

    def test_general_selection_retains_two_hop_symbol_expansion(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "src").mkdir()
            (root / "src" / "Root.kt").write_text("class Root { val direct: DirectNode? = null }\n")
            (root / "src" / "DirectNode.kt").write_text(
                "class DirectNode { val transitive: TransitiveNode? = null }\n"
            )
            (root / "src" / "TransitiveNode.kt").write_text("class TransitiveNode\n")
            profile, request = self._profile_request(root, requested_roles=["source"])
            collector = EvidenceCollector(profile, request, root / "task")
            records = collector.build_inventory()
            root_item = next(item for item in records if item.relative_path == "src/Root.kt")
            manifest = collector.complete_selection([root_item.key])
            paths = {item.relative_path for item in manifest.selected}
            self.assertEqual(paths, {"src/Root.kt", "src/DirectNode.kt", "src/TransitiveNode.kt"})

    def test_selection_contract_caps_model_selected_keys(self):
        keys = [f"key-{index}" for index in range(24)]
        contract = selection_response_contract(keys)
        self.assertEqual(contract["array_max_items"]["selected_keys"], 6)
        with tempfile.TemporaryDirectory() as temp:
            provider = DeterministicFakeProvider({
                "selection": {"selected_keys": keys[:7], "reasoning_summary": "too broad"}
            })
            with self.assertRaisesRegex(ProviderProtocolError, "at most 6"):
                provider.call_json(
                    purpose="selection",
                    system_prompt=selection_system_prompt(),
                    user_payload={},
                    response_contract=contract,
                    call_dir=Path(temp),
                )

    def test_guarded_selection_contract_can_return_no_optional_keys(self):
        contract = selection_response_contract(["required-a", "optional-b"], max_items=2, min_items=0)
        with tempfile.TemporaryDirectory() as temp:
            response = DeterministicFakeProvider({
                "selection": {"selected_keys": [], "reasoning_summary": "controller paths suffice"}
            }).call_json(
                purpose="selection",
                system_prompt=selection_system_prompt(),
                user_payload={},
                response_contract=contract,
                call_dir=Path(temp),
            )
        self.assertEqual(response.payload["selected_keys"], [])


    def test_production_fact_chunks_cap_dense_record_count(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "src").mkdir()
            source_bytes = b"".join(
                f"dense-{index:03d}\r\n".encode("utf-8")
                for index in range(1, 284)
            )
            self.assertLess(len(source_bytes), DEFAULT_FACT_CHUNK_BYTES)
            (root / "src" / "DenseDocument.kt").write_bytes(source_bytes)
            profile, request = self._profile_request(root, requested_roles=["source"])
            collector = EvidenceCollector(profile, request, root / "task")
            item = collector.build_inventory()[0]
            manifest = collector.complete_selection([item.key])
            chunks = collector.chunks_for(
                manifest.selected[0],
                chunk_bytes=DEFAULT_FACT_CHUNK_BYTES,
                max_records=DEFAULT_FACT_CHUNK_RECORDS,
            )
            self.assertEqual([len(chunk.records) for chunk in chunks], [80, 80, 80, 43])
            self.assertTrue(all(len(chunk.records) <= DEFAULT_FACT_CHUNK_RECORDS for chunk in chunks))
            self.assertEqual(sum(chunk.byte_count for chunk in chunks), len(source_bytes))

    def test_dense_fact_request_matches_owner_acceptance_record_cap(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "src").mkdir()
            source_bytes = b"".join(
                f"record-{index:03d} ".encode("utf-8") + (b"x" * 32) + b"\r\n"
                for index in range(1, 284)
            )
            (root / "src" / "DenseDocument.kt").write_bytes(source_bytes)
            profile, request = self._profile_request(root, requested_roles=["source"])
            collector = EvidenceCollector(profile, request, root / "task")
            item = collector.build_inventory()[0]
            manifest = collector.complete_selection([item.key])
            chunks = collector.chunks_for(
                manifest.selected[0],
                chunk_bytes=DEFAULT_FACT_CHUNK_BYTES,
                max_records=DEFAULT_FACT_CHUNK_RECORDS,
            )
            first = chunks[0]
            self.assertEqual(len(first.records), DEFAULT_FACT_CHUNK_RECORDS)
            payload = fact_prompt_payload(request, first)
            contract = fact_response_contract(first.first_record, first.last_record)
            schema = _response_contract_json_schema(contract)
            schema_text = json.dumps(schema, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
            grounded_system_prompt = (
                f"{fact_system_prompt()}\n\n"
                "Return exactly one JSON object. Do not wrap it in another object, markdown, prose, or code fences. "
                "The response must validate against this exact JSON schema:\n"
                f"{schema_text}"
            )
            request_payload = {
                "model": "fixture-model",
                "think": False,
                "stream": True,
                "format": schema,
                "messages": [
                    {"role": "system", "content": grounded_system_prompt},
                    {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
                ],
                "options": {"temperature": 0, "num_ctx": 8192},
            }
            request_bytes = canonical_json_bytes(request_payload)
            self.assertLess(len(request_bytes), 12 * 1024)
            self.assertEqual(first.last_record - first.first_record + 1, DEFAULT_FACT_CHUNK_RECORDS)
            item_schema = schema["properties"]["facts"]["items"]
            self.assertEqual(item_schema["properties"]["start_record"]["minimum"], 1)
            self.assertEqual(item_schema["properties"]["end_record"]["maximum"], DEFAULT_FACT_CHUNK_RECORDS)
            self.assertEqual(schema["properties"]["facts"]["maxItems"], DEFAULT_FACT_MAX_ITEMS)
            self.assertEqual(item_schema["properties"]["claim"]["maxLength"], DEFAULT_FACT_CLAIM_MAX_CHARS)

    def test_production_fact_chunks_are_bounded_to_four_kibibytes(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "src").mkdir()
            text = "".join(f"record-{index:04d} " + ("x" * 48) + "\n" for index in range(416))
            source_path = root / "src" / "LargeDocument.kt"
            source_bytes = text.encode("utf-8")
            source_path.write_bytes(source_bytes)
            profile, request = self._profile_request(root, requested_roles=["source"])
            collector = EvidenceCollector(profile, request, root / "task")
            item = collector.build_inventory()[0]
            manifest = collector.complete_selection([item.key])
            evidence_item = manifest.selected[0]
            chunks = collector.chunks_for(evidence_item, chunk_bytes=4 * 1024)
            self.assertGreater(len(chunks), 1)
            self.assertTrue(all(chunk.byte_count <= 4 * 1024 for chunk in chunks))
            self.assertEqual(sum(chunk.byte_count for chunk in chunks), len(source_bytes))

    def test_production_fact_chunks_account_for_crlf_source_bytes_exactly(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "src").mkdir()
            source_bytes = b"".join(
                f"record-{index:04d} ".encode("utf-8") + (b"x" * 48) + b"\r\n"
                for index in range(416)
            )
            (root / "src" / "LargeDocument.kt").write_bytes(source_bytes)
            profile, request = self._profile_request(root, requested_roles=["source"])
            collector = EvidenceCollector(profile, request, root / "task")
            item = collector.build_inventory()[0]
            manifest = collector.complete_selection([item.key])
            evidence_item = manifest.selected[0]
            chunks = collector.chunks_for(evidence_item, chunk_bytes=4 * 1024)
            self.assertGreater(len(chunks), 1)
            self.assertTrue(all(chunk.byte_count <= 4 * 1024 for chunk in chunks))
            self.assertEqual(sum(chunk.byte_count for chunk in chunks), len(source_bytes))
            reconstructed = "".join(
                record.text
                for chunk in chunks
                for record in chunk.records
            ).encode("utf-8")
            self.assertEqual(reconstructed, source_bytes)

    def test_selection_prompt_is_compact_and_omits_ranking_bloat(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "src").mkdir()
            for index in range(45):
                (root / "src" / f"Candidate{index:02d}.kt").write_text(f"class Candidate{index:02d}\n")
            profile, request = self._profile_request(root, requested_roles=["source"])
            collector = EvidenceCollector(profile, request, root / "task")
            collector.build_inventory()
            candidates = collector.candidate_index()
            payload = selection_prompt_payload(request, candidates)
            encoded = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            self.assertLess(len(encoded), 24 * 1024)
            self.assertLessEqual(len(payload["candidates"]), 40)
            self.assertEqual(
                set(payload["candidates"][0]),
                {"key", "path", "role"},
            )

    def test_unknown_selected_key_blocks(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "src").mkdir()
            (root / "src" / "Scanner.kt").write_text("class Scanner\n")
            profile, request = self._profile_request(root, requested_roles=["scanner"])
            collector = EvidenceCollector(profile, request, root / "task")
            collector.build_inventory()
            with self.assertRaises(ProviderProtocolError):
                collector.complete_selection(["missing"])

    def test_large_evidence_blocks_without_truncation(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "src").mkdir()
            (root / "src" / "Scanner.kt").write_text("x" * 2000)
            profile, request = self._profile_request(root, requested_roles=["scanner"], max_selected_bytes=100)
            collector = EvidenceCollector(profile, request, root / "task")
            records = collector.build_inventory()
            with self.assertRaises(EvidenceError):
                collector.complete_selection([records[0].key])

    def test_complete_file_is_chunked_sequentially(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "src").mkdir()
            (root / "src" / "Scanner.kt").write_text("\n".join(f"line {i}" for i in range(100)) + "\n")
            profile, request = self._profile_request(root, requested_roles=["scanner"])
            collector = EvidenceCollector(profile, request, root / "task")
            item = collector.build_inventory()[0]
            manifest = collector.complete_selection([item.key])
            chunks = collector.chunks_for(manifest.selected[0], chunk_bytes=80)
            records = [record.record_number for chunk in chunks for record in chunk.records]
            self.assertEqual(records, list(range(1, 101)))
            self.assertGreater(len(chunks), 1)

    def test_fact_range_validation_rejects_out_of_range(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "src").mkdir()
            (root / "src" / "Scanner.kt").write_text("one\ntwo\n")
            profile, request = self._profile_request(root, requested_roles=["scanner"])
            collector = EvidenceCollector(profile, request, root / "task")
            item = collector.build_inventory()[0]
            manifest = collector.complete_selection([item.key])
            chunks = collector.chunks_for(manifest.selected[0])
            with self.assertRaises(ProviderProtocolError):
                collector.validate_facts(manifest.selected[0], chunks, [{"start_record": 9, "end_record": 9, "claim": "bad"}])


if __name__ == "__main__":
    unittest.main()
