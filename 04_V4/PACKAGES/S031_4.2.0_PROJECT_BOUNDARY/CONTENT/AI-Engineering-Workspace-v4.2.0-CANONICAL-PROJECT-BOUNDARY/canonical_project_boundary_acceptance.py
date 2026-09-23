from __future__ import annotations

import argparse
import os
from pathlib import Path
import sys


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--agent", required=True)
    args = parser.parse_args()

    agent = Path(args.agent).resolve()
    sys.path.insert(0, str(agent))
    os.chdir(agent)

    import workspace_acceptance_test as suite

    suite.test_parent_selection_resolves_single_nested_git_gradle_project()
    suite.test_source_scan_excludes_newer_sibling_backup_and_marks_git_authority()
    suite.test_explicit_parent_project_selection_returns_canonical_root()
    suite.test_plain_non_repository_project_remains_supported()
    suite.test_ambiguous_nested_projects_block_instead_of_mixing_sources()
    suite.test_request_file_removes_optional_end_and_explicit_project_skips_prompt()

    print("=" * 72)
    print("CANONICAL PROJECT-BOUNDARY ACCEPTANCE: PASS")
    print("=" * 72)
    print("- parent-directory selection: SUPPORTED")
    print("- nested Git/Gradle root: RESOLVED")
    print("- newer sibling backup: EXCLUDED")
    print("- Git working-tree source role: AUTHORITATIVE")
    print("- plain non-repository project: PRESERVED")
    print("- multiple equal repositories: BLOCKED SAFELY")
    print("- model calls: NONE")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
