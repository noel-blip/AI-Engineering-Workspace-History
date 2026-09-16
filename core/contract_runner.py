from __future__ import annotations

from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
from typing import Any, Dict, Optional

from core.immutable_execution import (
    ImmutableExecutionEngine,
    ExecutionTaskStatus,
    ExecutionTaskType,
)
from engines.contract_review_engine import ContractReviewEngine
from engines.device_engine import DeviceEngine
from engines.verification_engine import VerificationEngine
from support.execution_contract import ExecutionContract, PreparedContract
from support.git_engine import GitEngine
from support.workspace_paths import CONTRACT_LOGS_ROOT, LOGS_ROOT, ensure_workspace_directories


WORKSPACE_RELEASE = "6.0.2"


def _write_json(path: Path, payload: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False, default=str) + "\n",
        encoding="utf-8",
    )
    temp.replace(path)


def _digest_file(path: Path) -> str:
    digest = sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def _queue_snapshot(queue: Any) -> Dict[str, Any]:
    return {
        "goal": queue.goal,
        "status": queue.status,
        "cycle_count": queue.cycle_count,
        "rollback_performed": queue.rollback_performed,
        "rollback_evidence": list(queue.rollback_evidence),
        "tasks": [
            {
                "task_id": task.task_id,
                "task_type": task.task_type.value,
                "description": task.description,
                "targets": list(task.targets),
                "depends_on": list(task.depends_on),
                "status": task.status.value,
                "evidence": list(task.evidence),
                "error": task.error,
                "requires_phone": task.requires_phone,
                "payload": task.payload,
            }
            for task in queue.tasks
        ],
    }


def _completed_task(queue: Any, task_type: ExecutionTaskType) -> Optional[Any]:
    values = [
        task
        for task in queue.tasks
        if task.task_type == task_type
        and task.status == ExecutionTaskStatus.COMPLETED
    ]
    return values[-1] if values else None


def _deterministic_evaluation(
    prepared: PreparedContract,
    queue: Any,
) -> Dict[str, Any]:
    failures: list[str] = []
    checks: list[dict[str, Any]] = []

    def check(name: str, passed: bool, evidence: str) -> None:
        checks.append({"name": name, "passed": bool(passed), "evidence": evidence})
        if not passed:
            failures.append(f"{name}: {evidence}")

    check(
        "Single engineering cycle",
        queue.cycle_count == 1,
        f"cycle_count={queue.cycle_count}",
    )
    check(
        "No rollback occurred before evaluation",
        not queue.rollback_performed,
        "rollback_performed=" + str(queue.rollback_performed),
    )
    incomplete = [
        f"{task.task_id}:{task.task_type.value}:{task.status.value}"
        for task in queue.tasks
        if task.status != ExecutionTaskStatus.COMPLETED
    ]
    check(
        "Every required queue task completed",
        not incomplete,
        "all tasks completed" if not incomplete else " | ".join(incomplete),
    )

    review = _completed_task(queue, ExecutionTaskType.CODE_REVIEW)
    review_result = (review.payload.get("review_result", {}) if review else {})
    check(
        "Complete-context code review approved",
        bool(review_result.get("approved")),
        str(review_result.get("summary", "No approved review result")),
    )

    build = _completed_task(queue, ExecutionTaskType.BUILD)
    build_result = (build.payload.get("build_result", {}) if build else {})
    check(
        "Exact approved build succeeded",
        bool(build_result.get("success")),
        (
            "tasks=" + ", ".join(build_result.get("gradle_tasks", []))
            if build_result
            else "No completed build result"
        ),
    )
    artifacts = build_result.get("artifacts", []) if isinstance(build_result, dict) else []
    if isinstance(artifacts, dict):
        artifacts = [artifacts]
    expected = [item for item in artifacts if isinstance(item, dict) and item.get("expected")]
    check(
        "Every expected artifact was verified",
        bool(expected) and all(bool(item.get("verified")) for item in expected),
        (
            " | ".join(
                f"{item.get('relative_path')}:{item.get('sha256')}:verified={item.get('verified')}"
                for item in expected
            )
            if expected
            else "No expected artifact record"
        ),
    )

    verify = _completed_task(queue, ExecutionTaskType.VERIFY)
    verify_result = (verify.payload.get("verification_result", {}) if verify else {})
    check(
        "Deterministic desktop verification passed",
        bool(verify_result.get("success")),
        (
            f"checks={len(verify_result.get('checks', []))}"
            if verify_result
            else "No completed verification result"
        ),
    )

    if prepared.contract.device_verification:
        device = _completed_task(queue, ExecutionTaskType.DEVICE_VERIFY)
        check(
            "Grouped device verification passed",
            device is not None,
            "completed grouped device task" if device else "No completed grouped device task",
        )

    root = Path(prepared.project_root).resolve()
    for operation in prepared.contract.operations:
        path = (root / operation.relative_path).resolve()
        exists = path.is_file()
        actual = _digest_file(path) if exists else "MISSING"
        check(
            f"Final target hash: {operation.relative_path}",
            exists and actual == operation.expected_after_sha256,
            f"expected={operation.expected_after_sha256}, actual={actual}",
        )

    verdict = "GOAL_ACHIEVED" if not failures else "BLOCKED"
    return {
        "verdict": verdict,
        "success_condition": prepared.contract.success_condition,
        "checks": checks,
        "failures": failures,
        "summary": (
            "Every immutable source, review, build, artifact, desktop, and required device gate passed."
            if not failures
            else "The immutable transaction did not satisfy every required evidence gate."
        ),
    }


