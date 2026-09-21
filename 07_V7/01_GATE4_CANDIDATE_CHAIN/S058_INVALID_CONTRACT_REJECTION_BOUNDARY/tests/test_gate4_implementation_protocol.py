from __future__ import annotations

import json
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from workspace.errors import ProviderProtocolError
from workspace.protocol import implementation_response_contract, parse_proposed_changes
from workspace.providers import (
    DeterministicFakeProvider,
    OllamaProvider,
    _response_contract_json_schema,
)


TARGET = "app/src/main/kotlin/com/music/echo/App.kt"
BEFORE = "7f2e71abc1ca67beceda6510d7330aca268fd424c130e0044784797c89ee3b6f"
FACT = "1a713ba51e3319270d0c"


def adopt_contract():
    return implementation_response_contract(
        TARGET,
        {FACT},
        target_exists=True,
        before_sha256=BEFORE,
        adopt_authorized=True,
    )


def valid_adopt():
    return {
        "changes": [{
            "path": TARGET,
            "action": "ADOPT",
            "before_sha256": BEFORE,
            "rationale_fact_ids": [FACT],
        }]
    }


REAL_BAD_RESPONSE = {
    "changes": [{
        "file_path": "/android/app/src/main/java/com/music/jiosaavn/MainActivity.kt",
        "action": "MODIFY",
        "before_sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
        "rationale_fact_ids": [
            "The user requested the removal of all logging statements from MainActivity.kt."
        ],
        "create_text": "",
    }]
}


class _ImplementationFixtureHandler(BaseHTTPRequestHandler):
    response_payloads: list[dict] = []
    requests: list[dict] = []

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        request = json.loads(self.rfile.read(length).decode("utf-8"))
        type(self).requests.append(request)
        payload = type(self).response_payloads.pop(0)
        content = json.dumps(payload)
        split = max(1, len(content) // 2)
        events = [
            {
                "model": "fixture-model",
                "done": False,
                "message": {"role": "assistant", "content": content[:split]},
            },
            {
                "model": "fixture-model",
                "done": True,
                "message": {"role": "assistant", "content": content[split:]},
                "prompt_eval_count": 1,
                "eval_count": 1,
            },
        ]
        body = b"".join((json.dumps(event) + "\n").encode("utf-8") for event in events)
        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format, *args):
        return


