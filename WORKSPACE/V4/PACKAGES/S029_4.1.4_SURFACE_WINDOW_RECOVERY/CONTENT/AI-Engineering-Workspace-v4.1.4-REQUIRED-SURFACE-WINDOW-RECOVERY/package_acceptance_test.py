from __future__ import annotations

import ast
import importlib
import os
import shutil
import sys
import tempfile
from pathlib import Path


OLD_TEST = "test_phase7_evidence_selection_prefers_navigation_sources"
DENSE_TEST = (
    "test_phase7_supporting_runtime_cannot_crowd_out_exact_decision_sources"
)
GOAL_HELPER = "phase7_regression_goal"


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def extract_function(tree: ast.Module, name: str) -> ast.FunctionDef:
    node = next(
        (
            value for value in tree.body
            if isinstance(value, ast.FunctionDef) and value.name == name
        ),
        None,
    )
    if node is None:
        raise AssertionError(f"Acceptance function missing: {name}")
    return node


def install_stubs(agent: Path) -> None:
    write(agent / "integrations" / "__init__.py", "")
    write(agent / "engines" / "__init__.py", "")
    write(agent / "support" / "__init__.py", "")
    write(
        agent / "support" / "source_finder.py",
        """
from pathlib import Path

def scan_project(project_path):
    root = Path(project_path)
    return [
        {
            "name": path.name,
            "path": str(path),
            "extension": path.suffix.lower(),
        }
        for path in root.rglob("*")
        if path.is_file()
    ]

def read_file(path):
    try:
        return Path(path).read_text(
            encoding="utf-8",
            errors="replace",
        )
    except OSError:
        return None

def build_file_context(files):
    return "\\n".join(str(item.get("path", "")) for item in files)
""".lstrip(),
    )
    write(
        agent / "support" / "strict_policy.py",
        """
class StrictPolicyViolation(RuntimeError):
    pass

def deterministic_decision_contract(goal):
    return None

def fail_closed_message(*args, **kwargs):
    return "blocked"
""".lstrip(),
    )
    write(
        agent / "engines" / "code_review_engine.py",
        "class CodeReviewEngine:\n    pass\n",
    )
    write(
        agent / "integrations" / "openwebui_client.py",
        "class StructuredRequestTimeout(TimeoutError):\n    pass\n",
    )


