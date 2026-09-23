"""Strict structured provider adapters for Ollama, OpenAI-compatible gateways, and local processes."""

from __future__ import annotations

import fnmatch
import json
import os
import subprocess
import urllib.error
import urllib.request
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Protocol, Sequence

from .errors import ProviderProtocolError, ProviderQuota, ProviderUnavailable
from .io_utils import atomic_write_json, canonical_json_bytes, contains_sensitive, redact, sha256_bytes, utc_now
from .process_runner import ProcessRunner

_HIGH_RISK_PURPOSES = {"decision", "implementation", "review"}


@dataclass(frozen=True)
class ProviderResponse:
    provider_id: str
    requested_model: str
    actual_model: str
    purpose: str
    payload: Dict[str, Any]
    usage: Dict[str, Any]
    created_utc: str
    raw_sha256: str


class StructuredProvider(Protocol):
    provider_id: str

    def call_json(
        self,
        *,
        purpose: str,
        system_prompt: str,
        user_payload: Mapping[str, Any],
        response_contract: Mapping[str, Any],
        call_dir: Path,
    ) -> ProviderResponse:
        ...


def _parse_json_content(content: str) -> Dict[str, Any]:
    stripped = content.strip()
    if stripped.startswith("```"):
        lines = stripped.splitlines()
        if len(lines) >= 3 and lines[-1].strip() == "```":
            stripped = "\n".join(lines[1:-1]).strip()
            if stripped.startswith("json"):
                stripped = stripped[4:].lstrip()
    try:
        payload = json.loads(stripped)
    except json.JSONDecodeError as exc:
        raise ProviderProtocolError("Provider response was not one strict JSON object.") from exc
    if not isinstance(payload, dict):
        raise ProviderProtocolError("Provider response root must be a JSON object.")
    return payload


def _validate_response_contract(payload: Mapping[str, Any], contract: Mapping[str, Any]) -> None:
    required = contract.get("required", [])
    missing = [key for key in required if key not in payload]
    if missing:
        raise ProviderProtocolError(f"Provider response omitted required keys: {missing}")
    allowed = contract.get("allowed")
    if allowed:
        unexpected = sorted(set(payload).difference(allowed))
        if unexpected:
            raise ProviderProtocolError(f"Provider response contains unsupported keys: {unexpected}")
    types = contract.get("types", {})
    type_map = {"string": str, "array": list, "object": dict, "boolean": bool, "integer": int}
    for key, type_name in types.items():
        if key in payload and type_name in type_map and not isinstance(payload[key], type_map[type_name]):
            raise ProviderProtocolError(f"Provider key {key!r} must be {type_name}.")


