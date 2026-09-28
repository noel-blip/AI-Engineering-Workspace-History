from support.console import configure_console_output
configure_console_output()

import argparse
import json
import os
import sys
from typing import Dict, List

from integrations.ai_collaboration import AICollaborationLayer
from engines.engineering_analysis import EngineeringAnalysisEngine
from engines.code_review_engine import CodeReviewEngine
from core.execution_engine import ExecutionEngine
from engines.evaluation_engine import EvaluationEngine
from engines.investigation_engine import investigate_request
from engines.learning_engine import LearningEngine
from engines.implementation_engine import ImplementationEngine
from integrations.openwebui_client import OpenWebUIClient
from integrations.model_router import ModelRouter
from core.orchestrator import Orchestrator
from engines.planning_engine import PlanningEngine
from support.project_loader import load_project_context, print_documentation_summary
from engines.review_engine import ReviewEngine
from engines.verification_engine import VerificationEngine
from engines.device_engine import DeviceEngine
from support.git_engine import GitEngine
from support.project_docs import (
    find_project_documentation,
    find_project_documentation_root,
)
from support.project_boundary import resolve_project_boundary
from support.owner_contract import is_owner_approved_contract


LAST_PROJECT_FILE = 'runtime/state/last_project.txt'


def load_config() -> Dict[str, str]:
    with open("config.json", "r", encoding="utf-8") as file:
        config = json.load(file)

    required = {"base_url", "email", "password"}
    missing = required.difference(config)

    if missing:
        raise ValueError(
            "config.json is missing: " + ", ".join(sorted(missing))
        )

    return config


def select_project(explicit_path: str = "") -> str:
    project_path = explicit_path.strip().strip('"')
    interactive_selection = not bool(project_path)

    if project_path and not os.path.isdir(project_path):
        raise ValueError(f"Project folder does not exist: {project_path}")

    if not project_path and os.path.exists(LAST_PROJECT_FILE):
        with open(LAST_PROJECT_FILE, "r", encoding="utf-8") as file:
            saved = file.read().strip()

        if saved.startswith("PROJECT_PATH="):
            saved_path = saved.replace("PROJECT_PATH=", "", 1)

            if os.path.isdir(saved_path):
                print("\nLast Project:")
                print(saved_path)

                choice = input("\nUse this project? (Y/N): ").strip().lower()
                if choice == "y":
                    project_path = saved_path

    while not project_path:
        entered = input(
            "\nEnter project folder path:\n> "
        ).strip().strip('"')

        if not os.path.isdir(entered):
            print("\n❌ Folder does not exist.")
            continue

        project_path = entered

    selected_path = os.path.abspath(project_path)
    resolution = resolve_project_boundary(selected_path)
    project_path = resolution.project_root

    print("\n✅ Project Selected")
    print(selected_path)

    if os.path.normcase(selected_path) != os.path.normcase(project_path):
        print("\n✅ Canonical Project Root")
        print(project_path)

    if interactive_selection:
        os.makedirs(os.path.dirname(LAST_PROJECT_FILE), exist_ok=True)
        with open(LAST_PROJECT_FILE, "w", encoding="utf-8") as file:
            file.write(f"PROJECT_PATH={project_path}")

    return project_path


def load_request_file(path: str) -> str:
    request_path = os.path.abspath(path)
    if not os.path.isfile(request_path):
        raise ValueError(f"Request file does not exist: {request_path}")
    with open(request_path, "r", encoding="utf-8-sig") as file:
        lines = file.read().splitlines()
    while lines and not lines[-1].strip():
        lines.pop()
    if lines and lines[-1].strip() == "END":
        lines.pop()
    request = "\n".join(lines).strip()
    if not request:
        raise ValueError(f"Request file is empty: {request_path}")
    return request


def read_multiline_request() -> str:
    print("\nYou:")
    print("Paste or type your request.")
    print("Type END on a new line to send.")
    print("Type quit on a new line to exit.\n")

    lines: List[str] = []

    while True:
        line = input()

        if not lines and line.strip().lower() in {"quit", "exit"}:
            raise SystemExit

        if line.strip() == "END":
            break

        lines.append(line)

    return "\n".join(lines).strip()


def print_verified_references(package) -> None:
    references = package.get("analysis", {}).get("evidence_references", [])

    print("\n" + "=" * 70)
    print("VERIFIED EVIDENCE REFERENCES")
    print("=" * 70)

    for reference in references:
        print(
            f"\n{reference['evidence_id']} | {reference['file']} | "
            f"Lines {reference['line_start']}-{reference['line_end']}"
        )
        print(f"Claim: {reference['claim']}")
        print("-" * 70)
        print(reference["verified_excerpt"])