def main() -> int:
    root = Path(__file__).resolve().parent
    payload = root / "payload" / "Agent"
    validation = root / "validation_sources"

    with tempfile.TemporaryDirectory() as directory:
        temp = Path(directory)
        agent = temp / "Agent"
        install_stubs(agent)

        shutil.copy2(
            payload / "integrations" / "ai_collaboration.py",
            agent / "integrations" / "ai_collaboration.py",
        )
        shutil.copy2(
            validation / "investigation_engine.py",
            agent / "engines" / "investigation_engine.py",
        )
        shutil.copy2(
            validation / "runtime_evidence.py",
            agent / "support" / "runtime_evidence.py",
        )

        sys.path.insert(0, str(agent))
        try:
            investigation_module = importlib.import_module(
                "engines.investigation_engine"
            )
            collaboration_module = importlib.import_module(
                "integrations.ai_collaboration"
            )

            class NeverCallClient:
                def structured_chat(self, *args, **kwargs):
                    raise AssertionError(
                        "Deterministic acceptance called a model."
                    )

            class FakeRouter:
                def resolve(self, capability: str, prompt: str = "") -> str:
                    return "fake-model"

            class RuntimeCrashRouter:
                def resolve(self, capability: str, prompt: str = "") -> str:
                    raise AssertionError(
                        "Deterministic Phase 7 acceptance resolved a model."
                    )

                def describe_routes(self):
                    return {"decision": ["never-call"]}

                def installed_models(self):
                    return ["never-call"]

            tree = ast.parse(
                (
                    payload / "workspace_acceptance_test.py"
                ).read_text(encoding="utf-8")
            )
            nodes = [
                extract_function(tree, GOAL_HELPER),
                extract_function(tree, OLD_TEST),
                extract_function(tree, DENSE_TEST),
            ]
            module = ast.Module(body=nodes, type_ignores=[])
            ast.fix_missing_locations(module)
            namespace = {
                "Path": Path,
                "tempfile": tempfile,
                "os": os,
                "investigate_request":
                    investigation_module.investigate_request,
                "AICollaborationLayer":
                    collaboration_module.AICollaborationLayer,
                "NeverCallClient": NeverCallClient,
                "FakeRouter": FakeRouter,
                "RuntimeCrashRouter": RuntimeCrashRouter,
            }
            exec(
                compile(module, "<v414-acceptance>", "exec"),
                namespace,
            )
            namespace[OLD_TEST]()
            namespace[DENSE_TEST]()

            # Exact current ContentSettings snapshot verification.
            repo = temp / "ExactEcho"
            source_root = (
                repo / "app" / "src" / "main" / "kotlin"
                / "com" / "music" / "echo"
            )
            mapping = {
                "MainActivity.kt": source_root / "MainActivity.kt",
                "PreferenceKeys.kt":
                    source_root / "constants" / "PreferenceKeys.kt",
                "Screens.kt":
                    source_root / "ui" / "screens" / "Screens.kt",
                "FloatingNavigationToolbar.kt":
                    source_root / "ui" / "component"
                    / "FloatingNavigationToolbar.kt",
                "ContentSettings.kt":
                    source_root / "ui" / "screens" / "settings"
                    / "ContentSettings.kt",
            }
            for name, destination in mapping.items():
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(
                    validation / "Echo-Music" / name,
                    destination,
                )

            crash = temp / "captured-crash.txt"
            crash.write_text(
                "E CrashHandler: App crashed\n"
                "E CrashHandler: java.lang.NullPointerException: "
                "Parameter specified as non-null is null: parameter screen\n"
                "E CrashHandler: at iad1tya.echo.music.MainActivity."
                "lambda(MainActivity.kt:2)\n"
                "E CrashHandler: at iad1tya.echo.music.ui.component."
                "FloatingNavigationToolbarKt.ToolbarItemsContainer"
                "(FloatingNavigationToolbar.kt:251)\n",
                encoding="utf-8",
            )
            goal = (
                "PHASE 7 SECOND RUNTIME CRASH FIX — COLLECTOR MODE "
                "LIVE DISABLE\n"
                "Runtime evidence:\n"
                f"{crash}\n"
                "Reach anonymous Online Home after live navigation change.\n"
                "Inspect exact source:\n"
                f"{mapping['MainActivity.kt']}\n"
                f"{mapping['Screens.kt']}\n"
                f"{mapping['FloatingNavigationToolbar.kt']}\n"
            )

            investigation = investigation_module.investigate_request(
                str(repo), goal
            )
            if not investigation["adequate"]:
                raise AssertionError(investigation["adequacy_errors"])

            layer = collaboration_module.AICollaborationLayer(
                NeverCallClient(),
                RuntimeCrashRouter(),
            )
            records = layer.prepare_evidence(
                str(repo), investigation, goal
            )
            write_records = [
                record
                for record in records
                if (
                    record.name == "ContentSettings.kt"
                    and "preference_write_path" in record.coverage_tags
                )
            ]
            if not any(
                (
                    record.source_line_start <= 658 <= record.source_line_end
                    or record.source_line_start <= 670 <= record.source_line_end
                )
                and any(
                    (
                        "onCheckedChange = onCollectorModeChange" in line
                        or "onCollectorModeChange(!collectorMode)" in line
                    )
                    for line in record.lines
                )
                for record in write_records
            ):
                raise AssertionError([
                    (
                        record.name,
                        record.source_line_start,
                        record.source_line_end,
                        record.coverage_tags,
                    )
                    for record in records
                ])

            errors = layer.validate_evidence_adequacy(records, goal)
            if errors:
                raise AssertionError(errors)

            stage_a = layer._deterministic_stage_a_payload(
                goal,
                records,
            )
            fact_surfaces = {
                fact["surface"]
                for fact in stage_a["facts"]
            }
            required_surfaces = set(
                investigation["required_coverage"]
            )
            if not required_surfaces.issubset(fact_surfaces):
                raise AssertionError(
                    sorted(required_surfaces - fact_surfaces)
                )
        finally:
            sys.path.remove(str(agent))
            for name in list(sys.modules):
                if (
                    name == "integrations"
                    or name.startswith("integrations.")
                    or name == "engines"
                    or name.startswith("engines.")
                    or name == "support"
                    or name.startswith("support.")
                ):
                    sys.modules.pop(name, None)

    print("v4.1.4 PACKAGE REQUIRED-SURFACE WINDOW ACCEPTANCE: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
