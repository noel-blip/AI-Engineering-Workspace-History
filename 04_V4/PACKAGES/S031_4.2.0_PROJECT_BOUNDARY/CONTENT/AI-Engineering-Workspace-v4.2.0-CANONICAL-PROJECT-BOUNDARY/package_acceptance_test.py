from __future__ import annotations

import importlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def create_repo(outer: Path, name: str) -> Path:
    project = outer / name
    current = project / "app/src/main/kotlin/example/Current.kt"
    write(current, "class Current\n")
    write(
        project / "settings.gradle.kts",
        'rootProject.name = "Fixture"\ninclude(":app")\n',
    )
    write(project / "gradlew.bat", "@echo off\n")
    write(
        project / "app/build.gradle.kts",
        'plugins { id("com.android.application") }\n',
    )
    for document in (
        "VISION.md",
        "WORKSPACE_SPECIFICATION.md",
        "PROJECT_STATE.md",
        "CHANGELOG.md",
        "KNOWLEDGE_BASE.md",
        "INVESTIGATION_LOG.md",
    ):
        write(project / document, f"# {document}\n")

    subprocess.run(
        ["git", "init"],
        cwd=project,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=True,
    )
    subprocess.run(
        ["git", "config", "user.email", "test@example.invalid"],
        cwd=project,
        check=True,
    )
    subprocess.run(
        ["git", "config", "user.name", "Test"],
        cwd=project,
        check=True,
    )
    subprocess.run(["git", "add", "."], cwd=project, check=True)
    subprocess.run(
        ["git", "commit", "-m", "fixture"],
        cwd=project,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=True,
    )
    return project


def main() -> int:
    root = Path(__file__).resolve().parent
    payload = root / "payload" / "Agent"

    with tempfile.TemporaryDirectory() as directory:
        temp = Path(directory)
        agent = temp / "Agent"
        support = agent / "support"
        support.mkdir(parents=True)

        shutil.copy2(
            payload / "support/project_boundary.py",
            support / "project_boundary.py",
        )
        shutil.copy2(
            payload / "support/source_finder.py",
            support / "source_finder.py",
        )
        write(support / "__init__.py", "")

        sys.path.insert(0, str(agent))
        try:
            boundary = importlib.import_module("support.project_boundary")
            finder = importlib.import_module("support.source_finder")

            outer = temp / "selected-parent"
            project = create_repo(outer, "Echo-Music-main")

            backup = outer / "artwork_debug_backup/Current.kt"
            write(backup, "class Historical\n")
            future = time.time() + 172800
            os.utime(backup, (future, future))

            resolved = Path(
                boundary.resolve_project_root(str(outer))
            ).resolve()
            assert resolved == project.resolve()

            files = finder.scan_project(str(outer))
            current = [
                item for item in files if item["name"] == "Current.kt"
            ]
            assert len(current) == 1
            assert Path(current[0]["path"]).resolve() == (
                project / "app/src/main/kotlin/example/Current.kt"
            ).resolve()
            assert current[0]["source_role"] == "active_tracked"
            assert not any(
                "artwork_debug_backup" in item["path"]
                for item in files
            )

            plain = temp / "plain"
            write(plain / "src/Plain.kt", "class Plain\n")
            assert Path(
                boundary.resolve_project_root(str(plain))
            ).resolve() == plain.resolve()
            plain_files = finder.scan_project(str(plain))
            assert len(plain_files) == 1
            assert plain_files[0]["source_role"] == "active_source"

            create_repo(outer, "Another-Repo")
            try:
                boundary.resolve_project_root(str(outer))
            except boundary.ProjectBoundaryError:
                pass
            else:
                raise AssertionError(
                    "Ambiguous nested repositories did not block."
                )
        finally:
            sys.path.remove(str(agent))
            for name in list(sys.modules):
                if name == "support" or name.startswith("support."):
                    sys.modules.pop(name, None)

    print("v4.2.0 PACKAGE CANONICAL-BOUNDARY ACCEPTANCE: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
