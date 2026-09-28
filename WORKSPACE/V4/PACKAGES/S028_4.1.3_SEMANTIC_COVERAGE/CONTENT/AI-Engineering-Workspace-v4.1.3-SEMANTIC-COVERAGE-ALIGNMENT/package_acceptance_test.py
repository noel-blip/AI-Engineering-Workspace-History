from __future__ import annotations

import ast
import importlib
import os
import shutil
import sys
import tempfile
from pathlib import Path


OLD_TEST = "test_phase7_evidence_selection_prefers_navigation_sources"
NEW_TEST = (
    "test_phase7_supporting_runtime_cannot_crowd_out_exact_decision_sources"
)
GOAL_HELPER = "phase7_regression_goal"


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def extract_function(tree: ast.Module, name: str) -> ast.FunctionDef:
    node = next(
        (
            value
            for value in tree.body
            if isinstance(value, ast.FunctionDef)
            and value.name == name
        ),
        None,
    )
    if node is None:
        raise AssertionError(f"Acceptance function missing: {name}")
    return node


def main() -> int:
    root = Path(__file__).resolve().parent
    payload = root / "payload" / "Agent"
    validation = root / "validation_sources"
    collaboration_source = (
        payload / "integrations" / "ai_collaboration.py"
    )
    acceptance_source = payload / "workspace_acceptance_test.py"

    with tempfile.TemporaryDirectory() as directory:
        agent = Path(directory) / "Agent"
        write(agent / "integrations" / "__init__.py", "")
        write(agent / "engines" / "__init__.py", "")
        write(agent / "support" / "__init__.py", "")

        shutil.copy2(
            collaboration_source,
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
    return "\\n".join(
        str(item.get("path", ""))
        for item in files
    )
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
                acceptance_source.read_text(encoding="utf-8")
            )
            nodes = [
                extract_function(tree, GOAL_HELPER),
                extract_function(tree, OLD_TEST),
                extract_function(tree, NEW_TEST),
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
                compile(
                    module,
                    filename=str(acceptance_source),
                    mode="exec",
                ),
                namespace,
            )
            namespace[OLD_TEST]()
            namespace[NEW_TEST]()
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

    print("v4.1.3 PACKAGE SEMANTIC-COVERAGE ACCEPTANCE: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
