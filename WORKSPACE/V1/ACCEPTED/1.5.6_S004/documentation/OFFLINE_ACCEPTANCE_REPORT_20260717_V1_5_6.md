# AI Engineering Workspace v1.5.6 Offline Acceptance Report

**Date:** 2026-07-17  
**Scope:** Stage-A practical batching, complete-JSON enforcement, output-reserve scaling, and truncation classification.

## Real failure evidence

The preserved v1.5.5 protocol log proved that the primary model response was not a valid wrong-shaped payload. It was truncated:

- model: `qwen3.5:9b-q4_K_M`
- prompt tokens evaluated: 10,468
- prompt throughput: 12.3829 tokens/second
- output tokens generated: 700
- output throughput: 3.0831 tokens/second
- first output latency: 860.954 seconds
- total elapsed: 1,088 seconds
- Ollama completion reason: `length`
- response state: incomplete JSON ending inside a fact string

The v1.5.5 parser scanned the incomplete outer response, found a complete nested fact object, and misreported `Stage-A facts must be a list.` The fallback 14B model produced no output before the 900-second idle deadline.

## v1.5.6 correction

- Added a 3,600 estimated-input-token practical Stage-A batch target in addition to hard context preflight.
- Added Stage-A output reservation scaling from 700 to 1,200 tokens according to required evidence count.
- Replaced nested-object scanning with strict complete top-level JSON parsing.
- Retained support for one complete Markdown JSON fence.
- Added deterministic `done_reason=length` classification before JSON/schema validation.
- Added `output_truncated` protocol telemetry and finite fallback handling.
- Updated checkpoint compatibility to prevent reuse of obsolete v1.5.5 batch layouts.

## Acceptance result

- Python compilation: PASS
- Existing lifecycle regression suite: PASS
- Phase-7-shaped practical batching test: PASS
- Incomplete outer JSON rejection test: PASS
- Markdown-fenced complete JSON compatibility test: PASS
- Stage-A output reserve scaling test: PASS
- Output truncation classification test: PASS
- Total tests: **27/27 PASS**

## Boundary

Tests use temporary repositories and fake model transports. They do not prove that the real local models will complete the resumed Phase 7 run. Echo Music source, Git state, build, APK, ADB, and phone state were not modified. The grouped ADB/device engine is not part of v1.5.6.

## Required next evidence

1. Install the overlay over v1.5.5 with rollback available.
2. Run Windows-local compile and acceptance.
3. Rerun the same Phase 7 goal with the phone disconnected.
4. Verify multiple Stage-A batches complete and checkpoint independently.
5. Review the final DECIDE package before execution approval.

```text
AI ENGINEERING WORKSPACE v1.5.6 ACCEPTANCE: PASS
```
