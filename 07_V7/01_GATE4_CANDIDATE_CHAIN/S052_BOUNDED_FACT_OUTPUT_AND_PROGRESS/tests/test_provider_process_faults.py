from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from workspace.errors import ProviderProtocolError, ProviderQuota, ProviderUnavailable
from workspace.process_runner import ProcessRunner
from workspace.providers import OllamaProvider
from workspace.protocol import FACT_CONTRACT


class _FaultHandler(BaseHTTPRequestHandler):
    mode = "valid"
    model = "fixture-model"
    requests = 0
    delay = 0.4
    chunk_delay = 0.03
    response_payload = {"facts": []}
    last_request = None

    def do_POST(self):
        type(self).requests += 1
        length = int(self.headers.get("Content-Length", "0"))
        request_bytes = self.rfile.read(length)
        type(self).last_request = json.loads(request_bytes.decode("utf-8"))
        if type(self).mode == "headers_stall":
            time.sleep(type(self).delay)
        if type(self).mode == "http_429":
            body = b'{"error":"quota"}'
            self.send_response(429)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if type(self).mode == "http_500":
            body = b'{"error":"broken"}'
            self.send_response(500)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        content = json.dumps(type(self).response_payload)
        body = json.dumps({
            "model": type(self).model,
            "done": True,
            "message": {"role": "assistant", "content": content},
            "prompt_eval_count": 1,
            "eval_count": 1,
        }).encode("utf-8")
        if type(self).mode == "stream_progress":
            self.send_response(200)
            self.send_header("Content-Type", "application/x-ndjson")
            self.send_header("Connection", "close")
            self.end_headers()
            progress_events = [
                {
                    "model": type(self).model,
                    "done": False,
                    "message": {"role": "assistant", "content": "", "thinking": f"progress-{index}"},
                }
                for index in range(5)
            ]
            final_event = {
                "model": type(self).model,
                "done": True,
                "message": {"role": "assistant", "content": content},
                "prompt_eval_count": 1,
                "eval_count": 1,
            }
            for event in [*progress_events, final_event]:
                try:
                    self.wfile.write((json.dumps(event) + "\n").encode("utf-8"))
                    self.wfile.flush()
                except (BrokenPipeError, ConnectionResetError):
                    break
                time.sleep(0.06)
            self.close_connection = True
            return
        if type(self).mode == "partial_body":
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body) + 100))
            self.end_headers()
            self.wfile.write(body[:20])
            self.wfile.flush()
            self.close_connection = True
            return
        if type(self).mode == "oversized":
            body = b"x" * 1000
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if type(self).mode == "late_output":
            for byte in body:
                try:
                    self.wfile.write(bytes([byte]))
                    self.wfile.flush()
                except (BrokenPipeError, ConnectionResetError):
                    break
                time.sleep(type(self).chunk_delay)
            return
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def log_message(self, format, *args):
        return


