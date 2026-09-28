# AI Engineering Workspace Project State

**Version:** v2.2.0 Exact Gradle Task Isolation Release  
**Date:** July 18, 2026  
**Status:** Offline end-to-end acceptance verified; ready to resume Echo Music Phase 7 through deterministic DECIDE, deterministic source execution, exact one-task Gradle build, desktop verification, and grouped device gating.

## Current capability

The Workspace implements:

UNDERSTAND → DECIDE → EXECUTE → BUILD & VERIFY → EVALUATE → LEARN

It preserves source evidence, approval gates, Git checkpoints, rollback state, build logs, APK integrity evidence, device evidence, project documentation, and scoped Git closure.

## v2.2.0 build correction

The v2.1.0 run successfully completed deterministic DECIDE, deterministic T003/T004 source edits, and deterministic semantic code review. The build queue then executed two tasks:

`assembleArm64FossDebug, BUILD`

The approved owner command contained only `gradlew.bat assembleArm64FossDebug`. The second task came from a Workspace parser defect: the owner goal was flattened into one line before Gradle-wrapper parsing, so the later lifecycle heading `BUILD & VERIFY` was consumed as part of the command tail. Gradle therefore ran the requested APK build plus the broad project `build` lifecycle, generated many unrelated variants/intermediates, failed after 28m59s, and correctly rolled the source patch back.

v2.2.0 fixes the orchestration defect rather than changing Echo Music:

- preserves the raw multi-line goal for build-command resolution;
- prefers specific variant tasks over generic lifecycle tasks;
- accepts a generic task only when it is the sole task in an explicit wrapper command;
- canonicalizes the task set again immediately before Gradle execution;
- repairs compatible stale queues containing `assembleArm64FossDebug, BUILD`;
- records distributable build outputs instead of hundreds of intermediary jars.

## Deterministic Phase 7 path

For the verified Collector Mode transition class:

- Stage A is source-grounded and checkpoint-compatible;
- Stage B compiles from exact source evidence without a decision or repair model;
- T003 and T004 compile exact source changes without an implementation model;
- semantic code review is deterministic;
- Gradle receives exactly `assembleArm64FossDebug`;
- desktop verification checks source scope, build log, APK SHA-256, archive integrity, manifest/dex, and unintended repository changes;
- the phone is requested only after all desktop work passes.

General engineering tasks retain the model-assisted path with the same evidence, approval, rollback, verification, evaluation, learning, and Git safeguards.

## Verified acceptance

- **68/68 offline tests passed.**
- The real long Phase 7 lifecycle prompt scheduled exactly one Gradle task.
- A strict fake Gradle wrapper failed on any unexpected extra task; the full cycle passed.
- A stale queue containing `assembleArm64FossDebug, BUILD` was narrowed at execution time and passed without rollback.
- Intermediate jars were excluded from final artifact evidence.
- Full deterministic desktop execution reached `WAITING_FOR_DEVICE_VERIFICATION` without any decision, implementation, or code-review model call.

## Next action

Install v2.2.0, rerun the same Phase 7 prompt, approve the plan and desktop gate, and verify that the build line is exactly:

`Running Gradle task(s): assembleArm64FossDebug`

Keep the phone disconnected until the grouped device gate.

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
