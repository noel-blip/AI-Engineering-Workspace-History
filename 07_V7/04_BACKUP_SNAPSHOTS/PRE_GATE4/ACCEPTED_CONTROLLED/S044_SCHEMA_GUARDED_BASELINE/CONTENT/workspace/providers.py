"""Strict structured local-Ollama provider adapters.

The Workspace is intentionally local-only. It does not contain cloud, API-key,
remote gateway, credentialed, or subprocess model implementations.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Protocol, Sequence

from .errors import ProviderProtocolError, ProviderQuota, ProviderUnavailable
from .io_utils import atomic_write_bytes, atomic_write_json, atomic_write_text, canonical_json_bytes, sha256_bytes, utc_now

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


def _response_contract_json_schema(contract: Mapping[str, Any]) -> Dict[str, Any]:
    """Translate the Workspace's compact response contract into an Ollama JSON schema."""

    required = [str(item) for item in contract.get("required", [])]
    allowed_value = contract.get("allowed")
    allowed = [str(item) for item in allowed_value] if allowed_value is not None else None
    types = {str(key): str(value) for key, value in dict(contract.get("types", {})).items()}
    keys = set(required) | set(types)
    if allowed is not None:
        keys.update(allowed)
    json_types = {
        "string": "string",
        "array": "array",
        "object": "object",
        "boolean": "boolean",
        "integer": "integer",
    }
    properties: Dict[str, Any] = {}
    for key in sorted(keys):
        type_name = types.get(key)
        properties[key] = {"type": json_types[type_name]} if type_name in json_types else {}
    schema: Dict[str, Any] = {
        "type": "object",
        "properties": properties,
        "required": required,
    }
    if allowed is not None:
        schema["additionalProperties"] = False
    return schema