def print_cycle_result(
    orchestrator: Orchestrator,
    result,
    analysis_engine: EngineeringAnalysisEngine,
    planning_engine: PlanningEngine,
    review_engine: ReviewEngine,
) -> None:
    print(f"\nStructured decision attempts: {result.attempts}")

    if result.validation_errors:
        print("\n" + "=" * 70)
        print("DECISION PACKAGE REJECTED BY EVIDENCE GATE")
        print("=" * 70)
        for error in result.validation_errors:
            print(f"- {error}")

    if result.package and not result.validation_errors:
        print_verified_references(result.package)

    if orchestrator.analysis:
        print("\n" + "=" * 70)
        print("PHASE 2 — DECIDE")
        print("=" * 70)
        print()
        analysis_engine.print_report()

    if result.outcome == "NO_CHANGE":
        reason = str(
            result.package.get("plan", {}).get(
                "decision_reason",
                "Current evidence does not justify a change.",
            )
        ).strip()

        print("\n" + "=" * 70)
        print("NO-CHANGE DECISION")
        print("=" * 70)
        print(reason)

    if orchestrator.plan:
        print()
        planning_engine.print_report()

    if orchestrator.review:
        print()
        review_engine.print_report()

    orchestrator.print_status()


def _approved_commit_paths(queue, learning, project_path: str) -> List[str]:
    paths: List[str] = []
    for task in getattr(queue, "tasks", []):
        payload = getattr(task, "payload", {}) or {}
        for key in ("applied_changes", "repair_changes"):
            values = payload.get(key, [])
            if isinstance(values, dict):
                values = [values]
            for change in values:
                if isinstance(change, dict):
                    value = str(change.get("relative_path", "")).strip()
                    if value and value not in paths:
                        paths.append(value)
        reviewed = payload.get("reviewed_sources", [])
        if isinstance(reviewed, dict):
            reviewed = [reviewed]
        for source in reviewed:
            if isinstance(source, dict):
                value = str(source.get("relative_path", "")).strip()
                if value and value not in paths:
                    paths.append(value)
    documentation = find_project_documentation(project_path)
    for name in getattr(learning, "updated_documents", []):
        absolute = documentation.get(str(name))
        if absolute and os.path.isfile(absolute) and absolute not in paths:
            paths.append(absolute)

    # Permanent documents that were bootstrapped for this verified cycle are
    # included only when Git still reports them as untracked. Existing tracked
    # documents are never widened into closure merely because Learning loaded them.
    try:
        git_engine = GitEngine()
        repo_root = git_engine.find_repo_root(project_path)
        for name in getattr(learning, "loaded_documents", []):
            absolute = documentation.get(str(name))
            if not absolute or not os.path.isfile(absolute) or absolute in paths:
                continue
            relative = str(
                __import__("pathlib").Path(absolute).resolve().relative_to(
                    __import__("pathlib").Path(repo_root).resolve()
                )
            ).replace("\\", "/")
            result = git_engine._run(
                repo_root,
                ["status", "--porcelain=v1", "--", relative],
                check=False,
            )
            if any(line.startswith("??") for line in result.stdout.splitlines()):
                paths.append(absolute)
    except Exception:
        # Git closure itself remains authoritative and will fail closed later.
        pass
    return paths


