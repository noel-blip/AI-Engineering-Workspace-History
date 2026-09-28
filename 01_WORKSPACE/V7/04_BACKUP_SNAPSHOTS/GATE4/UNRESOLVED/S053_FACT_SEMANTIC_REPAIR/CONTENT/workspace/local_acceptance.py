"""Owner-machine acceptance for the configured local Ollama models."""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Tuple

from .configuration import build_provider_router, load_workspace_config
from .constants import (
    DEFAULT_FACT_CHUNK_RECORDS,
    DEFAULT_FACT_CLAIM_MAX_CHARS,
    DEFAULT_FACT_MAX_ITEMS,
    DEFAULT_FACT_NUM_PREDICT,
)
from .errors import ProviderProtocolError
from .io_utils import utc_now
from .protocol import fact_response_contract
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
    """Validate each unique local model plus the production-sized facts route."""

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
            "think": False,
        })

    facts_provider_id = router.routes["facts"][0]
    facts_provider = router.providers[facts_provider_id]
    if not isinstance(facts_provider, OllamaProvider):
        raise ProviderProtocolError("Facts acceptance route is not local Ollama.")
    facts_model = facts_provider.model_for("facts")
    production_records = [
        {"record": index, "line": index, "text": f"acceptance-record-{index:03d} " + ("x" * 32) + "\n"}
        for index in range(1, DEFAULT_FACT_CHUNK_RECORDS + 1)
    ]
    expected_fact = {
        "facts": [{"start_record": 1, "end_record": 2, "claim": "Production fact probe passed."}]
    }
    fact_response = facts_provider.call_json(
        purpose="facts",
        system_prompt=(
            "This is a production-sized local fact-extraction acceptance check. "
            "Return exactly the supplied expected JSON object and no other keys."
        ),
        user_payload={
            "instruction": "Return expected_payload exactly after reading every numbered record.",
            "expected_payload": expected_fact,
            "records": production_records,
        },
        response_contract=fact_response_contract(1, len(production_records)),
        call_dir=output_root / "production-fact-probe",
    )
    if fact_response.payload != expected_fact:
        raise ProviderProtocolError(
            f"Local facts model {facts_model!r} did not return the exact production fact probe payload.",
            details={"payload": fact_response.payload, "expected": expected_fact},
        )
    results.append({
        "provider_id": facts_provider_id,
        "base_url": facts_provider.base_url,
        "model": facts_model,
        "roles": ["facts"],
        "probe_schema": "production-sized-fact-extraction",
        "actual_model": fact_response.actual_model,
        "status": "PASS",
        "response_sha256": fact_response.raw_sha256,
        "think": False,
    })

    return {
        "schema": "workspace-v7-local-model-acceptance-7",
        "created_utc": utc_now(),
        "config": str(Path(config_path).resolve()),
        "model_count": len(identities),
        "probe_count": len(results),
        "fact_record_cap": DEFAULT_FACT_CHUNK_RECORDS,
        "structured_thinking": "disabled",
        "fact_output_max_items": DEFAULT_FACT_MAX_ITEMS,
        "fact_claim_max_chars": DEFAULT_FACT_CLAIM_MAX_CHARS,
        "fact_num_predict": DEFAULT_FACT_NUM_PREDICT,
        "deterministic_fact_semantics": [
            "ascending_record_range",
            "non_blank_claim",
            "unique_fact_identity",
            "single_exact_error_protocol_repair",
        ],
        "models": results,
        "status": "PASS",
    }
