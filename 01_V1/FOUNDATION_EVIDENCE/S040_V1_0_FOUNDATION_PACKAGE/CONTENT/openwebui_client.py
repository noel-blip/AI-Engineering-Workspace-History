import json
import os
import subprocess
from typing import Any, Dict, List, Optional

import requests


class OpenWebUIClient:
    """Authenticated Open WebUI client used by every workspace engine."""

    def __init__(
        self,
        base_url: str,
        email: str,
        password: str,
        model: str,
        connect_timeout: int = 30,
        read_timeout: int = 900,
    ):
        self.base_url = base_url.rstrip("/")
        self.email = email
        self.password = password
        self.model = model
        self.connect_timeout = connect_timeout
        self.read_timeout = read_timeout
        self.headers: Optional[Dict[str, str]] = None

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
    ) -> str:
        if self.headers is None:
            raise RuntimeError("Open WebUI client is not authenticated.")

        payload: Dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "stream": True,
            "temperature": temperature,
        }

        if max_tokens is not None:
            payload["max_tokens"] = max_tokens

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

            content = choices[0].get("delta", {}).get("content")
            if not content:
                continue

            if print_output:
                print(content, end="", flush=True)

            assistant_response += content

        if print_output:
            print()

        if not assistant_response.strip():
            raise RuntimeError("The model returned an empty response.")

        return assistant_response

    def unload_model(self) -> bool:
        """Ask the local Ollama CLI to release this model from memory."""

        print(f"\nUnloading Ollama model: {self.model}...")

        creation_flags = 0
        if os.name == "nt":
            creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)

        try:
            result = subprocess.run(
                ["ollama", "stop", self.model],
                capture_output=True,
                text=True,
                timeout=30,
                creationflags=creation_flags,
                check=False,
            )
        except FileNotFoundError:
            print("⚠ The 'ollama' command was not found.")
            return False
        except subprocess.TimeoutExpired:
            print("⚠ Timed out while unloading the Ollama model.")
            return False
        except Exception as error:
            print(f"⚠ Model unload failed: {error}")
            return False

        if result.returncode == 0:
            print("✅ Ollama model unloaded.")
            return True

        detail = (result.stderr or result.stdout).strip()
        print("⚠ Could not unload the Ollama model automatically.")
        if detail:
            print(detail)
        return False
