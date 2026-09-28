"""Fail-closed deterministic evaluation of the six-phase transaction."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional

from .contracts import load_contract
from .errors import VerificationError
from .io_utils import atomic_write_json, load_json, sha256_file, utc_now
from .models import SealedContract, TaskState, Verdict


@dataclass
class GateResult:
    name: str
    passed: bool
    evidence: str
    detail: str = ""


@dataclass
class EvaluationResult:
    success: bool
    verdict: str
    gates: List[GateResult] = field(default_factory=list)
    failures: List[str] = field(default_factory=list)
    created_utc: str = ""


def _gate(results: List[GateResult], name: str, passed: bool, evidence: str, detail: str = "") -> None:
    results.append(GateResult(name=name, passed=bool(passed), evidence=evidence, detail=detail))


def evaluate_task(
    task_root: Path | str,
    state: TaskState,
    *,
    require_owner_closure: bool,
    require_commit: bool,
) -> EvaluationResult:
    root = Path(task_root).resolve()
    gates: List[GateResult] = []
    failures: List[str] = []

    contract: Optional[SealedContract] = None
    try:
        if not state.contract_path:
            raise VerificationError("No contract path is recorded.")
        contract = load_contract(state.contract_path)
        _gate(gates, "SEALED_CONTRACT", True, state.contract_path, contract.contract_sha256)
    except Exception as exc:
        _gate(gates, "SEALED_CONTRACT", False, state.contract_path or "", str(exc))
        failures.append(str(exc))

    approval_ok = bool(state.approval_path and Path(state.approval_path).is_file())
    _gate(gates, "OWNER_APPROVAL", approval_ok, state.approval_path or "", "Exact approval record required")
    if not approval_ok:
        failures.append("Owner approval record is missing.")

    execution_ok = bool(state.execution.get("scope_verified") and state.execution.get("changed_paths") is not None)
    _gate(gates, "EXECUTION_SCOPE", execution_ok, str(root / "execution"), str(state.execution.get("changed_paths")))
    if not execution_ok:
        failures.append("Execution scope was not deterministically verified.")

    build_ok = bool(state.build.get("success"))
    _gate(gates, "DESKTOP_BUILD_AND_ARTIFACTS", build_ok, str(root / "build"), str(state.build.get("failures", [])))
    if not build_ok:
        failures.append("Desktop build/artifact verification failed or is absent.")

    require_device = bool(contract.require_device) if contract else False
    device_ok = bool(state.device.get("success")) if require_device else True
    _gate(gates, "DEVICE_VERIFICATION", device_ok, str(root / "device"), "required" if require_device else "not required")
    if require_device and not device_ok:
        failures.append("Required device verification did not pass.")
    if require_device and not state.device.get("settings_restored"):
        failures.append("Device settings restoration is unproved.")
        _gate(gates, "DEVICE_STATE_RESTORED", False, str(root / "device"))
    elif require_device:
        _gate(gates, "DEVICE_STATE_RESTORED", True, str(root / "device"))

    autonomous_required = bool(
        contract
        and any(step.action == "echo_autonomous_verification" for step in contract.device_steps)
    )
    if autonomous_required:
        product_path = str(state.device.get("product_evidence_path") or "")
        autonomous_ok = bool(
            state.device.get("autonomous_verification")
            and product_path
            and Path(product_path).is_file()
        )
        _gate(
            gates,
            "AUTONOMOUS_PRODUCT_VERIFICATION",
            autonomous_ok,
            product_path or str(root / "device"),
            str(state.device.get("autonomous_criteria", [])),
        )
        if not autonomous_ok:
            failures.append(
                "Required autonomous product verification evidence is missing or incomplete."
            )

    closure_ok = bool(state.execution.get("owner_closure_applied")) if require_owner_closure else True
    _gate(gates, "OWNER_REPOSITORY_CLOSURE", closure_ok, str(state.execution.get("owner_root", "")))
    if not closure_ok:
        failures.append("Verified targets were not closed into the owner repository.")

    commit_ok = bool(state.execution.get("owner_commit")) if require_commit else True
    _gate(gates, "TARGET_ONLY_COMMIT", commit_ok, str(state.execution.get("owner_commit", "")))
    if not commit_ok:
        failures.append("Required target-only commit is absent.")

    all_passed = not failures and all(item.passed for item in gates)
    result = EvaluationResult(
        success=all_passed,
        verdict=Verdict.GOAL_ACHIEVED.value if all_passed else Verdict.FAILED_AND_ROLLED_BACK.value,
        gates=gates,
        failures=failures,
        created_utc=utc_now(),
    )
    atomic_write_json(root / "evaluation" / "evaluation.json", asdict(result))
    return result
