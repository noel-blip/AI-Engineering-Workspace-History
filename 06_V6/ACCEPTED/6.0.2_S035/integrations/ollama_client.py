from __future__ import annotations

import json
import time
from typing import Any, Dict, List, Optional

import requests


class StructuredRequestTimeout(RuntimeError):
    def __init__(self, model: str, timeout_seconds: int, *, timeout_kind: str) -> None:
        self.model = model
        self.timeout_seconds = timeout_seconds
        self.timeout_kind = timeout_kind
        super().__init__(
            f"Ollama structured request for {model} exceeded its {timeout_kind} "
            f"timeout after {timeout_seconds} seconds."
        )


class OllamaClient:
    """Direct local Ollama client for bounded structured-output requests.

    v6 does not depend on Open WebUI authentication or chat-session state. Every
    call is stateless, thinking is disabled, JSON schema is supplied directly,
    and callers independently validate the returned object before trusting it.
    """

    def __init__(
        self,
        *,
        ollama_url: str = "http://localhost:11434",
        connect_timeout: int = 30,
        read_timeout: int = 1200,
    ) -> None:
        self.ollama_url = ollama_url.rstrip("/")
        self.connect_timeout = int(connect_timeout)
        self.read_timeout = int(read_timeout)
        self.used_models: set[str] = set()
        self.last_structured_response_metadata: Dict[str, Any] = {}

    def health_check(self) -> List[str]:
        try:
            response = requests.get(
                f"{self.ollama_url}/api/tags",
                timeout=(self.connect_timeout, 15),
            )
            response.raise_for_status()
            payload = response.json()
        except (requests.RequestException, ValueError) as error:
            raise RuntimeError(
                f"Ollama is not reachable at {self.ollama_url}: {error}"
            ) from error
        models: List[str] = []
        for item in payload.get("models", []):
            name = str(item.get("name") or item.get("model") or "").strip()
            if name and name not in models:
                models.append(name)
        return models

    def structured_chat(
        self,
        messages: List[Dict[str, str]],
        *,
        max_tokens: Optional[int] = None,
        temperature: float = 0,
        response_format: Optional[Any] = None,
        keep_alive: Optional[Any] = None,
        model: Optional[str] = None,
        context_window: Optional[int] = None,
        read_timeout: Optional[int] = None,
        idle_timeout: Optional[int] = None,
        progress_label: str = "structured request",
    ) -> str:
        if not model:
            raise ValueError("Ollama structured_chat requires an explicit model.")
        if not messages or any(
            not isinstance(message, dict)
            or message.get("role") not in {"system", "user", "assistant"}
            or not isinstance(message.get("content"), str)
            for message in messages
        ):
            raise ValueError("messages must contain valid role/content objects.")
        self.used_models.add(model)

        ollama_format: Any = "json"
        if response_format not in (None, {"type": "json_object"}):
            ollama_format = response_format

        options: Dict[str, Any] = {"temperature": float(temperature)}
        if max_tokens is not None:
            if int(max_tokens) < 1:
                raise ValueError("max_tokens must be positive.")
            options["num_predict"] = int(max_tokens)
        if context_window is not None:
            if int(context_window) < 1024:
                raise ValueError("context_window must be at least 1024 tokens.")
            options["num_ctx"] = int(context_window)

        payload: Dict[str, Any] = {
            "model": model,
            "messages": messages,
            "stream": True,
            "think": False,
            "format": ollama_format,
            "options": options,
        }
        if keep_alive is not None:
            payload["keep_alive"] = keep_alive

        hard_timeout = int(read_timeout or self.read_timeout)
        effective_idle_timeout = int(idle_timeout or min(max(180, hard_timeout // 3), 600))
        if hard_timeout < 1 or effective_idle_timeout < 1:
            raise ValueError("Timeouts must be positive.")

        print(
            f"\n{progress_label}: model={model}, hard timeout={hard_timeout}s, "
            f"idle timeout={effective_idle_timeout}s, thinking=disabled"
        )
        started = time.monotonic()
        first_output_at: Optional[float] = None
        last_progress_at = started
        content_parts: List[str] = []
        final_data: Dict[str, Any] = {}
        chunks_seen = 0
        last_reported_chars = 0

        try:
            response = requests.post(
                f"{self.ollama_url}/api/chat",
                json=payload,
                stream=True,
                timeout=(self.connect_timeout, effective_idle_timeout),
            )
        except requests.Timeout as error:
            self._record_timeout(
                model=model,
                timeout_kind="idle",
                timeout_seconds=effective_idle_timeout,
                hard_timeout=hard_timeout,
                idle_timeout=effective_idle_timeout,
                started=started,
                first_output_at=None,
                last_progress_at=started,
                content_parts=[],
                chunks_seen=0,
                context_window=context_window,
                max_tokens=max_tokens,
            )
            raise StructuredRequestTimeout(
                model, effective_idle_timeout, timeout_kind="idle"
            ) from error
        except requests.RequestException as error:
            raise RuntimeError(f"Ollama structured request failed: {error}") from error

        if not response.ok:
            detail = response.text.strip()
            response.close()
            raise RuntimeError(
                f"Ollama structured request failed: HTTP {response.status_code}."
                + (f"\n{detail}" if detail else "")
            )

        try:
            try:
                for raw_line in response.iter_lines():
                    now = time.monotonic()
                    elapsed = now - started
                    if elapsed > hard_timeout:
                        self._record_timeout(
                            model=model,
                            timeout_kind="hard",
                            timeout_seconds=hard_timeout,
                            hard_timeout=hard_timeout,
                            idle_timeout=effective_idle_timeout,
                            started=started,
                            first_output_at=first_output_at,
                            last_progress_at=last_progress_at,
                            content_parts=content_parts,
                            chunks_seen=chunks_seen,
                            context_window=context_window,
                            max_tokens=max_tokens,
                        )
                        raise StructuredRequestTimeout(
                            model, hard_timeout, timeout_kind="hard"
                        )
                    if not raw_line:
                        continue
                    try:
                        data = json.loads(raw_line.decode("utf-8"))
                    except (UnicodeDecodeError, json.JSONDecodeError):
                        continue
                    chunks_seen += 1
                    final_data = data
                    if data.get("error"):
                        raise RuntimeError(f"Ollama model error: {data['error']}")
                    message = data.get("message")
                    if isinstance(message, dict):
                        fragment = str(message.get("content") or "")
                        if fragment:
                            if first_output_at is None:
                                first_output_at = now
                                print(
                                    f"{progress_label}: first output after "
                                    f"{first_output_at - started:.1f}s"
                                )
                            content_parts.append(fragment)
                            last_progress_at = now
                    current_chars = sum(len(part) for part in content_parts)
                    if current_chars - last_reported_chars >= 1000:
                        print(f"{progress_label}: {current_chars:,} characters received")
                        last_reported_chars = current_chars
                    if bool(data.get("done", False)):
                        break
            except requests.Timeout as error:
                self._record_timeout(
                    model=model,
                    timeout_kind="idle",
                    timeout_seconds=effective_idle_timeout,
                    hard_timeout=hard_timeout,
                    idle_timeout=effective_idle_timeout,
                    started=started,
                    first_output_at=first_output_at,
                    last_progress_at=last_progress_at,
                    content_parts=content_parts,
                    chunks_seen=chunks_seen,
                    context_window=context_window,
                    max_tokens=max_tokens,
                )
                raise StructuredRequestTimeout(
                    model, effective_idle_timeout, timeout_kind="idle"
                ) from error
        finally:
            response.close()

        content = "".join(content_parts)
        elapsed = time.monotonic() - started
        self.last_structured_response_metadata = {
            "model": str(final_data.get("model") or model),
            "done": bool(final_data.get("done", False)),
            "done_reason": str(final_data.get("done_reason") or ""),
            "prompt_eval_count": final_data.get("prompt_eval_count"),
            "eval_count": final_data.get("eval_count"),
            "requested_num_ctx": context_window,
            "requested_num_predict": max_tokens,
            "hard_timeout_seconds": hard_timeout,
            "idle_timeout_seconds": effective_idle_timeout,
            "elapsed_seconds": elapsed,
            "first_output_latency_seconds": (
                None if first_output_at is None else first_output_at - started
            ),
            "response_characters": len(content),
            "chunks_seen": chunks_seen,
        }
        if not content.strip():
            raise RuntimeError("Ollama returned an empty structured response.")
        if not bool(final_data.get("done", False)):
            raise RuntimeError(
                "Ollama stream ended without a done=true completion record; "
                "the response is not trusted."
            )
        print(f"{progress_label}: structured response completed in {elapsed:.1f}s")
        return content

    def _record_timeout(
        self,
        *,
        model: str,
        timeout_kind: str,
        timeout_seconds: int,
        hard_timeout: int,
        idle_timeout: int,
        started: float,
        first_output_at: Optional[float],
        last_progress_at: float,
        content_parts: List[str],
        chunks_seen: int,
        context_window: Optional[int],
        max_tokens: Optional[int],
    ) -> None:
        elapsed = time.monotonic() - started
        self.last_structured_response_metadata = {
            "model": model,
            "timed_out": True,
            "timeout_kind": timeout_kind,
            "timeout_seconds": timeout_seconds,
            "hard_timeout_seconds": hard_timeout,
            "idle_timeout_seconds": idle_timeout,
            "requested_num_ctx": context_window,
            "requested_num_predict": max_tokens,
            "elapsed_seconds": elapsed,
            "first_output_latency_seconds": (
                None if first_output_at is None else first_output_at - started
            ),
            "seconds_since_progress": elapsed - (last_progress_at - started),
            "response_characters": sum(len(part) for part in content_parts),
            "chunks_seen": chunks_seen,
        }

    def unload_model(self, model: str) -> bool:
        if not model:
            return True
        try:
            response = requests.post(
                f"{self.ollama_url}/api/generate",
                json={"model": model, "prompt": "", "stream": False, "keep_alive": 0},
                timeout=(3, 20),
            )
        except requests.RequestException as error:
            print(f"⚠ Ollama unload failed for {model}: {error}")
            return False
        if response.ok:
            self.used_models.discard(model)
            return True
        print(f"⚠ Ollama rejected unload for {model}: HTTP {response.status_code}")
        return False

    def unload_all_models(self) -> bool:
        success = True
        for model in list(self.used_models):
            success = self.unload_model(model) and success
        return success
