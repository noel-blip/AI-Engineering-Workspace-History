## v4.0.0 Strict Stabilization — 2026-07-19

- Replaced the patch-per-regression release method with fail-closed production gates.
- Corrected the v3.4.6 non-hermetic live-repository acceptance defect.
- Added strict deterministic-contract blocking with no AI fallback.
- Added stale-runtime-evidence blocking.
- Added transactional Python installer and pre/post rollback acceptance.
- Added exact request-file runner with final `END`.
- Added JVM initialization-cycle proof and second-crash root-cause record.

## v3.4.6 — 2026-07-19

- Fixed the Windows-only acceptance-fixture defect that wrote explicit CRLF through text mode, producing CRCRLF and moving the multiline source expression away from the captured stack line.
- The legacy multiline runtime-crash compiler test now writes exact CRLF bytes and remains fully deterministic with zero model calls.
- Preserved all v3.4.5 second-crash DECIDE, Screens.kt implementation/review, BUILD-before-VERIFY, and transactional source/APK rollback behavior.

## v3.4.5 — 2026-07-19
- The real grouped device run disproved the sufficiency of the MainActivity `mapNotNull` guard: Collector Mode live disable still crashed with a Kotlin non-null `screen` parameter failure at `FloatingNavigationToolbar.kt:251`.
- Exact source reconstruction proves the persistent null is created by the eager `Screens.MainScreens` companion property during nested-object/JVM class initialization.
- The bounded Echo Music correction now targets only `Screens.kt`: replace the eager list snapshot with a typed computed getter. Runtime success remains pending a fresh grouped phone block.
- Workspace runtime failure handling now restores both approved source changes and the pre-build APK.
- Isolated installation runs the full 112-test suite plus exact DAISY34 second-crash machine preflight before activation.


## v3.4.4 — 2026-07-19
- Fixed the exact production routing failure where the approved prompt said `RUNTIME CRASH FIX` while the deterministic implementation/review gate accepted only the literal phrase `runtime crash investigation`.
- Runtime-crash routing now recognizes bounded Collector Mode crash goals by semantic crash anchors (`runtime crash`, `NullPointerException`, `Screens.getRoute`, or `MainActivity.kt:627`) plus the exact MainActivity task contract.
- Added the exact user production prompt to offline acceptance and DAISY34 machine preflight; implementation and code review must make zero Ollama calls.
- Preserved the v3.4.3 BUILD-before-VERIFY queue correction.

## v3.4.2 — 2026-07-18
- Fixed the production T003 deterministic-implementation routing gap.
- Exact `navigationItems.map { it.route }.toSet()` replacement tasks now bypass Ollama and compile locally.
- Added exact production-wording machine preflight and acceptance coverage.

## v3.4.2 — Optional Supporting Batch Recovery — July 18, 2026

- Fixed the exact v3.4.0 DAISY34 pre-install failure where an optional supporting-only Stage-A batch with zero citation-valid facts was treated as fatal.
- Empty Stage-A output is accepted only for non-required Phase-7 supporting batches.
- Required empty batches, invalid facts, and globally missing architecture surfaces still block.
- Added acceptance coverage for first-run skip, checkpoint resume, and required-batch rejection.
- Full forced-CP1252 suite: 104/104 PASS.

## v3.4.0 — DAISY34 Machine-Validated Installation — July 18, 2026

- Targets the collected DAISY34 machine profile: Windows build 10.0.26200, CMD code page 437, Python 3.12.10 at the exact installed path, and Android Studio JBR Java 21.
- Validates an isolated candidate before replacing the active Agent.
- Runs the exact preserved 30,011,498-byte Phase 7 Logcat and current Echo Music repository through production investigation and deterministic DECIDE.
- Verifies the current MainActivity SHA-256 before activation.
- Forces UTF-8 for every Python entry point while preserving the original CMD code page after installation.
- Runs a post-install machine validation and automatically restores the previous Agent if activation changes behavior.
- Retains the v3.2.2 full-source recovery that repairs missing `online_home_reachability` from exact current source without a model retry.
- Adds machine-profile and machine-preflight regression tests.

## v3.2.1 — Windows Acceptance Line-Ending Correction — July 18, 2026

- Corrected the Windows console-encoding acceptance test to compare normalized raw UTF-8 bytes, allowing Windows CRLF without weakening the Unicode safety requirement.
- No production Workspace behavior changed from v3.2.0.

