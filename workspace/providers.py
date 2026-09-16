"""Strict structured local-Ollama provider adapters.

The Workspace is intentionally local-only. It does not contain cloud, API-key,
remote gateway, credentialed, or subprocess model implementations.
"""

from __future__ import annotations

import base64
import http.client
import ipaddress
import json
import socket
import time
import urllib.parse
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Callable, Dict, List, Mapping, Optional, Protocol, Sequence

from .constants import (
    DEFAULT_DECISION_NUM_CTX,
    DEFAULT_DECISION_NUM_PREDICT,
    DEFAULT_DECISION_REQUEST_MAX_BYTES,
    DEFAULT_IMPLEMENTATION_NUM_CTX,
    DEFAULT_IMPLEMENTATION_NUM_PREDICT,
    DEFAULT_VISUAL_NUM_PREDICT,
    DEFAULT_IMPLEMENTATION_REQUEST_MAX_BYTES,
    DEFAULT_FACT_NUM_PREDICT,
)
from .errors import ProviderProtocolError, ProviderQuota, ProviderUnavailable
from .io_utils import atomic_write_bytes, atomic_write_json, atomic_write_text, canonical_json_bytes, sha256_bytes, utc_now
from .live_progress import event as live_event, model_stream as live_model_stream

_HIGH_RISK_PURPOSES = {"decision", "implementation", "review"}


def _validate_loopback_base_url(value: str) -> str:
    parsed = urllib.parse.urlsplit(value)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("Ollama base_url must be an absolute HTTP(S) URL.")
    if parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError("Ollama base_url must not contain credentials, query parameters, or fragments.")
    if parsed.path not in ("", "/"):
        raise ValueError("Ollama base_url must identify the server root, not an API subpath.")
    hostname = parsed.hostname.casefold()
    if hostname != "localhost":
        try:
            address = ipaddress.ip_address(hostname)
        except ValueError as exc:
            raise ValueError("Ollama base_url must use localhost or a loopback IP address.") from exc
        if not address.is_loopback:
            raise ValueError("Ollama base_url must use localhost or a loopback IP address.")
    return value.rstrip("/")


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


@dataclass(frozen=True)
class _HttpTransportResult:
    status: int
    reason: str
    headers: Dict[str, str]
    body: bytes
    duration_seconds: float


class _HttpTransportFailure(Exception):
    def __init__(
        self,
        message: str,
        *,
        kind: str,
        status: Optional[int] = None,
        headers: Optional[Mapping[str, str]] = None,
        partial_body: bytes = b"",
        duration_seconds: float = 0.0,
    ):
        super().__init__(message)
        self.kind = kind
        self.status = status
        self.headers = dict(headers or {})
        self.partial_body = partial_body
        self.duration_seconds = duration_seconds


def _post_json_bounded(
    url: str,
    payload: bytes,
    *,
    connect_timeout: float,
    idle_timeout: float,
    first_byte_timeout: float,
    wall_timeout: float,
    max_response_bytes: int,
    progress_callback: Optional[Callable[[Mapping[str, Any]], None]] = None,
) -> _HttpTransportResult:
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise _HttpTransportFailure("Unsupported local provider URL.", kind="invalid_url")
    connection_class = http.client.HTTPSConnection if parsed.scheme == "https" else http.client.HTTPConnection
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    path = urllib.parse.urlunsplit(("", "", parsed.path or "/", parsed.query, ""))
    started = time.monotonic()
    connection = connection_class(parsed.hostname, port, timeout=max(0.001, connect_timeout))
    body = bytearray()
    status: Optional[int] = None
    reason = ""
    headers: Dict[str, str] = {}
    phase = "connect"
    stream_event_count = 0
    stream_chunk_count = 0
    last_progress_report = started
    try:
        connection.request(
            "POST",
            path,
            body=payload,
            headers={"Content-Type": "application/json", "Content-Length": str(len(payload))},
        )
        phase = "headers"
        elapsed = time.monotonic() - started
        remaining = wall_timeout - elapsed if wall_timeout > 0 else idle_timeout
        if remaining <= 0:
            raise _HttpTransportFailure("Provider wall timeout before response headers.", kind="wall_timeout")
        if connection.sock is not None:
            connection.sock.settimeout(max(0.001, min(first_byte_timeout, remaining)))
        response = connection.getresponse()
        status = int(response.status)
        reason = str(response.reason or "")
        headers = {str(key): str(value) for key, value in response.getheaders()}
        phase = "body"
        if progress_callback is not None:
            progress_callback({
                "phase": "headers",
                "elapsed_seconds": time.monotonic() - started,
                "response_bytes": 0,
                "event_count": 0,
                "chunk_count": 0,
                "final": False,
            })
        while True:
            elapsed = time.monotonic() - started
            remaining = wall_timeout - elapsed if wall_timeout > 0 else idle_timeout
            if remaining <= 0:
                raise _HttpTransportFailure(
                    "Provider response exceeded wall timeout.",
                    kind="wall_timeout",
                    status=status,
                    headers=headers,
                    partial_body=bytes(body),
                    duration_seconds=elapsed,
                )
            if connection.sock is not None:
                connection.sock.settimeout(max(0.001, min(idle_timeout, remaining)))
            chunk = response.read1(min(64 * 1024, max_response_bytes + 1 - len(body)))
            if not chunk:
                break
            body.extend(chunk)
            stream_chunk_count += 1
            stream_event_count += chunk.count(b"\n")
            now = time.monotonic()
            if progress_callback is not None and (stream_chunk_count == 1 or now - last_progress_report >= 5.0):
                progress_callback({
                    "phase": "body",
                    "elapsed_seconds": now - started,
                    "response_bytes": len(body),
                    "event_count": stream_event_count,
                    "chunk_count": stream_chunk_count,
                    "final": False,
                })
                last_progress_report = now
            if len(body) > max_response_bytes:
                raise _HttpTransportFailure(
                    "Provider response exceeded the configured byte boundary.",
                    kind="response_too_large",
                    status=status,
                    headers=headers,
                    partial_body=bytes(body),
                    duration_seconds=time.monotonic() - started,
                )
        content_length = headers.get("Content-Length") or headers.get("content-length")
        if content_length is not None:
            try:
                expected_length = int(content_length)
            except ValueError:
                raise _HttpTransportFailure(
                    "Provider response Content-Length is invalid.",
                    kind="invalid_content_length",
                    status=status,
                    headers=headers,
                    partial_body=bytes(body),
                    duration_seconds=time.monotonic() - started,
                )
            if expected_length != len(body):
                raise _HttpTransportFailure(
                    "Provider response ended before the declared Content-Length.",
                    kind="partial_body",
                    status=status,
                    headers=headers,
                    partial_body=bytes(body),
                    duration_seconds=time.monotonic() - started,
                )
        duration = time.monotonic() - started
        if progress_callback is not None:
            progress_callback({
                "phase": "complete",
                "elapsed_seconds": duration,
                "response_bytes": len(body),
                "event_count": stream_event_count,
                "chunk_count": stream_chunk_count,
                "final": True,
            })
        return _HttpTransportResult(
            status=status,
            reason=reason,
            headers=headers,
            body=bytes(body),
            duration_seconds=duration,
        )
    except _HttpTransportFailure:
        raise
    except (socket.timeout, TimeoutError) as exc:
        timeout_kind = "connect_timeout" if phase == "connect" else ("first_byte_timeout" if phase == "headers" else "idle_timeout")
        raise _HttpTransportFailure(
            f"Provider transport timed out during {phase}: {exc}",
            kind=timeout_kind,
            status=status,
            headers=headers,
            partial_body=bytes(body),
            duration_seconds=time.monotonic() - started,
        ) from exc
    except (OSError, http.client.HTTPException) as exc:
        raise _HttpTransportFailure(
            f"Provider transport failed: {exc}",
            kind="connection_or_http_error",
            status=status,
            headers=headers,
            partial_body=bytes(body),
            duration_seconds=time.monotonic() - started,
        ) from exc
    finally:
        connection.close()


