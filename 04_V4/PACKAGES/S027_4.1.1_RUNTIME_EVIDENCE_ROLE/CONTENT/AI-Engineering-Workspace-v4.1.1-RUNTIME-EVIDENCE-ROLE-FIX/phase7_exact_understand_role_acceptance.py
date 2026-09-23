from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--agent", required=True)
    parser.add_argument("--repo", required=True)
    args = parser.parse_args()

    agent = Path(args.agent).resolve()
    repo = Path(args.repo).resolve()
    sys.path.insert(0, str(agent))
    os.chdir(agent)

    from engines.investigation_engine import investigate_request

    request_path = agent / "requests" / "PHASE7_SECOND_RUNTIME_CRASH.txt"
    require(request_path.is_file(), f"Request missing: {request_path}")
    goal = request_path.read_text(encoding="utf-8")
    investigation = investigate_request(str(repo), goal)

    require(
        investigation["adequate"] is True,
        "Exact production UNDERSTAND path remained blocked: "
        + repr(investigation["adequacy_errors"]),
    )

    statuses = {
        Path(item["path"]).resolve(): item
        for item in investigation["external_evidence_statuses"]
    }

    crash_log = (
        agent
        / "workspace_logs"
        / "device"
        / "20260718-191731-925321-UTC-logcat.txt"
    ).resolve()
    clean_log = (
        agent
        / "workspace_logs"
        / "device"
        / "20260719-114316-212174-UTC-logcat.txt"
    ).resolve()
    report = (
        agent
        / "workspace_logs"
        / "device"
        / "20260719-114316-212174-UTC-device-report.json"
    ).resolve()
    package = (
        agent
        / "workspace_logs"
        / "device"
        / "20260719-114316-212174-UTC-package.txt"
    ).resolve()
    window = (
        agent
        / "workspace_logs"
        / "device"
        / "20260719-114316-212174-UTC-window.txt"
    ).resolve()

    for path in (crash_log, clean_log, report, package, window):
        require(path in statuses, f"Named evidence status missing: {path}")

    require(
        statuses[crash_log]["role"] == "crash_required"
        and statuses[crash_log]["status"] == "selected_crash_block",
        "Original crash Logcat was not required and selected as the fatal block.",
    )
    require(
        statuses[clean_log]["role"] == "clean_verification"
        and statuses[clean_log]["status"] == "no_fatal_block_found",
        "Successful-run Logcat was not accepted as readable clean evidence.",
    )
    for path in (report, package, window):
        require(
            statuses[path]["role"] == "supporting",
            f"Supporting runtime artifact received the wrong role: {path}",
        )
        require(
            statuses[path]["status"] == "selected_supporting",
            f"Supporting runtime artifact was not readable: {path}",
        )

    require(
        investigation["unreadable_file_count"] == 0,
        "Readable clean verification evidence was counted as unreadable.",
    )
    require(
        clean_log.as_posix().casefold()
        in {
            Path(path).resolve().as_posix().casefold()
            for path in investigation["external_evidence_paths"]
        },
        "Clean successful-run Logcat was omitted from readable evidence paths.",
    )

    print("=" * 72)
    print("PHASE 7 EXACT UNDERSTAND RUNTIME-ROLE ACCEPTANCE: PASS")
    print("=" * 72)
    print("- original crash Logcat: crash_required + selected_crash_block")
    print("- successful-run Logcat: clean_verification + no_fatal_block_found")
    print("- report/package/window: supporting + readable")
    print("- evidence adequacy: READY")
    print("- ADB/build/device actions: not invoked")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
