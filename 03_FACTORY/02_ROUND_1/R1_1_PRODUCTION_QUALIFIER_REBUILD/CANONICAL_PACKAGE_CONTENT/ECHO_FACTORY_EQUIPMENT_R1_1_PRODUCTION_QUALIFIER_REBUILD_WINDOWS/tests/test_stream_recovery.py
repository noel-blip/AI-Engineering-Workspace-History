import json
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from qualifier.console import OperatorConsole
from qualifier.ollama import OllamaClient


class MockState:
    stream_calls = 0
    payloads = []


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"

    def log_message(self, format, *args):
        pass

    def _json(self, obj, status=200):
        data = json.dumps(obj).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path == "/api/ps":
            return self._json({"models": []})
        if self.path == "/api/tags":
            return self._json({"models": []})
        return self._json({}, 404)

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        payload = json.loads(self.rfile.read(length) or b"{}")
        MockState.payloads.append(payload)
        if self.path == "/api/chat" and payload.get("messages") == []:
            return self._json({"model": payload.get("model"), "message": {"role": "assistant", "content": ""}, "done": True, "done_reason": "load"})
        if self.path == "/api/chat" and payload.get("stream") is True:
            MockState.stream_calls += 1
            self.send_response(200)
            self.send_header("Content-Type", "application/x-ndjson")
            self.end_headers()
            if MockState.stream_calls == 1:
                time.sleep(0.35)
            chunks = [
                {"model": payload.get("model"), "message": {"role": "assistant", "content": '{"status":"READY"}'}, "done": False},
                {"model": payload.get("model"), "message": {"role": "assistant", "content": ""}, "done": True,
                 "total_duration": 100000000, "load_duration": 0, "prompt_eval_count": 10, "prompt_eval_duration": 10000000,
                 "eval_count": 5, "eval_duration": 20000000, "done_reason": "stop"},
            ]
            try:
                for c in chunks:
                    self.wfile.write((json.dumps(c) + "\n").encode())
                    self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError):
                pass
            return
        return self._json({}, 404)


class StreamRecoveryTests(unittest.TestCase):
    def test_soft_supervisor_recovers_before_hard_timeout(self):
        MockState.stream_calls = 0
        MockState.payloads = []
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        t = threading.Thread(target=server.serve_forever, daemon=True); t.start()
        try:
            with tempfile.TemporaryDirectory() as td:
                base = f"http://127.0.0.1:{server.server_port}"
                client = OllamaClient(base, OperatorConsole(), Path(td))
                profile = {
                    "think": False, "temperature": 0, "num_ctx": 1024, "num_predict": 32,
                    "expected_seconds": 0.05, "soft_limit_seconds": 0.12, "hard_timeout_seconds": 2,
                    "stall_seconds": 0.12, "max_recoveries": 1, "recovery_num_ctx": 1024,
                    "recovery_num_predict": 32, "heartbeat_seconds": 0.05, "memory_abort_percent": 100,
                    "recovery_memory_gate_percent": 100, "abort_on_soft_without_useful": True,
                    "resource_interval_seconds": 0.05,
                }
                result = client.supervised_chat(
                    model="mock:1b", model_capabilities=["completion", "thinking"],
                    messages=[{"role": "user", "content": "ready"}], profile_name="TEST", profile=profile,
                    evidence_dir=Path(td) / "evidence", task_name="test", fmt={"type": "object"},
                )
                self.assertEqual(result["transport_status"], "RECOVERED")
                self.assertEqual(result["attempt_count"], 2)
                self.assertEqual(result["final"]["message"]["content"], '{"status":"READY"}')
                stream_payloads = [p for p in MockState.payloads if p.get("stream") is True]
                self.assertTrue(all(p.get("think") is False for p in stream_payloads))
        finally:
            server.shutdown(); server.server_close()


if __name__ == "__main__":
    unittest.main()
