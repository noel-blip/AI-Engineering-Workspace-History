# AI Engineering Workspace Project State

**Version:** v2.3.0 Verified APK Provenance Release  
**Date:** July 18, 2026  
**Status:** Offline end-to-end acceptance verified; ready to resume Echo Music Phase 7 through deterministic DECIDE, deterministic source execution, exact one-task Gradle build, explicit APK provenance, desktop verification, and grouped device gating.

## Current capability

The Workspace implements:

UNDERSTAND → DECIDE → EXECUTE → BUILD & VERIFY → EVALUATE → LEARN

It preserves source evidence, approval gates, Git checkpoints, rollback state, build logs, APK integrity evidence, device evidence, project documentation, and scoped Git closure.

## v2.3.0 device-gate correction

The v2.2.0 run completed the exact approved build and desktop verification, but the device gate then stopped with:

`No verified APK was recorded by the build task.`

The APK existed and the Gradle build had succeeded. The Workspace recorded only artifacts whose modification time changed during that invocation. Gradle had reused an already-packaged APK, so the unchanged expected APK was omitted from `build_result.artifacts`. Desktop verification therefore verified only the build log and source scope, while the device engine correctly refused to install an unrecorded APK.

v2.3.0 fixes the Workspace contract rather than changing Echo Music:

- parses the explicit `Expected APK:` path from the original owner goal;
- records that exact artifact even when Gradle reports it UP-TO-DATE and its mtime is unchanged;
- fails the build contract if the explicitly expected artifact is missing;
- stores build working-directory and artifact provenance evidence;
- verifies APK existence, SHA-256, ZIP integrity, manifest, and dex before device access;
- marks artifacts device-eligible only after successful desktop verification;
- selects the explicitly expected APK ahead of unrelated variants;
- performs a device preflight before asking the owner to connect or authorize the phone;
- blocks safely without any ADB command when artifact provenance is incomplete.

## Deterministic Phase 7 path

For the verified Collector Mode transition class:

- Stage A is source-grounded and checkpoint-compatible;
- Stage B compiles from exact source evidence without a decision or repair model;
- T003 and T004 compile exact source changes without an implementation model;
- semantic code review is deterministic;
- Gradle receives exactly `assembleArm64FossDebug`;
- the exact expected APK is recorded even when unchanged;
- desktop verification checks source scope, build log, APK SHA-256, archive integrity, manifest/dex, and unintended repository changes;
- the phone is requested only after artifact provenance and all desktop work pass.

General engineering tasks retain the model-assisted path with the same evidence, approval, rollback, verification, evaluation, learning, and Git safeguards.

## Verified acceptance

- **73/73 offline tests passed.**
- Exact expected APK extraction was verified from the real multi-line Phase 7 goal.
- An unchanged, one-hour-old APK was recorded and hashed after a successful UP-TO-DATE-style build.
- A missing expected APK blocked the build contract before device access.
- Device preflight selected the expected APK over a larger wrong-variant APK.
- An unverified artifact was rejected before any phone command.
- The full deterministic desktop execution still reached `WAITING_FOR_DEVICE_VERIFICATION` without decision, implementation, or code-review model calls.

## Next action

Install v2.3.0 and rerun the same Phase 7 prompt. Because the Echo Music source correction already exists, the deterministic compiler should produce a verification-only package. Approve the plan and desktop gate. The build must record:

`app/build/outputs/apk/arm64Foss/debug/app-arm64-foss-debug.apk`

The device preflight must print the exact APK path and SHA-256 before asking whether the phone is connected.

The phone may remain connected during installation, but the Workspace will not issue ADB commands until preflight passes and the owner confirms the grouped device gate.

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