def _run_device_verification_phase(
    *,
    goal: str,
    queue,
    config: Dict,
    orchestrator: Orchestrator,
    execution_engine: ExecutionEngine,
    project_path: str,
) -> str:
    device_engine = DeviceEngine()
    try:
        apk_record = device_engine.verified_apk_record(queue)
    except Exception as error:
        status = "WAITING_FOR_VERIFIED_APK"
        orchestrator.record_execution_status(status)
        print("\nDEVICE PREFLIGHT BLOCKED")
        print("-" * 70)
        print(str(error))
        print(
            "No ADB command, APK installation, or phone-setting change "
            "was attempted."
        )
        return status

    preserved_spec = device_engine.preserved_evidence_spec(goal)
    if preserved_spec:
        print("\n" + "=" * 70)
        print("PRESERVED GROUPED DEVICE EVIDENCE REVALIDATION")
        print("=" * 70)
        print("Verified APK: " + str(apk_record.get("relative_path", "")))
        print("APK SHA-256: " + str(apk_record.get("sha256", "")))
        print(
            "The Workspace will revalidate the exact prior grouped device "
            "report, Logcat, package/window evidence, requirements, chronology, "
            "and restored phone settings. ADB will not be called."
        )
        try:
            device_result = device_engine.reuse_preserved_grouped_block(
                queue,
                spec=preserved_spec,
            )
            status = "COMPLETED" if device_result.success else "FAILED"
            print("Preserved device evidence result: " + status)
            print("Revalidated report: " + device_result.report_path)
        except Exception as error:
            status = "WAITING_FOR_DEVICE_REVERIFICATION"
            print("\nPRESERVED DEVICE EVIDENCE REJECTED SAFELY")
            print("-" * 70)
            print(str(error))
            print(
                "No ADB command, APK installation, or phone-setting change "
                "was attempted. Live phone verification was not started "
                "automatically."
            )
    else:
        print("\n" + "=" * 70)
        print("ALL NON-DEVICE WORK COMPLETE")
        print("=" * 70)
        print("Verified APK: " + str(apk_record.get("relative_path", "")))
        print("APK SHA-256: " + str(apk_record.get("sha256", "")))
        print("Connect the phone now for one continuous grouped runtime block.")
        phone_choice = input(
            "Phone connected, unlocked, and USB debugging authorized? (Y/N): "
        ).strip().lower()
        if phone_choice != "y":
            status = "WAITING_FOR_DEVICE_VERIFICATION"
            orchestrator.record_execution_status(status)
            return status

        device_config = config.get("device", {}) if isinstance(config, dict) else {}
        try:
            device_result = device_engine.run_grouped_block(
                queue,
                configured_package=str(device_config.get("package_name", "")),
                interactive=True,
            )
            status = "COMPLETED" if device_result.success else "FAILED"
            print(f"\nGrouped device verification result: {status}")
            print(f"Device report: {device_result.report_path}")
        except Exception as error:
            status = "FAILED"
            print("\nGrouped device verification failed safely: " + str(error))
            print(
                "No runtime success was recorded. Review the exact error "
                "before retrying the grouped block."
            )

    if status == "FAILED":
        rollback = execution_engine.rollback_after_runtime_failure(
            project_path,
            queue,
        )
        print("\nRUNTIME FAILURE ROLLBACK")
        print("-" * 70)
        if rollback:
            for item in rollback:
                print("- " + item)
        else:
            print("- No applied source or generated artifact required restoration.")

    orchestrator.record_execution_status(status)
    print()
    execution_engine.print_report(queue)
    return status


