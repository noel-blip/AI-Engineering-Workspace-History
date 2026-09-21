"""Command-line interface with structured output and deterministic exit codes."""

from __future__ import annotations

import argparse
import json
from dataclasses import asdict
from pathlib import Path
from typing import Any, Dict

from .contracts import approval_phrase, load_contract
from .errors import WorkspaceError
from .evidence_bundle import verify_evidence_bundle
from .models import Verdict
from .local_acceptance import validate_local_models
from .orchestrator import WorkspaceOrchestrator
from .project_init import initialize_from_template
from .release_verify import verify_release
from .self_test import run_isolated_suite
from .visual_evidence import run_native_vision_device_probe, run_randomized_vision_challenge

EXIT_OK = 0
EXIT_READY_FOR_APPROVAL = 10
EXIT_WAITING_FOR_DEVICE = 11
EXIT_BLOCKED = 20
EXIT_FAILED = 30
EXIT_USAGE = 40


def _print_json(value: Any) -> None:
    print(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True, default=str))


def _state_exit(verdict: str) -> int:
    if verdict == Verdict.GOAL_ACHIEVED.value:
        return EXIT_OK
    if verdict == Verdict.READY_FOR_OWNER_APPROVAL.value:
        return EXIT_READY_FOR_APPROVAL
    if verdict == Verdict.WAITING_FOR_DEVICE_VERIFICATION.value:
        return EXIT_WAITING_FOR_DEVICE
    if verdict.startswith("BLOCKED") or verdict in (Verdict.BLOCKED_QUOTA.value, Verdict.INTERRUPTED_RESUMABLE.value):
        return EXIT_BLOCKED
    if verdict.startswith("FAILED"):
        return EXIT_FAILED
    return EXIT_OK


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="workspace-v7", description="Evidence-first Android engineering controller")
    sub = parser.add_subparsers(dest="command", required=True)

    inspect = sub.add_parser("inspect-project", help="Read-only Git/project inspection")
    inspect.add_argument("--config", required=True)
    inspect.add_argument("--profile", required=True)

    run = sub.add_parser("run-task", help="Start UNDERSTAND and advance to owner approval or a blocker")
    run.add_argument("--config", required=True)
    run.add_argument("--profile", required=True)
    run.add_argument("--request", required=True)
    run.add_argument("--interactive-device", action="store_true")

    approve = sub.add_parser("approve-task", help="Record exact approval for a sealed contract")
    approve.add_argument("--config", required=True)
    approve.add_argument("--task", required=True)
    approve.add_argument("--phrase", required=True)

    reject = sub.add_parser(
        "reject-contract",
        help="Reject one exact unapproved contract and reopen only DECIDE",
    )
    reject.add_argument("--config", required=True)
    reject.add_argument("--task", required=True)
    reject.add_argument("--contract-sha256", required=True)
    reject.add_argument("--reason", required=True)

    prepare_targets = sub.add_parser(
        "prepare-required-target-plan",
        help="Reject only a current unapproved plan that omits owner-mandated baseline targets",
    )
    prepare_targets.add_argument("--config", required=True)
    prepare_targets.add_argument("--task", required=True)
    prepare_targets.add_argument("--reason", required=True)

    resume = sub.add_parser("resume-task", help="Resume the same durable task phase")
    resume.add_argument("--config", required=True)
    resume.add_argument("--task", required=True)
    resume.add_argument("--interactive-device", action="store_true")

    status = sub.add_parser("show-status", help="Show durable task state and approval phrase")
    status.add_argument("--config", required=True)
    status.add_argument("--task", required=True)

    evidence = sub.add_parser("verify-evidence", help="Verify a Workspace evidence archive")
    evidence.add_argument("--archive", required=True)

    release = sub.add_parser("verify-release", help="Verify the installed release tree")
    release.add_argument("--root", default=str(Path(__file__).resolve().parents[1]))

    init_project = sub.add_parser("initialize-project", help="Create a new project repo from a real local Android template")
    init_project.add_argument("--template-root", required=True)
    init_project.add_argument("--destination-root", required=True)
    init_project.add_argument("--project-id", required=True)

    local_models = sub.add_parser("validate-local-models", help="Run real structured-protocol checks against every configured local Ollama model")
    local_models.add_argument("--config", required=True)
    local_models.add_argument("--output-dir", required=True)

    native_vision = sub.add_parser("validate-native-vision", help="Run the randomized image-only local vision challenge")
    native_vision.add_argument("--config", required=True)
    native_vision.add_argument("--output-dir", required=True)

    device_vision = sub.add_parser("native-vision-device-probe", help="Capture one authorized Android screenshot and obtain structured local visual evidence")
    device_vision.add_argument("--config", required=True)
    device_vision.add_argument("--output-dir", required=True)
    device_vision.add_argument("--adb-path")
    device_vision.add_argument("--serial")

    tests = sub.add_parser("self-test", help="Run the offline acceptance suite")
    tests.add_argument("--start-dir", default=str(Path(__file__).resolve().parents[1] / "tests"))
    tests.add_argument("--pattern", default="test_*.py")
    tests.add_argument("--module-timeout", type=float, default=300.0)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "inspect-project":
            result = WorkspaceOrchestrator(args.config).inspect_project(args.profile)
            _print_json(result)
            return EXIT_OK
        if args.command == "run-task":
            orchestrator = WorkspaceOrchestrator(args.config, interactive_device=args.interactive_device)
            state = orchestrator.start(args.profile, args.request)
            result = asdict(state)
            if state.contract_path and Path(state.contract_path).is_file():
                result["approval_phrase"] = approval_phrase(load_contract(state.contract_path))
            _print_json(result)
            return _state_exit(state.verdict)
        if args.command == "approve-task":
            orchestrator = WorkspaceOrchestrator(args.config)
            state = orchestrator.approve(args.task, args.phrase)
            _print_json(asdict(state))
            return EXIT_OK
        if args.command == "reject-contract":
            orchestrator = WorkspaceOrchestrator(args.config)
            state = orchestrator.reject_contract(
                args.task,
                args.contract_sha256,
                args.reason,
            )
            _print_json(asdict(state))
            return EXIT_OK
        if args.command == "prepare-required-target-plan":
            orchestrator = WorkspaceOrchestrator(args.config)
            state = orchestrator.prepare_required_target_plan(args.task, args.reason)
            _print_json(asdict(state))
            return EXIT_OK
        if args.command == "resume-task":
            orchestrator = WorkspaceOrchestrator(args.config, interactive_device=args.interactive_device)
            state = orchestrator.resume(args.task)
            _print_json(orchestrator.status(args.task))
            return _state_exit(state.verdict)
        if args.command == "show-status":
            orchestrator = WorkspaceOrchestrator(args.config)
            result = orchestrator.status(args.task)
            _print_json(result)
            return _state_exit(str(result.get("verdict", "")))
        if args.command == "verify-evidence":
            _print_json(verify_evidence_bundle(args.archive))
            return EXIT_OK
        if args.command == "verify-release":
            _print_json(verify_release(args.root))
            return EXIT_OK
        if args.command == "validate-local-models":
            _print_json(validate_local_models(args.config, args.output_dir))
            return EXIT_OK
        if args.command == "validate-native-vision":
            _print_json(run_randomized_vision_challenge(args.config, args.output_dir))
            return EXIT_OK
        if args.command == "native-vision-device-probe":
            _print_json(run_native_vision_device_probe(
                config_path=args.config,
                output_dir=args.output_dir,
                adb_path=args.adb_path,
                expected_serial=args.serial,
            ))
            return EXIT_OK
        if args.command == "initialize-project":
            _print_json(initialize_from_template(
                args.template_root, args.destination_root, project_id=args.project_id
            ))
            return EXIT_OK
        if args.command == "self-test":
            root = Path(__file__).resolve().parents[1]
            return run_isolated_suite(
                root=root,
                start_dir=args.start_dir,
                pattern=args.pattern,
                module_timeout_seconds=args.module_timeout,
            )
        parser.error("Unknown command")
        return EXIT_USAGE
    except WorkspaceError as exc:
        _print_json({
            "success": False,
            "verdict": exc.verdict,
            "code": exc.code,
            "message": str(exc),
            "details": exc.details or {},
        })
        return _state_exit(exc.verdict)
    except Exception as exc:
        _print_json({
            "success": False,
            "verdict": Verdict.FAILED_AND_ROLLED_BACK.value,
            "code": type(exc).__name__,
            "message": str(exc),
        })
        return EXIT_FAILED


if __name__ == "__main__":
    raise SystemExit(main())