class ProviderFaultTests(unittest.TestCase):
    def _server(self, mode="valid", *, model="fixture-model", payload=None):
        _FaultHandler.mode = mode
        _FaultHandler.model = model
        _FaultHandler.requests = 0
        _FaultHandler.last_request = None
        _FaultHandler.response_payload = payload if payload is not None else {"facts": []}
        server = ThreadingHTTPServer(("127.0.0.1", 0), _FaultHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        return server

    def _provider(self, server, **overrides):
        values = dict(
            provider_id="local",
            base_url=f"http://127.0.0.1:{server.server_port}",
            models={"facts": "fixture-model", "selection": "fixture-model", "decision": "fixture-model", "implementation": "fixture-model", "review": "fixture-model"},
            timeout_seconds=2,
            connect_timeout_seconds=0.3,
            idle_timeout_seconds=0.3,
            first_byte_timeout_seconds=0.3,
            high_risk_allowed=True,
            allow_sensitive_payload=True,
        )
        values.update(overrides)
        return OllamaProvider(**values)

    def _call(self, provider, root: Path, purpose="facts", payload=None):
        return provider.call_json(
            purpose=purpose,
            system_prompt="strict",
            user_payload=payload or {},
            response_contract=FACT_CONTRACT,
            call_dir=root,
        )

    def test_non_loopback_and_subpath_base_urls_are_rejected(self):
        for url in (
            "http://192.168.1.10:11434",
            "https://example.com",
            "http://127.0.0.1:11434/api",
            "http://user:pass@127.0.0.1:11434",
        ):
            with self.subTest(url=url), self.assertRaises(ValueError):
                OllamaProvider("local", url, {"facts": "fixture-model"})

    def test_unavailable_loopback_port_blocks_and_preserves_transport_evidence_for_every_role(self):
        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        sock.close()
        provider = OllamaProvider(
            "local",
            f"http://127.0.0.1:{port}",
            {purpose: "fixture-model" for purpose in ("selection", "facts", "decision", "implementation", "review")},
            timeout_seconds=0.5,
            connect_timeout_seconds=0.1,
            idle_timeout_seconds=0.1,
            high_risk_allowed=True,
            allow_sensitive_payload=True,
        )
        for purpose in ("selection", "facts", "decision", "implementation", "review"):
            with self.subTest(purpose=purpose), tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                with self.assertRaises(ProviderUnavailable) as caught:
                    self._call(provider, root, purpose=purpose)
                self.assertEqual(caught.exception.code, "PROVIDER_UNAVAILABLE")
                record = json.loads((root / "transport-error.json").read_text())
                self.assertIn(record["kind"], {"connection_or_http_error", "connect_timeout"})
                self.assertEqual(record["provider_id"], "local")
                self.assertEqual(record["requested_model"], "fixture-model")
                self.assertEqual(record["purpose"], purpose)
                self.assertTrue((root / "request.raw.json").is_file())
                self.assertTrue((root / "attempt-summary.json").is_file())

    def test_connection_refused_and_connect_timeout_have_distinct_typed_records(self):
        class RefusedConnection:
            def __init__(self, *args, **kwargs):
                self.sock = None

            def request(self, *args, **kwargs):
                raise ConnectionRefusedError(10061, "connection refused")

            def close(self):
                return None

        class TimeoutConnection:
            def __init__(self, *args, **kwargs):
                self.sock = None

            def request(self, *args, **kwargs):
                raise socket.timeout("connect timed out")

            def close(self):
                return None

        provider = OllamaProvider(
            "local",
            "http://127.0.0.1:11434",
            {"facts": "fixture-model"},
            timeout_seconds=1,
            connect_timeout_seconds=0.1,
            idle_timeout_seconds=0.1,
            high_risk_allowed=True,
            allow_sensitive_payload=True,
        )
        for connection_type, expected_kind in (
            (RefusedConnection, "connection_or_http_error"),
            (TimeoutConnection, "connect_timeout"),
        ):
            with self.subTest(expected_kind=expected_kind), tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                with mock.patch("workspace.providers.http.client.HTTPConnection", connection_type):
                    with self.assertRaises(ProviderUnavailable):
                        self._call(provider, root)
                record = json.loads((root / "transport-error.json").read_text())
                self.assertEqual(record["kind"], expected_kind)

    def test_headers_stall_first_byte_timeout_is_bounded_and_recorded(self):
        server = self._server("headers_stall")
        try:
            provider = self._provider(server, timeout_seconds=1, idle_timeout_seconds=0.1, first_byte_timeout_seconds=0.1)
            with tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                started = time.monotonic()
                with self.assertRaises(ProviderUnavailable):
                    self._call(provider, root)
                self.assertLess(time.monotonic() - started, 0.8)
                record = json.loads((root / "transport-error.json").read_text())
                self.assertEqual(record["kind"], "first_byte_timeout")
        finally:
            server.shutdown()
            server.server_close()

    def test_delayed_first_byte_can_exceed_stream_idle_timeout(self):
        server = self._server("headers_stall")
        try:
            _FaultHandler.delay = 0.2
            provider = self._provider(server, timeout_seconds=1, idle_timeout_seconds=0.05, first_byte_timeout_seconds=0.5)
            with tempfile.TemporaryDirectory() as temp:
                response = self._call(provider, Path(temp))
            self.assertEqual(response.payload, {"facts": []})
        finally:
            _FaultHandler.delay = 0.4
            server.shutdown()
            server.server_close()

    def test_partial_body_blocks_and_preserves_partial_bytes(self):
        server = self._server("partial_body")
        try:
            provider = self._provider(server)
            with tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                with self.assertRaises(ProviderUnavailable):
                    self._call(provider, root)
                record = json.loads((root / "transport-error.json").read_text())
                self.assertGreater(record["partial_response_bytes"], 0)
                partial = root / "response-envelope.partial.bin"
                self.assertTrue(partial.is_file())
                self.assertEqual(partial.stat().st_size, record["partial_response_bytes"])
        finally:
            server.shutdown()
            server.server_close()

    def test_stream_progress_longer_than_idle_timeout_completes(self):
        server = self._server("stream_progress")
        try:
            provider = self._provider(server, timeout_seconds=2, idle_timeout_seconds=0.1)
            with tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                started = time.monotonic()
                result = self._call(provider, root)
                elapsed = time.monotonic() - started
                self.assertGreater(elapsed, 0.25)
                self.assertEqual(result.payload, {"facts": []})
                self.assertTrue(_FaultHandler.last_request["stream"])
                envelope = json.loads((root / "response-envelope.json").read_text())
                self.assertEqual(envelope["event_count"], 6)
                self.assertTrue((root / "response-envelope.raw.ndjson").is_file())
        finally:
            server.shutdown()
            server.server_close()

    def test_late_trickle_output_hits_wall_timeout_not_infinite_read(self):
        server = self._server("late_output")
        try:
            provider = self._provider(server, timeout_seconds=0.18, idle_timeout_seconds=0.1)
            with tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                started = time.monotonic()
                with self.assertRaises(ProviderUnavailable):
                    self._call(provider, root)
                self.assertLess(time.monotonic() - started, 1.0)
                record = json.loads((root / "transport-error.json").read_text())
                self.assertEqual(record["kind"], "wall_timeout")
                self.assertGreater(record["partial_response_bytes"], 0)
        finally:
            server.shutdown()
            server.server_close()

    def test_response_byte_boundary_blocks_and_preserves_partial(self):
        server = self._server("oversized")
        try:
            provider = self._provider(server, max_response_bytes=128)
            with tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                with self.assertRaises(ProviderUnavailable):
                    self._call(provider, root)
                record = json.loads((root / "transport-error.json").read_text())
                self.assertEqual(record["kind"], "response_too_large")
                self.assertEqual(record["partial_response_bytes"], 129)
        finally:
            server.shutdown()
            server.server_close()

    def test_http_quota_and_failure_are_typed_and_preserved(self):
        for mode, error_type, status in (("http_429", ProviderQuota, 429), ("http_500", ProviderUnavailable, 500)):
            with self.subTest(mode=mode):
                server = self._server(mode)
                try:
                    provider = self._provider(server)
                    with tempfile.TemporaryDirectory() as temp:
                        root = Path(temp)
                        with self.assertRaises(error_type):
                            self._call(provider, root)
                        record = json.loads((root / "transport-error.json").read_text())
                        self.assertEqual(record["http_status"], status)
                        self.assertTrue((root / "response-envelope.raw.json").is_file())
                finally:
                    server.shutdown()
                    server.server_close()

    def test_wrong_model_retries_once_then_preserves_both_attempts(self):
        server = self._server("valid", model="wrong-model")
        try:
            provider = self._provider(server)
            with tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                with self.assertRaises(ProviderProtocolError) as caught:
                    self._call(provider, root)
                self.assertEqual(len(caught.exception.details["attempts"]), 2)
                self.assertEqual(_FaultHandler.requests, 2)
                self.assertTrue((root / "response-envelope.raw.ndjson").is_file())
                self.assertTrue((root / "retry-2" / "response-envelope.raw.ndjson").is_file())
                summary = json.loads((root / "attempt-summary.json").read_text())
                self.assertEqual(summary["status"], "BLOCKED_PROVIDER_PROTOCOL")
        finally:
            server.shutdown()
            server.server_close()

    def test_request_byte_boundary_exact_pass_and_one_byte_under_blocks(self):
        server = self._server("valid")
        try:
            payload = {"source": "x" * 4096}
            with tempfile.TemporaryDirectory() as temp:
                first = Path(temp) / "first"
                self._call(self._provider(server, max_request_bytes=1_000_000), first, payload=payload)
                exact_size = (first / "request.raw.json").stat().st_size
                exact = Path(temp) / "exact"
                self._call(self._provider(server, max_request_bytes=exact_size), exact, payload=payload)
                blocked = Path(temp) / "blocked"
                with self.assertRaises(ProviderProtocolError) as caught:
                    self._call(self._provider(server, max_request_bytes=exact_size - 1), blocked, payload=payload)
                self.assertEqual(caught.exception.details["kind"], "request_too_large")
                self.assertTrue((blocked / "request-boundary-error.json").is_file())
                self.assertFalse((blocked / "response-envelope.raw.json").exists())
                self.assertFalse((blocked / "response-envelope.raw.ndjson").exists())
        finally:
            server.shutdown()
            server.server_close()

    def test_repeated_valid_responses_are_stable(self):
        server = self._server("valid")
        try:
            provider = self._provider(server)
            with tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                hashes = []
                for index in range(20):
                    result = self._call(provider, root / f"call-{index}", payload={"index": index})
                    hashes.append(result.raw_sha256)
                self.assertEqual(len(hashes), 20)
                self.assertEqual(_FaultHandler.requests, 20)
                self.assertEqual(len(set(hashes)), 1)
        finally:
            server.shutdown()
            server.server_close()


class ProcessFaultTests(unittest.TestCase):
    def test_spaces_unicode_and_shell_metacharacters_are_literal_argv(self):
        with tempfile.TemporaryDirectory(prefix="workspace path Ω ") as temp:
            args = ["space value", "&", "|", ">", "$(echo bad)", "ユニコード"]
            code = (
                "import json,sys; "
                "sys.stdout.buffer.write(json.dumps(sys.argv[1:], ensure_ascii=False).encode('utf-8') + b'\\n')"
            )
            result = ProcessRunner(wall_timeout=5, idle_timeout=2).run(
                [sys.executable, "-c", code, *args], cwd=temp
            )
            self.assertTrue(result.success)
            self.assertEqual(json.loads(result.stdout), args)

    def test_timeout_terminates_child_and_grandchild_process_tree(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            child_pid_file = root / "child.pid"
            grandchild_pid_file = root / "grandchild.pid"
            child_script = root / "child.py"
            parent_script = root / "parent.py"
            child_script.write_text(
                "import subprocess,sys,time,pathlib\n"
                "p=subprocess.Popen([sys.executable,'-c','import time; time.sleep(30)'])\n"
                f"pathlib.Path({str(grandchild_pid_file)!r}).write_text(str(p.pid))\n"
                "print(p.pid, flush=True)\n"
                "time.sleep(30)\n"
            )
            parent_script.write_text(
                "import subprocess,sys,time,pathlib\n"
                f"p=subprocess.Popen([sys.executable,{str(child_script)!r}])\n"
                f"pathlib.Path({str(child_pid_file)!r}).write_text(str(p.pid))\n"
                "print(p.pid, flush=True)\n"
                "time.sleep(30)\n"
            )
            result = ProcessRunner(wall_timeout=2.0, idle_timeout=5).run(
                [sys.executable, str(parent_script)], cwd=root
            )
            self.assertTrue(result.timed_out)
            self.assertEqual(result.timeout_kind, "wall")
            deadline = time.monotonic() + 2
            while (not child_pid_file.exists() or not grandchild_pid_file.exists()) and time.monotonic() < deadline:
                time.sleep(0.02)
            self.assertTrue(child_pid_file.exists())
            self.assertTrue(grandchild_pid_file.exists())
            pids = [int(child_pid_file.read_text()), int(grandchild_pid_file.read_text())]
            for pid in pids:
                deadline = time.monotonic() + 3
                alive = True
                while time.monotonic() < deadline:
                    if os.name == "nt":
                        check = subprocess.run(["tasklist", "/FI", f"PID eq {pid}"], capture_output=True, text=True)
                        alive = str(pid) in check.stdout
                    else:
                        check = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True)
                        state = check.stdout.strip()
                        alive = bool(state) and not state.startswith("Z")
                    if not alive:
                        break
                    time.sleep(0.05)
                self.assertFalse(alive, f"descendant process still alive: {pid}")

    def test_timeout_log_and_json_receipt_capture_termination(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            log = root / "process.log"
            result = ProcessRunner(wall_timeout=0.8, idle_timeout=5).run(
                [sys.executable, "-c", "import time; print('start', flush=True); time.sleep(5)"],
                cwd=root,
                log_path=log,
            )
            self.assertTrue(result.timed_out)
            self.assertIn("TERMINATION_REASON", log.read_text())
            receipt = json.loads((root / "process.log.json").read_text())
            self.assertTrue(receipt["timed_out"])
            self.assertEqual(receipt["timeout_kind"], "wall")
            self.assertIn("start", receipt["stdout"])


if __name__ == "__main__":
    unittest.main()