def run_workspace_cycle(
    project_path: str,
    project_context: str,
    goal: str,
    collaboration: AICollaborationLayer,
    config: Dict,
) -> None:
    print("\n" + "=" * 70)
    print("PHASE 1 — UNDERSTAND")
    print("=" * 70)

    orchestrator = Orchestrator(max_decision_attempts=2)
    orchestrator.configure(goal=goal)

    analysis_engine = EngineeringAnalysisEngine()
    planning_engine = PlanningEngine()
    review_engine = ReviewEngine()
    implementation_engine = ImplementationEngine(
        collaboration.client,
        collaboration.model_router,
    )
    verification_engine = VerificationEngine()
    code_review_engine = CodeReviewEngine(
        collaboration.client,
        collaboration.model_router,
    )
    evaluation_engine = EvaluationEngine(
        collaboration.client,
        collaboration.model_router,
    )
    execution_engine = ExecutionEngine(
        implementation_engine=implementation_engine,
        verification_engine=verification_engine,
        code_review_engine=code_review_engine,
        max_code_review_repairs=1,
    )

    result = orchestrator.run_foundation_cycle(
        project_path=project_path,
        project_context=project_context,
        investigation_runner=investigate_request,
        collaboration=collaboration,
        analysis_engine=analysis_engine,
        planning_engine=planning_engine,
        review_engine=review_engine,
    )

    print_cycle_result(
        orchestrator,
        result,
        analysis_engine,
        planning_engine,
        review_engine,
    )

    if result.outcome != "AWAITING_APPROVAL":
        return

    if is_owner_approved_contract(goal):
        print("\nOWNER APPROVAL")
        print("-" * 70)
        print("The exact implementation contract already contains explicit owner approval.")
        orchestrator.approve(True)
    else:
        print("\nAPPROVAL GATE")
        print("-" * 70)
        print(
            "This gate approves the bounded plan, one semantic code-review "
            "repair, and one Evaluation repair cycle. Files remain unchanged "
            "until the desktop execution gate."
        )
        choice = input(
            "Approve this plan and prepare its execution queue? (Y/N): "
        ).strip().lower()
        orchestrator.approve(choice == "y")
        if not orchestrator.approved:
            orchestrator.print_status()
            return

    queue = orchestrator.prepare_execution(execution_engine)
    if queue is None:
        orchestrator.print_status()
        return

    print()
    execution_engine.print_report(queue)
    print("\nDESKTOP EXECUTION GATE")
    print("-" * 70)
    print(
        "All non-device work runs first: checkpoint, minimal source change, "
        "semantic review, build, artifact integrity, and desktop verification."
    )
    run_choice = input("Run currently available desktop tasks? (Y/N): ").strip().lower()
    if run_choice != "y":
        orchestrator.print_status()
        return

    status = execution_engine.run_desktop_tasks(
        project_path,
        queue,
        print_build_output=False,
    )
    orchestrator.record_execution_status(status)
    print(f"\nDesktop execution stopped with status: {status}")
    print()
    execution_engine.print_report(queue)

    if status == "WAITING_FOR_DEVICE_VERIFICATION":
        status = _run_device_verification_phase(
            goal=goal,
            queue=queue,
            config=config,
            orchestrator=orchestrator,
            execution_engine=execution_engine,
            project_path=project_path,
        )

    max_engineering_cycles = 2
    engineering_cycle = 1

    while status == "COMPLETED":
        print("\n" + "=" * 70)
        print("PHASE 4 — BUILD & VERIFY COMPLETE")
        print("=" * 70)
        print(
            "Source, build, artifact, repository-scope, and all required "
            "runtime evidence passed."
        )

        evaluation = evaluation_engine.evaluate(
            goal=goal,
            queue=queue,
            plan=orchestrator.plan,
            success_criteria=orchestrator.success_criteria,
        )
        orchestrator.record_evaluation(evaluation)
        print()
        print(evaluation_engine.generate_report(evaluation))

        if evaluation.verdict == "GOAL_ACHIEVED":
            print("\n" + "=" * 70)
            print("PHASE 5 — EVALUATE COMPLETE")
            print("=" * 70)

            documentation_root = find_project_documentation_root(project_path)
            learning_engine = LearningEngine(
                collaboration.client,
                collaboration.model_router,
                documentation_root=documentation_root,
            )
            directives = LearningEngine.extract_directives(goal)
            lower_goal = goal.lower()
            project_closure_requested = (
                "project_state.md" in lower_goal
                and "changelog.md" in lower_goal
            )
            milestone_completed = bool(
                directives["milestone_completed"] or project_closure_requested
            )
            learning = learning_engine.learn(
                goal=goal,
                queue=queue,
                evaluation=evaluation,
                plan=orchestrator.plan,
                milestone_completed=milestone_completed,
                architecture_changed=directives["architecture_changed"],
                milestone_label=(
                    "Verified engineering milestone"
                    if milestone_completed
                    else ""
                ),
            )
            orchestrator.record_learning(learning)
            print()
            print(learning_engine.generate_report(learning))

            commit_paths = _approved_commit_paths(
                queue,
                learning,
                project_path,
            )
            closure = GitEngine().commit_verified_state(
                project_path,
                message="AI Workspace: close verified engineering cycle",
                paths=commit_paths,
            )
            print("\n" + "=" * 70)
            print("GIT CLOSURE")
            print("=" * 70)
            print(f"Repository : {closure['repo_root']}")
            print(f"Commit     : {closure['commit']}")
            print(f"Created    : {closure['committed']}")
            print(f"Files      : {len(closure['paths'])}")

            print("\n" + "=" * 70)
            print("PHASE 6 — LEARN COMPLETE")
            print("=" * 70)
            print(
                "Verified project knowledge was updated transactionally and "
                "the final state received Git closure."
            )
            print("\n" + "=" * 70)
            print("SIX-PHASE ENGINEERING CYCLE COMPLETE")
            print("=" * 70)
            break

        should_repair = bool(
            evaluation.next_action == "START_ANOTHER_CYCLE"
            and evaluation.remaining_work
            and engineering_cycle < max_engineering_cycles
        )
        if not should_repair:
            break

        engineering_cycle += 1
        print("\n" + "=" * 70)
        print(
            f"AUTONOMOUS REPAIR CYCLE {engineering_cycle} / "
            f"{max_engineering_cycles}"
        )
        print("=" * 70)
        execution_engine.append_repair_cycle(
            queue,
            evaluation.remaining_work,
        )
        print()
        execution_engine.print_report(queue)
        status = execution_engine.run_desktop_tasks(
            project_path,
            queue,
            print_build_output=False,
        )
        orchestrator.record_execution_status(status)
        print(f"\nRepair execution stopped with status: {status}")
        print()
        execution_engine.print_report(queue)

        if status == "WAITING_FOR_DEVICE_VERIFICATION":
            print(
                "Repair desktop work is complete. Connect the phone for the "
                "single grouped re-verification block."
            )
            phone_choice = input(
                "Phone connected, unlocked, and authorized? (Y/N): "
            ).strip().lower()
            if phone_choice != "y":
                break
            device_config = config.get("device", {}) if isinstance(config, dict) else {}
            device_result = DeviceEngine().run_grouped_block(
                queue,
                configured_package=str(device_config.get("package_name", "")),
                interactive=True,
            )
            status = "COMPLETED" if device_result.success else "FAILED"
            if status == "FAILED":
                rollback = execution_engine.rollback_after_runtime_failure(
                    project_path,
                    queue,
                )
                print("\nRUNTIME FAILURE ROLLBACK")
                print("-" * 70)
                for item in rollback:
                    print("- " + item)
            orchestrator.record_execution_status(status)

    orchestrator.print_status()