def _transport_record(
    failure: _HttpTransportFailure,
    *,
    request_sha256: str,
    request_bytes: int,
    provider_id: str,
    requested_model: str,
    purpose: str,
) -> Dict[str, Any]:
    return {
        "provider_id": provider_id,
        "requested_model": requested_model,
        "purpose": purpose,
        "status": "BLOCKED_PROVIDER_TRANSPORT",
        "kind": failure.kind,
        "message": str(failure),
        "http_status": failure.status,
        "headers": failure.headers,
        "duration_seconds": failure.duration_seconds,
        "request_sha256": request_sha256,
        "request_bytes": request_bytes,
        "partial_response_bytes": len(failure.partial_body),
        "partial_response_sha256": sha256_bytes(failure.partial_body) if failure.partial_body else None,
    }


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
        images: Sequence[bytes] = (),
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


def _contract_value_json_schema(raw_spec: Mapping[str, Any], *, path: str) -> Dict[str, Any]:
    """Translate one nested compact-contract value into a strict JSON-schema fragment."""

    spec = dict(raw_spec)
    json_types = {
        "string": "string",
        "array": "array",
        "object": "object",
        "boolean": "boolean",
        "integer": "integer",
    }
    type_name = str(spec.get("type", ""))
    if type_name not in json_types:
        raise ProviderProtocolError(f"Response contract has unsupported type for {path}: {type_name}")
    schema: Dict[str, Any] = {"type": json_types[type_name]}
    if "enum" in spec:
        values = list(spec["enum"])
        if not values or len({json.dumps(item, sort_keys=True) for item in values}) != len(values):
            raise ProviderProtocolError(f"Response contract enum for {path} must be non-empty and unique.")
        schema["enum"] = values
    if type_name == "integer":
        if "minimum" in spec:
            schema["minimum"] = int(spec["minimum"])
        if "maximum" in spec:
            schema["maximum"] = int(spec["maximum"])
        if "minimum" in schema and "maximum" in schema and schema["maximum"] < schema["minimum"]:
            raise ProviderProtocolError(f"Response contract integer range for {path} is invalid.")
    if type_name == "string":
        if "min_length" in spec:
            minimum = int(spec["min_length"])
            if minimum < 0:
                raise ProviderProtocolError(f"Response contract min_length for {path} is invalid.")
            schema["minLength"] = minimum
        if "max_length" in spec:
            maximum = int(spec["max_length"])
            if maximum < 0:
                raise ProviderProtocolError(f"Response contract max_length for {path} is invalid.")
            schema["maxLength"] = maximum
    if type_name == "array":
        raw_items = spec.get("items")
        if raw_items is not None:
            if not isinstance(raw_items, Mapping):
                raise ProviderProtocolError(f"Response contract array item specification is invalid for {path}.")
            schema["items"] = _contract_value_json_schema(raw_items, path=f"{path}[]")
        if "min_items" in spec:
            minimum = int(spec["min_items"])
            if minimum < 0:
                raise ProviderProtocolError(f"Response contract min_items for {path} is invalid.")
            schema["minItems"] = minimum
        if "max_items" in spec:
            maximum = int(spec["max_items"])
            if maximum < 0:
                raise ProviderProtocolError(f"Response contract max_items for {path} is invalid.")
            schema["maxItems"] = maximum
        if "minItems" in schema and "maxItems" in schema and schema["maxItems"] < schema["minItems"]:
            raise ProviderProtocolError(f"Response contract array range for {path} is invalid.")
        if bool(spec.get("unique_items", False)):
            schema["uniqueItems"] = True
    if type_name == "object":
        required = [str(item) for item in spec.get("required", [])]
        allowed_value = spec.get("allowed")
        allowed = [str(item) for item in allowed_value] if allowed_value is not None else None
        raw_properties = dict(spec.get("properties", {}))
        keys = set(required) | set(raw_properties)
        if allowed is not None:
            keys.update(allowed)
        properties: Dict[str, Any] = {}
        for key in sorted(keys):
            raw_child = raw_properties.get(key)
            properties[key] = (
                _contract_value_json_schema(dict(raw_child), path=f"{path}.{key}")
                if isinstance(raw_child, Mapping)
                else {}
            )
        schema["properties"] = properties
        schema["required"] = required
        if allowed is not None:
            schema["additionalProperties"] = False
    return schema


