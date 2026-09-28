# AI Engineering Workspace Project State

**Version:** v3.4.1 DAISY34 Machine-Validated Recovery
**Status:** Machine-profile validated for DAISY34 with isolated pre-install and post-install rollback gates.

## Verified capabilities

- Streams large runtime evidence without whole-file loading.
- Isolates one fatal crash block and preserves original line numbers.
- Supports AndroidRuntime and Echo Music ComposeInternal/CrashHandler failures.
- Selects the exact current source line referenced by the captured stack.
- Rejects missing, unreadable, unsupported, and no-fatal evidence explicitly.
- Rejects runtime decisions whose exception, failed symbol, source frame, or target contradict captured evidence.
- Reconciles exact Stage-A architecture surfaces globally after independent batching, preventing repeated missing-surface failures caused only by evidence layout.
- Preserves the six-phase engineering lifecycle, rollback, build, verification, evaluation, learning, and grouped phone policy.

## Current Echo Music evidence

The preserved Phase 7 crash is a `NullPointerException` involving `Screens.getRoute()` at `MainActivity.kt:627`. The Workspace must stop at owner approval after producing an evidence-consistent DECIDE package.

## DAISY34 installation contract

- Active Agent is not renamed until the isolated candidate passes compile, machine preflight, the full offline suite, the real Logcat gate, and the exact DECIDE gate.
- The preserved current Agent is restored automatically if post-install validation fails.
- The installer preserves config, runtime state, evidence logs, telemetry, and checkpoints.
