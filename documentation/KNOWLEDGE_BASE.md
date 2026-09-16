## v4 strict invariant

A gate that has not executed is UNVERIFIED, never PASS. Recognized deterministic contracts may not fall back to a model. Historical runtime evidence that predates current source must BLOCK rather than authorize duplicate mutation or verification.

## Verified failure knowledge — Collector Mode second runtime crash (2026-07-19)

- First runtime crash: `Screens.getRoute()` null dereference at `MainActivity.kt:627`.
- First correction (`navigationItems.mapNotNull { it?.route }.toSet()`) guarded only route-set creation.
- Second runtime crash: Kotlin non-null parameter violation for `screen` at `FloatingNavigationToolbar.kt:251`.
- Proven persistent-null source: eager `Screens.MainScreens = listOf(Home, Search, ListenTogether, Library)` during nested `Screens.Library` initialization.
- Smallest evidence-supported correction: a typed computed `MainScreens` getter in `Screens.kt`.
- Runtime verification of that correction has not yet occurred.
- Any failed grouped runtime candidate must restore both source and the exact pre-build APK.


## v3.4.4 — 2026-07-19
- Deterministic routing must not depend on one literal owner-goal phrase when the task is already bounded by exact target, exact source expression, crash symbol, and source line.
- `RUNTIME CRASH FIX` and `RUNTIME CRASH INVESTIGATION` are equivalent routing intents for this proven Collector Mode crash contract.
- Acceptance must execute the exact production prompt, not only a paraphrased test goal.
- BUILD-before-VERIFY remains mandatory.

## v3.4.2 — 2026-07-18
- Fixed the production T003 deterministic-implementation routing gap.
- Exact `navigationItems.map { it.route }.toSet()` replacement tasks now bypass Ollama and compile locally.
- Added exact production-wording machine preflight and acceptance coverage.

# AI Engineering Workspace — Knowledge Base

## Evidence Selection

Documentation may provide history but cannot substitute for implementation evidence in a code root-cause decision. DECIDE requires architecture-relevant source windows and valid original source-line citations.

## Local-Model Workload Design

A context window is a capacity limit, not an ideal batch size. Large evidence sets must be split into practical Stage-A batches, checkpointed individually, then synthesized from validated facts.

## Structured Output

A response ending because of the model token limit is incomplete even when it contains a valid nested JSON object. Only one complete top-level JSON object is accepted.

## Timeout Policy

Model execution is bounded by separate idle and hard deadlines. Valid slow progress may receive a larger bounded allowance; indefinite execution is prohibited.

## Device Policy

Complete all non-device work first. Request the phone only when the verified APK and one continuous grouped runtime checklist are ready. Capture original settings, enable temporary USB stay-awake, restore settings in a `finally` path, then print the disconnect message.

## Learning Policy

Project facts belong in target-project documentation and evidence repositories. Workspace behavior belongs in deterministic engines and, later, verified training datasets. Automatic model-weight training is not enabled.

## Release Policy

Use complete consolidated releases for structural changes. Small patches are allowed only for isolated, independently verified defects after the release architecture is stable.
