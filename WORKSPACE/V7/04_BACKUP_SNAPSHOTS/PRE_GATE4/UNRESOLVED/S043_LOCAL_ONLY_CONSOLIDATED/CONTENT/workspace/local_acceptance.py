"""Owner-machine acceptance for the configured local Ollama models."""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Tuple

from .configuration import build_provider_router, load_workspace_config
from .errors import ProviderProtocolError
from .io_utils import utc_now
from .providers import OllamaProvider

_PROBE_CONTRACT = {
    "required": ["status"],
    "allowed": ["status"],
    "types": {"status": "string"},
}


def validate_local_models(config_path: Path | str, output_dir: Path | str) -> Dict[str, Any]:
    """Call every unique configured Ollama model once through the real provider adapter."""

    config = load_workspace_config(config_path)
    router = build_provider_router(config)
    output_root = Path(output_dir).resolve()
    output_root.mkdir(parents=True, exist_ok=True)

    identities: Dict[Tuple[str, str], Dict[str, Any]] = {}
    roles: Dict[Tuple[str, str], List[str]] = defaultdict(list)
    for purpose, provider_ids in router.routes.items():
        for provider_id in provider_ids:
            provider = router.providers[provider_id]
            if not isinstance(provider, OllamaProvider):
                raise ProviderProtocolError(f"Non-local provider reached local acceptance: {provider_id}")
            model = provider.model_for(purpose)
            key = (provider_id, model)
            identities.setdefault(key, {"provider": provider, "probe_purpose": purpose})
            if purpose not in roles[key]:
                roles[key].append(purpose)

    results = []
    for index, ((provider_id, model), record) in enumerate(sorted(identities.items()), start=1):
        provider: OllamaProvider = record["provider"]
        purpose = str(record["probe_purpose"])
        response = provider.call_json(
            purpose=purpose,
            system_prompt=(
                "This is a local structured-protocol acceptance check. Return exactly one JSON object "
                "with exactly one key named status and the string value MODEL_OK. Return no other keys."
            ),
            user_payload={"instruction": "Return status MODEL_OK", "model_under_test": model},
            response_contract=_PROBE_CONTRACT,
            call_dir=output_root / f"model-{index}-{provider_id}",
        )
        if response.payload != {"status": "MODEL_OK"}:
            raise ProviderProtocolError(
                f"Local model {model!r} did not return the exact acceptance payload.",
                details={"payload": response.payload},
            )
        results.append({
            "provider_id": provider_id,
            "base_url": provider.base_url,
            "model": model,
            "roles": sorted(roles[(provider_id, model)]),
            "actual_model": response.actual_model,
            "status": "PASS",
            "response_sha256": response.raw_sha256,
        })

    return {
        "schema": "workspace-v7-local-model-acceptance-1",
        "created_utc": utc_now(),
        "config": str(Path(config_path).resolve()),
        "model_count": len(results),
        "models": results,
        "status": "PASS",
    }
