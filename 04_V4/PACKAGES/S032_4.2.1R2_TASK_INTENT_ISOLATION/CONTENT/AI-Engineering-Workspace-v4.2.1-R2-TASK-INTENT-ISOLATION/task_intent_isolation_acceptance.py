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

    suite.test_phase8_guardrails_do_not_activate_phase7_runtime_crash_protocol()
    suite.test_phase8_task_projection_excludes_closed_and_verification_sections()
    suite.test_phase8_understand_is_not_blocked_by_missing_crash_evidence()
    suite.test_positive_phase7_crash_and_transition_intent_remain_supported()
    suite.test_positive_one_line_crash_goal_survives_verification_clause()
    suite.test_navigation_crash_without_named_runtime_evidence_keeps_legacy_scope()
    suite.test_negated_collector_navigation_guardrail_is_not_active_scope()

    print("=" * 72)
    print("TASK-INTENT ISOLATION ACCEPTANCE: PASS")
    print("=" * 72)
    print("- Phase 8 guardrails classified as active crash: NO")
    print("- Phase 8 stale Collector-navigation coverage: NONE")
    print("- closed milestone filenames in source search: EXCLUDED")
    print("- active audio-information source terms: PRESERVED")
    print("- positive Phase 7 runtime-evidence protocol: PRESERVED")
    print("- navigation-only crash scope without named runtime evidence: PRESERVED")
    print("- positive Collector transition protocol: PRESERVED")
    print("- model calls: NONE")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