# Changelog

## v3.2.1 — Production Runtime Recovery — July 18, 2026

- Replaced whole-file runtime ingestion with streaming bounded crash-block extraction.
- Added the preserved 30,011,498-byte Phase 7 Logcat to mandatory production acceptance.
- Bound the captured `NullPointerException`, `Screens.getRoute()`, and `MainActivity.kt:627` to current source evidence.
- Added deterministic runtime-crash DECIDE, implementation, and code-review compilers for the exact proven expression.
- Rejected conflicting exception names, failed symbols, source frames, VERIFY_ONLY, and stale decision checkpoints.
- Isolated desktop/closure requirements from grouped phone verification.
- Added automatic device fail-fast and stopped remaining runtime checks after a captured fatal crash.
- Added global Stage-A surface reconciliation across arbitrary evidence batch layouts.
- Added a production regression that reproduces the previously repeated `online_home_reachability` omission and verifies deterministic repair without any model call.
- Expanded consolidated acceptance to 96 tests.

## v2.5.1 — Custom Crash Evidence Investigation — July 18, 2026

- Added Echo Music `ComposeInternal` + `CrashHandler` fatal-sequence recognition.
- Added false-positive protection requiring a nearby exception class and stack frame.
- Added exact stack-frame source-line extraction such as `MainActivity.kt:627`.
- Added required DECIDE coverage for the exact current source line referenced by the crash.
- Added decision-quality enforcement requiring citations to both Logcat and the stack-referenced source.
- Added three regressions for custom-handler detection, exact source anchoring, and vendor-noise rejection.

## v2.5.0 — Runtime Evidence Investigation — July 18, 2026

- Added read-only ingestion of explicitly named `.txt`, `.log`, `.json`, `.trace`, and `.out` evidence outside the selected project.
- Added mandatory fatal-exception and relevant-stack-trace coverage for runtime-crash investigations.
- Excluded runtime-crash goals from the deterministic Phase 7 transition/verification-only compiler.
- Added deterministic Stage-A facts for captured fatal exception and stack trace while retaining exact source-line citations.
- Added a decision-quality invariant that rejects `VERIFY_ONLY` or no-change when captured fatal runtime evidence exists.
- Preserved runtime Logcat citations during Stage-B reference canonicalization alongside implementation targets.
- Added missing-path fail-fast behavior before any model request.
- Added four new runtime-evidence regressions; 80 top-level offline acceptance tests pass.

## v2.4.0 — Deterministic Verification-Only Review — July 18, 2026

- Fixed the real already-corrected Phase 7 rerun where `VERIFY_ONLY` current-state review still called Qwen twice and timed out.
- Prevented the code-review repair loop from invoking an implementation model for a verification-only plan that explicitly permits no source changes.
- Added exact deterministic current-source validation for `CollectorModeKey`, the settings toggle callback, live preference observation, previous-mode state, enabled Library redirect, guarded true-to-false Home transition, bounded back-stack operation, single-top behavior, and state update.
- Current valid Phase 7 source now reports `deterministic-phase7-current-state-review` with zero attempts.
- Missing, duplicated, or unguarded transition anchors block safely without any review or repair model call.
- Verification-only queue creation now sets code-review repairs to zero; execution adds a second hard prohibition on current-state repair.
- Added regressions for no-model approval, deterministic missing-anchor rejection, zero-repair queue policy, and the full already-fixed unchanged-APK path.
- Consolidated suite: **76/76 offline tests passed**.

## v2.3.0 — Verified APK Provenance and Device Preflight — July 18, 2026

- Fixed the real device-gate failure where a successful build produced/reused the expected APK but `build_result.artifacts` remained empty because only newly modified artifacts were recorded.
- Extracts the exact `Expected APK:` path from the original multi-line owner goal.
- Records and hashes the expected artifact even when Gradle leaves its timestamp unchanged.
- Fails the build contract when the explicitly expected artifact is absent.
- Stores artifact provenance fields: expected, created-or-updated, verified, SHA-256, size, path, and build working directory.
- Marks artifacts verified only after the complete desktop verification pass succeeds.
- Adds pre-device checks for completed desktop verification, exact expected-APK selection, file existence, SHA-256 stability, ZIP integrity, manifest, and dex.
- Prevents phone prompts and ADB commands when APK provenance is incomplete.
- Added regressions for unchanged expected APKs, missing expected APKs, wrong-variant selection, and unverified-artifact rejection.
- Consolidated suite: **73/73 offline tests passed**.

