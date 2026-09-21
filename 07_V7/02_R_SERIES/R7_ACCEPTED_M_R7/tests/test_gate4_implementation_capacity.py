from __future__ import annotations

import json
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from workspace.constants import (
    DEFAULT_IMPLEMENTATION_NUM_CTX,
    DEFAULT_IMPLEMENTATION_NUM_PREDICT,
    DEFAULT_IMPLEMENTATION_REQUEST_MAX_BYTES,
)
from workspace.errors import ProviderProtocolError
from workspace.io_utils import sha256_bytes
from workspace.models import Fact, TaskRequest
from workspace.protocol import (
    bounded_implementation_target,
    controller_adopt_payload,
    implementation_prompt_payload,
    implementation_response_contract,
    parse_proposed_changes,
    seal_implementation_line_edits,
)
from workspace.providers import OllamaProvider, _response_contract_json_schema


TARGET = "app/src/main/kotlin/com/music/echo/MainActivity.kt"
BEFORE = "caf88f43a9f3f3af407c8239094d803d21ce2853b7afd13cda92e169b21c8542"
FACT_ID = "8c443888afb660d38d4c"
OWNER_GOAL = (
    "Modify only MainActivity.kt to remove the temporary high-refresh-rate Log.d diagnostic "
    "while preserving the existing Collector Mode and Online Home navigation correction."
)


def target_fact() -> Fact:
    return Fact(
        fact_id=FACT_ID,
        file_key="main-key",
        start_record=239,
        end_record=240,
        claim="MainActivity.kt includes a temporary high-refresh-rate Log.d diagnostic that needs to be removed.",
        excerpt_sha256="0" * 64,
    )


def request() -> TaskRequest:
    return TaskRequest(
        task_id="gate4-capacity",
        project_id="echo-music",
        goal=OWNER_GOAL,
        requested_roles=["ui"],
        forbidden_scope=[],
        success_criteria=["Only the exact diagnostic line changes."],
        required_file_sha256={TARGET: BEFORE},
    )


def large_main_activity_source() -> str:
    lines = [f"// unrelated line {index}" for index in range(1, 1419)]
    lines[420] = 'Log.d("UpdateCheck", "Startup check success")'
    lines[424] = 'Log.d("UpdateCheck", "Posting update notification")'
    lines[436] = "LaunchedEffect(enableHighRefreshRate) {"
    lines[454] = "if (enableHighRefreshRate) {"
    lines[455] = "params.preferredRefreshRate = 0f"
    lines[457] = "params.preferredRefreshRate = 60f"
    lines[461] = 'Log.d("EchoMusic", "Applied high refresh rate setting: $enableHighRefreshRate")'
    lines[462] = "}"
    return "\n".join(lines) + "\n"


def modify_contract():
    return implementation_response_contract(
        TARGET,
        {FACT_ID},
        target_exists=True,
        before_sha256=BEFORE,
        adopt_authorized=False,
    )


def valid_modify():
    return {
        "changes": [{
            "path": TARGET,
            "action": "MODIFY",
            "before_sha256": BEFORE,
            "rationale_fact_ids": [FACT_ID],
            "line_edits": [{
                "start_line": 462,
                "end_line": 462,
                "replacement_text": "",
            }],
        }]
    }


class _ValidImplementationHandler(BaseHTTPRequestHandler):
    requests: list[dict] = []

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        request_payload = json.loads(self.rfile.read(length).decode("utf-8"))
        type(self).requests.append(request_payload)
        content = json.dumps(valid_modify(), separators=(",", ":"))
        body = json.dumps({
            "model": "fixture-model",
            "done": True,
            "done_reason": "stop",
            "message": {"role": "assistant", "content": content},
            "prompt_eval_count": 1000,
            "eval_count": 80,
        }).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format, *args):
        return