def _validate_response_contract(payload: Mapping[str, Any], contract: Mapping[str, Any]) -> None:
    required = contract.get("required", [])
    missing = [key for key in required if key not in payload]
    if missing:
        raise ProviderProtocolError(f"Provider response omitted required keys: {missing}")
    allowed = contract.get("allowed")
    if allowed is not None:
        unexpected = sorted(set(payload).difference(allowed))
        if unexpected:
            raise ProviderProtocolError(f"Provider response contains unsupported keys: {unexpected}")
    types = contract.get("types", {})
    type_map = {"string": str, "array": list, "object": dict, "boolean": bool, "integer": int}
    for key, type_name in types.items():
        if key in payload and type_name in type_map and not isinstance(payload[key], type_map[type_name]):
            raise ProviderProtocolError(f"Provider key {key!r} must be {type_name}.")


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

    def model_for(self, purpose: str) -> str:
        model = self.models.get(purpose) or self.models.get("default")
        if not model:
            raise ProviderUnavailable(f"No Ollama model configured for purpose {purpose!r}.")
        return model

    def _attempt_dir(self, call_dir: Path, attempt: int) -> Path:
        return call_dir if attempt == 1 else call_dir / f"retry-{attempt}"

    def call_json(
        self,
        *,
        purpose: str,
        system_prompt: str,
        user_payload: Mapping[str, Any],
        response_contract: Mapping[str, Any],
        call_dir: Path,
    ) -> ProviderResponse:
        model = self.model_for(purpose)
        if purpose in _HIGH_RISK_PURPOSES and not self.high_risk_allowed:
            raise ProviderUnavailable(
                f"Local provider {self.provider_id} is not approved for high-risk purpose {purpose}."
            )
        if purpose in _HIGH_RISK_PURPOSES and not self.allow_sensitive_payload:
            raise ProviderUnavailable(
                f"Local provider {self.provider_id} is not authorized to receive complete local evidence for {purpose}."
            )

        schema = _response_contract_json_schema(response_contract)
        schema_text = json.dumps(schema, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        grounded_system_prompt = (
            f"{system_prompt.rstrip()}\n\n"
            "Return exactly one JSON object. Do not wrap it in another object, markdown, prose, or code fences. "
            "The response must validate against this exact JSON schema:\n"
            f"{schema_text}"
        )
        attempts: List[Dict[str, Any]] = []
        last_protocol_error: Optional[ProviderProtocolError] = None

        for attempt in (1, 2):
            attempt_dir = self._attempt_dir(call_dir, attempt)
            attempt_dir.mkdir(parents=True, exist_ok=True)
            prompt = grounded_system_prompt
            if attempt > 1:
                prompt += (
                    "\n\nThis is the single protocol-repair retry. The previous response violated the schema. "
                    "Return the required root keys directly and nothing else."
                )
            request_payload = {
                "model": model,
                "stream": False,
                "format": schema,
                "messages": [
                    {"role": "system", "content": prompt},
                    {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
                ],
                "options": {"temperature": 0},
            }
            atomic_write_json(attempt_dir / "request.json", request_payload)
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
                body = exc.read().decode("utf-8", "replace")
                raise ProviderUnavailable(
                    f"Ollama HTTP failure {exc.code}: {self.provider_id}",
                    details={"body": body[:2000]},
                ) from exc
            except (urllib.error.URLError, TimeoutError) as exc:
                raise ProviderUnavailable(f"Ollama is unavailable at {self.base_url}: {exc}") from exc

            raw_sha = sha256_bytes(raw)
            raw_path = attempt_dir / "response-envelope.raw.json"
            atomic_write_bytes(raw_path, raw)
            atomic_write_json(
                attempt_dir / "response-envelope.json",
                {"attempt": attempt, "raw_sha256": raw_sha, "bytes": len(raw)},
            )
            content_path: Optional[Path] = None
            try:
                envelope = json.loads(raw.decode("utf-8"))
                if not envelope.get("done", True):
                    raise ProviderProtocolError("Ollama response did not finish with done=true.")
                content = envelope["message"]["content"]
                if not isinstance(content, str):
                    raise ProviderProtocolError("Ollama response content must be text.")
                content_path = attempt_dir / "response-content.txt"
                atomic_write_text(content_path, content)
                payload = _parse_json_content(content)
                _validate_response_contract(payload, response_contract)
            except (KeyError, TypeError, json.JSONDecodeError, UnicodeDecodeError) as exc:
                protocol_error = ProviderProtocolError("Ollama response envelope is invalid.")
                protocol_error.__cause__ = exc
            except ProviderProtocolError as exc:
                protocol_error = exc
            else:
                actual_model = str(envelope.get("model") or model)
                if actual_model != model:
                    raise ProviderProtocolError(
                        f"Ollama returned unexpected model {actual_model!r}; requested {model!r}.",
                        details={
                            "attempt": attempt,
                            "raw_sha256": raw_sha,
                            "raw_response_path": str(raw_path),
                            "response_content_path": str(content_path) if content_path else None,
                        },
                    )
                attempts.append({
                    "attempt": attempt,
                    "status": "PASS",
                    "raw_sha256": raw_sha,
                    "raw_response_path": str(raw_path),
                    "response_content_path": str(content_path) if content_path else None,
                })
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
                atomic_write_json(call_dir / "attempt-summary.json", {"attempts": attempts, "status": "PASS"})
                atomic_write_json(call_dir / "validated-response.json", asdict(result))
                return result

            last_protocol_error = protocol_error
            error_record = {
                "attempt": attempt,
                "status": "BLOCKED_PROVIDER_PROTOCOL",
                "message": str(protocol_error),
                "raw_sha256": raw_sha,
                "raw_response_path": str(raw_path),
                "response_content_path": str(content_path) if content_path else None,
            }
            attempts.append(error_record)
            atomic_write_json(attempt_dir / "protocol-error.json", error_record)

        atomic_write_json(call_dir / "attempt-summary.json", {"attempts": attempts, "status": "BLOCKED_PROVIDER_PROTOCOL"})
        final = last_protocol_error or ProviderProtocolError("Ollama response violated the provider protocol.")
        raise ProviderProtocolError(
            str(final),
            details={
                "attempts": attempts,
                "json_schema": schema,
                "call_dir": str(call_dir),
            },
        )


class DeterministicFakeProvider:
    """In-memory provider used only by offline acceptance tests."""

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
            raise ProviderQuota("Every configured local model route exhausted quota.", details={"failures": failures})
        raise ProviderUnavailable("No configured local model route was available.", details={"failures": failures})