## v2.2.0 — Exact Gradle Task Isolation — July 18, 2026

- Fixed the real Phase 7 build failure in which the multi-line owner goal was normalized into one line before build-task resolution.
- Prevented the later lifecycle heading `BUILD & VERIFY` from being misread as a second Gradle task after `assembleArm64FossDebug`.
- Build resolution now preserves original line boundaries and applies a specific-task-first policy.
- If a specific variant task and a generic task coexist, the generic task is discarded before Gradle execution.
- Added an execution-time guard that repairs compatible stale queues containing `assembleArm64FossDebug, BUILD`.
- Build artifact evidence now records distributable files under `build/outputs` or `build/libs`; Gradle intermediary jars are excluded.
- Added regressions using the real long Phase 7 lifecycle shape and a strict fake wrapper that fails if any task except `assembleArm64FossDebug` reaches Gradle.
- Added a full stale-queue reproduction proving source edit, deterministic review, exact one-task build, APK verification, and device-gate stop without rollback.
- Consolidated suite: **68/68 offline tests passed**.

## v2.0.0 — Deterministic Decision Compiler — July 18, 2026

- Removed local-model ownership from the real Phase 7 Stage-B path.
- Added exact source-block parsing for `CollectorModeKey`, `onCollectorModeChange`, `rememberPreference`, `navigationItems`, `defaultOpenTab`, and `LaunchedEffect(collectorMode, currentRoute)`.
- Compiles a HIGH-confidence root cause and one-file bounded plan when the live-disable transition is missing.
- Compiles a verification-only plan when both enabled and disabled transitions already exist.
- Preserves exact compiler citations instead of replacing them with weaker generic Stage-A facts.
- Binds the compiled package to the current Stage-A fact-set SHA-256 and resumes it without a model call.
- Preserves compatible configuration, logs, telemetry, runtime state, and v1.5.6-keyed DECIDE checkpoints.
- Added five direct regressions: zero-model Stage B, checkpoint resume, already-fixed verification-only, full Orchestrator first-attempt approval, and migration from the rejected v1.6.5 Stage-B package.
- Consolidated suite: **62/62 offline tests passed**.

## v1.6.5 — Exact Full-File Evidence Anchors — July 18, 2026

- Added supplemental exact source ranges verified directly from the current project file.
- Preserved evidence-record and DECIDE checkpoint fingerprints while repairing miscentered legacy windows.
- Fixed required `PreferenceKeys.kt` evidence recovery when `CollectorModeKey` is outside the selected primary window.
- Made deterministic exact-source Stage A the default for Phase-7 architecture investigations, including fresh runs.
- Kept strict citation bounds, semantic surface validation, fact-set SHA-256 binding, LOW-confidence rejection, and no-model failure behavior.
- Added regression tests for the real E4 miscentered-window failure and fresh Phase-7 zero-Stage-A-model behavior.

## v1.6.4 — Deterministic Stage-A Recovery and Fact-Set Binding — July 18, 2026

- Replaced whole-batch Phase-7 checkpoint regeneration with deterministic fact-level recovery from exact source anchors.
- Valid facts are retained; only semantically invalid facts are removed.
- Interrupted missing batches are reconstructed and checkpointed without a model call.
- Added a direct seven-batch regression reproducing the real Echo Music interruption: batches 1–3 resume, batch 4 reconstructs, batches 5–7 sanitize, and no Stage-A model is called.
- Required `supporting` facts must contain goal-relevant architecture markers, closing the unrelated-evidence loophole.
- If exact source anchors are unavailable, recovery blocks before any local-model retry instead of spending another 40+ minutes on two models.
- Stage-B packages are now bound to the SHA-256 of the validated Stage-A fact set; stale or legacy packages are discarded automatically.
- Stage-B invalidation is persisted immediately after every Stage-A change, so interruption cannot leave a stale decision marked reusable.
- Existing configuration, runtime state, logs, telemetry, and `1.5.6`-keyed checkpoints remain compatible.
- Consolidated suite: **55/55 offline tests passed**.

