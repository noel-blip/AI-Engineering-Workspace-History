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

    suite.test_phase7_evidence_selection_prefers_navigation_sources()
    suite.test_phase7_supporting_runtime_cannot_crowd_out_exact_decision_sources()

    print("=" * 72)
    print("PHASE 7 REQUIRED-SURFACE WINDOW RECOVERY: PASS")
    print("=" * 72)
    print("- legacy navigation selection: PASS")
    print("- dense unrelated settings callbacks: REPRODUCED")
    print("- exact Collector Mode write window: RECOVERED")
    print("- unrelated switch windows: REJECTED")
    print("- Screens.kt ALREADY_FIXED decision: PASS")
    print("- local model calls: NONE")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
