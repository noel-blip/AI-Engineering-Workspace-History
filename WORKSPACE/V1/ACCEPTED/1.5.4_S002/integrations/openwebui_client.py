import json
import time
from typing import Any, Dict, List, Optional

import requests


class StructuredRequestTimeout(RuntimeError):
    """A bounded Ollama structured-output request exceeded its deadline."""

    def __init__(self, model: str, timeout_seconds: int):
        self.model = model
        self.timeout_seconds = timeout_seconds
        super().__init__(
            f"Ollama structured request for {model} timed out after "
            f"{timeout_seconds} seconds."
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
    ) -> str:
        """Request strict structured output directly from Ollama.

        Open WebUI remains the transport for normal streamed collaboration.
        Structured JSON bypasses Open WebUI so Ollama receives its native
        ``think: false`` and ``format`` controls without translation loss.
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
            "stream": False,
            "think": False,
            "format": ollama_format,
            "options": options,
        }

        if keep_alive is not None:
            payload["keep_alive"] = keep_alive

        effective_read_timeout = int(read_timeout or self.read_timeout)
        print(
            "\nRequesting strict JSON from Ollama "
            "(native API, thinking disabled)..."
        )
        started = time.monotonic()

        try:
            response = requests.post(
                f"{self.ollama_url}/api/chat",
                json=payload,
                timeout=(self.connect_timeout, effective_read_timeout),
            )
        except requests.Timeout as error:
            self.last_structured_response_metadata = {
                "model": selected_model,
                "timed_out": True,
                "timeout_seconds": effective_read_timeout,
                "requested_num_ctx": context_window,
                "requested_num_predict": max_tokens,
            }
            raise StructuredRequestTimeout(
                selected_model,
                effective_read_timeout,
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
            data = response.json()
        except ValueError as error:
            raise RuntimeError(
                "Ollama returned a non-JSON API response."
            ) from error

        self.last_structured_response_metadata = {
            "model": str(data.get("model") or selected_model),
            "done": bool(data.get("done", False)),
            "done_reason": str(data.get("done_reason") or ""),
            "prompt_eval_count": data.get("prompt_eval_count"),
            "eval_count": data.get("eval_count"),
            "total_duration": data.get("total_duration"),
            "load_duration": data.get("load_duration"),
            "requested_num_ctx": context_window,
            "requested_num_predict": max_tokens,
        }

        message = data.get("message")
        if not isinstance(message, dict):
            raise RuntimeError(
                "Ollama response did not contain an assistant message."
            )

        content = str(message.get("content") or "")
        reasoning = (
            message.get("thinking")
            or message.get("reasoning_content")
            or message.get("reasoning")
        )

        if not content.strip():
            if reasoning:
                raise RuntimeError(
                    "Ollama produced reasoning but no final structured answer "
                    "even though thinking was disabled."
                )
            raise RuntimeError(
                "Ollama returned an empty structured response."
            )

        elapsed = time.monotonic() - started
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
