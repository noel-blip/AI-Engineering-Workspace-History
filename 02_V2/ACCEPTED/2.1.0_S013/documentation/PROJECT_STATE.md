# AI Engineering Workspace Project State

**Version:** v2.1.0 Deterministic Execution Compiler Release  
**Date:** July 18, 2026  
**Status:** Offline end-to-end acceptance verified; ready to run Echo Music Phase 7 DECIDE and desktop EXECUTE without decision, implementation, or code-review model calls.

## Current capability

The Workspace implements the six-phase lifecycle:

UNDERSTAND → DECIDE → EXECUTE → BUILD & VERIFY → EVALUATE → LEARN

It preserves evidence, rollback state, model telemetry, build logs, device evidence, project documentation, and Git closure artifacts.


## v2.1.0 execution correction

The first approved v2.0.0 desktop run proved the deterministic DECIDE package, Git checkpoint, and execution queue were correct, but T003 still delegated the exact source edit to `qwen2.5-coder:14b`. That implementation request exceeded its 300-second idle timeout before producing a patch. No Echo Music source file changed.

v2.1.0 extends the same compiler architecture into EXECUTE for this proven transition class. It reads the exact current `rememberPreference(CollectorModeKey)` declaration and the complete one-sided `LaunchedEffect(collectorMode, currentRoute)` block, then compiles the two approved source transformations directly. A deterministic semantic reviewer validates the exact final transition contract before the normal Gradle build and repository verification proceed.

For this Phase 7 path:

- T003 and T004 make zero implementation-model calls.
- Code review makes zero model calls when the exact compiled transition is present.
- Existing source anchors must match exactly; otherwise execution blocks rather than guessing.
- A full temporary nested Git/Gradle project completed checkpoint → T003 → T004 → deterministic review → build → APK integrity → repository-scope verification and stopped at grouped device verification.
- The phone remains disconnected until the desktop queue reaches the device gate.

## v2.0.0 architecture correction

The real Phase 7 run proved that Stage A had become deterministic and correct, while Stage B still depended on local models to synthesize fields that the deterministic quality gate demanded with exactness. That contradiction produced long synthesis/repair runs and repeated rejection for assumptions, unknowns, and vague tasks.

v2.0.0 introduces a deterministic decision compiler for the Collector Mode live-navigation state-transition class. It reads exact current source blocks for `CollectorModeKey`, `onCollectorModeChange`, `rememberPreference`, `navigationItems`, `defaultOpenTab`, and `LaunchedEffect(collectorMode, currentRoute)`. From those verified blocks it compiles the root cause, bounded target, concrete implementation tasks, risks, rollback, desktop verification, grouped device verification, and exact `GOAL_ACHIEVED` contract.

For this Phase 7 path:

- Stage A remains deterministic and checkpoint-compatible.
- Stage B does not call Qwen or any repair model.
- A valid compiled decision is checkpointed and resumes directly.
- If the disabled transition already exists, the compiler emits a verification-only package instead of inventing another edit.
- Exact compiler citations are preserved and revalidated against Stage-A facts.
- The plan targets only `MainActivity.kt` when the one-sided transition is proven.

General engineering tasks continue to use the existing model-assisted path with deterministic evidence, quality, review, execution, verification, evaluation, learning, rollback, and Git safeguards.

## Safety boundary

- Echo Music source is not modified during UNDERSTAND or DECIDE.
- LOW-confidence or speculative change plans cannot reach approval.
- Required evidence must have an exact goal-relevant source anchor.
- Phase 7 DECIDE cannot start a decision-synthesis or decision-repair model call when the exact transition pattern is present.
- The compiled plan requires one bounded source target, explicit risks, desktop verification, one grouped phone block, and rollback.
- Phone access begins only after all desktop work is ready.

## Verified acceptance

- 64/64 offline tests passed.
- Fresh-source defect path compiled to HIGH-confidence `AWAITING_APPROVAL` with zero model calls.
- Already-fixed path compiled to verification-only with zero model calls.
- Completed compiled package resumed from checkpoint with zero model calls.
- Full Orchestrator UNDERSTAND → DECIDE → Review reached `AWAITING_APPROVAL` on the first attempt with a client that fails if any model is called.

## Next action

Install v2.1.0 and rerun the same Phase 7 prompt. DECIDE, T003, T004, and semantic code review should complete without local-model calls; keep the phone disconnected until the grouped device gate.

## Historical v1.6.5 correction


The Phase 7 run exposed a required-evidence window centered on unrelated preference declarations. `PreferenceKeys.kt` evidence E4 covered lines 160–231, while the exact `CollectorModeKey` declaration was elsewhere in the same current source file. v1.6.4 correctly refused to fabricate a fact, but could not recover the required evidence.

v1.6.5 adds exact full-file source-anchor verification while preserving the original evidence-record fingerprint and compatible checkpoints. A required fact may use a tiny supplemental verified range only when that range is read directly from the current project file and passes the same semantic marker contract.

Phase-7 Stage A now prefers deterministic exact-source construction even on a fresh run. It does not start local-model fact extraction when the required architecture facts can be proven directly from source. Stage B remains model-generated and is invalidated whenever the exact validated fact-set SHA-256 changes.

## Safety boundary

- Echo Music source is not modified during UNDERSTAND or DECIDE.
- LOW-confidence or speculative change plans cannot reach approval.
- Required evidence must have an exact goal-relevant source anchor.
- Supplemental verified ranges do not alter checkpoint identity.
- No Stage-A local-model retry occurs for recoverable Phase-7 evidence.
- Phone access begins only after all desktop work is ready.

## Historical status

v1.6.5 is superseded by v2.0.0. Its deterministic Stage-A evidence work is retained, while v2.0.0 replaces the model-dependent Stage-B path with the deterministic decision compiler.
