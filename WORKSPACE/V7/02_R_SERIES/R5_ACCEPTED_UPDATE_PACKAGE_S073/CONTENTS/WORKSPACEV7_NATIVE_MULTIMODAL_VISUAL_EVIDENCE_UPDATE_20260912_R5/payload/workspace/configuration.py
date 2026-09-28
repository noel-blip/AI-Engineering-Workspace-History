"""Strict local-only configuration loading and Ollama provider construction."""

from __future__ import annotations

from dataclasses import fields
import re
from pathlib import Path
from typing import Any, Dict, Mapping, Optional, Sequence, Type, TypeVar

from .constants import EVIDENCE_ROLE_NAMES
from .errors import ContractError, ProviderUnavailable
from .io_utils import load_json, normalize_relative_path
from .models import ProjectProfile, TaskRequest
from .process_runner import ProcessRunner
from .providers import OllamaProvider, ProviderRouter, StructuredProvider

T = TypeVar("T")

_REQUIRED_PURPOSES = {"selection", "facts", "decision", "implementation", "review"}
_OPTIONAL_PURPOSES = {"visual"}
_HIGH_RISK_PURPOSES = {"decision", "implementation", "review"}
_PROVIDER_KEYS = {
    "id",
    "type",
    "base_url",
    "models",
    "timeout_seconds",
    "connect_timeout_seconds",
    "idle_timeout_seconds",
    "first_byte_timeout_seconds",
    "max_request_bytes",
    "max_response_bytes",
    "high_risk_allowed",
    "allow_sensitive_payload",
}


def _strict_dataclass(data: Mapping[str, Any], cls: Type[T]) -> T:
    allowed = {field.name for field in fields(cls)}
    unknown = sorted(set(data).difference(allowed))
    if unknown:
        raise ContractError(f"Unsupported {cls.__name__} keys: {unknown}")
    try:
        return cls(**dict(data))
    except TypeError as exc:
        raise ContractError(f"Invalid {cls.__name__}: {exc}") from exc


def load_project_profile(path: Path | str) -> ProjectProfile:
    data = load_json(path)
    if not isinstance(data, dict):
        raise ContractError("Project profile must be one JSON object.")
    profile = _strict_dataclass(data, ProjectProfile)
    if not profile.project_id.strip() or not profile.project_root.strip():
        raise ContractError("Project profile requires project_id and project_root.")
    if profile.build_wrapper:
        normalize_relative_path(profile.build_wrapper)
    for collection in (
        profile.source_roots,
        profile.document_paths,
        profile.artifact_paths,
    ):
        for value in collection:
            if value not in ("", "."):
                normalize_relative_path(value)
    if profile.project_type not in {"android-existing", "android-new", "generic-git"}:
        raise ContractError(f"Unsupported project_type: {profile.project_type}")
    return profile


def load_task_request(path: Path | str) -> TaskRequest:
    data = load_json(path)
    if not isinstance(data, dict):
        raise ContractError("Task request must be one JSON object.")
    request = _strict_dataclass(data, TaskRequest)
    if not request.task_id.strip() or not request.project_id.strip() or not request.goal.strip():
        raise ContractError("Task request requires task_id, project_id, and goal.")
    if request.max_selected_files < 1 or request.max_selected_bytes < 1:
        raise ContractError("Evidence boundaries must be positive.")
    normalized_roles = [str(role).strip().casefold() for role in request.requested_roles]
    if any(not role for role in normalized_roles):
        raise ContractError("requested_roles contains an empty evidence role.")
    if len(set(normalized_roles)) != len(normalized_roles):
        raise ContractError("requested_roles contains duplicates.")
    unknown_roles = sorted(set(normalized_roles).difference(EVIDENCE_ROLE_NAMES))
    if unknown_roles:
        raise ContractError(
            f"requested_roles contains unsupported evidence roles: {unknown_roles}; "
            f"allowed={sorted(EVIDENCE_ROLE_NAMES)}"
        )
    normalized_adopt = [normalize_relative_path(value) for value in request.adopt_existing_paths]
    if len(set(normalized_adopt)) != len(normalized_adopt):
        raise ContractError("adopt_existing_paths contains duplicates.")
    hash_pattern = re.compile(r"^[0-9a-fA-F]{64}$")
    if request.required_git_head and not re.fullmatch(r"[0-9a-fA-F]{40,64}", request.required_git_head):
        raise ContractError("required_git_head must be a full hexadecimal Git object ID.")
    if request.required_status_sha256 and not hash_pattern.fullmatch(request.required_status_sha256):
        raise ContractError("required_status_sha256 must be one SHA-256 value.")
    for relative, expected in request.required_file_sha256.items():
        normalize_relative_path(relative)
        if not hash_pattern.fullmatch(str(expected)):
            raise ContractError(f"required_file_sha256 contains an invalid SHA-256 value: {relative}")
    if request.apply_verified_state and not request.commit_verified_state:
        raise ContractError(
            "apply_verified_state requires commit_verified_state so closure is atomic, target-only, and resumably recognizable."
        )
    return request