def _learning_record(
    prepared: PreparedContract,
    queue: Any,
    evaluation: Dict[str, Any],
) -> Dict[str, Any]:
    build = _completed_task(queue, ExecutionTaskType.BUILD)
    build_result = build.payload.get("build_result", {}) if build else {}
    review = _completed_task(queue, ExecutionTaskType.CODE_REVIEW)
    review_result = review.payload.get("review_result", {}) if review else {}
    device = _completed_task(queue, ExecutionTaskType.DEVICE_VERIFY)
    return {
        "workspace_release": WORKSPACE_RELEASE,
        "recorded_utc": datetime.now(timezone.utc).isoformat(),
        "contract_id": prepared.contract.contract_id,
        "contract_sha256": prepared.contract.contract_sha256,
        "goal": prepared.contract.goal,
        "success_condition": prepared.contract.success_condition,
        "targets": [
            {
                "relative_path": operation.relative_path,
                "operation": operation.operation,
                "before_sha256": operation.expected_before_sha256,
                "after_sha256": operation.expected_after_sha256,
            }
            for operation in prepared.contract.operations
        ],
        "review": {
            "approved": bool(review_result.get("approved")),
            "model": review_result.get("model", ""),
            "summary": review_result.get("summary", ""),
            "log_path": review_result.get("log_path", ""),
        },
        "build": {
            "tasks": build_result.get("gradle_tasks", []),
            "log_path": build_result.get("log_path", ""),
            "artifacts": build_result.get("artifacts", []),
        },
        "device": {
            "required": bool(prepared.contract.device_verification),
            "completed": device is not None,
            "evidence": list(device.evidence) if device else [],
        },
        "evaluation": evaluation,
        "learning_rule": (
            "Only verified facts are recorded. Project documentation changes must be "
            "explicit immutable contract targets; no model may mutate documentation automatically."
        ),
    }


def _rollback_transaction(
    *,
    project_path: str,
    queue: Any,
    engine: ImmutableExecutionEngine,
    reason: str,
) -> list[str]:
    evidence = engine.rollback(project_path, queue)
    queue.status = reason
    return evidence