class Gate4ImplementationProtocolTests(unittest.TestCase):
    def call_fake(self, payload):
        with tempfile.TemporaryDirectory() as temp:
            return DeterministicFakeProvider({"implementation": payload}).call_json(
                purpose="implementation",
                system_prompt="strict",
                user_payload={},
                response_contract=adopt_contract(),
                call_dir=Path(temp),
            )

    def assert_fake_rejected(self, payload, pattern=None):
        with tempfile.TemporaryDirectory() as temp:
            provider = DeterministicFakeProvider({"implementation": payload})
            context = self.assertRaisesRegex(ProviderProtocolError, pattern) if pattern else self.assertRaises(ProviderProtocolError)
            with context:
                provider.call_json(
                    purpose="implementation",
                    system_prompt="strict",
                    user_payload={},
                    response_contract=adopt_contract(),
                    call_dir=Path(temp),
                )

    def test_contract_schema_closes_exact_target_and_fact_ids(self):
        schema = _response_contract_json_schema(adopt_contract())
        changes = schema["properties"]["changes"]
        self.assertEqual(changes["minItems"], 1)
        self.assertEqual(changes["maxItems"], 1)
        item = changes["items"]
        self.assertFalse(item["additionalProperties"])
        self.assertEqual(item["properties"]["path"]["enum"], [TARGET])
        self.assertEqual(item["properties"]["action"]["enum"], ["ADOPT"])
        facts = item["properties"]["rationale_fact_ids"]
        self.assertEqual(facts["items"]["enum"], [FACT])
        self.assertTrue(facts["uniqueItems"])

    def test_real_file_path_shape_is_rejected_before_orchestrator_parse(self):
        self.assert_fake_rejected(REAL_BAD_RESPONSE, r"omitted required keys.*path")

    def test_missing_path_is_rejected(self):
        payload = valid_adopt()
        del payload["changes"][0]["path"]
        self.assert_fake_rejected(payload, r"omitted required keys.*path")

    def test_blank_path_is_rejected(self):
        payload = valid_adopt()
        payload["changes"][0]["path"] = ""
        self.assert_fake_rejected(payload, r"not one exact allowed value")

    def test_whitespace_path_is_rejected(self):
        payload = valid_adopt()
        payload["changes"][0]["path"] = "   "
        self.assert_fake_rejected(payload, r"not one exact allowed value")

    def test_null_path_is_rejected(self):
        payload = valid_adopt()
        payload["changes"][0]["path"] = None
        self.assert_fake_rejected(payload, r"must be string")

    def test_unauthorized_path_is_rejected(self):
        payload = valid_adopt()
        payload["changes"][0]["path"] = "app/src/main/kotlin/Other.kt"
        self.assert_fake_rejected(payload, r"not one exact allowed value")

    def test_prose_instead_of_fact_id_is_rejected(self):
        payload = valid_adopt()
        payload["changes"][0]["rationale_fact_ids"] = ["The user requested a change."]
        self.assert_fake_rejected(payload, r"not one exact allowed value")

    def test_duplicate_fact_ids_are_rejected(self):
        payload = valid_adopt()
        payload["changes"][0]["rationale_fact_ids"] = [FACT, FACT]
        self.assert_fake_rejected(payload, r"must not contain duplicate")

    def test_exact_owner_authorized_adopt_passes(self):
        response = self.call_fake(valid_adopt())
        self.assertEqual(response.payload, valid_adopt())
        parsed = parse_proposed_changes(response.payload, [TARGET], {FACT}, [TARGET])
        self.assertEqual(parsed[0].path, TARGET)
        self.assertEqual(parsed[0].action, "ADOPT")

    def test_adopt_contract_rejects_generated_content_key(self):
        payload = valid_adopt()
        payload["changes"][0]["replacement_text"] = "invented"
        self.assert_fake_rejected(payload, r"unsupported keys.*replacement_text")

    def test_parser_independently_rejects_missing_path_as_blank(self):
        with self.assertRaisesRegex(ProviderProtocolError, r"non-blank string"):
            parse_proposed_changes(
                {"changes": [{"action": "ADOPT", "before_sha256": BEFORE, "rationale_fact_ids": [FACT]}]},
                [TARGET],
                {FACT},
                [TARGET],
            )

    def test_invalid_controller_target_is_rejected_before_transport(self):
        with self.assertRaisesRegex(ProviderProtocolError, r"non-blank relative path"):
            implementation_response_contract(
                "   ",
                {FACT},
                target_exists=True,
                before_sha256=BEFORE,
                adopt_authorized=True,
            )

    def test_ollama_single_retry_repairs_real_gate4_shape(self):
        _ImplementationFixtureHandler.response_payloads = [REAL_BAD_RESPONSE, valid_adopt()]
        _ImplementationFixtureHandler.requests = []
        server = ThreadingHTTPServer(("127.0.0.1", 0), _ImplementationFixtureHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            provider = OllamaProvider(
                "local",
                f"http://127.0.0.1:{server.server_port}",
                {"implementation": "fixture-model"},
                high_risk_allowed=True,
            )
            with tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                result = provider.call_json(
                    purpose="implementation",
                    system_prompt="strict",
                    user_payload={"target": TARGET},
                    response_contract=adopt_contract(),
                    call_dir=root,
                )
                self.assertEqual(result.payload, valid_adopt())
                self.assertEqual(len(_ImplementationFixtureHandler.requests), 2)
                self.assertTrue((root / "protocol-error.json").is_file())
                self.assertTrue((root / "retry-2" / "response-envelope.raw.ndjson").is_file())
                repair_prompt = _ImplementationFixtureHandler.requests[1]["messages"][0]["content"]
                self.assertIn("single protocol-repair retry", repair_prompt)
                self.assertIn("omitted required keys", repair_prompt)
        finally:
            server.shutdown()
            server.server_close()

    def test_ollama_second_invalid_response_blocks_and_preserves_both_attempts(self):
        _ImplementationFixtureHandler.response_payloads = [REAL_BAD_RESPONSE, REAL_BAD_RESPONSE]
        _ImplementationFixtureHandler.requests = []
        server = ThreadingHTTPServer(("127.0.0.1", 0), _ImplementationFixtureHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            provider = OllamaProvider(
                "local",
                f"http://127.0.0.1:{server.server_port}",
                {"implementation": "fixture-model"},
                high_risk_allowed=True,
            )
            with tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                with self.assertRaisesRegex(ProviderProtocolError, r"omitted required keys"):
                    provider.call_json(
                        purpose="implementation",
                        system_prompt="strict",
                        user_payload={"target": TARGET},
                        response_contract=adopt_contract(),
                        call_dir=root,
                    )
                summary = json.loads((root / "attempt-summary.json").read_text())
                self.assertEqual(summary["status"], "BLOCKED_PROVIDER_PROTOCOL")
                self.assertEqual(len(summary["attempts"]), 2)
                self.assertTrue((root / "response-envelope.raw.ndjson").is_file())
                self.assertTrue((root / "retry-2" / "response-envelope.raw.ndjson").is_file())
                self.assertTrue((root / "protocol-error.json").is_file())
                self.assertTrue((root / "retry-2" / "protocol-error.json").is_file())
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()