def load_workspace_config(path: Path | str) -> Dict[str, Any]:
    data = load_json(path)
    if not isinstance(data, dict):
        raise ContractError("Workspace configuration must be one JSON object.")
    allowed = {
        "runtime_root",
        "providers",
        "routes",
        "commit_verified_state",
        "apply_verified_state",
    }
    unknown = sorted(set(data).difference(allowed))
    if unknown:
        raise ContractError(f"Unsupported workspace configuration keys: {unknown}")
    if not isinstance(data.get("providers", []), list):
        raise ContractError("providers must be an array.")
    if not isinstance(data.get("routes", {}), dict):
        raise ContractError("routes must be an object.")
    return data


def _configured_model(provider: Mapping[str, Any], purpose: str) -> str:
    models = provider["models"]
    return str(models.get(purpose) or models.get("default") or "").strip()


def build_provider_router(config: Mapping[str, Any], runner: Optional[ProcessRunner] = None) -> ProviderRouter:
    """Build an Ollama-only router and reject any external-provider architecture."""

    del runner  # Kept in the signature for orchestrator compatibility; local HTTP calls need no process runner.
    providers: list[StructuredProvider] = []
    provider_records: Dict[str, Dict[str, Any]] = {}

    for raw_value in config.get("providers", []):
        if not isinstance(raw_value, dict):
            raise ContractError("Each provider configuration must be an object.")
        raw = dict(raw_value)
        unknown_keys = sorted(set(raw).difference(_PROVIDER_KEYS))
        if unknown_keys:
            raise ContractError(f"Unsupported local provider keys: {unknown_keys}")
        provider_id = str(raw.get("id", "")).strip()
        provider_type = str(raw.get("type", "")).strip()
        if not provider_id or provider_id in provider_records:
            raise ContractError(f"Provider ID is empty or duplicated: {provider_id!r}")
        if provider_type != "ollama":
            raise ContractError(
                f"Workspace V7 local-only accepts provider type 'ollama' only; rejected {provider_type!r}: {provider_id}"
            )
        base_url = str(raw.get("base_url", "http://127.0.0.1:11434")).strip()
        if not base_url:
            raise ContractError(f"Local provider {provider_id} requires a non-empty base_url.")
        models = raw.get("models") or {}
        if not isinstance(models, dict) or not models:
            raise ContractError(f"Local provider models must be a non-empty object: {provider_id}")
        if any(not isinstance(key, str) or not isinstance(value, str) or not value.strip() for key, value in models.items()):
            raise ContractError(f"Every local model mapping must contain non-empty string keys and values: {provider_id}")
        high_risk_allowed = bool(raw.get("high_risk_allowed", False))
        allow_sensitive_payload = bool(raw.get("allow_sensitive_payload", True))
        provider_record = {
            "id": provider_id,
            "type": provider_type,
            "base_url": base_url,
            "models": dict(models),
            "timeout_seconds": float(raw.get("timeout_seconds", 1200)),
            "connect_timeout_seconds": float(raw.get("connect_timeout_seconds", 30)),
            "idle_timeout_seconds": float(raw.get("idle_timeout_seconds", 400)),
            "first_byte_timeout_seconds": float(raw.get("first_byte_timeout_seconds", 900)),
            "max_request_bytes": int(raw.get("max_request_bytes", 32 * 1024 * 1024)),
            "max_response_bytes": int(raw.get("max_response_bytes", 16 * 1024 * 1024)),
            "high_risk_allowed": high_risk_allowed,
            "allow_sensitive_payload": allow_sensitive_payload,
        }
        if any(provider_record[key] <= 0 for key in (
            "timeout_seconds", "connect_timeout_seconds", "idle_timeout_seconds", "first_byte_timeout_seconds",
            "max_request_bytes", "max_response_bytes",
        )):
            raise ContractError(f"Local provider timeouts and byte boundaries must be positive: {provider_id}")
        provider_records[provider_id] = provider_record
        try:
            providers.append(OllamaProvider(
                provider_id=provider_id,
                base_url=base_url,
                models=models,
                timeout_seconds=provider_record["timeout_seconds"],
                connect_timeout_seconds=provider_record["connect_timeout_seconds"],
                idle_timeout_seconds=provider_record["idle_timeout_seconds"],
                first_byte_timeout_seconds=provider_record["first_byte_timeout_seconds"],
                max_request_bytes=provider_record["max_request_bytes"],
                max_response_bytes=provider_record["max_response_bytes"],
                high_risk_allowed=high_risk_allowed,
                allow_sensitive_payload=allow_sensitive_payload,
            ))
        except ValueError as exc:
            raise ContractError(f"Invalid local provider configuration {provider_id}: {exc}") from exc

    routes_raw = config.get("routes") or {}
    routes: Dict[str, Sequence[str]] = {}
    unknown_purposes = sorted(set(routes_raw).difference(_REQUIRED_PURPOSES | _OPTIONAL_PURPOSES))
    if unknown_purposes:
        raise ContractError(f"Unsupported local model route purposes: {unknown_purposes}")
    missing_purposes = sorted(_REQUIRED_PURPOSES.difference(routes_raw))
    if missing_purposes:
        raise ContractError(f"Missing required local model routes: {missing_purposes}")
    for purpose, route in routes_raw.items():
        if not isinstance(route, list) or not route or any(not isinstance(item, str) for item in route):
            raise ContractError(f"Provider route {purpose!r} must be a non-empty string array.")
        routes[str(purpose)] = list(route)

    if not providers:
        raise ProviderUnavailable("At least one local Ollama provider is required.")
    unknown_route_ids = sorted({provider_id for route in routes.values() for provider_id in route}.difference(provider_records))
    if unknown_route_ids:
        raise ContractError(f"Provider routes reference unknown IDs: {unknown_route_ids}")

    for purpose, route in routes.items():
        for provider_id in route:
            provider = provider_records[provider_id]
            model = _configured_model(provider, purpose)
            if not model:
                raise ContractError(f"Provider {provider_id} has no model configured for route {purpose!r}.")
            if purpose in _HIGH_RISK_PURPOSES:
                if not provider["high_risk_allowed"]:
                    raise ContractError(f"Provider {provider_id} is not approved for high-risk route {purpose!r}.")
                if not provider["allow_sensitive_payload"]:
                    raise ContractError(
                        f"Local provider {provider_id} must allow complete local evidence for high-risk route {purpose!r}."
                    )

    implementation_models = {
        _configured_model(provider_records[provider_id], "implementation")
        for provider_id in routes["implementation"]
    }
    review_models = {
        _configured_model(provider_records[provider_id], "review")
        for provider_id in routes["review"]
    }
    shared_models = sorted(implementation_models.intersection(review_models))
    if shared_models:
        raise ContractError(
            "Implementation and independent review must use different local model IDs; "
            f"shared={shared_models}"
        )

    return ProviderRouter(providers, routes)