def run_legacy_chat(
    project_path: str,
    project_context: str,
    collaboration: AICollaborationLayer,
    client: OpenWebUIClient,
) -> None:
    print("\nLegacy v0.9 investigation/chat mode.")
    messages: List[Dict[str, str]] = []

    while True:
        goal = read_multiline_request()
        if not goal:
            continue

        investigation = investigate_request(project_path, goal)
        records = collaboration.prepare_evidence(
            project_path,
            investigation,
            goal,
        )

        full_prompt = collaboration.build_legacy_prompt(
            project_context,
            investigation,
            goal,
            records,
        )

        messages.append({"role": "user", "content": full_prompt})

        print("\nAssistant:\n")

        try:
            selected_model = collaboration.model_router.resolve(
                "general",
                prompt=goal,
            )
            print(f"Selected general model: {selected_model}")

            assistant_response = client.stream_chat(
                messages,
                print_output=True,
                model=selected_model,
            )
        except Exception:
            messages.pop()
            raise

        messages.append(
            {"role": "assistant", "content": assistant_response}
        )


def parse_arguments():
    parser = argparse.ArgumentParser(
        description="AI Engineering Workspace v5.0.0 Owner Contract Execution"
    )
    parser.add_argument(
        "--legacy-chat",
        action="store_true",
        help="Run the recoverable v0.9 investigation/chat workflow.",
    )
    parser.add_argument(
        "--request-file",
        default="",
        help="Load one complete engineering request from a UTF-8 text file; a trailing END line is optional.",
    )
    parser.add_argument(
        "--project",
        default="",
        help="Use this project path without asking for project selection.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_arguments()

    print("=" * 52)
    print("AI Engineering Workspace v5.0.0 — Owner Contract Execution")
    print("=" * 52)

    config = load_config()
    project_path = select_project(args.project)

    print_documentation_summary(project_path)
    project_context = load_project_context(project_path)
    print("\n✅ Project context loaded.")

    model_router = ModelRouter()
    print("\nModel routes loaded:")
    for capability, candidates in model_router.describe_routes().items():
        print(f"- {capability}: {' -> '.join(candidates)}")

    client = OpenWebUIClient(
        base_url=config["base_url"],
        email=config["email"],
        password=config["password"],
    )
    client.authenticate()

    collaboration = AICollaborationLayer(client, model_router)

    try:
        if args.legacy_chat:
            run_legacy_chat(
                project_path,
                project_context,
                collaboration,
                client,
            )
            return

        if args.request_file:
            goal = load_request_file(args.request_file)
            print("\nLoaded request file: " + os.path.abspath(args.request_file))
            run_workspace_cycle(
                project_path,
                project_context,
                goal,
                collaboration,
                config,
            )
            return

        while True:
            goal = read_multiline_request()
            if not goal:
                continue

            run_workspace_cycle(
                project_path,
                project_context,
                goal,
                collaboration,
                config,
            )
    finally:
        client.unload_all_models()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n\nInterrupted by user.")
    except SystemExit:
        print("\nEnding conversation.")
    except Exception as error:
        print("\n❌ Workspace failed.")
        print(error)
        sys.exit(1)
