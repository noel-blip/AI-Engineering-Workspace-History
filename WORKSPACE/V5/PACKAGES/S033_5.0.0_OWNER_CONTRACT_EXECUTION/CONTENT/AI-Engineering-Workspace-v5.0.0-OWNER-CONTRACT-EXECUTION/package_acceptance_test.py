from __future__ import annotations
import argparse
from pathlib import Path
import tempfile
from types import SimpleNamespace


def prompt() -> str:
    return """OWNER APPROVAL: GRANTED FOR THE EXACT SCOPE BELOW.
GOAL_ACHIEVED
====================
EXACT FILE SCOPE
====================
1. ADD:
src/New.kt
2. MODIFY:
src/Existing.kt
====================
EXACT IMPLEMENTATION
====================
----------
A. New.kt
----------
Create class NewThing on Dispatchers.IO.
----------
B. Existing.kt
----------
Preserve existing behavior and call NewThing.
====================
BUILD AND DESKTOP VERIFY
====================
gradlew.bat assembleDebug
Expected APK:
app/build/outputs/apk/debug/app-debug.apk
====================
GROUPED DEVICE VERIFICATION
====================
Run all approved device/runtime checks in one grouped phone block.
"""


def main() -> int:
    import sys
    import types

    parser = argparse.ArgumentParser()
    parser.add_argument("--agent", default="")
    args = parser.parse_args()

    package_root = Path(__file__).resolve().parent
    agent = (
        Path(args.agent).resolve()
        if args.agent
        else package_root / "payload" / "Agent"
    )
    sys.path.insert(0, str(agent))

    # The package-level test tree intentionally contains only changed files.
    # The installed Workspace has the real strict-policy module.
    if not (agent / "support/strict_policy.py").is_file():
        strict = types.ModuleType("support.strict_policy")
        strict.deterministic_implementation_contract = lambda *args, **kwargs: None
        strict.fail_closed_message = lambda *args, **kwargs: "blocked"
        strict.StrictPolicyViolation = type("StrictPolicyViolation", (RuntimeError,), {})
        sys.modules.setdefault("support.strict_policy", strict)

    from support.owner_contract import compile_owner_contract, is_owner_approved_contract
    from engines.change_engine import ChangeEngine
    from engines.planning_engine import PlanningEngine
    from engines.code_review_engine import CodeReviewEngine
    from core.orchestrator import Orchestrator

    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        (root / "src").mkdir()
        (root / "src/Existing.kt").write_text("class Existing\n", encoding="utf-8")

        contract = compile_owner_contract(str(root), prompt())
        assert is_owner_approved_contract(prompt())
        assert contract.target_operations == {
            "src/New.kt": "add",
            "src/Existing.kt": "modify",
        }
        package = contract.decision_package()
        plan = PlanningEngine().build_from_dict(prompt(), package["plan"])
        assert plan.ready_for_review
        assert [item["targets"] for item in plan.implementation_tasks] == [
            ["src/New.kt"], ["src/Existing.kt"]
        ]

        # Owner-contract orchestration must not call generic investigation or DECIDE.
        class AnalysisEngine:
            def build_from_dict(self, goal, data):
                return SimpleNamespace(
                    ready_for_planning=True,
                    confidence="HIGH",
                    root_cause=list(data.get("root_cause", [])),
                    risks=list(data.get("risks", [])),
                    assumptions=[],
                    unknowns=[],
                )

        class ReviewEngine:
            def calculate_risk(self, plan):
                self.result = SimpleNamespace(review_required=True)
                return self.result
            def validate(self, plan, analysis):
                return SimpleNamespace(status="APPROVED", review_required=True)

        class Never:
            def __getattr__(self, name):
                raise AssertionError("generic model/evidence path must not run")

        orchestrator = Orchestrator()
        orchestrator.configure(goal=prompt())
        result = orchestrator.run_foundation_cycle(
            project_path=str(root),
            project_context="",
            investigation_runner=lambda *args, **kwargs: (_ for _ in ()).throw(
                AssertionError("generic investigation must not run")
            ),
            collaboration=Never(),
            analysis_engine=AnalysisEngine(),
            planning_engine=PlanningEngine(),
            review_engine=ReviewEngine(),
        )
        assert result.outcome == "AWAITING_APPROVAL"
        assert result.attempts == 0
        assert orchestrator.plan.target_files == ["src/New.kt", "src/Existing.kt"]

        change_engine = ChangeEngine(str(root))
        created = change_engine.create_text("src/New.kt", "class NewThing\n")
        assert (root / "src/New.kt").is_file()
        change_engine.delete_created("src/New.kt", expected_sha256=created.after_sha256)
        assert not (root / "src/New.kt").exists()

        from engines.implementation_engine import ImplementationEngine
        implementation = ImplementationEngine(
            client=None,
            model_router=SimpleNamespace(resolve=lambda *a, **k: "unused"),
        )
        normalized, errors = implementation._validate_changes(
            root,
            ["src/New.kt"],
            {
                "changes": [
                    {
                        "relative_path": "src/New.kt",
                        "operation": "create_file",
                        "new_text": "class NewThing\n",
                    }
                ]
            },
        )
        assert not errors, errors
        assert normalized[0]["operation"] == "create_file"
        assert normalized[0]["expected_sha256"] == "ABSENT"

        changes = [
            {"relative_path": "src/New.kt", "operation": "create_file", "old_text": "", "new_text": "class NewThing\n"},
            {"relative_path": "src/Existing.kt", "operation": "replace_exact", "old_text": "class Existing\n", "new_text": "class Existing { val x = NewThing() }\n"},
        ]
        fake_router = SimpleNamespace(
            resolve=lambda *args, **kwargs: (_ for _ in ()).throw(
                AssertionError("code-review model must not run")
            )
        )
        review = CodeReviewEngine(None, fake_router).review(
            goal=prompt(), task_description="exact contract", applied_changes=changes
        )
        assert review.approved
        assert review.model == "deterministic-owner-contract-review"

        # Import ExecutionEngine with lightweight package-level stubs when the
        # untouched dependencies are not included in the release payload.
        if not (agent / "engines/build_engine.py").is_file():
            build_mod = types.ModuleType("engines.build_engine")
            build_mod.BuildEngine = type("BuildEngine", (), {})
            sys.modules.setdefault("engines.build_engine", build_mod)
            verify_mod = types.ModuleType("engines.verification_engine")
            verify_mod.VerificationEngine = type("VerificationEngine", (), {})
            sys.modules.setdefault("engines.verification_engine", verify_mod)
            git_mod = types.ModuleType("support.git_engine")
            git_mod.GitEngine = type("GitEngine", (), {})
            sys.modules.setdefault("support.git_engine", git_mod)
            resolver_mod = types.ModuleType("support.build_task_resolver")
            class Resolver:
                def extract_approved_tasks(self, text):
                    return ["assembleDebug"] if "assembleDebug" in str(text) else []
                def canonicalize_task_set(self, tasks):
                    return list(tasks)
                def _safe_task(self, task):
                    return task
            resolver_mod.BuildTaskResolver = Resolver
            sys.modules.setdefault("support.build_task_resolver", resolver_mod)

        from core.execution_engine import ExecutionEngine, ExecutionTaskType
        resolver = SimpleNamespace(
            extract_approved_tasks=lambda text: ["assembleDebug"] if "assembleDebug" in str(text) else [],
            canonicalize_task_set=lambda tasks: list(tasks),
            _safe_task=lambda task: task,
        )
        execution = ExecutionEngine(
            implementation_engine=implementation,
            build_task_resolver=resolver,
            verification_engine=SimpleNamespace(),
            code_review_engine=SimpleNamespace(),
        )
        queue = execution.create_queue(orchestrator.plan)
        reads = [t for t in queue.tasks if t.task_type == ExecutionTaskType.READ_SOURCE]
        modifies = [t for t in queue.tasks if t.task_type == ExecutionTaskType.MODIFY_FILE]
        assert len(reads) == 2
        assert reads[0].payload["allow_absent"] is True
        assert [task.targets for task in modifies] == [["src/New.kt"], ["src/Existing.kt"]]
        assert any(t.task_type == ExecutionTaskType.BUILD for t in queue.tasks)
        assert any(t.task_type == ExecutionTaskType.DEVICE_VERIFY for t in queue.tasks)

    print("v5.0.0 OWNER-CONTRACT FOCUSED ACCEPTANCE: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
