# Gate 4 Legacy Retry Attempt-Omission Recovery Correction

## Owner evidence

The `G4_STAGE5_FIX` owner run completed the safety suite, real local-model acceptance, transactional installation, runtime preservation, and Echo Music read-only preflight. Stage 5 still blocked before any task-state change. The visible Construction View reported:

- `first_protocol_error_exists=False`
- `retry_boundary_error_exists=False`
- `CONTRACT_INVALID`
- no later stage started
- Echo Music and the completed inspection remained untouched

Source classification: `VERIFIED_OWNER_OUTPUT`.

## Proven root cause

The Stage-5 fallback required the durable request-boundary details to include `attempt: 2`. The blocker being recovered was created by the older `G4_FOUR_PIECE_FIX` provider. Exact source inspection of that release proves its boundary record contained:

- `status`
- `kind`
- `request_sha256`
- `request_bytes`
- `max_request_bytes`

but did not yet include `attempt`.

Therefore the exact durable failure seal was present, but the new fallback rejected it solely because it expected a field that the historical writer never persisted.

## Smallest safe correction

Recovery now recognizes two exact durable shapes:

1. Current shape: exact immutable boundary identity plus explicit `attempt: 2`.
2. Legacy shape: the same exact immutable boundary identity, exact provider-boundary message, and an absent—not wrong—`attempt` field.

The accepted legacy identity is fixed to:

- phase: `DECIDE`
- code: `PROVIDER_PROTOCOL`
- message: `Provider request exceeds the configured byte boundary.`
- status: `BLOCKED_PROVIDER_PROTOCOL` when present
- kind: `request_too_large`
- request SHA-256: `3ff87d1bb2d687f5a8100db96a10dad4f1d153088ddde1fed0065b68c345737b`
- request bytes: `15550`
- maximum request bytes: `14336`
- `attempt` field: absent

The correction does not generalize recovery to arbitrary missing fields or arbitrary failures.

## Preserved guards

Recovery still requires all of the following before it archives anything:

- canonical byte-equivalent JSON identity between durable `state.failure` and `failure.json`;
- active phase `DECIDE`;
- completed `UNDERSTAND` and incomplete `DECIDE`;
- no active contract;
- no owner approval;
- no completed durable side effect;
- exact task and project identity;
- exact Git HEAD, index, and working-tree status identity;
- exact hashes for all four guarded Echo Music source targets;
- nonblank evidence-backed recovery reason.

Any mismatch blocks without state change.

## Durable receipt

Successful legacy recovery records:

- `recovery_basis: exact-legacy-state-boundary-signature`
- `legacy_attempt_field_missing: true`
- exact request hash, byte count, and maximum
- preserved checkpoint and fact counts
- exact archive file inventory and hashes
- owner Git identity
- state hash after recovery

## Tests

Added acceptance coverage proves:

- the exact historical no-attempt shape reopens the same task at `DECIDE`;
- UNDERSTAND evidence remains preserved;
- Echo owner bytes remain unchanged;
- the exact failed planning transaction is archived;
- a wrong request hash with the same missing-attempt shape fails closed;
- current explicit-attempt recovery remains valid;
- visible failure output exposes whether the attempt field was present and the required immutable retry identity.

## Safety and scope

No Echo Music source, APK, Git branch, commit, phone state, or protected runtime evidence is modified by this correction package. Owner Windows acceptance and real Ollama checks remain required for the exact sealed release.
