import json
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from qualifier.console import OperatorConsole
from qualifier.ollama import OllamaClient


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"
    def log_message(self, format, *args):
        pass
    def _json(self, obj):
        data = json.dumps(obj).encode()
        self.send_response(200); self.send_header("Content-Type","application/json"); self.send_header("Content-Length",str(len(data))); self.end_headers(); self.wfile.write(data)
    def do_GET(self):
        if self.path == "/api/ps": return self._json({"models": []})
        if self.path == "/api/tags": return self._json({"models": []})
        return self._json({})
    def do_POST(self):
        length=int(self.headers.get("Content-Length","0")); payload=json.loads(self.rfile.read(length) or b"{}")
        if self.path == "/api/chat" and payload.get("messages") == []:
            return self._json({"model":payload.get("model"),"message":{"role":"assistant","content":""},"done":True})
        if self.path == "/api/chat":
            self.send_response(200); self.send_header("Content-Type","application/x-ndjson"); self.end_headers()
            try:
                for _ in range(1000):
                    c={"model":payload.get("model"),"message":{"role":"assistant","content":"","thinking":"x"},"done":False}
                    self.wfile.write((json.dumps(c)+"\n").encode()); self.wfile.flush(); time.sleep(0.02)
            except (BrokenPipeError, ConnectionResetError):
                pass


class ContinuousStreamTimeoutTests(unittest.TestCase):
    def test_hard_breaker_applies_even_with_constant_thinking_chunks(self):
        server=ThreadingHTTPServer(("127.0.0.1",0),Handler)
        th=threading.Thread(target=server.serve_forever,daemon=True); th.start()
        try:
            with tempfile.TemporaryDirectory() as td:
                client=OllamaClient(f"http://127.0.0.1:{server.server_port}",OperatorConsole(),Path(td))
                profile={
                    "think":True,"temperature":0,"num_ctx":1024,"num_predict":1000,
                    "expected_seconds":0.05,"soft_limit_seconds":10,"hard_timeout_seconds":0.30,
                    "stall_seconds":10,"max_recoveries":0,"heartbeat_seconds":0.05,
                    "memory_abort_percent":100,"abort_on_soft_without_useful":False,"resource_interval_seconds":0.05,
                }
                start=time.monotonic()
                result=client.supervised_chat(model="mock:1b",model_capabilities=["completion","thinking"],messages=[{"role":"user","content":"think"}],profile_name="TEST",profile=profile,evidence_dir=Path(td)/"ev",task_name="continuous")
                elapsed=time.monotonic()-start
                self.assertEqual(result["transport_status"],"INFRA_FAILURE")
                self.assertEqual(result["final"]["interrupt_reason"],"HARD_TIMEOUT")
                self.assertLess(elapsed,2.0)
        finally:
            server.shutdown(); server.server_close()

if __name__ == "__main__": unittest.main()
