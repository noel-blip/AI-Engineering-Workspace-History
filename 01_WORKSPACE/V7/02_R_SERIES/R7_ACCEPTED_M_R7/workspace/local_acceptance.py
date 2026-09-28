"""Owner-machine acceptance for the configured local Ollama models."""

from __future__ import annotations

from collections import defaultdict
import sys
from pathlib import Path
from typing import Any, Dict, List, Tuple

from .configuration import build_provider_router, load_workspace_config
from .constants import (
    DEFAULT_DECISION_FACT_MAX_ITEMS,
    DEFAULT_DECISION_NUM_CTX,
    DEFAULT_DECISION_NUM_PREDICT,
    DEFAULT_DECISION_REQUEST_MAX_BYTES,
    DEFAULT_IMPLEMENTATION_NUM_CTX,
    DEFAULT_IMPLEMENTATION_NUM_PREDICT,
    DEFAULT_IMPLEMENTATION_REQUEST_MAX_BYTES,
    DEFAULT_FACT_CHUNK_RECORDS,
    DEFAULT_FACT_CLAIM_MAX_CHARS,
    DEFAULT_FACT_MAX_ITEMS,
    DEFAULT_FACT_NUM_PREDICT,
)
from .errors import ProviderProtocolError
from .io_utils import utc_now
from .models import Fact, TaskRequest
from .protocol import (
    decision_response_contract,
    fact_response_contract,
    implementation_response_contract,
    normalize_review_fact_ids,
    review_prompt_payload,
    review_response_contract,
    review_system_prompt,
    validate_review_response,
)
from .providers import OllamaProvider

_DECISION_PROBE_CONTRACT = {
    "required": ["status", "target_paths"],
    "allowed": ["status", "target_paths"],
    "types": {"status": "string", "target_paths": "array"},
}

_DECISION_EXPECTED = {
    "status": "READY_FOR_IMPLEMENTATION",
    "target_paths": ["adopted.txt", "main.txt"],
}
_IMPLEMENTATION_EXPECTED = {
    "changes": [{
        "path": "main.txt",
        "action": "MODIFY",
        "rationale_fact_ids": ["fact-1"],
        "before_sha256": "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef",
        "line_edits": [{
            "start_line": 2,
            "end_line": 2,
            "replacement_text": "",
        }],
    }],
}



