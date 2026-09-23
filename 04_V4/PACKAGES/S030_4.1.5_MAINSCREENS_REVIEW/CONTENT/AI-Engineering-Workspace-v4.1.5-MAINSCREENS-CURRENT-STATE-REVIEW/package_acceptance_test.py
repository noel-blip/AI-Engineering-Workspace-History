from __future__ import annotations

import importlib
import os
import shutil
import sys
import tempfile
from pathlib import Path


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def main() -> int:
    root = Path(__file__).resolve().parent
    source = root / "payload" / "Agent" / "engines" / "code_review_engine.py"

    with tempfile.TemporaryDirectory() as directory:
        agent = Path(directory) / "Agent"
        write(agent / "engines" / "__init__.py", "")
        write(agent / "support" / "__init__.py", "")
        shutil.copy2(source, agent / "engines" / "code_review_engine.py")
        write(
            agent / "support" / "strict_policy.py",
            """
def deterministic_implementation_contract(goal, paths):
    return None

def fail_closed_message(phase, contract):
    return f"{phase} blocked"
""".lstrip(),
        )

        sys.path.insert(0, str(agent))
        previous = Path.cwd()
        os.chdir(agent)
        try:
            module = importlib.import_module(
                "engines.code_review_engine"
            )

            class NeverCallClient:
                def __getattr__(self, name):
                    raise AssertionError(
                        f"Model client called unexpectedly: {name}"
                    )

            class NeverResolveRouter:
                def __getattr__(self, name):
                    raise AssertionError(
                        f"Model router called unexpectedly: {name}"
                    )

            engine = module.CodeReviewEngine(
                NeverCallClient(),
                NeverResolveRouter(),
            )
            goal = (
                "PHASE 7 SECOND RUNTIME CRASH FIX — COLLECTOR MODE "
                "LIVE DISABLE\n"
                "Captured parameter screen NullPointerException in "
                "FloatingNavigationToolbar and prove the MainScreens "
                "initialization cycle."
            )
            relative = (
                "app/src/main/kotlin/com/music/echo/"
                "ui/screens/Screens.kt"
            )
            eager = (
                "companion object {\n"
                "        val MainScreens = "
                "listOf(Home, Search, ListenTogether, Library)\n"
                "    }\n"
            )
            getter = (
                "companion object {\n"
                "        val MainScreens: List<Screens>\n"
                "            get() = "
                "listOf(Home, Search, ListenTogether, Library)\n"
                "    }\n"
            )

            approved = engine.review_existing_state(
                goal=goal,
                task_description="Review already-fixed current source.",
                source_states=[
                    {
                        "relative_path": relative,
                        "content": getter,
                    }
                ],
            )
            assert approved.approved is True
            assert approved.status == "APPROVED"
            assert (
                approved.model
                == "deterministic-main-screens-init-current-state-review"
            )
            assert approved.attempts == 0

            blocked = engine.review_existing_state(
                goal=goal,
                task_description="Review eager current source.",
                source_states=[
                    {
                        "relative_path": relative,
                        "content": eager,
                    }
                ],
            )
            assert blocked.approved is False
            assert blocked.status == "BLOCKED"
            assert (
                blocked.model
                == "deterministic-main-screens-init-current-state-review"
            )
            assert any(
                "typed computed mainscreens getter"
                in finding.requirement.lower()
                for finding in blocked.findings
            )
            assert any(
                "eager mainscreens"
                in finding.requirement.lower()
                for finding in blocked.findings
            )

            patch_review = engine.review(
                goal=goal,
                task_description="Apply the exact computed getter.",
                applied_changes=[
                    {
                        "relative_path": relative,
                        "old_text": (
                            "val MainScreens = "
                            "listOf(Home, Search, "
                            "ListenTogether, Library)"
                        ),
                        "new_text": (
                            "val MainScreens: List<Screens>\n"
                            "            get() = listOf("
                            "Home, Search, ListenTogether, Library)"
                        ),
                    }
                ],
            )
            assert patch_review.approved is True
            assert (
                patch_review.model
                == "deterministic-main-screens-init-code-review"
            )
        finally:
            os.chdir(previous)
            sys.path.remove(str(agent))
            for name in list(sys.modules):
                if (
                    name == "engines"
                    or name.startswith("engines.")
                    or name == "support"
                    or name.startswith("support.")
                ):
                    sys.modules.pop(name, None)

    print("v4.1.5 PACKAGE CURRENT-STATE REVIEW ACCEPTANCE: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
