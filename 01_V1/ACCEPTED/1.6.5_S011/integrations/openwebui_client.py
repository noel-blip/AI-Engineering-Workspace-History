import json
import time
from typing import Any, Dict, List, Optional

import requests


class StructuredRequestTimeout(RuntimeError):
    """A bounded Ollama structured-output request exceeded a deadline."""

    def __init__(
        self,
        model: str,
        timeout_seconds: int,
        *,
        timeout_kind: str = "hard",
    ):
        self.model = model
        self.timeout_seconds = timeout_seconds
        self.timeout_kind = timeout_kind
        label = "idle" if timeout_kind == "idle" else "hard"
        super().__init__(
            f"Ollama structured request for {model} exceeded its {label} "
            f"timeout after {timeout_seconds} seconds."
        )


class OpenWebUIClient:
    """Authenticated Open WebUI client used by every workspace engine."""

    def __init__(
        self,
        base_url: str,
        email: str,
        password: str,
        model: Optional[str] = None,
        connect_timeout: int = 30,
        read_timeout: int = 900,
        ollama_url: str = "http://localhost:11434",
    ):
        self.base_url = base_url.rstrip("/")
        self.email = email
        self.password = password
        self.default_model = model
        self.used_models: set[str] = set()
        self.connect_timeout = connect_timeout
        self.read_timeout = read_timeout
        self.ollama_url = ollama_url.rstrip("/")
        self.headers: Optional[Dict[str, str]] = None
        self.last_structured_response_metadata: Dict[str, Any] = {}

    def authenticate(self) -> None:
        print("\nSigning in to Open WebUI...")

        response = requests.post(
            f"{self.base_url}/api/v1/auths/signin",
            json={
                "email": self.email,
                "password": self.password,
            },
            timeout=self.connect_timeout,
        )

        print(f"HTTP Status Code : {response.status_code}")

        if not response.ok:
            raise RuntimeError("Authentication failed.\n" + response.text)

        token = response.json().get("token")
        if not token:
            raise RuntimeError("Login succeeded but no token was returned.")

        self.headers = {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        }

        print("✅ Authentication successful!")

    def stream_chat(
        self,
        messages: List[Dict[str, str]],
        *,
        print_output: bool = True,
        max_tokens: Optional[int] = None,
        temperature: float = 0,
        reasoning_effort: Optional[str] = None,
        response_format: Optional[Dict[str, Any]] = None,
        model: Optional[str] = None,
    ) -> str:
        if self.headers is None:
            raise RuntimeError("Open WebUI client is not authenticated.")

        selected_model = model or self.default_model
        if not selected_model:
            raise ValueError("No model was selected for stream_chat().")
        self.used_models.add(selected_model)

        payload: Dict[str, Any] = {
            "model": selected_model,
            "messages": messages,
            "stream": True,
            "temperature": temperature,
        }

        if max_tokens is not None:
            payload["max_tokens"] = max_tokens

        if reasoning_effort is not None:
            payload["reasoning_effort"] = reasoning_effort

        if response_format is not None:
            payload["response_format"] = response_format

        response = requests.post(
            f"{self.base_url}/api/v1/chat/completions",
            headers=self.headers,
            json=payload,
            stream=True,
            timeout=(self.connect_timeout, self.read_timeout),
        )

        if not response.ok:
            raise RuntimeError("Chat request failed.\n" + response.text)

        assistant_response = ""
        reasoning_seen = False

        for line in response.iter_lines():
            if not line:
                continue

            decoded = line.decode("utf-8")

            if decoded.strip() == "data: [DONE]":
                break

            if not decoded.startswith("data: "):
                continue

            try:
                chunk = json.loads(decoded[6:])
            except json.JSONDecodeError:
                continue

            choices = chunk.get("choices", [])
            if not choices:
                continue

            delta = choices[0].get("delta", {})

            reasoning = (
                delta.get("thinking")
                or delta.get("reasoning_content")
                or delta.get("reasoning")
            )
            if reasoning:
                reasoning_seen = True

            content = delta.get("content")
            if not content:
                continue

            if print_output:
                print(content, end="", flush=True)

            assistant_response += content

        if print_output:
            print()

        if not assistant_response.strip():
            if reasoning_seen:
                raise RuntimeError(
                    "The model produced reasoning but no final answer. "
                    "Use reasoning_effort='none' for structured-output requests "
                    "or increase the output budget."
                )
            raise RuntimeError("The model returned an empty response.")

        return assistant_response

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
        """Request strict structured output directly from Ollama.

        The request uses Ollama streaming even though callers receive one
        completed string. Streaming exposes first-token latency, token progress,
        and an idle deadline independently from the bounded hard deadline.
        """

        selected_model = model or self.default_model
        if not selected_model:
            raise ValueError("No model was selected for structured_chat().")
        self.used_models.add(selected_model)

        ollama_format: Any = "json"
        if response_format not in (None, {"type": "json_object"}):
            ollama_format = response_format

        options: Dict[str, Any] = {"temperature": temperature}
        if max_tokens is not None:
            options["num_predict"] = max_tokens
        if context_window is not None:
            if context_window < 1024:
                raise ValueError(
                    "context_window must be at least 1024 tokens."
                )
            options["num_ctx"] = context_window

        payload: Dict[str, Any] = {
            "model": selected_model,
            "messages": messages,
            "stream": True,
            "think": False,
            "format": ollama_format,
            "options": options,
        }

        if keep_alive is not None:
            payload["keep_alive"] = keep_alive

        hard_timeout = int(read_timeout or self.read_timeout)
        effective_idle_timeout = int(
            idle_timeout
            or min(max(180, hard_timeout // 3), 600)
        )
        print(
            "\nRequesting strict JSON from Ollama "
            "(native API, thinking disabled, progress streaming enabled)..."
        )
        print(
            f"{progress_label}: hard timeout={hard_timeout}s, "
            f"idle timeout={effective_idle_timeout}s"
        )

        started = time.monotonic()
        first_token_at: Optional[float] = None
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
            self.last_structured_response_metadata = {
                "model": selected_model,
                "timed_out": True,
                "timeout_kind": "idle",
                "timeout_seconds": effective_idle_timeout,
                "hard_timeout_seconds": hard_timeout,
                "idle_timeout_seconds": effective_idle_timeout,
                "requested_num_ctx": context_window,
                "requested_num_predict": max_tokens,
                "elapsed_seconds": time.monotonic() - started,
            }
            raise StructuredRequestTimeout(
                selected_model,
                effective_idle_timeout,
                timeout_kind="idle",
            ) from error
        except requests.RequestException as error:
            raise RuntimeError(
                f"Ollama structured request failed: {error}"
            ) from error

        if not response.ok:
            detail = response.text.strip()
            raise RuntimeError(
                "Ollama structured request failed: "
                f"HTTP {response.status_code}."
                + (f"\n{detail}" if detail else "")
            )

        try:
            for raw_line in response.iter_lines():
                now = time.monotonic()
                elapsed = now - started
                if elapsed > hard_timeout:
                    self.last_structured_response_metadata = {
                        "model": selected_model,
                        "timed_out": True,
                        "timeout_kind": "hard",
                        "timeout_seconds": hard_timeout,
                        "hard_timeout_seconds": hard_timeout,
                        "idle_timeout_seconds": effective_idle_timeout,
                        "requested_num_ctx": context_window,
                        "requested_num_predict": max_tokens,
                        "elapsed_seconds": elapsed,
                        "first_token_latency_seconds": (
                            None
                            if first_token_at is None
                            else first_token_at - started
                        ),
                        "response_characters": sum(
                            len(part) for part in content_parts
                        ),
                        "chunks_seen": chunks_seen,
                    }
                    response.close()
                    raise StructuredRequestTimeout(
                        selected_model,
                        hard_timeout,
                        timeout_kind="hard",
                    )

                if not raw_line:
                    continue

                try:
                    data = json.loads(raw_line.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError):
                    continue

                chunks_seen += 1
                final_data = data
                message = data.get("message")
                if isinstance(message, dict):
                    fragment = str(message.get("content") or "")
                    if fragment:
                        if first_token_at is None:
                            first_token_at = now
                            print(
                                f"{progress_label}: first output after "
                                f"{first_token_at - started:.1f}s"
                            )
                        content_parts.append(fragment)
                        last_progress_at = now

                current_chars = sum(len(part) for part in content_parts)
                if current_chars - last_reported_chars >= 1000:
                    print(
                        f"{progress_label}: {current_chars:,} response "
                        f"characters received"
                    )
                    last_reported_chars = current_chars

                if bool(data.get("done", False)):
                    break
        except requests.Timeout as error:
            elapsed = time.monotonic() - started
            self.last_structured_response_metadata = {
                "model": selected_model,
                "timed_out": True,
                "timeout_kind": "idle",
                "timeout_seconds": effective_idle_timeout,
                "hard_timeout_seconds": hard_timeout,
                "idle_timeout_seconds": effective_idle_timeout,
                "requested_num_ctx": context_window,
                "requested_num_predict": max_tokens,
                "elapsed_seconds": elapsed,
                "first_token_latency_seconds": (
                    None
                    if first_token_at is None
                    else first_token_at - started
                ),
                "seconds_since_progress": elapsed - (
                    last_progress_at - started
                ),
                "response_characters": sum(
                    len(part) for part in content_parts
                ),
                "chunks_seen": chunks_seen,
            }
            raise StructuredRequestTimeout(
                selected_model,
                effective_idle_timeout,
                timeout_kind="idle",
            ) from error
        except requests.RequestException as error:
            if "timed out" in str(error).lower():
                elapsed = time.monotonic() - started
                self.last_structured_response_metadata = {
                    "model": selected_model,
                    "timed_out": True,
                    "timeout_kind": "idle",
                    "timeout_seconds": effective_idle_timeout,
                    "hard_timeout_seconds": hard_timeout,
                    "idle_timeout_seconds": effective_idle_timeout,
                    "requested_num_ctx": context_window,
                    "requested_num_predict": max_tokens,
                    "elapsed_seconds": elapsed,
                    "first_token_latency_seconds": (
                        None
                        if first_token_at is None
                        else first_token_at - started
                    ),
                    "response_characters": sum(
                        len(part) for part in content_parts
                    ),
                    "chunks_seen": chunks_seen,
                }
                raise StructuredRequestTimeout(
                    selected_model,
                    effective_idle_timeout,
                    timeout_kind="idle",
                ) from error
            raise RuntimeError(
                f"Ollama structured stream failed: {error}"
            ) from error

        content = "".join(content_parts)
        elapsed = time.monotonic() - started
        prompt_eval_count = final_data.get("prompt_eval_count")
        eval_count = final_data.get("eval_count")
        prompt_eval_duration = final_data.get("prompt_eval_duration")
        eval_duration = final_data.get("eval_duration")

        prompt_tps = None
        if (
            isinstance(prompt_eval_count, (int, float))
            and isinstance(prompt_eval_duration, (int, float))
            and prompt_eval_duration > 0
        ):
            prompt_tps = float(prompt_eval_count) / (
                float(prompt_eval_duration) / 1_000_000_000
            )

        output_tps = None
        if (
            isinstance(eval_count, (int, float))
            and isinstance(eval_duration, (int, float))
            and eval_duration > 0
        ):
            output_tps = float(eval_count) / (
                float(eval_duration) / 1_000_000_000
            )

        self.last_structured_response_metadata = {
            "model": str(final_data.get("model") or selected_model),
            "done": bool(final_data.get("done", False)),
            "done_reason": str(final_data.get("done_reason") or ""),
            "prompt_eval_count": prompt_eval_count,
            "eval_count": eval_count,
            "prompt_eval_duration": prompt_eval_duration,
            "eval_duration": eval_duration,
            "prompt_tokens_per_second": prompt_tps,
            "output_tokens_per_second": output_tps,
            "total_duration": final_data.get("total_duration"),
            "load_duration": final_data.get("load_duration"),
            "requested_num_ctx": context_window,
            "requested_num_predict": max_tokens,
            "hard_timeout_seconds": hard_timeout,
            "idle_timeout_seconds": effective_idle_timeout,
            "elapsed_seconds": elapsed,
            "first_token_latency_seconds": (
                None
                if first_token_at is None
                else first_token_at - started
            ),
            "response_characters": len(content),
            "chunks_seen": chunks_seen,
        }

        if not content.strip():
            message = final_data.get("message")
            reasoning = None
            if isinstance(message, dict):
                reasoning = (
                    message.get("thinking")
                    or message.get("reasoning_content")
                    or message.get("reasoning")
                )
            if reasoning:
                raise RuntimeError(
                    "Ollama produced reasoning but no final structured answer "
                    "even though thinking was disabled."
                )
            raise RuntimeError(
                "Ollama returned an empty structured response."
            )

        print(f"✅ Structured response received in {elapsed:.1f}s.")
        return content

    def unload_model(self, model: Optional[str] = None) -> bool:
        """Release one model through Ollama's local HTTP API."""

        selected_model = model or self.default_model
        if not selected_model:
            return True

        print(f"\nUnloading Ollama model: {selected_model}...")

        try:
            response = requests.post(
                f"{self.ollama_url}/api/generate",
                json={
                    "model": selected_model,
                    "prompt": "",
                    "stream": False,
                    "keep_alive": 0,
                },
                timeout=(3, 15),
            )
        except requests.Timeout:
            print("⚠ Ollama unload request timed out; cleanup will not block exit.")
            return False
        except requests.RequestException as error:
            print(f"⚠ Ollama unload request failed: {error}")
            return False

        if response.ok:
            self.used_models.discard(selected_model)
            print("✅ Ollama model unloaded.")
            return True

        print(
            "⚠ Ollama rejected the unload request: "
            f"HTTP {response.status_code}."
        )
        detail = response.text.strip()
        if detail:
            print(detail)
        return False

    def unload_all_models(self) -> bool:
        """Unload every model used during this workspace session."""

        models = list(self.used_models)
        if not models and self.default_model:
            models = [self.default_model]

        success = True
        for model in models:
            success = self.unload_model(model) and success
        return success