class _LengthExhaustedHandler(BaseHTTPRequestHandler):
    requests: list[dict] = []

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        request_payload = json.loads(self.rfile.read(length).decode("utf-8"))
        type(self).requests.append(request_payload)
        events = [
            {
                "model": "fixture-model",
                "done": False,
                "message": {"role": "assistant", "content": '{"changes":[{"path":"'},
            },
            {
                "model": "fixture-model",
                "done": True,
                "done_reason": "length",
                "message": {"role": "assistant", "content": ""},
                "prompt_eval_count": 8127,
                "eval_count": 65,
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


class Gate4ImplementationCapacityTests(unittest.TestCase):
    def test_modify_contract_is_line_edit_only(self):
        schema = _response_contract_json_schema(modify_contract())
        item = schema["properties"]["changes"]["items"]
        self.assertEqual(item["properties"]["action"]["enum"], ["MODIFY"])
        self.assertIn("line_edits", item["required"])
        self.assertNotIn("replacement_text", item["properties"])
        edit = item["properties"]["line_edits"]["items"]
        self.assertEqual(
            set(edit["required"]),
            {"start_line", "end_line", "replacement_text"},
        )
        self.assertNotIn("expected_region_sha256", edit["properties"])

    def test_controller_adopt_payload_is_exact(self):
        payload = controller_adopt_payload(
            "app/src/main/kotlin/com/music/echo/App.kt",
            "7f2e71abc1ca67beceda6510d7330aca268fd424c130e0044784797c89ee3b6f",
            {"fact-2", "fact-1"},
        )
        self.assertEqual(payload["changes"][0]["action"], "ADOPT")
        self.assertEqual(payload["changes"][0]["rationale_fact_ids"], ["fact-1", "fact-2"])
        self.assertNotIn("replacement_text", payload["changes"][0])
        self.assertNotIn("line_edits", payload["changes"][0])

    def test_large_real_shape_projection_is_bounded_and_contains_exact_diagnostic(self):
        fact = target_fact()
        target = bounded_implementation_target(
            {
                "path": TARGET,
                "exists": True,
                "before_sha256": BEFORE,
                "encoding": "utf-8",
                "text": large_main_activity_source(),
            },
            OWNER_GOAL,
            [fact],
        )
        serialized = json.dumps(target, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        self.assertLess(len(serialized), 12 * 1024)
        excerpts = "\n".join(item["numbered_text"] for item in target["source_excerpts"])
        self.assertIn(
            '462: Log.d("EchoMusic", "Applied high refresh rate setting: $enableHighRefreshRate")',
            excerpts,
        )
        self.assertNotIn("// unrelated line 1000", excerpts)

    def test_full_implementation_prompt_remains_below_transport_boundary(self):
        fact = target_fact()
        payload = implementation_prompt_payload(
            request(),
            {
                "status": "READY_FOR_IMPLEMENTATION",
                "target_paths": [TARGET],
                "fact_ids": [FACT_ID],
            },
            [fact],
            [{
                "path": TARGET,
                "exists": True,
                "before_sha256": BEFORE,
                "encoding": "utf-8",
                "text": large_main_activity_source(),
            }],
        )
        encoded = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        self.assertLess(encoded.__len__(), DEFAULT_IMPLEMENTATION_REQUEST_MAX_BYTES)
        self.assertIn("source_excerpts", payload["target"])
        self.assertNotIn("text", payload["target"])

    def test_controller_seals_exact_line_region_hash(self):
        current = b"one\ntarget\nthree\n"
        payload = {
            "changes": [{
                "path": TARGET,
                "action": "MODIFY",
                "before_sha256": sha256_bytes(current),
                "rationale_fact_ids": [FACT_ID],
                "line_edits": [{
                    "start_line": 2,
                    "end_line": 2,
                    "replacement_text": "",
                }],
            }]
        }
        sealed = seal_implementation_line_edits(payload, TARGET, current)
        edit = sealed["changes"][0]["line_edits"][0]
        self.assertEqual(edit["expected_region_sha256"], sha256_bytes(b"target\n"))
        parsed = parse_proposed_changes(sealed, [TARGET], {FACT_ID})
        self.assertEqual(parsed[0].line_edits[0].expected_region_sha256, sha256_bytes(b"target\n"))
        self.assertNotIn("expected_region_sha256", payload["changes"][0]["line_edits"][0])

    def test_controller_rejects_out_of_range_and_overlapping_line_edits(self):
        current = b"one\ntwo\nthree\n"
        base = {
            "path": TARGET,
            "action": "MODIFY",
            "before_sha256": sha256_bytes(current),
            "rationale_fact_ids": [FACT_ID],
        }
        with self.assertRaisesRegex(ProviderProtocolError, "outside the exact current target"):
            seal_implementation_line_edits(
                {"changes": [{**base, "line_edits": [{
                    "start_line": 4,
                    "end_line": 4,
                    "replacement_text": "",
                }]}]},
                TARGET,
                current,
            )
        with self.assertRaisesRegex(ProviderProtocolError, "overlap"):
            seal_implementation_line_edits(
                {"changes": [{**base, "line_edits": [
                    {"start_line": 1, "end_line": 2, "replacement_text": ""},
                    {"start_line": 2, "end_line": 3, "replacement_text": ""},
                ]}]},
                TARGET,
                current,
            )

    def test_provider_uses_bounded_implementation_options_without_schema_duplication(self):
        _ValidImplementationHandler.requests = []
        server = ThreadingHTTPServer(("127.0.0.1", 0), _ValidImplementationHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            provider = OllamaProvider(
                "local",
                f"http://127.0.0.1:{server.server_port}",
                {"implementation": "fixture-model"},
                high_risk_allowed=True,
            )
            fact = target_fact()
            user_payload = implementation_prompt_payload(
                request(),
                {
                    "status": "READY_FOR_IMPLEMENTATION",
                    "target_paths": [TARGET],
                    "fact_ids": [FACT_ID],
                },
                [fact],
                [{
                    "path": TARGET,
                    "exists": True,
                    "before_sha256": BEFORE,
                    "encoding": "utf-8",
                    "text": large_main_activity_source(),
                }],
            )
            with tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                result = provider.call_json(
                    purpose="implementation",
                    system_prompt="bounded implementation",
                    user_payload=user_payload,
                    response_contract=modify_contract(),
                    call_dir=root,
                )
                self.assertEqual(result.payload, valid_modify())
                request_payload = _ValidImplementationHandler.requests[0]
                self.assertEqual(request_payload["options"]["num_ctx"], DEFAULT_IMPLEMENTATION_NUM_CTX)
                self.assertEqual(request_payload["options"]["num_predict"], DEFAULT_IMPLEMENTATION_NUM_PREDICT)
                system_prompt = request_payload["messages"][0]["content"]
                self.assertNotIn('"additionalProperties"', system_prompt)
                self.assertIn("matching the supplied response schema", system_prompt)
                self.assertLess((root / "request.raw.json").stat().st_size, DEFAULT_IMPLEMENTATION_REQUEST_MAX_BYTES)
        finally:
            server.shutdown()
            server.server_close()

    def test_generation_length_exhaustion_is_typed_and_not_retried(self):
        _LengthExhaustedHandler.requests = []
        server = ThreadingHTTPServer(("127.0.0.1", 0), _LengthExhaustedHandler)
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
                with self.assertRaisesRegex(
                    ProviderProtocolError,
                    "exhausted the configured context/output capacity",
                ) as caught:
                    provider.call_json(
                        purpose="implementation",
                        system_prompt="bounded implementation",
                        user_payload={"target": TARGET},
                        response_contract=modify_contract(),
                        call_dir=root,
                    )
                self.assertEqual(len(_LengthExhaustedHandler.requests), 1)
                self.assertFalse((root / "retry-2").exists())
                self.assertTrue((root / "response-content.txt").is_file())
                summary = json.loads((root / "attempt-summary.json").read_text())
                self.assertEqual(len(summary["attempts"]), 1)
                self.assertEqual(
                    summary["attempts"][0]["details"]["kind"],
                    "generation_length_exhausted",
                )
                self.assertEqual(caught.exception.details["attempts"][0]["details"]["prompt_eval_count"], 8127)
        finally:
            server.shutdown()
            server.server_close()

    def test_missing_target_prompt_preserves_create_capability(self):
        missing = "app/src/main/kotlin/com/music/echo/NewFile.kt"
        payload = implementation_prompt_payload(
            request(),
            {
                "status": "READY_FOR_IMPLEMENTATION",
                "target_paths": [missing],
                "fact_ids": [FACT_ID],
            },
            [target_fact()],
            [{
                "path": missing,
                "exists": False,
                "before_sha256": None,
            }],
        )
        self.assertFalse(payload["target"]["exists"])
        self.assertNotIn("source_excerpts", payload["target"])
        self.assertTrue(any("For CREATE" in rule for rule in payload["rules"]))
        self.assertFalse(any("For MODIFY" in rule for rule in payload["rules"]))

    def test_real_replay_records_both_length_exhaustions(self):
        replay_path = Path(__file__).resolve().parents[1] / (
            "GATE4_IMPLEMENTATION_CONTEXT_EXHAUSTION_REAL_EVIDENCE_REPLAY.json"
        )
        replay = json.loads(replay_path.read_text())
        self.assertEqual(replay["configured_num_ctx"], 8192)
        self.assertEqual(
            [item["done_reason"] for item in replay["old_requests"]],
            ["length", "length"],
        )
        self.assertEqual(
            [item["prompt_eval_count"] + item["eval_count"] for item in replay["old_requests"]],
            [8192, 8192],
        )


if __name__ == "__main__":
    unittest.main()
