from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--agent", required=True)
    args = parser.parse_args()

    agent = Path(args.agent).resolve()
    sys.path.insert(0, str(agent))
    os.chdir(agent)

    import workspace_acceptance_test as suite

    suite.test_second_runtime_crash_implementation_and_review_use_no_model()
    suite.test_second_runtime_crash_verify_only_current_state_review_uses_no_model()
    suite.test_second_runtime_crash_verify_only_eager_state_blocks_without_model()

    print("=" * 72)
    print("MAINSCREENS VERIFY-ONLY CURRENT-STATE REVIEW: PASS")
    print("=" * 72)
    print("- normal eager-to-getter patch review: PASS")
    print("- already-fixed getter current-state review: APPROVED")
    print("- eager current state: BLOCKED")
    print("- local model calls: NONE")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
