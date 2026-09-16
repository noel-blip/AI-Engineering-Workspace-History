# Failure, resume, and rollback

## Durable blockers

Baseline-guard mismatch, provider/transport failure, missing evidence, missing or unauthorized device, contract mismatch, build/APK failure, restoration failure, and interruption preserve the current phase and task directory. Resolve the exact blocker and resume the same task.

## Provider and process failure

Every local-model call preserves the exact request, raw Ollama response envelope or partial body, extracted response content when available, hashes, transport/protocol error, and per-attempt summary. Connect, idle, wall, request-size, response-size, HTTP, truncation, wrong-model, parse, and schema failures are distinct. One same-model schema-repair retry is allowed after a parse/contract violation. A second violation blocks. Process timeout receipts preserve drained stdout/stderr and termination evidence.

## Before model calls

Task-level branch, Git HEAD, complete status SHA-256, canonical index SHA-256, and per-file SHA-256 guards are checked before evidence selection. Any mismatch blocks without sending project evidence to a model and without modifying Echo Music.

## Before owner closure

All source work occurs in `runtime/tasks/<task-id>/execution/project`. Normal candidate changes are applied only there. ADOPT paths remain unchanged and must match the sealed identical before/after hash through scope, build, and device verification. Build/APK/device failure leaves the owner repository untouched.

## During owner closure

Before the first owner write, V7 writes a durable rollback journal containing original target bytes/existence/modes, branch, HEAD/ref, real index, staged state, and unrelated owner work. Closure uses a temporary index containing only sealed targets.

If target verification, owner writes, temporary-index operations, commit construction, ref update, real-index alignment, receipt creation, final evaluation, learning, or evidence creation fails, V7 restores exact target state, branch/ref/index/staged state, modes, and unrelated owner work. On resume, an interrupted closure is rolled back before safe reclosure. Duplicate reachable commits and false `GOAL_ACHIEVED` are blocked.

## Build and device failures

Pre-existing artifacts cannot satisfy a build. Every desktop failure writes a receipt. Device discovery, settings, installation, installed-APK identity, launch, process health, evidence capture, APK stability, and restoration are fail-closed. Every restoration operation is attempted and read back even when another restoration operation fails.

## Evidence failure

Evidence snapshots and final ZIP creation are transactional. Archive member set, order, names, timestamps/metadata, sizes, hashes, count/total claims, duplicate/case collisions, and seal are independently verified. A tampered completed bundle is quarantined and rebuilt rather than silently trusted.

## Local-model stream failures

Connection timeout, no-progress timeout, wall timeout, HTTP failure, Ollama error event, malformed NDJSON, model-identity drift, missing terminal `done=true`, response-size overflow, and schema failure are separately typed and preserved. Provider failure stops before installation or owner-repository mutation.

## Selector false-block recovery

A selector protocol failure occurs before contract creation and before project mutation. Recovery is a fresh corrected release and a fresh reconciliation task; no Echo rollback is necessary.

## Evidence-graph boundary recovery

A guarded evidence graph that exceeds task limits blocks before fact extraction, contract creation, approval, or mutation. The correction must be installed transactionally and the baseline reconciliation restarted from a fresh task state. Echo rollback is unnecessary because no Echo side effect has occurred.
