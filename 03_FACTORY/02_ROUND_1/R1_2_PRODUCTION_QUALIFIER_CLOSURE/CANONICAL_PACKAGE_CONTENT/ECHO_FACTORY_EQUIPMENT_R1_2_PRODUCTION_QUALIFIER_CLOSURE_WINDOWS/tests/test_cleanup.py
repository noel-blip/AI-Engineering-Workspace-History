import json
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from qualifier.console import OperatorConsole
from qualifier.ollama import OllamaClient


class State:
    resident = ["mock:4b"]


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"
    def log_message(self, format, *args):
        pass
    def _json(self, obj):
        data = json.dumps(obj).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(data))); self.end_headers(); self.wfile.write(data)
    def do_GET(self):
        if self.path == "/api/ps":
            return self._json({"models": [{"name": x} for x in State.resident]})
        if self.path == "/api/tags":
            return self._json({"models": []})
        return self._json({})
    def do_POST(self):
        n = int(self.headers.get("Content-Length", "0")); payload = json.loads(self.rfile.read(n) or b"{}")
        if self.path == "/api/chat" and payload.get("keep_alive") == 0:
            model = payload.get("model")
            State.resident = [x for x in State.resident if x != model]
            return self._json({"model": model, "done": True})
        return self._json({"done": True, "message": {"role": "assistant", "content": ""}})


class CleanupTests(unittest.TestCase):
    def test_unload_all_verified_proves_empty_residency(self):
        State.resident = ["mock:4b"]
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        t = threading.Thread(target=server.serve_forever, daemon=True); t.start()
        try:
            with tempfile.TemporaryDirectory() as td:
                client = OllamaClient(f"http://127.0.0.1:{server.server_port}", OperatorConsole(), Path(td))
                result = client.unload_all_verified(retries=2, settle_s=0)
                self.assertTrue(result["pass"])
                self.assertEqual(result["remaining_models"], [])
                self.assertEqual(State.resident, [])
        finally:
            server.shutdown(); server.server_close()


if __name__ == "__main__":
    unittest.main()