def _validate_contract_value(value: Any, raw_spec: Mapping[str, Any], *, path: str) -> None:
    """Apply the same nested contract checks locally after provider JSON parsing."""

    spec = dict(raw_spec)
    type_name = str(spec.get("type", ""))
    type_map = {"string": str, "array": list, "object": dict, "boolean": bool, "integer": int}
    expected_type = type_map.get(type_name)
    if expected_type is None:
        raise ProviderProtocolError(f"Response contract has unsupported type for {path}: {type_name}")
    if not isinstance(value, expected_type) or (type_name == "integer" and isinstance(value, bool)):
        raise ProviderProtocolError(f"Provider value {path} must be {type_name}.")
    if "enum" in spec and value not in list(spec["enum"]):
        raise ProviderProtocolError(f"Provider value {path} is not one exact allowed value: {value!r}.")
    if type_name == "integer":
        if "minimum" in spec and value < int(spec["minimum"]):
            raise ProviderProtocolError(f"Provider value {path} is below the allowed minimum.")
        if "maximum" in spec and value > int(spec["maximum"]):
            raise ProviderProtocolError(f"Provider value {path} exceeds the allowed maximum.")
    if type_name == "string":
        if "min_length" in spec and len(value) < int(spec["min_length"]):
            raise ProviderProtocolError(f"Provider value {path} is shorter than the allowed minimum.")
        if "max_length" in spec and len(value) > int(spec["max_length"]):
            raise ProviderProtocolError(f"Provider value {path} exceeds the allowed maximum length.")
        if bool(spec.get("non_blank", False)) and not value.strip():
            raise ProviderProtocolError(f"Provider value {path} must contain non-whitespace text.")
    if type_name == "array":
        if "min_items" in spec and len(value) < int(spec["min_items"]):
            raise ProviderProtocolError(f"Provider value {path} must contain at least {int(spec['min_items'])} items.")
        if "max_items" in spec and len(value) > int(spec["max_items"]):
            raise ProviderProtocolError(f"Provider value {path} must contain at most {int(spec['max_items'])} items.")
        if bool(spec.get("unique_items", False)):
            fingerprints = [json.dumps(item, ensure_ascii=False, sort_keys=True, separators=(",", ":")) for item in value]
            if len(fingerprints) != len(set(fingerprints)):
                raise ProviderProtocolError(f"Provider value {path} must not contain duplicate items.")
        raw_items = spec.get("items")
        if raw_items is not None:
            if not isinstance(raw_items, Mapping):
                raise ProviderProtocolError(f"Response contract array item specification is invalid for {path}.")
            for index, item in enumerate(value):
                _validate_contract_value(item, raw_items, path=f"{path}[{index}]")
    if type_name == "object":
        required = [str(item) for item in spec.get("required", [])]
        missing = [key for key in required if key not in value]
        if missing:
            raise ProviderProtocolError(f"Provider value {path} omitted required keys: {missing}")
        allowed_value = spec.get("allowed")
        if allowed_value is not None:
            allowed = {str(item) for item in allowed_value}
            unexpected = sorted(set(value).difference(allowed))
            if unexpected:
                raise ProviderProtocolError(f"Provider value {path} contains unsupported keys: {unexpected}")
        for key, child_spec in dict(spec.get("properties", {})).items():
            if key in value:
                if not isinstance(child_spec, Mapping):
                    raise ProviderProtocolError(f"Response contract property specification is invalid for {path}.{key}.")
                _validate_contract_value(value[key], child_spec, path=f"{path}.{key}")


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

    for key, raw_values in dict(contract.get("string_enums", {})).items():
        if properties.get(key, {}).get("type") != "string":
            raise ProviderProtocolError(f"Response contract string_enums references non-string key: {key}")
        values = [str(item) for item in raw_values]
        if not values or len(set(values)) != len(values):
            raise ProviderProtocolError(f"Response contract string enum for {key} must be non-empty and unique.")
        properties[key]["enum"] = values

    for key, value in dict(contract.get("string_min_lengths", {})).items():
        if properties.get(key, {}).get("type") != "string" or int(value) < 0:
            raise ProviderProtocolError(f"Response contract has invalid minLength for {key}.")
        properties[key]["minLength"] = int(value)
    for key, value in dict(contract.get("string_max_lengths", {})).items():
        if properties.get(key, {}).get("type") != "string" or int(value) < 0:
            raise ProviderProtocolError(f"Response contract has invalid maxLength for {key}.")
        properties[key]["maxLength"] = int(value)
        minimum = properties[key].get("minLength")
        if minimum is not None and int(value) < int(minimum):
            raise ProviderProtocolError(f"Response contract string range for {key} is invalid.")

    array_items = dict(contract.get("array_items", {}))
    for key, raw_spec in array_items.items():
        if properties.get(key, {}).get("type") != "array":
            raise ProviderProtocolError(f"Response contract array_items references non-array key: {key}")
        if not isinstance(raw_spec, Mapping):
            raise ProviderProtocolError(f"Response contract array item specification is invalid for {key}.")
        properties[key]["items"] = _contract_value_json_schema(raw_spec, path=f"{key}[]")

    for key, value in dict(contract.get("array_min_items", {})).items():
        if properties.get(key, {}).get("type") != "array" or int(value) < 0:
            raise ProviderProtocolError(f"Response contract has invalid minItems for {key}.")
        properties[key]["minItems"] = int(value)
    for key, value in dict(contract.get("array_max_items", {})).items():
        if properties.get(key, {}).get("type") != "array" or int(value) < 0:
            raise ProviderProtocolError(f"Response contract has invalid maxItems for {key}.")
        properties[key]["maxItems"] = int(value)
    for key in contract.get("array_unique_items", []):
        if properties.get(key, {}).get("type") != "array":
            raise ProviderProtocolError(f"Response contract uniqueItems references non-array key: {key}")
        properties[key]["uniqueItems"] = True
    schema: Dict[str, Any] = {
        "type": "object",
        "properties": properties,
        "required": required,
    }
    if allowed is not None:
        schema["additionalProperties"] = False
    return schema



