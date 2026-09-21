# AI Engineering Workspace — Project State

**Version:** v2.5.0 Runtime Evidence Investigation Release  
**Date:** July 18, 2026  
**Status:** Offline acceptance verified. Runtime-crash investigations now consume explicitly named preserved Logcat/device evidence and cannot be misclassified as the already-fixed Phase 7 verification-only path.

## v2.5.0 correction

The real Phase 7 crash-investigation rerun exposed two orchestration defects in v2.4.0:

1. explicit absolute paths to preserved Logcat/device reports outside the Echo Music repository were ignored by project-only source scanning;
2. the generic deterministic Phase 7 transition compiler classified the runtime-crash investigation as `VERIFY_ONLY`, then execution reached the unrelated current-state review path.

v2.5.0 adds read-only external runtime-evidence ingestion, fatal-exception/stack-trace adequacy gates, deterministic Stage-A runtime facts, and a runtime-crash decision gate. A captured fatal crash can no longer be normalized into `VERIFY_ONLY` or no-change. The transition compiler is explicitly excluded from runtime-crash goals.

## Required next behavior

Rerun the Phase 7 runtime-crash investigation prompt. UNDERSTAND must list the named Logcat as `runtime_evidence`, show `[FOUND] captured fatal exception` and `[FOUND] captured relevant stack trace`, and Stage B must synthesize a change decision citing Logcat plus current implementation evidence. Stop at owner approval; do not approve execution until the decision package is independently reviewed.

---

# AI Engineering Workspace Project State

**Version:** v2.4.0 Deterministic Verification-Only Review Release  
**Date:** July 18, 2026  
**Status:** Offline end-to-end acceptance verified; the already-fixed Echo Music Phase 7 path now reaches exact build/APK/device preflight without decision, implementation, current-state review, or repair model calls.

## Current capability

The Workspace implements:

UNDERSTAND → DECIDE → EXECUTE → BUILD & VERIFY → EVALUATE → LEARN

It preserves source evidence, approval gates, Git checkpoints, rollback state, build logs, APK integrity evidence, device evidence, project documentation, and scoped Git closure.

## v2.4.0 verification-only correction

The v2.3.0 rerun correctly recognized that the Phase 7 source correction already existed and generated a `VERIFY_ONLY` plan. Desktop execution then sent the current source to the general model-assisted code-review path. Both Qwen review attempts timed out. The Workspace subsequently attempted an implementation-model repair even though the approved plan explicitly required no source modification.

v2.4.0 fixes that orchestration defect:

- verification-only Phase 7 source review compiles deterministically from exact current-source anchors;
- the review verifies `CollectorModeKey`, the live toggle callback, `rememberPreference`, the previous-mode state, the enabled Library redirect, the guarded true-to-false Home redirect, bounded `popUpTo`, `launchSingleTop`, and the single previous-mode update;
- approved current source returns `deterministic-phase7-current-state-review` with zero model attempts;
- missing or duplicated anchors block safely without a model call;
- verification-only code-review tasks have `max_repairs=0`;
- the execution engine explicitly prohibits implementation repair during current-state review;
- the exact one-task Gradle build, expected-APK provenance, desktop integrity, and grouped device preflight remain unchanged.

## Deterministic Phase 7 path

For the verified Collector Mode transition class:

- Stage A is source-grounded and checkpoint-compatible;
- Stage B compiles from exact source evidence without a decision or repair model;
- missing source transitions compile through deterministic T003/T004 execution;
- already-present transitions use deterministic current-state review;
- no verification-only review repair may modify source;
- Gradle receives exactly `assembleArm64FossDebug`;
- the exact expected APK is recorded even when unchanged;
- desktop verification checks source scope, build log, APK SHA-256, archive integrity, manifest/dex, and unintended repository changes;
- the phone is requested only after artifact provenance and all desktop work pass.

General engineering tasks retain the model-assisted path with the same evidence, approval, rollback, verification, evaluation, learning, and Git safeguards.

## Verified acceptance

- **76/76 offline tests passed.**
- The exact real verify-only failure was reproduced: current-state review tried Qwen and then attempted a model repair.
- The fixed current-state review approved the complete Phase 7 source with `NeverCallClient`, proving zero local-model calls.
- A missing/unguarded disabled transition blocked deterministically with zero model calls.
- Verification-only execution queues record zero permitted review repairs.
- The full already-fixed path completed source review, `assembleArm64FossDebug`, unchanged expected-APK capture, APK integrity, repository-scope verification, and device preflight.
- Existing deterministic DECIDE, deterministic source execution, rollback, exact Gradle-task isolation, and APK-provenance tests remained green.

## Next action

Install v2.4.0 and rerun the same Phase 7 prompt. The existing Echo Music correction should produce a verification-only plan. Approve the plan and desktop gate.

The review must report:

`Model    : deterministic-phase7-current-state-review`

`Attempts : 0`

No `Requesting strict JSON from Ollama` may appear during current-state review, and no repair patch may be generated. The build must then record the exact expected APK and proceed to the grouped device gate.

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
