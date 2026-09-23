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
    bad_model = None

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        request = json.loads(self.rfile.read(length).decode("utf-8"))
        requested = request["model"]
        if request.get("think") is not False or "think" in request.get("options", {}):
            self.send_response(422)
            self.end_headers()
            return
        type(self).requested_models.append(requested)
        actual = "unexpected" if requested == type(self).bad_model else requested
        user_payload = json.loads(request["messages"][1]["content"])
        content = json.dumps(user_payload["expected_payload"], separators=(",", ":"))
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
            self.assertEqual(result["schema"], "workspace-v7-local-model-acceptance-7")
            self.assertEqual(result["fact_record_cap"], 80)
            self.assertEqual(result["fact_output_max_items"], 6)
            self.assertEqual(result["fact_claim_max_chars"], 360)
            self.assertEqual(result["fact_num_predict"], 1024)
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
            self.assertTrue(all(item["think"] is False for item in result["models"]))
            self.assertEqual(result["probe_count"], 3)
            self.assertEqual(
                [item["probe_schema"] for item in result["models"]],
                [
                    "owner-authorized-adopt-decision",
                    "owner-authorized-adopt-implementation",
                    "production-sized-fact-extraction",
                ],
            )
            self.assertEqual(sorted(_EchoModelHandler.requested_models), ["analysis-model", "analysis-model", "implementation-model"])
        finally:
            server.shutdown()
            server.server_close()

    def test_model_identity_mismatch_blocks_acceptance(self):
        _EchoModelHandler.requested_models = []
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
