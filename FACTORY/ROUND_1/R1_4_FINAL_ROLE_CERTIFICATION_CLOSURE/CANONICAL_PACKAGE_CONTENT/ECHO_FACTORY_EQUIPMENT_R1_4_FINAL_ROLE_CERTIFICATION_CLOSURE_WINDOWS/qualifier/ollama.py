from __future__ import annotations

import http.client
import json
import os
import queue
import socket
import subprocess
import sys
import threading
import statistics
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from .console import OperatorConsole
from .resources import ResourceSampler, memory_snapshot
from .util import append_jsonl, atomic_write_json, ensure_localhost_url, now_iso


class OllamaError(RuntimeError):
    pass


class _StreamWorker:
    def __init__(self, base_url: str, payload: dict[str, Any]) -> None:
        self.base_url = base_url
        self.payload = payload
        self.events: queue.Queue[tuple[str, Any]] = queue.Queue()
        self.stop_event = threading.Event()
        self.thread: threading.Thread | None = None
        self.conn: http.client.HTTPConnection | None = None

    def start(self) -> None:
        self.thread = threading.Thread(target=self._run, name="ollama-stream", daemon=True)
        self.thread.start()

    def _run(self) -> None:
        parsed = urlparse(self.base_url)
        host = parsed.hostname or "127.0.0.1"
        port = parsed.port or 11434
        path = (parsed.path.rstrip("/") if parsed.path else "") + "/api/chat"
        try:
            self.conn = http.client.HTTPConnection(host, port, timeout=3600)
            body = json.dumps(self.payload).encode("utf-8")
            self.conn.request("POST", path, body=body, headers={"Content-Type": "application/json"})
            resp = self.conn.getresponse()
            if resp.status != 200:
                data = resp.read().decode("utf-8", errors="replace")
                self.events.put(("http_error", {"status": resp.status, "reason": resp.reason, "body": data}))
                return
            while not self.stop_event.is_set():
                line = resp.readline()
                if not line:
                    break
                raw = line.decode("utf-8", errors="replace").strip()
                if not raw:
                    continue
                try:
                    obj = json.loads(raw)
                except Exception as exc:
                    self.events.put(("decode_error", {"error": str(exc), "raw": raw}))
                    continue
                self.events.put(("chunk", {"raw": raw, "obj": obj}))
                if obj.get("done") is True:
                    break
            self.events.put(("eof", None))
        except Exception as exc:
            self.events.put(("error", f"{type(exc).__name__}: {exc}"))
        finally:
            try:
                if self.conn:
                    self.conn.close()
            except Exception:
                pass

    def abort(self) -> None:
        self.stop_event.set()
        try:
            if self.conn and getattr(self.conn, "sock", None):
                try:
                    self.conn.sock.shutdown(socket.SHUT_RDWR)
                except Exception:
                    pass
            if self.conn:
                self.conn.close()
        except Exception:
            pass

    def join(self, timeout: float = 3) -> None:
        if self.thread:
            self.thread.join(timeout=timeout)


