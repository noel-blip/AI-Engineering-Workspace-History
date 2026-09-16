# AI Engineering Workspace v1.5.7 Offline Acceptance Report

**Date:** 2026-07-17  
**Scope:** Stage-A per-evidence surface contracts, constrained structured schemas, exact fallback feedback, and checkpoint preservation.

## Real failure evidence

The v1.5.6 real Phase 7 rerun split seven evidence records into seven practical batches. Batches 1 and 2 completed and were checkpointed. Batch 3 received complete structured responses from both Qwen models, but each response assigned unsupported architecture surfaces to E5.

E5's permitted surfaces were:

- `navigation_graph`
- `preference_observation_path`
- `preference_write_path`

The primary response also assigned `preference_declaration`, `live_destination_transition`, and `online_home_reachability`. The fallback also assigned `live_destination_transition` and `online_home_reachability`. The deterministic gate rejected both and stopped safely as `BLOCKED`.

## v1.5.7 correction

- Added explicit per-evidence allowed-surface maps to Stage-A prompts.
- Marked global architecture surfaces as context-only.
- Added batch-specific JSON schemas constraining evidence IDs, surfaces, and numeric line bounds.
- Preserved deterministic per-record citation and surface validation.
- Added exact validation feedback to fallback attempts.
- Preserved v1.5.6 checkpoint compatibility so completed batches 1 and 2 can resume.

## Acceptance result

- Python compilation: PASS
- Existing lifecycle regression suite: PASS
- Stage-A prompt contract test: PASS
- Batch-specific schema constraint test: PASS
- Exact fallback validation-feedback test: PASS
- v1.5.6 checkpoint compatibility test: PASS
- Total tests: **30/30 PASS**

## Boundary

Tests use temporary repositories and fake model transports. They do not prove that the real models will complete batches 3–7 or Stage B. Echo Music source, Git, build, APK, ADB, and phone state were not modified. The grouped ADB/device engine is not part of v1.5.7.

```text
AI ENGINEERING WORKSPACE v1.5.7 ACCEPTANCE: PASS
```
