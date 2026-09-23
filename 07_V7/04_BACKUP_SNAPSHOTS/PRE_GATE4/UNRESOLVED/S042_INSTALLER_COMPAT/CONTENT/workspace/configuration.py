"""Strict configuration loading and provider construction without persisting credentials."""

from __future__ import annotations

from dataclasses import fields
from pathlib import Path
from typing import Any, Dict, Iterable, Mapping, Optional, Sequence, Type, TypeVar

from .errors import ContractError, ProviderUnavailable
from .io_utils import load_json, normalize_relative_path
from .models import ProjectProfile, TaskRequest
from .process_runner import ProcessRunner
from .providers import (
    ExternalProcessProvider,
    OllamaProvider,
    OpenAICompatibleProvider,
    ProviderRouter,
    StructuredProvider,
)

T = TypeVar("T")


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


def build_provider_router(config: Mapping[str, Any], runner: Optional[ProcessRunner] = None) -> ProviderRouter:
    runner = runner or ProcessRunner()
    providers: list[StructuredProvider] = []
    seen: set[str] = set()
    for raw in config.get("providers", []):
        if not isinstance(raw, dict):
            raise ContractError("Each provider configuration must be an object.")
        provider_id = str(raw.get("id", "")).strip()
        provider_type = str(raw.get("type", "")).strip()
        if not provider_id or provider_id in seen:
            raise ContractError(f"Provider ID is empty or duplicated: {provider_id!r}")
        seen.add(provider_id)
        common = {
            "provider_id": provider_id,
            "high_risk_allowed": bool(raw.get("high_risk_allowed", False)),
        }
        models = raw.get("models") or {}
        if not isinstance(models, dict):
            raise ContractError(f"Provider models must be an object: {provider_id}")
        if provider_type == "openai-compatible":
            api_key_env = str(raw.get("api_key_env", "")).strip()
            base_url = str(raw.get("base_url", "")).strip()
            if not api_key_env:
                raise ContractError(f"Provider {provider_id} requires api_key_env, not a literal secret.")
            if not base_url:
                raise ContractError(f"Provider {provider_id} requires a non-empty base_url.")
            providers.append(OpenAICompatibleProvider(
                **common,
                base_url=base_url,
                api_key_env=api_key_env,
                models=models,
                allowed_actual_models=raw.get("allowed_actual_models") or {},
                timeout_seconds=float(raw.get("timeout_seconds", 600)),
                allow_sensitive_payload=bool(raw.get("allow_sensitive_payload", False)),
            ))
        elif provider_type == "ollama":
            providers.append(OllamaProvider(
                **common,
                base_url=str(raw.get("base_url", "http://127.0.0.1:11434")).strip(),
                models=models,
                timeout_seconds=float(raw.get("timeout_seconds", 1200)),
                allow_sensitive_payload=bool(raw.get("allow_sensitive_payload", True)),
            ))
        elif provider_type == "external-process":
            argv = raw.get("argv")
            if not isinstance(argv, list) or not argv or any(not isinstance(item, str) for item in argv):
                raise ContractError(f"External provider {provider_id} requires an argv array.")
            joined_argv = "\n".join(argv)
            if "{request}" not in joined_argv or "{response}" not in joined_argv:
                raise ContractError(
                    f"External provider {provider_id} argv must contain both {{request}} and {{response}} placeholders."
                )
            providers.append(ExternalProcessProvider(
                **common,
                argv_template=argv,
                requested_model=str(raw.get("requested_model", "external")).strip(),
                runner=runner,
                allow_sensitive_payload=bool(raw.get("allow_sensitive_payload", False)),
            ))
        else:
            raise ContractError(f"Unsupported provider type {provider_type!r}: {provider_id}")

    routes: Dict[str, Sequence[str]] = {}
    for purpose, route in (config.get("routes") or {}).items():
        if not isinstance(route, list) or not route or any(not isinstance(item, str) for item in route):
            raise ContractError(f"Provider route {purpose!r} must be a non-empty string array.")
        routes[str(purpose)] = list(route)
    if not providers or not routes:
        raise ProviderUnavailable("At least one provider and one purpose route are required.")
    unknown_route_ids = sorted({provider_id for route in routes.values() for provider_id in route}.difference(seen))
    if unknown_route_ids:
        raise ContractError(f"Provider routes reference unknown IDs: {unknown_route_ids}")
    return ProviderRouter(providers, routes)