def run_contract_cycle(
    *,
    project_path: str,
    contract_path: str,
    client: Any,
    model_router: Any,
    config: Dict[str, Any],
    interactive: bool = True,
    code_review_engine: Optional[Any] = None,
    verification_engine: Optional[Any] = None,
    execution_engine: Optional[ImmutableExecutionEngine] = None,
    device_engine: Optional[Any] = None,
) -> str:
    """Execute exactly one immutable contract through all six phases.

    Source generation and all automatic repair loops are impossible in this path.
    Any failed gate rolls the candidate source and generated artifact back to the
    exact pre-run state.
    """

    ensure_workspace_directories()
    contract = ExecutionContract.load(contract_path)
    prepared = contract.prepare(project_path)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-%f-UTC")
    run_dir = CONTRACT_LOGS_ROOT / f"{stamp}-{contract.contract_id}"
    run_dir.mkdir(parents=True, exist_ok=False)
    _write_json(run_dir / "01-contract.json", contract.to_dict())
    _write_json(run_dir / "02-preflight-evidence.json", prepared.evidence_report)

    print("\n" + "=" * 70)
    print("PHASE 1 — UNDERSTAND")
    print("=" * 70)
    print(f"Contract: {contract.contract_id}")
    print(f"Contract SHA-256: {contract.contract_sha256}")
    print(f"Expected Git HEAD: {contract.expected_git_head}")
    print(f"Complete supporting source files verified: {len(contract.evidence_files)}")
    print(f"Immutable target files verified: {len(contract.operations)}")
    print("No model will generate, edit, or repair source.")

    print("\n" + "=" * 70)
    print("PHASE 2 — DECIDE")
    print("=" * 70)
    print("The exact owner-approved final files, source evidence, hashes, build, and verification contract passed preflight.")
    for operation in contract.operations:
        print(f"- {operation.operation}: {operation.relative_path}")

    review = code_review_engine or ContractReviewEngine(
        client,
        model_router,
        project_root=project_path,
        contract=contract,
        logs_dir=str(run_dir / "review"),
    )
    verify = verification_engine or VerificationEngine()
    engine = execution_engine or ImmutableExecutionEngine(
        verification_engine=verify,
        code_review_engine=review,
    )
    # Even an injected engine is bound to the verified review and verification gates.
    engine.code_review_engine = review
    engine.verification_engine = verify

    queue = prepared.queue
    engine.queue = queue
    _write_json(run_dir / "03-queue-before-execution.json", _queue_snapshot(queue))

    print("\n" + "=" * 70)
    print("PHASE 3 — EXECUTE")
    print("=" * 70)
    print("One all-or-nothing transaction. There is no second patch, repair attempt, or widened file scope.")
    if interactive:
        choice = input("Run the immutable desktop transaction? (Y/N): ").strip().lower()
        if choice != "y":
            queue.status = "OWNER_DECLINED_EXECUTION"
            _write_json(run_dir / "99-final.json", _queue_snapshot(queue))
            return queue.status

    try:
        status = engine.run_desktop_tasks(
            project_path,
            queue,
            print_build_output=False,
        )
    except Exception as error:
        rollback = _rollback_transaction(
            project_path=project_path,
            queue=queue,
            engine=engine,
            reason="UNEXPECTED_EXECUTION_FAILURE_ROLLED_BACK",
        )
        _write_json(
            run_dir / "98-failure.json",
            {"phase": "EXECUTE", "error": f"{type(error).__name__}: {error}", "rollback": rollback},
        )
        _write_json(run_dir / "99-final.json", _queue_snapshot(queue))
        raise

    _write_json(run_dir / "04-queue-after-desktop.json", _queue_snapshot(queue))

    print("\n" + "=" * 70)
    print("PHASE 4 — BUILD & VERIFY")
    print("=" * 70)
    print(f"Desktop result: {status}")

    if status == "WAITING_FOR_DEVICE_VERIFICATION":
        if not interactive:
            # A non-interactive process cannot observe the phone screen. Fail
            # closed before ADB is located or the device is touched.
            rollback = _rollback_transaction(
                project_path=project_path,
                queue=queue,
                engine=engine,
                reason="DEVICE_INTERACTION_REQUIRED_ROLLED_BACK",
            )
            _write_json(
                run_dir / "05-device-interaction-required-rollback.json",
                {
                    "reason": (
                        "The immutable contract requires explicit owner runtime "
                        "observations; non-interactive mode cannot provide them."
                    ),
                    "adb_touched": False,
                    "rollback": rollback,
                },
            )
            _write_json(run_dir / "99-final.json", _queue_snapshot(queue))
            return queue.status

        print("All desktop gates passed. The phone is needed only now.")
        choice = input(
            "Phone connected, unlocked, and USB debugging authorized? (Y/N): "
        ).strip().lower()
        if choice != "y":
            rollback = _rollback_transaction(
                project_path=project_path,
                queue=queue,
                engine=engine,
                reason="DEVICE_DEFERRED_ROLLED_BACK",
            )
            _write_json(run_dir / "05-device-deferred-rollback.json", {"rollback": rollback})
            _write_json(run_dir / "99-final.json", _queue_snapshot(queue))
            return queue.status
        device = device_engine or DeviceEngine(logs_dir=str(LOGS_ROOT / "device"))
        configured_package = ""
        if isinstance(config, dict):
            device_config = config.get("device", {})
            if isinstance(device_config, dict):
                configured_package = str(device_config.get("package_name", ""))
        try:
            result = device.run_grouped_block(
                queue,
                configured_package=configured_package,
                interactive=interactive,
            )
            status = "COMPLETED" if result.success else "FAILED"
        except Exception as error:
            status = "FAILED"
            _write_json(
                run_dir / "05-device-error.json",
                {"error": f"{type(error).__name__}: {error}"},
            )
            print("Grouped device verification failed safely: " + str(error))
        if status != "COMPLETED":
            rollback = _rollback_transaction(
                project_path=project_path,
                queue=queue,
                engine=engine,
                reason="DEVICE_VERIFICATION_FAILED_ROLLED_BACK",
            )
            _write_json(run_dir / "05-device-rollback.json", {"rollback": rollback})
            _write_json(run_dir / "99-final.json", _queue_snapshot(queue))
            return queue.status
        queue.status = "COMPLETED"
        _write_json(run_dir / "05-queue-after-device.json", _queue_snapshot(queue))

    if status != "COMPLETED":
        # Desktop failures normally roll back inside ImmutableExecutionEngine. Verify that
        # no partial transaction is allowed to survive an unfamiliar stop state.
        if not queue.rollback_performed and any(
            task.status == ExecutionTaskStatus.COMPLETED
            and task.task_type == ExecutionTaskType.MODIFY_FILE
            for task in queue.tasks
        ):
            _rollback_transaction(
                project_path=project_path,
                queue=queue,
                engine=engine,
                reason="DESKTOP_STOP_ROLLED_BACK",
            )
        _write_json(run_dir / "99-final.json", _queue_snapshot(queue))
        return queue.status

    print("\n" + "=" * 70)
    print("PHASE 5 — EVALUATE")
    print("=" * 70)
    evaluation = _deterministic_evaluation(prepared, queue)
    _write_json(run_dir / "06-evaluation.json", evaluation)
    print("Verdict: " + evaluation["verdict"])
    print(evaluation["summary"])
    if evaluation["verdict"] != "GOAL_ACHIEVED":
        rollback = _rollback_transaction(
            project_path=project_path,
            queue=queue,
            engine=engine,
            reason="EVALUATION_FAILED_ROLLED_BACK",
        )
        _write_json(run_dir / "06-evaluation-rollback.json", {"rollback": rollback})
        _write_json(run_dir / "99-final.json", _queue_snapshot(queue))
        return queue.status

    print("\n" + "=" * 70)
    print("PHASE 6 — LEARN")
    print("=" * 70)
    learning = _learning_record(prepared, queue, evaluation)
    _write_json(run_dir / "07-learning-record.json", learning)
    print("Verified facts were recorded. No model changed project documentation.")
    print("Documentation updates, when required, must already be explicit contract targets.")

    git = GitEngine()
    try:
        closure = git.commit_verified_state(
            project_path,
            message=f"AI Workspace v{WORKSPACE_RELEASE}: close {contract.contract_id}",
            paths=list(contract.target_paths),
        )
    except Exception as error:
        try:
            git.unstage_paths(project_path, list(contract.target_paths))
        except Exception:
            pass
        rollback = _rollback_transaction(
            project_path=project_path,
            queue=queue,
            engine=engine,
            reason="GIT_CLOSURE_FAILED_ROLLED_BACK",
        )
        _write_json(
            run_dir / "08-git-closure-failure.json",
            {
                "error": f"{type(error).__name__}: {error}",
                "rollback": rollback,
            },
        )
        _write_json(run_dir / "99-final.json", _queue_snapshot(queue))
        return queue.status

    queue.status = "GOAL_ACHIEVED"
    _write_json(
        run_dir / "08-git-closure.json",
        {
            "repo_root": closure.get("repo_root"),
            "commit": closure.get("commit"),
            "committed": closure.get("committed"),
            "paths": closure.get("paths", []),
        },
    )
    _write_json(run_dir / "99-final.json", _queue_snapshot(queue))
    print("GOAL_ACHIEVED")
    return queue.status
