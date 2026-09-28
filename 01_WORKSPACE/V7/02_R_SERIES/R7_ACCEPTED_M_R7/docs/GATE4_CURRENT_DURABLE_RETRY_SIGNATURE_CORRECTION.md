# Gate 4 Current Durable Retry Signature Correction

## Owner evidence

The `G4_LEGACY_ATTEMPT_FIX` Windows run completed the full 322-test offline suite, both real local-model acceptance probes, transactional installation, runtime preservation, and Echo Music read-only preflight. Stage 5 then blocked before any task-state change.

The durable failure receipt reported this exact shape:

- phase: `DECIDE`
- code: `PROVIDER_PROTOCOL`
- message: `Provider request exceeds the configured byte boundary.`
- status: `BLOCKED_PROVIDER_PROTOCOL`
- kind: `request_too_large`
- request bytes: `15550`
- maximum request bytes: `14336`
- request SHA-256: `7095139b328684257ef9022eec74c0e79f1d0ad3b077c08ebcc56b2424400044`
- `attempt` field: absent
- per-attempt protocol-error receipt: absent
- per-attempt retry-boundary receipt: absent

No later stage started. No Echo Music file, approval, build, phone action, commit, or side effect was created.

## Proven defect

The previous recovery release recognized only the earlier documented retry seal:

`3ff87d1bb2d687f5a8100db96a10dad4f1d153088ddde1fed0065b68c345737b`

The active durable task instead contains the exact current seal:

`7095139b328684257ef9022eec74c0e79f1d0ad3b077c08ebcc56b2424400044`

Both receipts describe the same typed failure boundary and byte counts, but they are distinct request byte streams. Requiring only the earlier hash made Stage 5 fail closed even though the current durable receipt was intact.

## Smallest safe correction

Recovery now accepts an explicit closed set of two evidence-backed request seals:

1. `documented-owner-checklist-retry-v1` — `3ff87d1b...5737b`
2. `durable-owner-checklist-retry-v2` — `7095139b...00044`

The accepted request must still match all other immutable fields exactly: message, status, kind, 15,550 request bytes, 14,336-byte maximum, and either explicit attempt 2 or the known legacy missing-attempt shape.

All pre-existing guards remain mandatory:

- canonical `state.failure` equals `failure.json`;
- current phase is `DECIDE`;
- `UNDERSTAND` is complete and `DECIDE` is incomplete;
- no active contract;
- no owner approval;
- no completed side effect;
- exact Git HEAD, index, and working-tree identity;
- exact hashes for all four guarded Echo Music targets.

Unknown hashes, wrong sizes, wrong status/kind, explicit wrong attempts, Git drift, target-byte drift, approval, or any side effect still block without changing state.

## Durable receipt improvement

Successful recovery records `retry_signature_id` so the archive proves which exact sealed historical request was matched.

For the current owner state the expected value is:

`durable-owner-checklist-retry-v2`
