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


def select_project() -> str:
    project_path = ""

    if os.path.exists(LAST_PROJECT_FILE):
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

        with open(LAST_PROJECT_FILE, "w", encoding="utf-8") as file:
            file.write(f"PROJECT_PATH={project_path}")

    print("\n✅ Project Selected")
    print(project_path)
    return project_path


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


def run_workspace_cycle(
    project_path: str,
    project_context: str,
    goal: str,
    collaboration: AICollaborationLayer,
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
    learning_engine = LearningEngine(
        collaboration.client,
        collaboration.model_router,
        documentation_root="documentation",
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

    print("\nAPPROVAL GATE")
    print("-" * 70)
    print(
        "This gate approves the plan, one semantic code-review repair, "
        "and one bounded Evaluation repair cycle inside the same targets. "
        "Files remain unchanged until the desktop execution gate."
    )

    choice = input(
        "Approve this plan and prepare its execution queue? (Y/N): "
    ).strip().lower()

    orchestrator.approve(choice == "y")

    if not orchestrator.approved:
        orchestrator.print_status()
        return

    queue = orchestrator.prepare_execution(execution_engine)

    if queue is not None:
        print()
        execution_engine.print_report(queue)

        print("\nDESKTOP EXECUTION GATE")
        print("-" * 70)
        print(
            "This may inspect files and create a Git checkpoint. "
            "Source changes require a structured patch."
        )
        run_choice = input(
            "Run currently available desktop tasks? (Y/N): "
        ).strip().lower()

        if run_choice == "y":
            status = execution_engine.run_desktop_tasks(
                project_path,
                queue,
                print_build_output=False,
            )
            orchestrator.record_execution_status(status)

            print(
                f"\nDesktop execution stopped with status: {status}"
            )
            print()
            execution_engine.print_report(queue)

            max_engineering_cycles = 2
            engineering_cycle = 1

            while status == "COMPLETED":
                print("\n" + "=" * 70)
                print("PHASE 4 — BUILD & VERIFY COMPLETE")
                print("=" * 70)
                print(
                    "The final source patch, semantic code review, explicit "
                    "build, repository scope, and artifact evidence passed."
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
                    print(
                        "Verified engineering evidence satisfies the "
                        "approved goal."
                    )

                    directives = LearningEngine.extract_directives(goal)
                    learning = learning_engine.learn(
                        goal=goal,
                        queue=queue,
                        evaluation=evaluation,
                        plan=orchestrator.plan,
                        milestone_completed=directives[
                            "milestone_completed"
                        ],
                        architecture_changed=directives[
                            "architecture_changed"
                        ],
                        milestone_label=(
                            "User-designated engineering milestone"
                            if directives["milestone_completed"]
                            else ""
                        ),
                    )
                    orchestrator.record_learning(learning)

                    print()
                    print(learning_engine.generate_report(learning))
                    print("\n" + "=" * 70)
                    print("PHASE 6 — LEARN COMPLETE")
                    print("=" * 70)
                    print(
                        "Verified engineering knowledge was preserved "
                        "transactionally with backups and a final report."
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
                print(
                    "Evaluation identified bounded remaining work. The "
                    "workspace will repair only the already approved targets, "
                    "then review, rebuild, verify, and evaluate again."
                )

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
                print(
                    f"\nRepair execution stopped with status: {status}"
                )
                print()
                execution_engine.print_report(queue)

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
        description="AI Engineering Workspace v1.5.4 Six-Phase Lifecycle"
    )
    parser.add_argument(
        "--legacy-chat",
        action="store_true",
        help="Run the recoverable v0.9 investigation/chat workflow.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_arguments()

    print("=" * 52)
    print("AI Engineering Workspace v1.5.4 — Six-Phase Lifecycle")
    print("=" * 52)

    config = load_config()
    project_path = select_project()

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

        while True:
            goal = read_multiline_request()
            if not goal:
                continue

            run_workspace_cycle(
                project_path,
                project_context,
                goal,
                collaboration,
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
