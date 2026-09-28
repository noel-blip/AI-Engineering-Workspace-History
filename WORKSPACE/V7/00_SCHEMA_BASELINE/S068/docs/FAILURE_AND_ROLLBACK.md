# Failure, resume, and rollback

## Durable blockers

Baseline-guard mismatch, provider failure, missing evidence, missing device, contract mismatch, and interruption preserve the current phase and task directory. Resolve the exact blocker and resume the same task.

## Provider protocol failure

Every local-model call preserves the exact request, raw Ollama response envelope, extracted response content when available, response SHA-256, and a per-attempt summary. One same-model schema-repair retry is allowed after a parse/contract violation. A second violation blocks with both attempts preserved. Actual-model identity mismatch blocks immediately and is never repaired by switching providers.

## Before model calls

Task-level Git HEAD, complete status SHA-256, and per-file SHA-256 guards are checked before evidence selection. Any mismatch blocks without sending project evidence to a model and without modifying Echo Music.

## Before owner closure

All source work occurs in `runtime/tasks/<task-id>/execution/project`. Normal candidate changes are applied only there. ADOPT paths remain unchanged and must match the sealed identical before/after hash through scope, build, and device verification. A failure leaves the owner repository untouched.

## During owner closure

V7 rechecks exact HEAD, complete status bytes, and index hash, then stores every original target byte. Normal targets are copied from verified sandbox bytes. ADOPT targets are not rewritten; their owner and sandbox hashes must still match the seal. The temporary Git index includes only sealed targets.

If target verification, commit construction, ref update, index alignment, or final cleanliness fails, V7 restores target bytes/existence, the original branch ref, and exact original index bytes. Unrelated owner state remains outside the target-only commit.

## Device restoration

Captured settings are restored in `finally`. Restoration failure blocks closure.

## Evidence failure

The evidence ZIP is created only after final deterministic evaluation and state persistence. Member set, sizes, hashes, seal, and duplicate names are independently verified.
