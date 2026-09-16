# AI Engineering Workspace — Technical Specification

## Lifecycle

```text
UNDERSTAND → DECIDE → EXECUTE → BUILD & VERIFY → EVALUATE → LEARN
```

## Locked Safety Rules

1. Investigate before modification.
2. Documentation is context, not primary implementation evidence.
3. DECIDE requires architecture coverage and valid original source-line citations.
4. Every model request is context-budgeted and time-bounded.
5. Only complete top-level structured output is accepted.
6. Create a Git checkpoint before approved source modification.
7. Apply the smallest approved change; prohibit unrelated edits.
8. Build and verify desktop evidence before requesting a phone.
9. Perform all required phone checks in one grouped block.
10. Restore phone settings even after failures or interruption.
11. Evaluate against explicit evidence; never infer runtime success from build success.
12. Update target-project documentation only from verified outcomes.
13. Commit only approved source and documentation paths.
14. Snapshot expected build artifacts before BUILD and restore them with source on any grouped runtime failure.
15. A runtime failure must leave neither failed source nor a failed candidate APK as the active local state.

## DECIDE Pipeline

```text
Ranked source windows
→ architecture coverage
→ overlap deduplication
→ practical Stage-A batches
→ citation-validated facts
→ bounded Stage-B synthesis
→ deterministic decision validation
```

Stage-A checkpoints are resumable. During Phase-7 migration, each saved fact is revalidated independently. Invalid facts and interrupted missing batches are rebuilt deterministically from exact marker-bearing source ranges; recovery never starts a local model. Stage-B citations must reuse validated Stage-A ranges, and a completed Stage-B package is reusable only when its saved Stage-A fact-set SHA-256 matches the current validated facts.

## Device Engine Contract

The device engine must:

- require exactly one authorized ADB device;
- use the APK recorded by the successful build task;
- determine the package through configured metadata or Android SDK tools;
- capture original power settings;
- enable USB stay-awake temporarily;
- install and launch the verified APK;
- capture Logcat, package, and window evidence;
- request explicit owner observations for visual/audio behavior;
- restore original settings in all exit paths;
- print `You can disconnect the phone now.` after restoration.

## Documentation Contract

The selected project must contain:

- `VISION.md`
- `WORKSPACE_SPECIFICATION.md`
- `PROJECT_STATE.md`
- `CHANGELOG.md`
- `KNOWLEDGE_BASE.md`
- `INVESTIGATION_LOG.md`

Workspace documentation and target-project documentation remain separate.

## Completion Contract

`GOAL_ACHIEVED` requires all requested source, build, artifact, runtime, regression, documentation, and Git evidence. Missing phone evidence cannot be replaced by static reasoning.

## Exact Gradle task contract

- Resolve build commands from the original multi-line owner goal, never from a whitespace-flattened report string.
- Prefer specific variant tasks such as `assembleArm64FossDebug` over generic lifecycle tokens such as `build`.
- Never promote lifecycle headings or prose (`BUILD & VERIFY`) into Gradle tasks.
- Canonicalize the task set immediately before execution so compatible stale queues cannot widen an approved variant build.
- Record distributable outputs from `build/outputs` or `build/libs`; exclude `build/intermediates` from artifact evidence.
- On any build failure, preserve the complete log and roll approved source changes back exactly.

## Second-Crash Deterministic Contract

For the captured Collector Mode failure with Kotlin `parameter screen` at `FloatingNavigationToolbar.kt:251`, the Workspace must:

- ingest the exact second Logcat and exact current `MainActivity.kt`, `Screens.kt`, and `FloatingNavigationToolbar.kt`;
- prove the `Screens.MainScreens` initialization cycle before modification;
- target `Screens.kt` only;
- replace the eager list property with the typed computed getter;
- use zero model calls for DECIDE, implementation, and code review;
- build before verification;
- restore both source and the pre-build APK after any runtime failure.