def _controller_owned_decision_normalization(
    payload: Mapping[str, Any],
    contract: Mapping[str, Any],
    *,
    purpose: str,
) -> tuple[Dict[str, Any], Optional[Dict[str, Any]]]:
    """Stamp exact owner-owned decision fields after raw model output is preserved.

    The local planner chooses engineering targets and checks. It does not author, shorten, or
    paraphrase the owner's immutable GOAL_ACHIEVED checklist. When that checklist is sealed in
    ``array_required_items``, the controller replaces the model copy with the exact ordered owner
    values before deterministic response validation. The raw response remains on disk unchanged,
    and a hash-only normalization receipt records whether the model omitted or altered the field.
    """

    normalized = dict(payload)
    if purpose != "decision":
        return normalized, None
    required = dict(contract.get("array_required_items", {})).get("goal_achieved_condition")
    if not isinstance(required, list) or not required:
        return normalized, None
    exact = [str(item) for item in required]
    previous = normalized.get("goal_achieved_condition")
    if previous == exact:
        return normalized, None
    previous_count = len(previous) if isinstance(previous, list) else None
    previous_hash = None
    if previous is not None:
        previous_hash = sha256_bytes(canonical_json_bytes(previous))
    normalized["goal_achieved_condition"] = exact
    return normalized, {
        "schema": "workspace-v7-controller-owned-decision-normalization-1",
        "purpose": purpose,
        "field": "goal_achieved_condition",
        "reason": "exact_owner_success_criteria_are_controller_owned",
        "model_item_count": previous_count,
        "model_value_sha256": previous_hash,
        "controller_item_count": len(exact),
        "controller_value_sha256": sha256_bytes(canonical_json_bytes(exact)),
        "created_utc": utc_now(),
    }


