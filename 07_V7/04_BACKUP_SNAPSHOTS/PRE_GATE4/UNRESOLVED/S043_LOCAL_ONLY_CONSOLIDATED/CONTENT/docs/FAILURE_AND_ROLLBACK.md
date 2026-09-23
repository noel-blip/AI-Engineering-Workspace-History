# Failure, resume, and rollback

## Durable blockers

Provider quota, provider unavailability, missing evidence, missing device, contract mismatch, and interruption preserve the current phase and task directory. Resume the same task after resolving the exact blocker.

## Before owner closure

All source work occurs in `runtime/tasks/<task-id>/execution/project`. A build/device failure leaves the owner repository untouched.

## During owner closure

V7 rechecks exact HEAD, complete status bytes, and index hash. It stores every original target byte. If target application, commit construction, ref update, index alignment, or final target cleanliness fails, it restores:

- target bytes/existence;
- the original branch ref;
- the exact original index bytes.

Unrelated owner state is not included in the target-only commit.

## Device restoration

Captured settings are restored in `finally`. Failure to restore is itself a device-verification failure and blocks closure.

## Evidence failure

The evidence ZIP is created only after final deterministic evaluation and state persistence. ZIP member set, size, hash, manifest seal, and duplicate names are verified independently.