class OpenAICompatibleProvider:
    def __init__(
        self,
        provider_id: str,
        base_url: str,
        api_key_env: str,
        models: Mapping[str, str],
        allowed_actual_models: Optional[Mapping[str, Sequence[str]]] = None,
        timeout_seconds: float = 600,
        high_risk_allowed: bool = True,
        allow_sensitive_payload: bool = False,
    ):
        self.provider_id = provider_id
        self.base_url = base_url.rstrip("/")
        self.api_key_env = api_key_env
        self.models = dict(models)
        self.allowed_actual_models = {k: list(v) for k, v in (allowed_actual_models or {}).items()}
        self.timeout_seconds = float(timeout_seconds)
        self.high_risk_allowed = bool(high_risk_allowed)
        self.allow_sensitive_payload = bool(allow_sensitive_payload)

    def _model_for(self, purpose: str) -> str:
        model = self.models.get(purpose) or self.models.get("default")
        if not model:
            raise ProviderUnavailable(f"No model is configured for provider purpose {purpose!r}.")
        if purpose in _HIGH_RISK_PURPOSES and not self.high_risk_allowed:
            raise ProviderUnavailable(
                f"Provider {self.provider_id} is not approved for high-risk purpose {purpose}."
            )
        return model

    def _check_actual_model(self, purpose: str, actual_model: str) -> None:
        patterns = self.allowed_actual_models.get(purpose) or self.allowed_actual_models.get("default")
        if patterns and not any(fnmatch.fnmatch(actual_model, pattern) for pattern in patterns):
            raise ProviderProtocolError(
                f"Provider returned unapproved model {actual_model!r} for {purpose}; allowed={patterns}"
            )

    def call_json(
        self,
        *,
        purpose: str,
        system_prompt: str,
        user_payload: Mapping[str, Any],
        response_contract: Mapping[str, Any],
        call_dir: Path,
    ) -> ProviderResponse:
        model = self._model_for(purpose)
        api_key = os.environ.get(self.api_key_env, "")
        if not api_key:
            raise ProviderUnavailable(
                f"Environment variable {self.api_key_env} is not set for provider {self.provider_id}."
            )
        call_dir.mkdir(parents=True, exist_ok=True)
        if purpose in _HIGH_RISK_PURPOSES and contains_sensitive(user_payload) and not self.allow_sensitive_payload:
            raise ProviderUnavailable(
                f"Provider {self.provider_id} is not authorized to receive sensitive source payloads for {purpose}."
            )
        outbound_payload = user_payload if self.allow_sensitive_payload else redact(user_payload)
        request_payload = {
            "model": model,
            "temperature": 0,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": json.dumps(outbound_payload, ensure_ascii=False)},
            ],
            "response_format": {"type": "json_object"},
        }
        atomic_write_json(call_dir / "request.json", redact(request_payload))
        request = urllib.request.Request(
            f"{self.base_url}/chat/completions",
            data=canonical_json_bytes(request_payload),
            method="POST",
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout_seconds) as response:
                raw = response.read()
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", "replace")
            if exc.code == 429:
                raise ProviderQuota(
                    f"Provider quota/rate limit reached for {self.provider_id}.",
                    details={"status": exc.code, "body": redact(body)},
                ) from exc
            if exc.code in (401, 403):
                raise ProviderUnavailable(
                    f"Provider authentication failed for {self.provider_id}.",
                    details={"status": exc.code},
                ) from exc
            raise ProviderUnavailable(
                f"Provider HTTP failure {exc.code} for {self.provider_id}.",
                details={"body": redact(body)},
            ) from exc
        except (urllib.error.URLError, TimeoutError) as exc:
            raise ProviderUnavailable(f"Provider connection failed for {self.provider_id}: {exc}") from exc

        raw_sha = sha256_bytes(raw)
        atomic_write_json(call_dir / "response-envelope.json", {"raw_sha256": raw_sha, "bytes": len(raw)})
        try:
            envelope = json.loads(raw.decode("utf-8"))
            choice = envelope["choices"][0]
            content = choice["message"]["content"]
        except (KeyError, IndexError, TypeError, json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise ProviderProtocolError("OpenAI-compatible response envelope is invalid.") from exc
        payload = _parse_json_content(content)
        _validate_response_contract(payload, response_contract)
        actual_model = str(envelope.get("model") or model)
        self._check_actual_model(purpose, actual_model)
        result = ProviderResponse(
            provider_id=self.provider_id,
            requested_model=model,
            actual_model=actual_model,
            purpose=purpose,
            payload=dict(payload),
            usage=dict(envelope.get("usage") or {}),
            created_utc=utc_now(),
            raw_sha256=raw_sha,
        )
        atomic_write_json(call_dir / "validated-response.json", asdict(result))
        return result


class OllamaProvider:
    def __init__(
        self,
        provider_id: str,
        base_url: str,
        models: Mapping[str, str],
        timeout_seconds: float = 1200,
        high_risk_allowed: bool = False,
        allow_sensitive_payload: bool = True,
    ):
        self.provider_id = provider_id
        self.base_url = base_url.rstrip("/")
        self.models = dict(models)
        self.timeout_seconds = float(timeout_seconds)
        self.high_risk_allowed = bool(high_risk_allowed)
        self.allow_sensitive_payload = bool(allow_sensitive_payload)

    def call_json(
        self,
        *,
        purpose: str,
        system_prompt: str,
        user_payload: Mapping[str, Any],
        response_contract: Mapping[str, Any],
        call_dir: Path,
    ) -> ProviderResponse:
        model = self.models.get(purpose) or self.models.get("default")
        if not model:
            raise ProviderUnavailable(f"No Ollama model configured for purpose {purpose!r}.")
        if purpose in _HIGH_RISK_PURPOSES and not self.high_risk_allowed:
            raise ProviderUnavailable(
                f"Local provider {self.provider_id} is not approved for high-risk purpose {purpose}."
            )
        if purpose in _HIGH_RISK_PURPOSES and contains_sensitive(user_payload) and not self.allow_sensitive_payload:
            raise ProviderUnavailable(
                f"Provider {self.provider_id} is not authorized to receive sensitive source payloads for {purpose}."
            )
        outbound_payload = user_payload if self.allow_sensitive_payload else redact(user_payload)
        request_payload = {
            "model": model,
            "stream": False,
            "format": "json",
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": json.dumps(outbound_payload, ensure_ascii=False)},
            ],
            "options": {"temperature": 0},
        }
        call_dir.mkdir(parents=True, exist_ok=True)
        atomic_write_json(call_dir / "request.json", request_payload)
        request = urllib.request.Request(
            f"{self.base_url}/api/chat",
            data=canonical_json_bytes(request_payload),
            method="POST",
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout_seconds) as response:
                raw = response.read()
        except urllib.error.HTTPError as exc:
            if exc.code == 429:
                raise ProviderQuota(f"Ollama provider quota/rate limit reached: {self.provider_id}") from exc
            raise ProviderUnavailable(f"Ollama HTTP failure {exc.code}: {self.provider_id}") from exc
        except (urllib.error.URLError, TimeoutError) as exc:
            raise ProviderUnavailable(f"Ollama is unavailable at {self.base_url}: {exc}") from exc
        raw_sha = sha256_bytes(raw)
        try:
            envelope = json.loads(raw.decode("utf-8"))
            if not envelope.get("done", True):
                raise ProviderProtocolError("Ollama response did not finish with done=true.")
            content = envelope["message"]["content"]
        except (KeyError, TypeError, json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise ProviderProtocolError("Ollama response envelope is invalid.") from exc
        payload = _parse_json_content(content)
        _validate_response_contract(payload, response_contract)
        actual_model = str(envelope.get("model") or model)
        if actual_model != model:
            raise ProviderProtocolError(
                f"Ollama returned unexpected model {actual_model!r}; requested {model!r}."
            )
        result = ProviderResponse(
            provider_id=self.provider_id,
            requested_model=model,
            actual_model=actual_model,
            purpose=purpose,
            payload=dict(payload),
            usage={
                "prompt_eval_count": envelope.get("prompt_eval_count"),
                "eval_count": envelope.get("eval_count"),
            },
            created_utc=utc_now(),
            raw_sha256=raw_sha,
        )
        atomic_write_json(call_dir / "validated-response.json", asdict(result))
        return result


class ExternalProcessProvider:
    def __init__(
        self,
        provider_id: str,
        argv_template: Sequence[str],
        requested_model: str,
        runner: Optional[ProcessRunner] = None,
        high_risk_allowed: bool = True,
        allow_sensitive_payload: bool = False,
    ):
        self.provider_id = provider_id
        self.argv_template = list(argv_template)
        joined_argv = "\n".join(self.argv_template)
        if "{request}" not in joined_argv or "{response}" not in joined_argv:
            raise ProviderUnavailable(
                f"External provider {provider_id} argv must reference both request and response files."
            )
        self.requested_model = requested_model
        self.runner = runner or ProcessRunner()
        self.high_risk_allowed = bool(high_risk_allowed)
        self.allow_sensitive_payload = bool(allow_sensitive_payload)

    def call_json(
        self,
        *,
        purpose: str,
        system_prompt: str,
        user_payload: Mapping[str, Any],
        response_contract: Mapping[str, Any],
        call_dir: Path,
    ) -> ProviderResponse:
        if purpose in _HIGH_RISK_PURPOSES and not self.high_risk_allowed:
            raise ProviderUnavailable(f"Process provider {self.provider_id} is not high-risk approved.")
        if purpose in _HIGH_RISK_PURPOSES and contains_sensitive(user_payload) and not self.allow_sensitive_payload:
            raise ProviderUnavailable(
                f"Process provider {self.provider_id} is not authorized to receive sensitive source payloads for {purpose}."
            )
        outbound_payload = user_payload if self.allow_sensitive_payload else redact(user_payload)
        call_dir.mkdir(parents=True, exist_ok=True)
        request_path = call_dir / "request.json"
        response_path = call_dir / "response.json"
        atomic_write_json(request_path, {
            "purpose": purpose,
            "system_prompt": system_prompt,
            "user_payload": outbound_payload,
            "response_contract": response_contract,
        })
        argv = [
            item.replace("{request}", str(request_path)).replace("{response}", str(response_path))
            for item in self.argv_template
        ]
        result = self.runner.run(argv, cwd=call_dir, log_path=call_dir / "process.log")
        if not result.success:
            combined = (result.stdout + "\n" + result.stderr).casefold()
            if "quota" in combined or "rate limit" in combined or "429" in combined:
                raise ProviderQuota(f"External provider quota reached: {self.provider_id}")
            raise ProviderUnavailable(
                f"External provider failed: {self.provider_id}",
                details={"returncode": result.returncode, "timeout": result.timeout_kind},
            )
        if not response_path.is_file():
            raise ProviderProtocolError("External provider did not create its response JSON file.")
        raw = response_path.read_bytes()
        try:
            envelope = json.loads(raw.decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise ProviderProtocolError("External provider response file is invalid JSON.") from exc
        payload = envelope.get("payload", envelope)
        if not isinstance(payload, dict):
            raise ProviderProtocolError("External provider payload must be a JSON object.")
        _validate_response_contract(payload, response_contract)
        result_obj = ProviderResponse(
            provider_id=self.provider_id,
            requested_model=self.requested_model,
            actual_model=str(envelope.get("model") or self.requested_model),
            purpose=purpose,
            payload=dict(payload),
            usage=dict(envelope.get("usage") or {}),
            created_utc=utc_now(),
            raw_sha256=sha256_bytes(raw),
        )
        atomic_write_json(call_dir / "validated-response.json", asdict(result_obj))
        return result_obj


class DeterministicFakeProvider:
    def __init__(self, scripted: Mapping[str, Sequence[Mapping[str, Any]] | Mapping[str, Any]]):
        self.provider_id = "deterministic-fake"
        self.scripted: Dict[str, List[Mapping[str, Any]]] = {}
        for purpose, value in scripted.items():
            if isinstance(value, Mapping):
                self.scripted[purpose] = [value]
            else:
                self.scripted[purpose] = list(value)
        self.calls: List[str] = []

    def call_json(
        self,
        *,
        purpose: str,
        system_prompt: str,
        user_payload: Mapping[str, Any],
        response_contract: Mapping[str, Any],
        call_dir: Path,
    ) -> ProviderResponse:
        self.calls.append(purpose)
        queue = self.scripted.get(purpose, [])
        if not queue:
            raise ProviderUnavailable(f"No scripted response for {purpose}")
        payload = dict(queue.pop(0))
        _validate_response_contract(payload, response_contract)
        call_dir.mkdir(parents=True, exist_ok=True)
        atomic_write_json(call_dir / "request.json", {"purpose": purpose, "user_payload": user_payload})
        response = ProviderResponse(
            provider_id=self.provider_id,
            requested_model="fake",
            actual_model="fake",
            purpose=purpose,
            payload=payload,
            usage={},
            created_utc=utc_now(),
            raw_sha256=sha256_bytes(canonical_json_bytes(payload)),
        )
        atomic_write_json(call_dir / "validated-response.json", asdict(response))
        return response


class ProviderRouter:
    def __init__(self, providers: Sequence[StructuredProvider], purpose_routes: Mapping[str, Sequence[str]]):
        self.providers = {provider.provider_id: provider for provider in providers}
        self.routes = {purpose: list(ids) for purpose, ids in purpose_routes.items()}

    def call_json(self, *, purpose: str, **kwargs) -> ProviderResponse:
        provider_ids = self.routes.get(purpose) or self.routes.get("default") or []
        if not provider_ids:
            raise ProviderUnavailable(f"No provider route configured for purpose {purpose!r}.")
        base_call_dir = Path(kwargs.pop("call_dir"))
        failures = []
        quota_only = True
        for index, provider_id in enumerate(provider_ids, start=1):
            provider = self.providers.get(provider_id)
            if provider is None:
                failures.append({"provider": provider_id, "error": "not configured"})
                quota_only = False
                continue
            try:
                call_dir = base_call_dir / f"provider-{index}-{provider_id}"
                return provider.call_json(purpose=purpose, call_dir=call_dir, **kwargs)
            except ProviderQuota as exc:
                failures.append({"provider": provider_id, "verdict": exc.verdict, "error": str(exc)})
            except ProviderUnavailable as exc:
                quota_only = False
                failures.append({"provider": provider_id, "verdict": exc.verdict, "error": str(exc)})
        if quota_only:
            raise ProviderQuota("Every configured provider route exhausted quota.", details={"failures": failures})
        raise ProviderUnavailable("No configured provider route was available.", details={"failures": failures})
