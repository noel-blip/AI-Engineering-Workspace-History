"""Owner-machine acceptance for the configured local Ollama models."""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Tuple

from .configuration import build_provider_router, load_workspace_config
from .errors import ProviderProtocolError
from .io_utils import utc_now
from .providers import OllamaProvider

_DECISION_PROBE_CONTRACT = {
    "required": ["status", "target_paths"],
    "allowed": ["status", "target_paths"],
    "types": {"status": "string", "target_paths": "array"},
}
_IMPLEMENTATION_PROBE_CONTRACT = {
    "required": ["changes"],
    "allowed": ["changes"],
    "types": {"changes": "array"},
}

_DECISION_EXPECTED = {
    "status": "READY_FOR_IMPLEMENTATION",
    "target_paths": ["adopted.txt", "main.txt"],
}
_IMPLEMENTATION_EXPECTED = {
    "changes": [{
        "path": "adopted.txt",
        "action": "ADOPT",
        "rationale_fact_ids": ["fact-1"],
        "before_sha256": "0123456789abcdef",
    }],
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
        model_roles = sorted(roles[(provider_id, model)])
        if "implementation" in model_roles:
            probe_schema = "owner-authorized-adopt-implementation"
            expected = _IMPLEMENTATION_EXPECTED
            contract = _IMPLEMENTATION_PROBE_CONTRACT
            system_prompt = (
                "This is a local Workspace protocol acceptance check. Return exactly the supplied expected JSON object. "
                "The ADOPT action means preserve the exact current owner bytes; return no replacement content and no other keys."
            )
        else:
            probe_schema = "owner-authorized-adopt-decision"
            expected = _DECISION_EXPECTED
            contract = _DECISION_PROBE_CONTRACT
            system_prompt = (
                "This is a local Workspace protocol acceptance check. Return exactly the supplied expected JSON object. "
                "The owner-authorized adopted path must remain in target_paths. Return no other keys."
            )
        response = provider.call_json(
            purpose=purpose,
            system_prompt=system_prompt,
            user_payload={
                "instruction": "Return expected_payload exactly",
                "model_under_test": model,
                "expected_payload": expected,
            },
            response_contract=contract,
            call_dir=output_root / f"model-{index}-{provider_id}",
        )
        if response.payload != expected:
            raise ProviderProtocolError(
                f"Local model {model!r} did not return the exact {probe_schema} acceptance payload.",
                details={"payload": response.payload, "expected": expected},
            )
        results.append({
            "provider_id": provider_id,
            "base_url": provider.base_url,
            "model": model,
            "roles": model_roles,
            "probe_schema": probe_schema,
            "actual_model": response.actual_model,
            "status": "PASS",
            "response_sha256": response.raw_sha256,
        })

    return {
        "schema": "workspace-v7-local-model-acceptance-2",
        "created_utc": utc_now(),
        "config": str(Path(config_path).resolve()),
        "model_count": len(results),
        "models": results,
        "status": "PASS",
    }
