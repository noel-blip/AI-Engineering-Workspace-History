from __future__ import annotations

import argparse
import importlib
import os
import shutil
import sys
import tempfile
from pathlib import Path


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def write_source_finder(path: Path) -> None:
    path.write_text(
        """
from pathlib import Path

def scan_project(project_path):
    root = Path(project_path)
    return [
        {
            "name": item.name,
            "path": str(item),
            "extension": item.suffix.lower(),
        }
        for item in root.rglob("*")
        if item.is_file()
    ]

def read_file(path):
    try:
        return Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None

def build_file_context(files):
    return "\\n".join(str(item.get("path", "")) for item in files)
""".lstrip(),
        encoding="utf-8",
    )


def create_project(root: Path) -> Path:
    project = root / "repo"
    project.mkdir()
    (project / "MainActivity.kt").write_text(
        "val (collectorMode) = rememberPreference(CollectorModeKey, false)\\n"
        "val navigationItems = if (collectorMode) "
        "listOf(Screens.Library, Screens.Search) else Screens.MainScreens\\n"
        "NavHost(navController, startDestination = Screens.Home.route) {}\\n"
        "LaunchedEffect(collectorMode) { "
        "navController.navigate(Screens.Home.route) }\\n",
        encoding="utf-8",
    )
    (project / "PreferenceKeys.kt").write_text(
        'val CollectorModeKey = booleanPreferencesKey("collectorMode")\\n',
        encoding="utf-8",
    )
    (project / "ContentSettings.kt").write_text(
        "onCollectorModeChange(!collectorMode)\\n",
        encoding="utf-8",
    )
    toolbar_lines = ["// filler"] * 250
    toolbar_lines.append("val selected = isSelected(screen)")
    (project / "FloatingNavigationToolbar.kt").write_text(
        "\\n".join(toolbar_lines) + "\\n",
        encoding="utf-8",
    )
    (project / "Screens.kt").write_text(
        "val MainScreens: List<Screens>\\n"
        "    get() = listOf(Home, Search, ListenTogether, Library)\\n",
        encoding="utf-8",
    )
    return project


def write_crash(path: Path) -> None:
    path.write_text(
        "E CrashHandler: App crashed\\n"
        "E CrashHandler: java.lang.NullPointerException: "
        "Parameter specified as non-null is null: parameter screen\\n"
        "E CrashHandler: at iad1tya.echo.music.MainActivity."
        "echomusicApp$lambda$14$0(MainActivity.kt:1)\\n",
        encoding="utf-8",
    )


def write_large_clean(path: Path) -> None:
    with path.open("w", encoding="utf-8") as handle:
        for number in range(130000):
            handle.write(
                f"D EchoMusic: clean-{number:06d} " + ("x" * 52) + "\\n"
            )


def goal(crash: Path, clean: Path) -> str:
    return f"""PHASE 7 RUNTIME CRASH FIX — COLLECTOR MODE LIVE DISABLE
Runtime evidence:
{crash}
Preserved verified device Logcat:
{clean}
Collector Mode app crashed while disabling live.
"""


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--payload", required=True)
    parser.add_argument("--runtime-source", required=True)
    args = parser.parse_args()

    payload = Path(args.payload).resolve()
    runtime_source = Path(args.runtime_source).resolve()

    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        agent = root / "Agent"
        (agent / "engines").mkdir(parents=True)
        (agent / "support").mkdir(parents=True)
        (agent / "engines" / "__init__.py").write_text("", encoding="utf-8")
        (agent / "support" / "__init__.py").write_text("", encoding="utf-8")
        shutil.copy2(
            payload / "engines" / "investigation_engine.py",
            agent / "engines" / "investigation_engine.py",
        )
        shutil.copy2(
            runtime_source,
            agent / "support" / "runtime_evidence.py",
        )
        write_source_finder(agent / "support" / "source_finder.py")

        sys.path.insert(0, str(agent))
        try:
            investigation_module = importlib.import_module(
                "engines.investigation_engine"
            )
            investigate_request = investigation_module.investigate_request
            project = create_project(root)
            crash = root / "crash.txt"
            clean = root / "clean.txt"
            write_crash(crash)
            write_large_clean(clean)

            positive = investigate_request(
                str(project),
                goal(crash, clean),
            )
            require(positive["adequate"] is True, repr(positive["adequacy_errors"]))
            statuses = {
                Path(item["path"]).resolve(): item
                for item in positive["external_evidence_statuses"]
            }
            require(
                statuses[crash.resolve()]["role"] == "crash_required"
                and statuses[crash.resolve()]["status"]
                == "selected_crash_block",
                "Crash role/status failed.",
            )
            require(
                statuses[clean.resolve()]["role"] == "clean_verification"
                and statuses[clean.resolve()]["status"]
                == "no_fatal_block_found",
                "Clean verification role/status failed.",
            )
            require(
                positive["unreadable_file_count"] == 0,
                "Clean verification was counted unreadable.",
            )

            missing = root / "missing.txt"
            negative_missing = investigate_request(
                str(project),
                goal(crash, missing),
            )
            require(
                negative_missing["adequate"] is False
                and any(
                    "role=clean_verification" in error
                    and "status=missing" in error
                    for error in negative_missing["adequacy_errors"]
                ),
                "Missing clean verification did not block.",
            )

            dirty = root / "dirty.txt"
            write_crash(dirty)
            negative_dirty = investigate_request(
                str(project),
                goal(crash, dirty),
            )
            require(
                negative_dirty["adequate"] is False
                and any(
                    "Preserved successful-run Logcat contains a relevant "
                    "fatal block" in error
                    for error in negative_dirty["adequacy_errors"]
                ),
                "Dirty successful-run Logcat did not block.",
            )

            only_clean = root / "only-clean.txt"
            only_clean.write_text("clean\\n", encoding="utf-8")
            generic = investigate_request(
                str(project),
                goal(only_clean, clean),
            )
            require(
                generic["adequate"] is False
                and any(
                    "Required crash evidence contains no relevant fatal block"
                    in error
                    for error in generic["adequacy_errors"]
                ),
                "Generic crash evidence became incorrectly permissive.",
            )
        finally:
            sys.path.remove(str(agent))
            for name in list(sys.modules):
                if name.startswith("engines") or name.startswith("support"):
                    sys.modules.pop(name, None)

    print("v4.1.1 PACKAGE ROLE ACCEPTANCE: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
