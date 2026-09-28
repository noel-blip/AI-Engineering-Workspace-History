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
    scenario = "post_event_stall"


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"
    def log_message(self, format, *args): pass
    def _json(self, obj, status=200):
        data=json.dumps(obj).encode(); self.send_response(status); self.send_header("Content-Type","application/json"); self.send_header("Content-Length",str(len(data))); self.end_headers(); self.wfile.write(data)
    def do_GET(self):
        if self.path=="/api/ps": return self._json({"models":[]})
        if self.path=="/api/tags": return self._json({"models":[]})
        return self._json({},404)
    def do_POST(self):
        n=int(self.headers.get("Content-Length","0")); payload=json.loads(self.rfile.read(n) or b"{}")
        if self.path=="/api/chat" and payload.get("messages")==[]:
            return self._json({"model":payload.get("model"),"message":{"role":"assistant","content":""},"done":True})
        if self.path!="/api/chat": return self._json({},404)
        MockState.stream_calls += 1
        self.send_response(200); self.send_header("Content-Type","application/x-ndjson"); self.end_headers()
        try:
            if MockState.scenario=="prefill_delay":
                time.sleep(0.22)
            elif MockState.scenario=="post_event_stall" and MockState.stream_calls==1:
                self.wfile.write((json.dumps({"model":payload.get("model"),"message":{"role":"assistant","thinking":"x","content":""},"done":False})+"\n").encode()); self.wfile.flush()
                time.sleep(0.30)
            chunks=[
                {"model":payload.get("model"),"message":{"role":"assistant","content":"{\"status\":\"READY\"}"},"done":False},
                {"model":payload.get("model"),"message":{"role":"assistant","content":""},"done":True,"prompt_eval_count":10,"prompt_eval_duration":10_000_000,"eval_count":5,"eval_duration":20_000_000,"done_reason":"stop"},
            ]
            for c in chunks:
                self.wfile.write((json.dumps(c)+"\n").encode()); self.wfile.flush()
        except (BrokenPipeError,ConnectionResetError): pass


def profile(**kw):
    p={
        "think":False,"temperature":0,"num_ctx":1024,"num_predict":32,
        "expected_seconds":0.05,"soft_limit_seconds":0.6,"hard_timeout_seconds":1.2,
        "stall_seconds":0.12,"max_recoveries":1,"recovery_num_ctx":768,"recovery_num_predict":24,
        "heartbeat_seconds":0.04,"memory_abort_percent":100,"recovery_memory_gate_percent":100,
        "abort_on_soft_without_useful":True,"resource_interval_seconds":0.03,
        "first_event_min_seconds":0.4,"first_event_max_seconds":0.8,"prefill_fallback_tok_s":1000,
        "prefill_budget_multiplier":1.0,"prefill_margin_seconds":0,
        "overall_call_budget_seconds":1.2,
    }
    p.update(kw); return p


class StreamRecoveryTests(unittest.TestCase):
    def setUp(self):
        MockState.stream_calls=0
        self.server=ThreadingHTTPServer(("127.0.0.1",0),Handler)
        self.th=threading.Thread(target=self.server.serve_forever,daemon=True); self.th.start()
    def tearDown(self):
        self.server.shutdown(); self.server.server_close()

    def test_post_first_event_stall_recovers_before_hard_timeout(self):
        MockState.scenario="post_event_stall"
        with tempfile.TemporaryDirectory() as td:
            client=OllamaClient(f"http://127.0.0.1:{self.server.server_port}",OperatorConsole(),Path(td))
            result=client.supervised_chat(model="mock:1b",model_capabilities=["completion"],messages=[{"role":"user","content":"ready"}],profile_name="TEST",profile=profile(),evidence_dir=Path(td)/"ev",task_name="test",fmt={"type":"object"})
            self.assertEqual(result["transport_status"],"RECOVERED")
            self.assertEqual(result["attempt_count"],2)
            self.assertEqual(result["attempts"][0]["interrupt_reason"],"STALL")

    def test_legitimate_prefill_silence_is_not_called_generation_stall(self):
        MockState.scenario="prefill_delay"
        with tempfile.TemporaryDirectory() as td:
            client=OllamaClient(f"http://127.0.0.1:{self.server.server_port}",OperatorConsole(),Path(td))
            result=client.supervised_chat(model="mock:1b",model_capabilities=["completion"],messages=[{"role":"user","content":"ready"}],profile_name="TEST",profile=profile(max_recoveries=0),evidence_dir=Path(td)/"ev",task_name="prefill",fmt={"type":"object"})
            self.assertEqual(result["transport_status"],"COMPLETED")
            self.assertEqual(result["attempt_count"],1)
            self.assertGreaterEqual(result["final"]["timings"]["first_event_s"],0.20)
            self.assertIsNone(result["final"]["interrupt_reason"])

if __name__=="__main__": unittest.main()