def _compact_protocol_repair_hint(error: ProviderProtocolError) -> str:
    """Return a bounded repair hint without repeating schema-owned values.

    The full closed schema is already sent through Ollama's top-level ``format`` field. Echoing
    long missing arrays in the retry prompt can itself exceed the sealed request boundary.
    """

    details = error.details or {}
    if details.get("kind") == "missing_controller_required_array_items":
        key = str(details.get("key", "array"))
        missing = int(details.get("missing_count", 0) or 0)
        return (
            f"Array {key!r} omitted {missing} schema-required item(s). "
            "Return every item required by the supplied schema exactly once; do not copy values from this message."
        )
    text = str(error).strip() or "The previous response violated the response contract."
    maximum = 512
    if len(text) > maximum:
        text = text[:maximum].rstrip() + "..."
    return text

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

    for key, raw_values in dict(contract.get("string_enums", {})).items():
        if key in payload and payload[key] not in [str(item) for item in raw_values]:
            raise ProviderProtocolError(f"Provider key {key!r} is not one exact allowed value: {payload[key]!r}.")

    for key, minimum in dict(contract.get("string_min_lengths", {})).items():
        if key in payload and isinstance(payload[key], str) and len(payload[key]) < int(minimum):
            raise ProviderProtocolError(f"Provider key {key!r} is shorter than the allowed minimum length.")
    for key, maximum in dict(contract.get("string_max_lengths", {})).items():
        if key in payload and isinstance(payload[key], str) and len(payload[key]) > int(maximum):
            raise ProviderProtocolError(f"Provider key {key!r} exceeds the allowed maximum length.")

    for key, raw_spec in dict(contract.get("array_items", {})).items():
        if key not in payload or not isinstance(payload[key], list):
            continue
        if not isinstance(raw_spec, Mapping):
            raise ProviderProtocolError(f"Response contract array item specification is invalid for {key}.")
        for index, item in enumerate(payload[key]):
            _validate_contract_value(item, raw_spec, path=f"{key}[{index}]")
    for key, minimum in dict(contract.get("array_min_items", {})).items():
        if key in payload and isinstance(payload[key], list) and len(payload[key]) < int(minimum):
            raise ProviderProtocolError(f"Provider key {key!r} must contain at least {int(minimum)} items.")
    for key, maximum in dict(contract.get("array_max_items", {})).items():
        if key in payload and isinstance(payload[key], list) and len(payload[key]) > int(maximum):
            raise ProviderProtocolError(f"Provider key {key!r} must contain at most {int(maximum)} items.")

    for key, required_values in dict(contract.get("array_required_items", {})).items():
        values = payload.get(key)
        if not isinstance(values, list):
            continue
        missing = [item for item in list(required_values) if item not in values]
        if missing:
            raise ProviderProtocolError(
                f"Provider key {key!r} omitted {len(missing)} controller-required item(s).",
                details={
                    "kind": "missing_controller_required_array_items",
                    "key": key,
                    "missing_count": len(missing),
                    "required_count": len(list(required_values)),
                },
            )

    for rule in contract.get("conditional_array_min_items", []):
        if not isinstance(rule, Mapping):
            raise ProviderProtocolError("Response contract conditional minimum rule is invalid.")
        when_key = str(rule.get("when_key", ""))
        array_key = str(rule.get("array_key", ""))
        minimum = int(rule.get("min_items", 0))
        if payload.get(when_key) == rule.get("equals"):
            values = payload.get(array_key)
            if not isinstance(values, list) or len(values) < minimum:
                raise ProviderProtocolError(
                    f"Provider key {array_key!r} must contain at least {minimum} items when "
                    f"{when_key!r} is {rule.get('equals')!r}."
                )
    for rule in contract.get("conditional_array_max_items", []):
        if not isinstance(rule, Mapping):
            raise ProviderProtocolError("Response contract conditional maximum rule is invalid.")
        when_key = str(rule.get("when_key", ""))
        array_key = str(rule.get("array_key", ""))
        maximum = int(rule.get("max_items", 0))
        if payload.get(when_key) == rule.get("equals"):
            values = payload.get(array_key)
            if not isinstance(values, list) or len(values) > maximum:
                raise ProviderProtocolError(
                    f"Provider key {array_key!r} must contain at most {maximum} items when "
                    f"{when_key!r} is {rule.get('equals')!r}."
                )
    for key in contract.get("array_unique_items", []):
        if key in payload and isinstance(payload[key], list):
            values = payload[key]
            try:
                unique_count = len({json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")) for value in values})
            except (TypeError, ValueError) as exc:
                raise ProviderProtocolError(f"Provider key {key!r} contains a value that cannot be compared for uniqueness.") from exc
            if len(values) != unique_count:
                raise ProviderProtocolError(f"Provider key {key!r} must not contain duplicate items.")

    for key, raw_pairs in dict(contract.get("array_item_integer_order", {})).items():
        values = payload.get(key)
        if not isinstance(values, list):
            continue
        pairs = list(raw_pairs)
        for pair in pairs:
            if not isinstance(pair, (list, tuple)) or len(pair) != 2:
                raise ProviderProtocolError(f"Response contract integer-order rule for {key!r} is invalid.")
            lower_key, upper_key = str(pair[0]), str(pair[1])
            for index, item in enumerate(values):
                if not isinstance(item, dict):
                    continue
                lower = item.get(lower_key)
                upper = item.get(upper_key)
                if (
                    not isinstance(lower, int)
                    or isinstance(lower, bool)
                    or not isinstance(upper, int)
                    or isinstance(upper, bool)
                ):
                    continue
                if lower > upper:
                    raise ProviderProtocolError(
                        f"Provider value {key}[{index}].{lower_key} must be less than or equal to "
                        f"{key}[{index}].{upper_key}."
                    )

    for key, raw_fields in dict(contract.get("array_item_unique_by", {})).items():
        values = payload.get(key)
        if not isinstance(values, list):
            continue
        fields = [str(field) for field in raw_fields]
        if not fields:
            raise ProviderProtocolError(f"Response contract unique-by rule for {key!r} is empty.")
        seen = set()
        for index, item in enumerate(values):
            if not isinstance(item, dict) or any(field not in item for field in fields):
                continue
            fingerprint = tuple(
                json.dumps(item[field], ensure_ascii=False, sort_keys=True, separators=(",", ":"))
                for field in fields
            )
            if fingerprint in seen:
                raise ProviderProtocolError(
                    f"Provider value {key}[{index}] duplicates an earlier item across fields {fields}."
                )
            seen.add(fingerprint)


def _decode_ollama_response(raw: bytes, *, expected_model: str) -> tuple[Dict[str, Any], int]:
    """Decode one Ollama JSON envelope or a streamed NDJSON envelope sequence."""

    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ProviderProtocolError("Ollama response was not valid UTF-8.") from exc
    stripped = text.strip()
    if not stripped:
        raise ProviderProtocolError("Ollama response was empty.")

    events: List[Dict[str, Any]] = []
    try:
        single = json.loads(stripped)
    except json.JSONDecodeError:
        for line_number, line in enumerate(text.splitlines(), start=1):
            if not line.strip():
                continue
            try:
                event = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ProviderProtocolError(
                    f"Ollama streamed response line {line_number} was not valid JSON."
                ) from exc
            if not isinstance(event, dict):
                raise ProviderProtocolError(
                    f"Ollama streamed response line {line_number} must be a JSON object."
                )
            events.append(dict(event))
    else:
        if not isinstance(single, dict):
            raise ProviderProtocolError("Ollama response envelope must be a JSON object.")
        events.append(dict(single))

    if not events:
        raise ProviderProtocolError("Ollama response contained no JSON events.")
    for index, event in enumerate(events, start=1):
        if "error" in event:
            raise ProviderUnavailable(
                f"Ollama returned an error event: {event.get('error')}",
                details={"event_index": index, "event": event},
            )
    if not events[-1].get("done", False):
        raise ProviderProtocolError("Ollama streamed response did not finish with done=true.")
    if any(event.get("done", False) for event in events[:-1]):
        raise ProviderProtocolError("Ollama streamed response continued after done=true.")

    content_parts: List[str] = []
    for index, event in enumerate(events, start=1):
        model_value = event.get("model")
        if not isinstance(model_value, str) or not model_value:
            raise ProviderProtocolError(f"Ollama streamed event {index} is missing model identity.")
        if model_value != expected_model:
            raise ProviderProtocolError(
                f"Ollama streamed event {index} returned model {model_value!r}; requested {expected_model!r}."
            )
        message = event.get("message")
        if message is None:
            continue
        if not isinstance(message, dict):
            raise ProviderProtocolError(f"Ollama streamed event {index} message must be an object.")
        content = message.get("content", "")
        if not isinstance(content, str):
            raise ProviderProtocolError(f"Ollama streamed event {index} content must be text.")
        content_parts.append(content)
    final = dict(events[-1])
    final_message = dict(final.get("message") or {})
    final_message["content"] = "".join(content_parts)
    final["message"] = final_message
    return final, len(events)


class OllamaProvider:
    def __init__(
        self,
        provider_id: str,
        base_url: str,
        models: Mapping[str, str],
        timeout_seconds: float = 1200,
        connect_timeout_seconds: float = 30,
        idle_timeout_seconds: float = 400,
        first_byte_timeout_seconds: float = 900,
        max_request_bytes: int = 32 * 1024 * 1024,
        max_response_bytes: int = 16 * 1024 * 1024,
        high_risk_allowed: bool = False,
        allow_sensitive_payload: bool = True,
    ):
        self.provider_id = provider_id
        self.base_url = _validate_loopback_base_url(base_url)
        self.models = dict(models)
        self.timeout_seconds = float(timeout_seconds)
        self.connect_timeout_seconds = float(connect_timeout_seconds)
        self.idle_timeout_seconds = float(idle_timeout_seconds)
        self.first_byte_timeout_seconds = float(first_byte_timeout_seconds)
        self.max_request_bytes = int(max_request_bytes)
        self.max_response_bytes = int(max_response_bytes)
        if self.timeout_seconds <= 0 or self.connect_timeout_seconds <= 0 or self.idle_timeout_seconds <= 0 or self.first_byte_timeout_seconds <= 0:
            raise ValueError("Provider timeouts must be positive.")
        if self.max_request_bytes < 1 or self.max_response_bytes < 1:
            raise ValueError("Provider byte boundaries must be positive.")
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
        images: Sequence[bytes] = (),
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
        if purpose in {"decision", "implementation"}:
            # Ollama already receives the exact closed schema through the top-level format field.
            # Repeating it inside bounded decision or implementation prompts wastes scarce local
            # context and can leave too few tokens to finish the JSON object.
            grounded_system_prompt = (
                f"{system_prompt.rstrip()}\n\n"
                "Return exactly one JSON object matching the supplied response schema. "
                "Do not add prose, markdown, code fences, or wrapper objects."
            )
        else:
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
                repair_hint = _compact_protocol_repair_hint(
                    last_protocol_error or ProviderProtocolError(
                        "The previous response violated the response contract."
                    )
                )
                prompt += (
                    "\n\nThis is the single protocol-repair retry. "
                    f"The previous response failed deterministic validation: {repair_hint} "
                    "Correct only that issue using the supplied closed schema, preserve supported facts where possible, "
                    "omit any fact that cannot be corrected from the numbered records, and return the required root keys directly with nothing else."
                )
            options: Dict[str, Any] = {"temperature": 0}
            if purpose in {"selection", "facts", "decision"}:
                # Evidence selection, numbered facts, and bounded decisions must remain fully visible
                # instead of silently falling back to a roughly 2K-token context.
                options["num_ctx"] = DEFAULT_DECISION_NUM_CTX
            if purpose == "implementation":
                options["num_ctx"] = DEFAULT_IMPLEMENTATION_NUM_CTX
            if purpose == "facts":
                # Bound local generation after the response schema has bounded fact count and claim length.
                options["num_predict"] = DEFAULT_FACT_NUM_PREDICT
            if purpose == "decision":
                # The decision schema is output-bounded; prevent an unnecessarily long local generation.
                options["num_predict"] = DEFAULT_DECISION_NUM_PREDICT
            if purpose == "implementation":
                # Bounded line edits are small; reserve enough output for one strict object without
                # allowing whole-file generations.
                options["num_predict"] = DEFAULT_IMPLEMENTATION_NUM_PREDICT
            if purpose == "visual":
                # Keep visual requests bounded and deterministic just like implementation output.
                options["num_ctx"] = DEFAULT_IMPLEMENTATION_NUM_CTX
                options["num_predict"] = DEFAULT_VISUAL_NUM_PREDICT
            user_message: Dict[str, Any] = {
                "role": "user",
                "content": json.dumps(user_payload, ensure_ascii=False),
            }
            encoded_images: List[str] = []
            image_manifest: List[Dict[str, Any]] = []
            for index, image in enumerate(images, start=1):
                if not isinstance(image, (bytes, bytearray)):
                    raise ProviderProtocolError("Visual provider images must be raw bytes.")
                raw_image = bytes(image)
                if not raw_image:
                    raise ProviderProtocolError("Visual provider images must not be empty.")
                encoded_images.append(base64.b64encode(raw_image).decode("ascii"))
                image_manifest.append({
                    "index": index,
                    "bytes": len(raw_image),
                    "sha256": sha256_bytes(raw_image),
                })
            if encoded_images:
                user_message["images"] = encoded_images
                atomic_write_json(call_dir / "image-input-manifest.json", {
                    "schema": "workspace-v7-ollama-image-input-manifest-1",
                    "created_utc": utc_now(),
                    "purpose": purpose,
                    "model": model,
                    "image_count": len(image_manifest),
                    "images": image_manifest,
                })

            request_payload = {
                "model": model,
                # Every Workspace provider call is a strict structured-output transaction.
                # Disable model reasoning traces at the Ollama API boundary so thinking-capable
                # models emit the contracted JSON content instead of spending the transport
                # budget on message.thinking events. This must remain a top-level API field.
                "think": False,
                "stream": True,
                "format": schema,
                "messages": [
                    {"role": "system", "content": prompt},
                    user_message,
                ],
                "options": options,
            }
            request_bytes = canonical_json_bytes(request_payload)
            request_sha = sha256_bytes(request_bytes)
            if purpose == "decision":
                decision_boundary = DEFAULT_DECISION_REQUEST_MAX_BYTES
            elif purpose == "implementation":
                decision_boundary = DEFAULT_IMPLEMENTATION_REQUEST_MAX_BYTES
            else:
                decision_boundary = self.max_request_bytes
            if len(request_bytes) > decision_boundary:
                boundary_record = {
                    "status": "BLOCKED_PROVIDER_PROTOCOL",
                    "kind": "request_too_large",
                    "attempt": attempt,
                    "request_sha256": request_sha,
                    "request_bytes": len(request_bytes),
                    "max_request_bytes": decision_boundary,
                }
                atomic_write_json(attempt_dir / "request-boundary-error.json", boundary_record)
                atomic_write_json(
                    call_dir / "attempt-summary.json",
                    {"attempts": [*attempts, boundary_record], "status": "BLOCKED_PROVIDER_PROTOCOL"},
                )
                raise ProviderProtocolError(
                    "Provider request exceeds the configured byte boundary.",
                    details=boundary_record,
                )
            atomic_write_bytes(attempt_dir / "request.raw.json", request_bytes)
            atomic_write_json(attempt_dir / "request.json", request_payload)
            live_event(
                "LOCAL MODEL",
                "request started" if attempt == 1 else "protocol repair started",
                f"{model} / {purpose}; request={len(request_bytes)} bytes; attempt={attempt}/2",
                data={
                    "provider_id": self.provider_id,
                    "model": model,
                    "purpose": purpose,
                    "attempt": attempt,
                    "request_bytes": len(request_bytes),
                    "call_dir": str(call_dir),
                },
            )

            def _live_transport_progress(progress: Mapping[str, Any]) -> None:
                phase_name = str(progress.get("phase", ""))
                if phase_name == "headers":
                    live_event(
                        "LOCAL MODEL",
                        "connection established",
                        f"{model} / {purpose}; waiting for streamed JSON",
                    )
                    return
                live_model_stream(
                    purpose=purpose,
                    model=model,
                    elapsed_seconds=float(progress.get("elapsed_seconds", 0.0)),
                    response_bytes=int(progress.get("response_bytes", 0)),
                    event_count=int(progress.get("event_count", 0)),
                    final=bool(progress.get("final", False)),
                )

            try:
                transport = _post_json_bounded(
                    f"{self.base_url}/api/chat",
                    request_bytes,
                    connect_timeout=self.connect_timeout_seconds,
                    idle_timeout=self.idle_timeout_seconds,
                    first_byte_timeout=self.first_byte_timeout_seconds,
                    wall_timeout=self.timeout_seconds,
                    max_response_bytes=self.max_response_bytes,
                    progress_callback=_live_transport_progress,
                )
            except _HttpTransportFailure as exc:
                record = _transport_record(
                    exc,
                    request_sha256=request_sha,
                    request_bytes=len(request_bytes),
                    provider_id=self.provider_id,
                    requested_model=model,
                    purpose=purpose,
                )
                if exc.partial_body:
                    partial_path = attempt_dir / "response-envelope.partial.bin"
                    atomic_write_bytes(partial_path, exc.partial_body)
                    record["partial_response_path"] = str(partial_path)
                atomic_write_json(attempt_dir / "transport-error.json", record)
                atomic_write_json(call_dir / "attempt-summary.json", {"attempts": [record], "status": "BLOCKED_PROVIDER_UNAVAILABLE"})
                if exc.status == 429:
                    raise ProviderQuota(
                        f"Ollama provider quota/rate limit reached: {self.provider_id}",
                        details=record,
                    ) from exc
                raise ProviderUnavailable(
                    f"Ollama transport unavailable at {self.base_url}: {exc}",
                    details=record,
                ) from exc
            raw = transport.body
            if transport.status == 429:
                record = {
                    "status": "BLOCKED_QUOTA",
                    "kind": "http_429",
                    "http_status": transport.status,
                    "headers": transport.headers,
                    "response_bytes": len(raw),
                    "response_sha256": sha256_bytes(raw),
                    "request_sha256": request_sha,
                    "request_bytes": len(request_bytes),
                }
                atomic_write_bytes(attempt_dir / "response-envelope.raw.json", raw)
                atomic_write_json(attempt_dir / "transport-error.json", record)
                atomic_write_json(call_dir / "attempt-summary.json", {"attempts": [record], "status": "BLOCKED_QUOTA"})
                raise ProviderQuota(f"Ollama provider quota/rate limit reached: {self.provider_id}", details=record)
            if transport.status < 200 or transport.status >= 300:
                record = {
                    "status": "BLOCKED_PROVIDER_UNAVAILABLE",
                    "kind": "http_status",
                    "http_status": transport.status,
                    "reason": transport.reason,
                    "headers": transport.headers,
                    "response_bytes": len(raw),
                    "response_sha256": sha256_bytes(raw),
                    "request_sha256": request_sha,
                    "request_bytes": len(request_bytes),
                }
                atomic_write_bytes(attempt_dir / "response-envelope.raw.json", raw)
                atomic_write_json(attempt_dir / "transport-error.json", record)
                atomic_write_json(call_dir / "attempt-summary.json", {"attempts": [record], "status": "BLOCKED_PROVIDER_UNAVAILABLE"})
                raise ProviderUnavailable(
                    f"Ollama HTTP failure {transport.status}: {self.provider_id}",
                    details=record,
                )

            raw_sha = sha256_bytes(raw)
            raw_path = attempt_dir / "response-envelope.raw.ndjson"
            atomic_write_bytes(raw_path, raw)
            content_path: Optional[Path] = None
            non_retryable_protocol = False
            try:
                envelope, event_count = _decode_ollama_response(raw, expected_model=model)
                content = envelope["message"]["content"]
                content_path = attempt_dir / "response-content.txt"
                atomic_write_text(content_path, content)
                if str(envelope.get("done_reason", "")).casefold() == "length":
                    non_retryable_protocol = True
                    raise ProviderProtocolError(
                        "Ollama exhausted the configured context/output capacity before completing JSON.",
                        details={
                            "kind": "generation_length_exhausted",
                            "prompt_eval_count": envelope.get("prompt_eval_count"),
                            "eval_count": envelope.get("eval_count"),
                            "num_ctx": options.get("num_ctx"),
                            "num_predict": options.get("num_predict"),
                            "done_reason": envelope.get("done_reason"),
                        },
                    )
                raw_payload = _parse_json_content(content)
                payload, controller_normalization = _controller_owned_decision_normalization(
                    raw_payload,
                    response_contract,
                    purpose=purpose,
                )
                if controller_normalization is not None:
                    atomic_write_json(
                        attempt_dir / "controller-normalization.json",
                        controller_normalization,
                    )
                    live_event(
                        "DECIDE",
                        "owner finish checklist sealed",
                        (
                            "The controller restored the exact owner checklist; "
                            f"model items={controller_normalization.get('model_item_count')}; "
                            f"sealed items={controller_normalization.get('controller_item_count')}"
                        ),
                        data=controller_normalization,
                    )
                _validate_response_contract(payload, response_contract)
                actual_model = str(envelope.get("model") or model)
                if actual_model != model:
                    raise ProviderProtocolError(
                        f"Ollama returned unexpected model {actual_model!r}; requested {model!r}."
                    )
                atomic_write_json(
                    attempt_dir / "response-envelope.json",
                    {
                        "attempt": attempt,
                        "raw_sha256": raw_sha,
                        "bytes": len(raw),
                        "event_count": event_count,
                        "stream": True,
                        "requested_model": model,
                        "actual_model": actual_model,
                        "purpose": purpose,
                        "duration_seconds": transport.duration_seconds,
                    },
                )
            except ProviderUnavailable as exc:
                server_record = {
                    "status": "BLOCKED_PROVIDER_UNAVAILABLE",
                    "kind": "ollama_error_event",
                    "message": str(exc),
                    "provider_id": self.provider_id,
                    "requested_model": model,
                    "purpose": purpose,
                    "raw_sha256": raw_sha,
                    "raw_response_path": str(raw_path),
                    "duration_seconds": transport.duration_seconds,
                    "details": exc.details,
                }
                atomic_write_json(attempt_dir / "server-error.json", server_record)
                atomic_write_json(call_dir / "attempt-summary.json", {"attempts": [server_record], "status": "BLOCKED_PROVIDER_UNAVAILABLE"})
                raise ProviderUnavailable(
                    f"Ollama server error for {model!r} during {purpose}: {exc}",
                    details=server_record,
                ) from exc
            except (KeyError, TypeError) as exc:
                protocol_error = ProviderProtocolError("Ollama response envelope is invalid.")
                protocol_error.__cause__ = exc
            except ProviderProtocolError as exc:
                protocol_error = exc
            else:
                attempts.append({
                    "attempt": attempt,
                    "status": "PASS",
                    "raw_sha256": raw_sha,
                    "raw_response_path": str(raw_path),
                    "response_content_path": str(content_path) if content_path else None,
                    "event_count": event_count,
                    "duration_seconds": transport.duration_seconds,
                    "provider_id": self.provider_id,
                    "requested_model": model,
                    "purpose": purpose,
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
                        "total_duration": envelope.get("total_duration"),
                        "load_duration": envelope.get("load_duration"),
                        "prompt_eval_duration": envelope.get("prompt_eval_duration"),
                        "eval_duration": envelope.get("eval_duration"),
                    },
                    created_utc=utc_now(),
                    raw_sha256=raw_sha,
                )
                atomic_write_json(call_dir / "attempt-summary.json", {"attempts": attempts, "status": "PASS"})
                atomic_write_json(call_dir / "validated-response.json", asdict(result))
                live_event(
                    "LOCAL MODEL",
                    "validated response",
                    f"{actual_model} / {purpose}; strict schema PASS; {event_count} events; {transport.duration_seconds:.1f}s",
                    data={
                        "provider_id": self.provider_id,
                        "model": actual_model,
                        "purpose": purpose,
                        "attempt": attempt,
                        "event_count": event_count,
                        "duration_seconds": transport.duration_seconds,
                        "raw_sha256": raw_sha,
                    },
                )
                return result

            last_protocol_error = protocol_error
            error_record = {
                "attempt": attempt,
                "status": "BLOCKED_PROVIDER_PROTOCOL",
                "message": str(protocol_error),
                "raw_sha256": raw_sha,
                "raw_response_path": str(raw_path),
                "response_content_path": str(content_path) if content_path else None,
                "provider_id": self.provider_id,
                "requested_model": model,
                "purpose": purpose,
                "duration_seconds": transport.duration_seconds,
                "details": protocol_error.details,
            }
            attempts.append(error_record)
            atomic_write_json(attempt_dir / "protocol-error.json", error_record)
            atomic_write_json(
                call_dir / "attempt-summary.json",
                {"attempts": attempts, "status": "RETRYING_PROVIDER_PROTOCOL"},
            )
            live_event(
                "LOCAL MODEL",
                "response rejected",
                f"{model} / {purpose}; {protocol_error}; attempt={attempt}/2",
                data={"purpose": purpose, "model": model, "attempt": attempt, "details": protocol_error.details},
            )
            if non_retryable_protocol:
                break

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
        images: Sequence[bytes] = (),
    ) -> ProviderResponse:
        del images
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