def validate_local_models(config_path: Path | str, output_dir: Path | str) -> Dict[str, Any]:
    """Validate each unique local model while avoiding unnecessary model switch-backs."""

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

    decision_provider_id = router.routes["decision"][0]
    decision_provider = router.providers[decision_provider_id]
    if not isinstance(decision_provider, OllamaProvider):
        raise ProviderProtocolError("Decision acceptance route is not local Ollama.")
    decision_model = decision_provider.model_for("decision")
    decision_key = (decision_provider_id, decision_model)

    facts_provider_id = router.routes["facts"][0]
    facts_provider = router.providers[facts_provider_id]
    if not isinstance(facts_provider, OllamaProvider):
        raise ProviderProtocolError("Facts acceptance route is not local Ollama.")
    facts_model = facts_provider.model_for("facts")
    facts_key = (facts_provider_id, facts_model)

    review_provider_id = router.routes["review"][0]
    review_provider = router.providers[review_provider_id]
    if not isinstance(review_provider, OllamaProvider):
        raise ProviderProtocolError("Review acceptance route is not local Ollama.")
    review_model = review_provider.model_for("review")
    review_key = (review_provider_id, review_model)

    # Run the analysis/decision model group first and finish every production-sized
    # probe for that model before loading another model. This prevents the owner
    # acceptance path from switching qwen2.5 -> qwen3.5 -> qwen2.5 on constrained RAM.
    ordered_keys = sorted(
        identities,
        key=lambda key: (
            0 if key == decision_key else (1 if key == facts_key else (2 if key == review_key else 3)),
            key[0],
            key[1],
        ),
    )

    results: List[Dict[str, Any]] = []

    def progress(message: str) -> None:
        print(f"[LOCAL_MODEL_ACCEPTANCE] {message}", file=sys.stderr, flush=True)

    def run_basic_probe(index: int, key: Tuple[str, str]) -> None:
        provider_id, model = key
        record = identities[key]
        provider: OllamaProvider = record["provider"]
        model_roles = sorted(roles[key])
        if "implementation" in model_roles:
            purpose = "implementation"
            probe_schema = "bounded-line-edit-implementation"
            expected = _IMPLEMENTATION_EXPECTED
            contract = implementation_response_contract(
                "main.txt",
                {"fact-1"},
                target_exists=True,
                before_sha256=_IMPLEMENTATION_EXPECTED["changes"][0]["before_sha256"],
                adopt_authorized=False,
                exact_delete_line_numbers=[2],
            )
            system_prompt = (
                "This is a local Workspace protocol acceptance check. Return exactly the supplied expected JSON object. "
                "The MODIFY action must use the exact bounded line_edits object and no whole-file replacement or other keys."
            )
        else:
            purpose = "decision" if "decision" in model_roles else str(record["probe_purpose"])
            probe_schema = "owner-authorized-adopt-decision"
            expected = _DECISION_EXPECTED
            contract = _DECISION_PROBE_CONTRACT
            system_prompt = (
                "This is a local Workspace protocol acceptance check. Return exactly the supplied expected JSON object. "
                "The owner-authorized adopted path must remain in target_paths. Return no other keys."
            )
        progress(f"basic probe started: model={model}; purpose={purpose}")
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
        progress(f"basic probe passed: model={model}; purpose={purpose}")

    def run_production_decision_probe() -> None:
        decision_fact_ids = [
            f"decision-fact-{index:02d}"
            for index in range(1, DEFAULT_DECISION_FACT_MAX_ITEMS + 1)
        ]
        decision_targets = [
            "app/src/main/kotlin/example/Adopted.kt",
            "app/src/main/kotlin/example/Main.kt",
        ]
        expected_decision = {
            "status": "READY_FOR_IMPLEMENTATION",
            "target_paths": list(decision_targets),
            "approved_paths": list(decision_targets),
            "risks": ["Preserve the adopted file bytes exactly."],
            "desktop_checks": ["Run the exact configured build and verify the expected artifact."],
            "device_steps": [],
            "documentation_targets": [],
            "goal_achieved_condition": ["Every deterministic gate passes."],
            "fact_ids": decision_fact_ids[:4],
            "blockers": [],
        }
        progress(f"production decision probe started: model={decision_model}; facts={len(decision_fact_ids)}")
        response = decision_provider.call_json(
            purpose="decision",
            system_prompt=(
                "This is a production-sized local decision acceptance check. "
                "Read the bounded fact list and return exactly the supplied expected JSON object with no other keys."
            ),
            user_payload={
                "instruction": "Return expected_payload exactly after reading every supplied fact.",
                "expected_payload": expected_decision,
                "facts": [
                    {
                        "fact_id": fact_id,
                        "path": f"app/src/main/kotlin/example/File{index % 4}.kt",
                        "claim": f"Bounded production decision fact {index:02d} proves one exact engineering constraint.",
                    }
                    for index, fact_id in enumerate(decision_fact_ids, start=1)
                ],
            },
            response_contract=decision_response_contract(
                decision_fact_ids,
                decision_targets,
                [],
                ["launch_activity", "manual_observation"],
            ),
            call_dir=output_root / "production-decision-probe",
        )
        request_path = output_root / "production-decision-probe" / "request.raw.json"
        request_bytes = request_path.stat().st_size
        if request_bytes > DEFAULT_DECISION_REQUEST_MAX_BYTES:
            raise ProviderProtocolError(
                "Production decision probe exceeded the capacity-safe request boundary.",
                details={
                    "request_bytes": request_bytes,
                    "max_request_bytes": DEFAULT_DECISION_REQUEST_MAX_BYTES,
                },
            )
        if response.payload != expected_decision:
            raise ProviderProtocolError(
                f"Local decision model {decision_model!r} did not return the exact production decision probe payload.",
                details={"payload": response.payload, "expected": expected_decision},
            )
        results.append({
            "provider_id": decision_provider_id,
            "base_url": decision_provider.base_url,
            "model": decision_model,
            "roles": ["decision"],
            "probe_schema": "production-sized-bounded-decision",
            "actual_model": response.actual_model,
            "status": "PASS",
            "response_sha256": response.raw_sha256,
            "think": False,
            "num_ctx": DEFAULT_DECISION_NUM_CTX,
            "num_predict": DEFAULT_DECISION_NUM_PREDICT,
            "decision_fact_count": len(decision_fact_ids),
            "request_bytes": request_bytes,
            "request_max_bytes": DEFAULT_DECISION_REQUEST_MAX_BYTES,
        })
        progress(f"production decision probe passed: model={decision_model}")

    def run_production_fact_probe() -> None:
        production_records = [
            {"record": index, "line": index, "text": f"acceptance-record-{index:03d} " + ("x" * 32) + "\n"}
            for index in range(1, DEFAULT_FACT_CHUNK_RECORDS + 1)
        ]
        expected_fact = {
            "facts": [{"start_record": 1, "end_record": 2, "claim": "Production fact probe passed."}]
        }
        progress(f"production facts probe started: model={facts_model}; records={len(production_records)}")
        response = facts_provider.call_json(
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
        if response.payload != expected_fact:
            raise ProviderProtocolError(
                f"Local facts model {facts_model!r} did not return the exact production fact probe payload.",
                details={"payload": response.payload, "expected": expected_fact},
            )
        results.append({
            "provider_id": facts_provider_id,
            "base_url": facts_provider.base_url,
            "model": facts_model,
            "roles": ["facts"],
            "probe_schema": "production-sized-fact-extraction",
            "actual_model": response.actual_model,
            "status": "PASS",
            "response_sha256": response.raw_sha256,
            "think": False,
        })
        progress(f"production facts probe passed: model={facts_model}")


    def run_production_review_probe() -> None:
        fact_id = "review-fact-1"
        path = "app/src/main/kotlin/com/music/echo/MainActivity.kt"
        fact = Fact(
            fact_id=fact_id,
            file_key="review-mainactivity",
            start_record=462,
            end_record=462,
            claim="MainActivity.kt includes a temporary high-refresh-rate Log.d diagnostic that must be removed.",
            excerpt_sha256="0" * 64,
        )
        request = TaskRequest(
            task_id="local-review-acceptance",
            project_id="echo-music",
            goal=(
                "Preserve three exact owner-byte ADOPT targets and modify only MainActivity.kt "
                "by removing one temporary high-refresh-rate Log.d diagnostic."
            ),
            requested_roles=["source", "build"],
            forbidden_scope=[],
            success_criteria=["Every deterministic build, device, rollback, and evidence gate passes."],
            adopt_existing_paths=[
                "app/src/main/kotlin/com/music/echo/App.kt",
                "app/src/main/kotlin/com/music/echo/eq/audio/CustomEqualizerAudioProcessor.kt",
                "app/src/main/kotlin/com/music/echo/utils/EmbeddedArtworkFetcher.kt",
            ],
            require_device=True,
            require_independent_review=True,
        )
        final_targets = [
            {
                "path": "app/src/main/kotlin/com/music/echo/App.kt",
                "action": "ADOPT",
                "before_sha256": "1" * 64,
                "after_sha256": "1" * 64,
                "rationale_fact_ids": ["adopt-fact-1"],
                "unified_diff": "",
            },
            {
                "path": "app/src/main/kotlin/com/music/echo/eq/audio/CustomEqualizerAudioProcessor.kt",
                "action": "ADOPT",
                "before_sha256": "2" * 64,
                "after_sha256": "2" * 64,
                "rationale_fact_ids": ["adopt-fact-2"],
                "unified_diff": "",
            },
            {
                "path": "app/src/main/kotlin/com/music/echo/utils/EmbeddedArtworkFetcher.kt",
                "action": "ADOPT",
                "before_sha256": "3" * 64,
                "after_sha256": "3" * 64,
                "rationale_fact_ids": ["adopt-fact-3"],
                "unified_diff": "",
            },
            {
                "path": path,
                "action": "MODIFY",
                "before_sha256": "4" * 64,
                "after_sha256": "5" * 64,
                "rationale_fact_ids": [fact_id],
                "unified_diff": (
                    "--- a/app/src/main/kotlin/com/music/echo/MainActivity.kt\n"
                    "+++ b/app/src/main/kotlin/com/music/echo/MainActivity.kt\n"
                    "@@ -459,7 +459,6 @@\n"
                    "                 window.attributes = params\n"
                    "             }\n"
                    '-        Log.d("EchoMusic", "Applied high refresh rate setting: $enableHighRefreshRate")\n'
                    "         }\n"
                ),
            },
        ]
        decision = {
            "status": "READY_FOR_IMPLEMENTATION",
            "target_paths": [item["path"] for item in final_targets],
            "approved_paths": [item["path"] for item in final_targets],
            "documentation_targets": [],
            "desktop_checks": [
                "Delete every pre-existing configured artifact before the exact build.",
                "Run gradlew.bat assembleArm64FossDebug and require zero exit code.",
                "Require a newly created APK with exact package and version metadata.",
                "Verify only the four sealed source targets changed.",
                "Restore exact owner bytes and Git state on any failure.",
            ],
            "device_steps": [
                {"action": "launch_activity", "args": {}, "required": True},
                {"action": "assert_activity", "args": {}, "required": True},
            ],
            "goal_achieved_condition": list(request.success_criteria),
            "fact_ids": [fact_id],
            "blockers": [],
            "risks": [],
        }
        verification_plan = {
            "desktop_checks": list(decision["desktop_checks"]),
            "build_wrapper": "gradlew.bat",
            "build_tasks": ["assembleArm64FossDebug"],
            "artifacts": [{
                "relative_path": "app/build/outputs/apk/arm64Foss/debug/app-arm64-foss-debug.apk",
                "package_name": "iad1tya.echo.music.debug",
                "version_name": "5.2.22",
                "version_code": "516",
                "require_apk_metadata": True,
            }],
            "device_steps": list(decision["device_steps"]),
            "require_device": True,
        }
        contract = review_response_contract(final_targets, {fact_id})
        payload = review_prompt_payload(
            request,
            decision,
            [fact],
            final_targets,
            controller_verification_plan=verification_plan,
        )
        progress(f"generic review route probe started: model={review_model}; candidate_changes=1")
        response = review_provider.call_json(
            purpose="review",
            system_prompt=review_system_prompt(),
            user_payload=payload,
            response_contract=contract,
            call_dir=output_root / "production-review-probe",
        )
        review_payload, fact_ids_derived = normalize_review_fact_ids(response.payload)
        semantic_retry_used = False
        try:
            validate_review_response(review_payload, request, final_targets, {fact_id})
        except ProviderProtocolError as first_error:
            kind = first_error.details.get("kind")
            if kind not in {
                "owner_adopt_authorization_contradiction",
                "speculative_review_finding",
                "review_diff_presence_contradiction",
            }:
                raise
            semantic_retry_used = True
            correction = (
                "The prior response contradicted the sealed review evidence. "
                "The candidate unified_diff contains one exact deleted Log.d line and the three ADOPT targets are hash-only context. "
                "Report a concrete supported defect on the candidate or approve with empty findings."
            )
            response = review_provider.call_json(
                purpose="review",
                system_prompt=review_system_prompt(),
                user_payload=review_prompt_payload(
                    request,
                    decision,
                    [fact],
                    final_targets,
                    controller_verification_plan=verification_plan,
                    controller_protocol_correction=correction,
                ),
                response_contract=contract,
                call_dir=output_root / "production-review-probe-controller-retry",
            )
            review_payload, retry_derived = normalize_review_fact_ids(response.payload)
            fact_ids_derived = fact_ids_derived or retry_derived
            validate_review_response(review_payload, request, final_targets, {fact_id})
        if review_payload != {"approved": True, "findings": [], "fact_ids": []}:
            raise ProviderProtocolError(
                f"Local review model {review_model!r} did not approve the generic bounded review-route probe.",
                details={"payload": review_payload},
            )
        results.append({
            "provider_id": review_provider_id,
            "base_url": review_provider.base_url,
            "model": review_model,
            "roles": ["review"],
            "probe_schema": "generic-candidate-review-route",
            "actual_model": response.actual_model,
            "status": "PASS",
            "response_sha256": response.raw_sha256,
            "think": False,
            "semantic_retry_used": semantic_retry_used,
            "fact_ids_derived_from_findings": fact_ids_derived,
            "candidate_change_count": 1,
            "probe_scope": "generic_non_guarded_candidate",
            "exact_guarded_task_model_approval_required": False,
        })
        progress(f"generic review route probe passed: model={review_model}")

    for index, key in enumerate(ordered_keys, start=1):
        run_basic_probe(index, key)
        if key == decision_key:
            run_production_decision_probe()
        if key == facts_key:
            run_production_fact_probe()
        if key == review_key:
            run_production_review_probe()

    return {
        "schema": "workspace-v7-local-model-acceptance-14",
        "created_utc": utc_now(),
        "config": str(Path(config_path).resolve()),
        "model_count": len(identities),
        "probe_count": len(results),
        "probe_execution_policy": "grouped_by_model_without_return_switch",
        "fact_record_cap": DEFAULT_FACT_CHUNK_RECORDS,
        "structured_thinking": "disabled",
        "fact_output_max_items": DEFAULT_FACT_MAX_ITEMS,
        "fact_claim_max_chars": DEFAULT_FACT_CLAIM_MAX_CHARS,
        "fact_num_predict": DEFAULT_FACT_NUM_PREDICT,
        "decision_fact_max_items": DEFAULT_DECISION_FACT_MAX_ITEMS,
        "decision_num_ctx": DEFAULT_DECISION_NUM_CTX,
        "decision_num_predict": DEFAULT_DECISION_NUM_PREDICT,
        "implementation_num_ctx": DEFAULT_IMPLEMENTATION_NUM_CTX,
        "implementation_num_predict": DEFAULT_IMPLEMENTATION_NUM_PREDICT,
        "implementation_request_max_bytes": DEFAULT_IMPLEMENTATION_REQUEST_MAX_BYTES,
        "decision_request_max_bytes": DEFAULT_DECISION_REQUEST_MAX_BYTES,
        "decision_prompt_projection": ["fact_id", "path", "claim"],
        "deterministic_decision_semantics": [
            "closed_status_enum",
            "closed_fact_id_enum",
            "closed_target_path_enum",
            "nonempty_blockers_when_blocked",
            "empty_blockers_when_ready",
            "single_exact_error_protocol_repair",
            "capacity_safe_compact_fact_projection",
            "format_schema_not_duplicated_in_prompt",
        ],
        "deterministic_fact_semantics": [
            "ascending_record_range",
            "non_blank_claim",
            "unique_fact_identity",
            "single_exact_error_protocol_repair",
        ],
        "deterministic_review_semantics": [
            "candidate_authored_paths_only",
            "adopt_hash_only_context",
            "root_fact_ids_derived_only_from_finding_fact_ids",
            "diff_presence_contradiction_rejected",
            "single_bounded_semantic_retry",
            "generic_review_route_probe_before_install",
            "exact_guarded_production_replay_is_controller_deterministic",
            "stochastic_review_bypassed_only_for_exact_sealed_policy",
            "normal_candidates_still_require_independent_model_review",
        ],
        "deterministic_implementation_semantics": [
            "closed_exact_target_path_enum",
            "closed_action_enum",
            "closed_fact_id_enum",
            "closed_change_object_keys",
            "bounded_numbered_source_excerpts",
            "controller_sealed_line_region_hashes",
            "deterministic_owner_adopt_without_model_generation",
            "nonretryable_generation_length_exhaustion",
            "single_exact_error_protocol_repair",
        ],
        "models": results,
        "status": "PASS",
    }