class OllamaClient:
    def __init__(self, base_url: str, console: OperatorConsole, package_root: Path) -> None:
        ensure_localhost_url(base_url)
        self.base_url = base_url.rstrip("/")
        self.console = console
        self.package_root = package_root
        self.prompt_speed_history: dict[str, list[float]] = {}
        parsed = urlparse(self.base_url)
        self.host = parsed.hostname or "127.0.0.1"
        self.port = parsed.port or 11434
        self.base_path = parsed.path.rstrip("/") if parsed.path else ""

    def _request(self, path: str, payload: dict[str, Any] | None = None, timeout: float = 120) -> Any:
        conn = http.client.HTTPConnection(self.host, self.port, timeout=timeout)
        try:
            body = None if payload is None else json.dumps(payload).encode("utf-8")
            method = "GET" if payload is None else "POST"
            headers = {} if body is None else {"Content-Type": "application/json"}
            conn.request(method, self.base_path + path, body=body, headers=headers)
            resp = conn.getresponse()
            data = resp.read().decode("utf-8", errors="replace")
            if resp.status != 200:
                raise OllamaError(f"HTTP {resp.status} {resp.reason}: {data[:1000]}")
            return json.loads(data) if data.strip() else {}
        finally:
            conn.close()

    def health(self) -> dict[str, Any]:
        return {"tags": self.tags(), "ps": self.ps()}

    def tags(self) -> list[dict[str, Any]]:
        return (self._request("/api/tags", timeout=30) or {}).get("models", [])

    def show(self, model: str) -> dict[str, Any]:
        return self._request("/api/show", {"model": model}, timeout=120)

    def ps(self) -> dict[str, Any]:
        try:
            return self._request("/api/ps", timeout=15)
        except Exception as exc:
            return {"error": f"{type(exc).__name__}: {exc}"}

    def load_model(self, model: str, keep_alive: int | str = -1, timeout_s: float = 900) -> tuple[dict[str, Any], float]:
        started = time.monotonic()
        result = self._request(
            "/api/chat",
            {"model": model, "messages": [], "stream": False, "keep_alive": keep_alive},
            timeout=timeout_s,
        )
        return result, time.monotonic() - started

    def unload_model(self, model: str, timeout_s: float = 180) -> tuple[dict[str, Any], float]:
        started = time.monotonic()
        result = self._request(
            "/api/chat",
            {"model": model, "messages": [], "stream": False, "keep_alive": 0},
            timeout=timeout_s,
        )
        return result, time.monotonic() - started

    def unload_all(self) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        ps = self.ps()
        for item in ps.get("models", []) if isinstance(ps, dict) else []:
            model = item.get("name") or item.get("model")
            if not model or "cloud" in str(model).lower():
                continue
            try:
                result, elapsed = self.unload_model(str(model))
                rows.append({"model": model, "ok": True, "elapsed_s": elapsed, "result": result})
            except Exception as exc:
                rows.append({"model": model, "ok": False, "error": f"{type(exc).__name__}: {exc}"})
        return rows

    def unload_all_verified(self, retries: int = 3, settle_s: float = 1.0) -> dict[str, Any]:
        """Unload every locally resident model and verify /api/ps is empty.

        Ollama service itself remains available; only model residency is cleared. This is
        the correct production cleanup for the user's requirement that no model stay in
        RAM after qualification.
        """
        attempts: list[dict[str, Any]] = []
        for attempt in range(1, max(1, retries) + 1):
            unload = self.unload_all()
            if settle_s > 0:
                time.sleep(settle_s)
            ps = self.ps()
            models = []
            if isinstance(ps, dict):
                for item in ps.get("models", []) or []:
                    name = item.get("name") or item.get("model")
                    if name and "cloud" not in str(name).lower():
                        models.append(str(name))
            row = {"attempt": attempt, "unload": unload, "ps": ps, "remaining_models": models}
            attempts.append(row)
            if not models and not (isinstance(ps, dict) and ps.get("error")):
                return {"pass": True, "attempts": attempts, "remaining_models": [], "memory": memory_snapshot()}
        last_models = attempts[-1].get("remaining_models", []) if attempts else []
        return {"pass": False, "attempts": attempts, "remaining_models": last_models, "memory": memory_snapshot()}

    def wait_memory_recovery(self, max_load_percent: float = 82, timeout_s: float = 90) -> dict[str, Any]:
        started = time.monotonic()
        last = memory_snapshot()
        next_notice = started + 10
        while time.monotonic() - started < timeout_s:
            last = memory_snapshot()
            load = float(last.get("load_percent", 0) or 0)
            if load <= max_load_percent:
                return {"recovered": True, "elapsed_s": time.monotonic() - started, "memory": last}
            now = time.monotonic()
            if now >= next_notice:
                self.console.event("HEART", "MEMORY", f"waiting for RAM recovery: load={load:.0f}% target<={max_load_percent:.0f}% elapsed={now-started:.0f}s")
                next_notice = now + 10
            remaining = timeout_s - (time.monotonic() - started)
            if remaining <= 0:
                break
            time.sleep(min(2.0, max(0.01, remaining)))
        return {"recovered": False, "elapsed_s": time.monotonic() - started, "memory": last}

    def wait_memory_stable(
        self,
        *,
        max_load_percent: float = 75,
        min_available_bytes: int = int(3.5 * 1024**3),
        stable_samples: int = 3,
        sample_interval_s: float = 2.0,
        timeout_s: float = 120,
    ) -> dict[str, Any]:
        """Require a genuinely clean, stable host baseline before loading a candidate.

        R1.2 accepted 83% RAM merely because it was below an 84% one-shot threshold.
        R1.3 requires multiple consecutive samples under both a load ceiling and a
        physical-free-memory floor. This protects fairness without blaming the model for
        delayed Windows/Ollama memory release.
        """
        started=time.monotonic(); consecutive=0; samples=[]; next_notice=started+10
        last={}
        while time.monotonic()-started < timeout_s:
            last=memory_snapshot(); samples.append(last)
            load=float(last.get("load_percent",100) or 100)
            avail=int(last.get("avail_phys",0) or 0)
            ok=(load <= max_load_percent and avail >= min_available_bytes)
            consecutive = consecutive + 1 if ok else 0
            if consecutive >= max(1,int(stable_samples)):
                return {
                    "recovered": True, "stable": True, "elapsed_s": time.monotonic()-started,
                    "required_consecutive_samples": stable_samples, "samples": samples[-max(6,stable_samples):],
                    "memory": last, "max_load_percent": max_load_percent,
                    "min_available_bytes": min_available_bytes,
                }
            now=time.monotonic()
            if now >= next_notice:
                self.console.event("HEART","MEMORY",f"stabilizing RAM load={load:.0f}% avail={avail/1024**3:.1f}GiB consecutive={consecutive}/{stable_samples}")
                next_notice=now+10
            time.sleep(max(0.05,float(sample_interval_s)))
        return {
            "recovered": False, "stable": False, "elapsed_s": time.monotonic()-started,
            "required_consecutive_samples": stable_samples, "samples": samples[-max(6,stable_samples):],
            "memory": last, "max_load_percent": max_load_percent,
            "min_available_bytes": min_available_bytes,
        }

    def seed_prompt_speed(self, model: str, values: list[float]) -> None:
        good=[float(x) for x in values if x is not None and float(x)>0]
        if good:
            self.prompt_speed_history.setdefault(model,[]).extend(good[-20:])

    def _prompt_speed_estimate(self, model: str, profile: dict[str, Any]) -> float:
        vals=self.prompt_speed_history.get(model) or []
        if vals:
            # Lower-biased median protects slow prefill without making the hard breaker meaningless.
            med=float(statistics.median(vals[-10:]))
            return max(0.5, med * float(profile.get("prefill_speed_safety_factor",0.65)))
        return float(profile.get("prefill_fallback_tok_s",5.0))

    @staticmethod
    def _estimate_prompt_tokens(messages: list[dict[str,Any]], tools: list[dict[str,Any]]|None, fmt: Any) -> int:
        chars=0
        for m in messages:
            chars += len(str(m.get("content") or ""))
            # Images are not text-tokenized here; reserve a conservative fixed allowance.
            if m.get("images"):
                chars += 2048
        if tools:
            chars += len(json.dumps(tools,ensure_ascii=False))
        if fmt is not None:
            chars += len(json.dumps(fmt,ensure_ascii=False))
        # Conservative approximation for English/code/JSON plus template overhead.
        return max(16, int(chars/3.5)+64)

    def _prefill_budget_seconds(self, model: str, estimated_tokens: int, profile: dict[str,Any], hard_timeout: float) -> float:
        speed=self._prompt_speed_estimate(model,profile)
        projected=estimated_tokens/max(speed,0.5)
        margin=float(profile.get("prefill_margin_seconds",20.0))
        multiplier=float(profile.get("prefill_budget_multiplier",1.65))
        minimum=float(profile.get("first_event_min_seconds",profile.get("stall_seconds",60)))
        maximum=max(minimum,float(profile.get("first_event_max_seconds",hard_timeout*0.80)))
        return min(maximum,max(minimum,projected*multiplier+margin))

    def pull_streaming(self, model: str, log_path: Path) -> dict[str, Any]:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        self.console.event("PULL", "MODEL", f"{model}  streaming download output below")
        started = time.monotonic()
        with log_path.open("wb") as log:
            p = subprocess.Popen(
                ["ollama", "pull", model],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                bufsize=0,
            )
            assert p.stdout is not None
            while True:
                chunk = p.stdout.read(512)
                if not chunk:
                    if p.poll() is not None:
                        break
                    time.sleep(0.05)
                    continue
                log.write(chunk)
                log.flush()
                try:
                    sys.stdout.buffer.write(chunk)
                    sys.stdout.buffer.flush()
                except Exception:
                    sys.stdout.write(chunk.decode("utf-8", errors="replace"))
                    sys.stdout.flush()
            rc = p.wait()
        elapsed = time.monotonic() - started
        self.console.event("PULL", "MODEL", f"{model}  rc={rc} elapsed={elapsed:.1f}s")
        return {"model": model, "returncode": rc, "elapsed_s": elapsed, "log_path": str(log_path)}

    def supervised_chat(
        self,
        *,
        model: str,
        model_capabilities: list[str],
        messages: list[dict[str, Any]],
        profile_name: str,
        profile: dict[str, Any],
        evidence_dir: Path,
        task_name: str,
        tools: list[dict[str, Any]] | None = None,
        fmt: dict[str, Any] | str | None = None,
        images_in_messages: bool = False,
        allow_recovery: bool = True,
    ) -> dict[str, Any]:
        """Run a streamed local inference with supervised, cause-specific recovery.

        R1.2 deliberately preserves hard timeouts as circuit breakers, but a slow or
        memory-hostile attempt is diagnosed before the breaker.  Recovery must make a
        material change (context/output/format/residency) rather than blindly repeat the
        same request.
        """
        evidence_dir.mkdir(parents=True, exist_ok=True)
        overall_started = time.monotonic()
        attempts: list[dict[str, Any]] = []
        current = dict(profile)
        current_fmt = fmt
        max_attempts = 1 + int(profile.get("max_recoveries", 1) if allow_recovery else 0)
        explicit_overall_budget = profile.get("overall_call_budget_seconds")
        overall_budget = (
            float(explicit_overall_budget) if explicit_overall_budget is not None
            else float(profile.get("hard_timeout_seconds", 300)) * max_attempts
        )

        for attempt_num in range(1, max_attempts + 1):
            remaining_total = overall_budget - (time.monotonic() - overall_started)
            if remaining_total <= 0.02:
                break
            attempt_dir = evidence_dir / f"attempt_{attempt_num:02d}"
            attempt_dir.mkdir(parents=True, exist_ok=True)

            if attempt_num > 1:
                prior_reason = str(attempts[-1].get("interrupt_reason") or "prior failure")
                previous = dict(current)
                current = self._recovery_profile(current, profile, prior_reason)
                if bool(profile.get("recovery_disable_format", False)) and prior_reason in {
                    "STALL", "EXCESSIVE_LATENCY_NO_USEFUL_OUTPUT", "SLOW_PROGRESS"
                }:
                    current_fmt = None
                material = (
                    current.get("num_ctx") != previous.get("num_ctx")
                    or current.get("num_predict") != previous.get("num_predict")
                    or current.get("think") != previous.get("think")
                    or current_fmt != fmt
                    or prior_reason in {"MEMORY_PRESSURE", "HTTP_ERROR", "TRANSPORT_ERROR", "HARD_TIMEOUT"}
                )
                if not material:
                    self.console.diagnostic(model, task_name, prior_reason, "no safe material recovery exists; stop instead of blind retry")
                    break
                self.console.diagnostic(
                    model, task_name, prior_reason,
                    f"optimized retry ctx={current.get('num_ctx')} think={current.get('think')} "
                    f"num_predict={current.get('num_predict')} format={'off' if current_fmt is None else 'on'}"
                )
                remaining_total = overall_budget - (time.monotonic() - overall_started)
                if remaining_total <= 0.05:
                    break
                step_timeout = max(0.05, min(30.0, remaining_total * 0.15))
                try:
                    self.unload_model(model, timeout_s=step_timeout)
                except Exception:
                    pass
                remaining_total = overall_budget - (time.monotonic() - overall_started)
                # Recovery must establish a genuinely stable host baseline, not accept a
                # single lucky low-load sample.  R1.2/R1.3 audit showed one-shot 83-84%
                # gates can immediately reload into delayed Windows/Ollama memory release.
                recovery_timeout=max(0.05, min(45.0, remaining_total * 0.25))
                recovery_stable_samples=max(2, int(current.get("recovery_memory_stable_samples", 2)))
                recovery_sample_interval=min(1.0, max(0.1, recovery_timeout/(recovery_stable_samples+1)))
                mem_gate = self.wait_memory_stable(
                    max_load_percent=min(float(current.get("recovery_memory_gate_percent", 75)), 75.0),
                    min_available_bytes=max(
                        int(current.get("recovery_memory_min_available_bytes", int(3.0 * 1024**3))),
                        int(3.0 * 1024**3),
                    ),
                    stable_samples=recovery_stable_samples,
                    sample_interval_s=recovery_sample_interval,
                    timeout_s=recovery_timeout,
                )
                atomic_write_json(attempt_dir / "MEMORY_RECOVERY.json", mem_gate)
                remaining_total = overall_budget - (time.monotonic() - overall_started)
                try:
                    load_result, load_elapsed = self.load_model(
                        model, keep_alive=-1, timeout_s=max(0.05, min(120.0, remaining_total * 0.35))
                    )
                    atomic_write_json(attempt_dir / "RELOAD.json", {"elapsed_s": load_elapsed, "response": load_result})
                except Exception as exc:
                    atomic_write_json(attempt_dir / "RELOAD.json", {"error": f"{type(exc).__name__}: {exc}"})
                remaining_total = overall_budget - (time.monotonic() - overall_started)
                if remaining_total <= 0.05:
                    break
                current["hard_timeout_seconds"] = min(float(current.get("hard_timeout_seconds", remaining_total)), remaining_total)
                current["soft_limit_seconds"] = min(
                    float(current.get("soft_limit_seconds", remaining_total * 0.65)),
                    max(0.02, remaining_total * 0.65),
                )

            result = self._stream_attempt(
                model=model,
                model_capabilities=model_capabilities,
                messages=messages,
                profile_name=profile_name,
                profile=current,
                evidence_dir=attempt_dir,
                task_name=task_name,
                tools=tools,
                fmt=current_fmt,
            )
            result["request_format_enabled"] = current_fmt is not None
            attempts.append(result)
            if result.get("transport_status") == "COMPLETED":
                return {
                    "transport_status": "RECOVERED" if attempt_num > 1 else "COMPLETED",
                    "attempt_count": attempt_num,
                    "attempts": attempts,
                    "final": result,
                    "profile_name": profile_name,
                    "overall_call_budget_seconds": overall_budget,
                    "total_wall_s": round(time.monotonic() - overall_started, 3),
                }
            if result.get("worker_alive_after_abort"):
                self.console.failure("RECOVERY", f"{model}::{task_name} stream worker did not terminate; refusing concurrent retry")
                break
            if result.get("interrupt_reason") not in {
                "STALL", "MEMORY_PRESSURE", "EXCESSIVE_LATENCY_NO_USEFUL_OUTPUT",
                "SLOW_PROGRESS", "HARD_TIMEOUT", "HTTP_ERROR", "TRANSPORT_ERROR",
            }:
                break

        return {
            "transport_status": "INFRA_FAILURE",
            "attempt_count": len(attempts),
            "attempts": attempts,
            "final": attempts[-1] if attempts else {},
            "profile_name": profile_name,
            "overall_call_budget_seconds": overall_budget,
            "total_wall_s": round(time.monotonic() - overall_started, 3),
        }

    @staticmethod
    def _recovery_profile(current: dict[str, Any], original: dict[str, Any], reason: str) -> dict[str, Any]:
        p = dict(current)
        # Do not erase capability globally. This is only transport recovery; deliberate
        # deep-thinking escalation is handled at task level after a completed weak answer.
        if reason == "MEMORY_PRESSURE":
            p["num_ctx"] = min(
                max(768, int(int(p.get("num_ctx", 4096)) * 0.60)),
                int(original.get("recovery_num_ctx", 2048)),
            )
            p["num_predict"] = min(int(p.get("num_predict", 512)), int(original.get("recovery_num_predict", 256)))
        elif reason in {"STALL", "EXCESSIVE_LATENCY_NO_USEFUL_OUTPUT", "SLOW_PROGRESS"}:
            p["num_ctx"] = min(int(p.get("num_ctx", 4096)), int(original.get("recovery_num_ctx", 2048)))
            p["num_predict"] = min(int(p.get("num_predict", 512)), int(original.get("recovery_num_predict", 256)))
            # Capability preservation: a deliberate deep-thinking path stays thinking.
            # Runtime recovery may trim context/output, but it must not silently amputate
            # the reasoning mode whose capability we are trying to measure.
        else:
            # HTTP/transport/hard-timeout recovery primarily refreshes residency; keep
            # capability settings unless explicit recovery values are smaller.
            p["num_ctx"] = min(int(p.get("num_ctx", 4096)), int(original.get("recovery_num_ctx", p.get("num_ctx", 4096))))
            p["num_predict"] = min(int(p.get("num_predict", 512)), int(original.get("recovery_num_predict", p.get("num_predict", 512))))
        p["expected_seconds"] = float(original.get("recovery_expected_seconds", original.get("expected_seconds", 90)))
        p["soft_limit_seconds"] = float(original.get("recovery_soft_limit_seconds", original.get("soft_limit_seconds", 180)))
        p["hard_timeout_seconds"] = float(original.get("recovery_hard_timeout_seconds", original.get("hard_timeout_seconds", 420)))
        return p

    def _stream_attempt(
        self,
        *,
        model: str,
        model_capabilities: list[str],
        messages: list[dict[str, Any]],
        profile_name: str,
        profile: dict[str, Any],
        evidence_dir: Path,
        task_name: str,
        tools: list[dict[str, Any]] | None,
        fmt: dict[str, Any] | str | None,
    ) -> dict[str, Any]:
        raw_path = evidence_dir / "RESPONSE_STREAM.jsonl"
        supervisor_path = evidence_dir / "SUPERVISOR_EVENTS.jsonl"
        resources_path = evidence_dir / "RESOURCE_TIMESERIES.jsonl"
        payload: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "stream": True,
            "keep_alive": -1,
            "options": {
                "temperature": float(profile.get("temperature", 0)),
                "num_ctx": int(profile.get("num_ctx", 4096)),
                "num_predict": int(profile.get("num_predict", 512)),
            },
        }
        if tools:
            payload["tools"] = tools
        if fmt is not None:
            payload["format"] = fmt
        if "thinking" in set(model_capabilities) and profile.get("think") is not None:
            payload["think"] = profile.get("think")

        atomic_write_json(evidence_dir / "REQUEST.json", payload)
        append_jsonl(supervisor_path, {"utc": now_iso(), "event": "ATTEMPT_START", "profile": profile_name, "settings": profile})

        sampler = ResourceSampler(resources_path, self.package_root, ollama_ps=self.ps, interval_s=float(profile.get("resource_interval_seconds", 1)))
        sampler.start()
        worker = _StreamWorker(self.base_url, payload)
        started = time.monotonic()
        last_progress = started
        first_event_s: float | None = None
        first_content_s: float | None = None
        first_thinking_s: float | None = None
        first_tool_s: float | None = None
        content_parts: list[str] = []
        thinking_parts: list[str] = []
        native_tool_calls: list[Any] = []
        final_chunk: dict[str, Any] | None = None
        error: Any = None
        interrupt_reason: str | None = None
        warned_slow = False
        useful_output = False
        worker.start()

        heartbeat_interval = float(profile.get("heartbeat_seconds", 10))
        expected = float(profile.get("expected_seconds", 60))
        soft_limit = float(profile.get("soft_limit_seconds", max(120, expected * 2)))
        hard_timeout = float(profile.get("hard_timeout_seconds", max(300, expected * 5)))
        stall_seconds = float(profile.get("stall_seconds", 90))
        memory_abort_percent = float(profile.get("memory_abort_percent", 98))
        memory_abort_min_available_bytes = int(profile.get("memory_abort_min_available_bytes", 0) or 0)
        abort_on_soft_without_useful = bool(profile.get("abort_on_soft_without_useful", True))
        estimated_prompt_tokens = self._estimate_prompt_tokens(messages, tools, fmt)
        first_event_budget = self._prefill_budget_seconds(model, estimated_prompt_tokens, profile, hard_timeout)
        append_jsonl(supervisor_path, {
            "utc": now_iso(), "event": "PREFILL_BUDGET", "estimated_prompt_tokens": estimated_prompt_tokens,
            "prompt_speed_estimate_tok_s": self._prompt_speed_estimate(model, profile),
            "first_event_budget_s": first_event_budget,
        })

        next_heartbeat = started + heartbeat_interval
        try:
            while True:
                now_loop = time.monotonic()
                elapsed = now_loop - started
                # Hard safety is checked continuously, even when the model streams constantly.
                if elapsed >= hard_timeout:
                    interrupt_reason = "HARD_TIMEOUT"
                    self.console.diagnostic(model, task_name, interrupt_reason, "final safety breaker reached")
                    break

                # Supervisor heartbeat is independent of stream activity, so a busy thinking stream
                # cannot hide RAM pressure or pathological runtime.
                if now_loop >= next_heartbeat:
                    mem = memory_snapshot()
                    since = now_loop - last_progress
                    content_chars = sum(map(len, content_parts))
                    thinking_chars = sum(map(len, thinking_parts))
                    phase_note = "PREFILL" if first_event_s is None else ("SLOW" if elapsed > expected else "RUNNING")
                    self.console.heartbeat(
                        model=model,
                        task=task_name,
                        elapsed_s=elapsed,
                        since_progress_s=since,
                        chars=content_chars,
                        thinking_chars=thinking_chars,
                        memory=mem,
                        note=phase_note,
                    )
                    append_jsonl(supervisor_path, {
                        "utc": now_iso(), "event": "HEARTBEAT", "elapsed_s": elapsed,
                        "since_progress_s": since, "memory": mem, "useful_output": useful_output,
                        "content_chars": content_chars, "thinking_chars": thinking_chars,
                    })
                    load = float(mem.get("load_percent", 0) or 0)
                    avail = int(mem.get("avail_phys", 0) or 0)
                    if load >= memory_abort_percent or (memory_abort_min_available_bytes and avail and avail <= memory_abort_min_available_bytes):
                        interrupt_reason = "MEMORY_PRESSURE"
                        self.console.diagnostic(
                            model, task_name, interrupt_reason,
                            f"cancel before paging spiral; load={load:.1f}% avail={avail}B, then reduce context / refresh residency"
                        )
                        break
                    # Before the first streamed event, Ollama may still be doing prompt
                    # evaluation/prefill. R1.2 treated that silence as a generation stall.
                    if first_event_s is None:
                        if elapsed >= first_event_budget:
                            interrupt_reason = "PREFILL_BUDGET_EXCEEDED"
                            self.console.diagnostic(model, task_name, interrupt_reason,
                                f"no first event after prefill-aware budget {first_event_budget:.1f}s; classify performance rather than blindly retry")
                            break
                    else:
                        if since >= stall_seconds:
                            interrupt_reason = "STALL"
                            self.console.diagnostic(model, task_name, interrupt_reason, "post-first-event stream stopped progressing; recover")
                            break
                        if elapsed >= soft_limit and abort_on_soft_without_useful and not useful_output:
                            interrupt_reason = "EXCESSIVE_LATENCY_NO_USEFUL_OUTPUT"
                            self.console.diagnostic(model, task_name, interrupt_reason, "cancel before hard timeout and retry optimized")
                            break
                        if (elapsed >= soft_limit and bool(profile.get("recover_on_soft_limit", False))
                                and not native_tool_calls and content_chars < int(profile.get("soft_min_content_chars", 24))):
                            interrupt_reason = "SLOW_PROGRESS"
                            self.console.diagnostic(model, task_name, interrupt_reason, "useful post-prefill progress is below the production envelope; retry optimized")
                            break
                    if elapsed > expected and not warned_slow:
                        warned_slow = True
                        append_jsonl(supervisor_path, {
                            "utc": now_iso(), "event": "EXPECTED_ENVELOPE_EXCEEDED", "elapsed_s": elapsed,
                            "memory": mem, "ollama_ps": self.ps()
                        })
                    next_heartbeat = now_loop + heartbeat_interval

                wait_s = max(0.05, min(0.5, next_heartbeat - time.monotonic()))
                try:
                    kind, data = worker.events.get(timeout=wait_s)
                except queue.Empty:
                    continue

                if kind == "chunk":
                    obj = data["obj"]
                    append_jsonl(raw_path, obj)
                    now = time.monotonic()
                    if first_event_s is None:
                        first_event_s = now - started
                    msg = obj.get("message") or {}
                    content = msg.get("content") or ""
                    thinking = msg.get("thinking") or ""
                    tcalls = msg.get("tool_calls") or []
                    if content:
                        content_parts.append(str(content)); last_progress = now; useful_output = True
                        if first_content_s is None:
                            first_content_s = now - started
                    if thinking:
                        thinking_parts.append(str(thinking)); last_progress = now
                        if first_thinking_s is None:
                            first_thinking_s = now - started
                    if tcalls:
                        native_tool_calls.extend(tcalls); last_progress = now; useful_output = True
                        if first_tool_s is None:
                            first_tool_s = now - started
                        for call in tcalls:
                            fn = (call or {}).get("function") or {}
                            self.console.tool(model, str(fn.get("name")), fn.get("arguments") or {})
                    if obj.get("done") is True:
                        final_chunk = obj
                        break
                    continue
                if kind == "http_error":
                    error = data
                    interrupt_reason = "HTTP_ERROR"
                    break
                if kind == "decode_error":
                    append_jsonl(supervisor_path, {"utc": now_iso(), "event": "DECODE_ERROR", **data})
                    continue
                if kind == "error":
                    error = data
                    interrupt_reason = "TRANSPORT_ERROR"
                    break
                if kind == "eof":
                    if final_chunk is None:
                        interrupt_reason = "STREAM_EOF_WITHOUT_DONE"
                    break
        finally:
            if interrupt_reason:
                worker.abort()
            worker.join(timeout=3)
            resource_summary = sampler.stop()

        elapsed = time.monotonic() - started
        message = {
            "role": "assistant",
            "content": "".join(content_parts),
            "thinking": "".join(thinking_parts),
            "tool_calls": native_tool_calls,
        }
        timings = {
            "wall_s": round(elapsed, 3),
            "estimated_prompt_tokens": estimated_prompt_tokens,
            "first_event_budget_s": round(first_event_budget,3),
            "first_event_s": first_event_s,
            "first_content_s": first_content_s,
            "first_thinking_s": first_thinking_s,
            "first_tool_s": first_tool_s,
        }
        if final_chunk:
            for key in ["total_duration", "load_duration", "prompt_eval_count", "prompt_eval_duration", "eval_count", "eval_duration", "done_reason"]:
                if key in final_chunk:
                    timings[key] = final_chunk[key]
            if final_chunk.get("eval_count") and final_chunk.get("eval_duration"):
                timings["generation_tok_s"] = round(final_chunk["eval_count"] / (final_chunk["eval_duration"] / 1e9), 3)
            if final_chunk.get("prompt_eval_count") and final_chunk.get("prompt_eval_duration"):
                timings["prompt_tok_s"] = round(final_chunk["prompt_eval_count"] / (final_chunk["prompt_eval_duration"] / 1e9), 3)
                self.seed_prompt_speed(model,[timings["prompt_tok_s"]])

        status = "COMPLETED" if final_chunk is not None and not interrupt_reason else "INTERRUPTED"
        worker_alive_after_abort = bool(worker.thread and worker.thread.is_alive())
        result = {
            "transport_status": status,
            "interrupt_reason": interrupt_reason,
            "worker_alive_after_abort": worker_alive_after_abort,
            "error": error,
            "message": message,
            "final_chunk": final_chunk,
            "timings": timings,
            "resource_summary": resource_summary,
            "profile": profile,
            "profile_name": profile_name,
        }
        atomic_write_json(evidence_dir / "FINAL_RESPONSE.json", result)
        append_jsonl(supervisor_path, {"utc": now_iso(), "event": "ATTEMPT_END", "status": status, "interrupt_reason": interrupt_reason, "timings": timings})
        return result