## v1.6.3 — Decision Quality and Semantic Checkpoint Revalidation — July 18, 2026

- Added a deterministic decision-quality gate before planning and owner approval.
- LOW-confidence source-change decisions are blocked.
- Speculative root-cause wording, unresolved assumptions/unknowns, missing risks, vague code tasks, and target/task mismatches are blocked.
- Added a second Review Engine defense so an invalid package cannot bypass the collaboration validator.
- Expanded compact repair so it can correct root cause, risks, strategy, assumptions, unknowns, confidence, citations, and plan fields.
- Final DECIDE citations are target/claim scoped; investigation windows are not cited merely because they were selected.
- Added semantic Stage-A surface validation. A cited excerpt must contain implementation markers for the assigned architecture surface.
- Saved Stage-A checkpoints are revalidated on resume. Only invalid batches are regenerated.
- Regenerating any Stage-A batch invalidates the stale Stage-B package and forces a new synthesis from corrected facts.
- Existing checkpoint key remains `1.5.6` for selective reuse.
- Consolidated suite: **49/49 offline tests passed**.

## v1.6.2 — Claim-Scoped Decision Validation — July 18, 2026

- Removed the false Stage-B requirement to cite every architecture surface investigated during UNDERSTAND.
- Preserved strict Stage-A architecture coverage before DECIDE.
- Preserved original source-line bounds, Stage-A citation provenance, required-evidence citations, bounded schemas, and rollback safeguards.
- Canonical citation repair now prioritizes required and targeted evidence records instead of trying to satisfy an impossible global surface checklist within the 12-reference schema cap.
- Existing v1.5.6-compatible Stage-A and v1.6.1 Stage-B checkpoints remain reusable.
- Consolidated suite: **43/43 offline tests passed**.

# AI Engineering Workspace — Changelog

## v1.6.1 — Resumable Decision Repair — July 17, 2026

### Repair Pipeline

- Removed the full owner goal and raw source excerpts from decision-repair prompts.
- Repair now uses exact deterministic validation failures, the Stage-A validated fact catalogue, and only current fields that may need correction.
- Added a bounded repair-specific JSON schema and adaptive 900–2,048-token output reserve.
- Added deterministic citation canonicalization using only Stage-A validated ranges.
- The fallback repair model receives validation errors from the fully merged candidate package, not merely the patch object.

### Resume and Failure Recovery

- Completed Stage-B packages are now stored in the DECIDE checkpoint, not only their SHA-256.
- Restarting after a repair failure resumes the Stage-B package and goes directly to repair.
- Deterministically repaired packages are checkpointed without a model call.
- The Stage-A checkpoint version remains `1.5.6`, preserving all existing Phase 7 extraction work.

### Verification

- Added five regression tests for compact repair preflight, validated-fact citation repair, Stage-B package resume, deterministic repair checkpointing, and bounded repair schemas.
- Consolidated suite: **42/42 offline tests passed**.

## v1.6.0 — Consolidated Release — July 17, 2026

### Consolidation

- Replaced the v1.5.3–v1.5.8 overlay chain with one complete Workspace distribution.
- Removed historical patch-application files from the active installation.
- Added a transactional full installer that preserves configuration, runtime state, logs, and DECIDE checkpoints.

### DECIDE Reliability

- Preserved semantic evidence ranking, architecture coverage, strict citations, evidence deduplication, practical Stage-A batches, resumable checkpoints, timeout telemetry, strict complete JSON parsing, and truncation classification.
- Increased bounded Stage-B output capacity to 4,096 tokens.
- Tightened Stage-B field sizes and item counts to reduce truncation risk.

### Device Verification

- Added a real grouped Android ADB verification engine.
- Desktop work must complete before the phone is requested.
- Captures and restores `stay_on_while_plugged_in` and `screen_off_timeout`.
- Installs and launches only the verified APK recorded by the build task.
- Captures package, window, Logcat, and owner-observation evidence.
- Prints exactly: `You can disconnect the phone now.`

### Learning and Closure

- Learning now targets the selected project’s six permanent documents.
- Final Git closure stages and commits only approved source and updated project-documentation paths.
- Unrelated dirty files remain untouched.

### Verification

- Added offline tests for desktop/device queue separation, target-project documentation discovery, phone-state restoration, and scoped Git closure.
