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
    print("PHASE 7 SEMANTIC-COVERAGE ALIGNMENT: PASS")
    print("=" * 72)
    print("- legacy navigation evidence selection: PASS")
    print("- preferences[CollectorModeKey] observation: PASS")
    print("- NavHost/startDestination transition evidence: PASS")
    print("- supporting runtime exclusion from DECIDE: PASS")
    print("- exact Collector Mode write anchor: PASS")
    print("- Screens.kt deterministic ALREADY_FIXED decision: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
