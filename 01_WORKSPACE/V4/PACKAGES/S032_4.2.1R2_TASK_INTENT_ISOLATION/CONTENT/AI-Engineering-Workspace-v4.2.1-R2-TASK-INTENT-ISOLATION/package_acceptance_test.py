from __future__ import annotations

import importlib.util
from pathlib import Path
import sys


def load_module(path: Path):
    spec = importlib.util.spec_from_file_location("task_intent_payload", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("Cannot load task-intent payload.")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def phase8_goal() -> str:
    return """ECHO MUSIC — PHASE 8
CLOSED MILESTONES — PRESERVE, DO NOT REINVESTIGATE
Embedded artwork uses EmbeddedArtworkFetcher.kt and App.kt.
Do not modify Collector Mode or navigation behavior.
PHASE 8 GOAL
Implement read-only detailed local audio information.
UNRESOLVED-STATE GATE
Inspect SongEntity.kt, LocalSongScanner.kt, and MediaMetadataRetriever.
PHASE 4 — BUILD & VERIFY
Capture Logcat. Fail immediately on a fatal exception.
Collector Mode remains functional and no crash occurs.
GOAL_ACHIEVED
No crash occurs.
"""


def main() -> int:
    root = Path(__file__).resolve().parent
    payload = root / "payload" / "Agent"
    module = load_module(payload / "support" / "task_intent.py")

    goal = phase8_goal()
    assert module.is_runtime_crash_goal(goal) is False
    assert module.requires_collector_navigation_coverage(goal) is False
    assert module.required_architecture_coverage(goal) == []

    projected = module.active_investigation_text(goal).lower()
    assert "songentity.kt" in projected
    assert "localsongscanner.kt" in projected
    assert "mediametadataretriever" in projected
    assert "embeddedartworkfetcher.kt" not in projected
    assert "capture logcat" not in projected
    assert "fatal exception" not in projected

    phase7 = """PHASE 7 RUNTIME CRASH INVESTIGATION — COLLECTOR MODE LIVE DISABLE
Collector Mode crashed while disabling live. Parse the fatal exception and stack trace,
inspect navigation to Online Home, and prove root cause."""
    assert module.is_runtime_crash_goal(phase7) is True
    assert module.requires_collector_navigation_coverage(phase7) is True
    assert len(module.required_architecture_coverage(phase7)) == 9

    navigation_only = (
        "Investigate and fix the Collector Mode live-disable navigation crash. "
        "Expose anonymous Online Home without an invalid destination."
    )
    assert module.is_runtime_crash_goal(navigation_only) is False
    assert module.requires_collector_navigation_coverage(navigation_only) is True
    assert len(module.required_architecture_coverage(navigation_only)) == 6

    investigation = (payload / "engines" / "investigation_engine.py").read_text(encoding="utf-8")
    collaboration = (payload / "integrations" / "ai_collaboration.py").read_text(encoding="utf-8")
    assert "task_search_text = active_investigation_text(user_request)" in investigation
    assert "return is_runtime_crash_goal(user_request)" in investigation
    assert "return required_architecture_coverage(user_request)" in investigation
    assert "return is_runtime_crash_goal(goal)" in collaboration
    assert "return required_architecture_coverage(goal)" in collaboration
    assert 'any(marker in lower for marker in ("runtime crash", "fatal exception", "logcat"))' not in investigation
    assert 'any(marker in lower for marker in ("runtime crash", "fatal exception", "logcat"))' not in collaboration

    print("v4.2.1-R2 PACKAGE TASK-INTENT ACCEPTANCE: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
