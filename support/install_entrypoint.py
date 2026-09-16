"""Safe Windows installer entry point for AI Engineering Workspace v6.1.0.

The batch launcher passes no directory arguments. This avoids Windows command-line
parsing ambiguity when a quoted candidate path ends in a backslash.
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import sys
from typing import Sequence

WORKSPACE_ROOT = Path(__file__).resolve().parents[1]
if str(WORKSPACE_ROOT) not in sys.path:
    sys.path.insert(0, str(WORKSPACE_ROOT))

from support.transactional_installer import transactional_install


RELEASE_VERSION = "6.1.0"
DEFAULT_WORKSPACE_RELATIVE = Path("Documents") / "Evidence Collection on Agent"


def resolve_install_paths(
    *,
    script_file: Path | None = None,
    user_profile: Path | None = None,
    workspace_base_override: Path | None = None,
) -> tuple[Path, Path]:
    script = (script_file or Path(__file__)).resolve()
    candidate_root = script.parents[1]
    if workspace_base_override is not None:
        workspace_base = workspace_base_override.resolve()
    else:
        profile_value = user_profile
        if profile_value is None:
            raw = os.environ.get("USERPROFILE", "").strip()
            profile_value = Path(raw) if raw else Path.home()
        workspace_base = (profile_value / DEFAULT_WORKSPACE_RELATIVE).resolve()
    return candidate_root, workspace_base


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Install AI Engineering Workspace v6 safely.")
    parser.add_argument(
        "--workspace-base",
        help="Optional controlled override used for acceptance rehearsal.",
    )
    args = parser.parse_args(argv)
    override = Path(args.workspace_base) if args.workspace_base else None
    candidate, workspace_base = resolve_install_paths(workspace_base_override=override)

    print(f"Candidate: {candidate}")
    print(f"Active base: {workspace_base}")
    print()
    try:
        result = transactional_install(candidate, workspace_base)
    except Exception as error:
        print("INSTALLATION BLOCKED — ACTIVE WORKSPACE PRESERVED OR RESTORED")
        print(f"{type(error).__name__}: {error}")
        return 1

    print("INSTALLATION SUCCESSFUL")
    print(f"Release: {result['release_version']}")
    print(f"Active Agent: {result['active']}")
    if result["backup"]:
        print(f"Rollback backup: {result['backup']}")
    print(f"Install log: {result['log']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
