# Gate 4 Stage-5 Recovery Signature and Worksite Failure Explanation Correction

Date: 2026-08-03
Status: candidate pending exact owner run
Task: `echo-baseline-reconciliation-20260801-production-facts`

## Owner evidence

The owner run of the prior candidate passed:

- 314/314 offline tests;
- both real local-model acceptance jobs;
- transactional installation;
- exact runtime preservation;
- Echo Music read-only preflight.

Stage 5 then returned `CONTRACT_INVALID` before changing the durable task:

- `first_protocol_error_exists: false`
- `retry_boundary_error_exists: false`
- message: `Failed-DECIDE recovery evidence is incomplete.`

The raw owner session log SHA-256 is recorded in
`GATE4_STAGE5_RECOVERY_RECEIPT_LOCATION_REAL_EVIDENCE_REPLAY.json`.

## Proven defect

The recovery routine assumed two legacy per-attempt files would still exist at these active paths:

- `provider_calls/decision/protocol-error.json`
- `provider_calls/decision/retry-2/request-boundary-error.json`

The preserved task no longer had those files at the assumed paths. The routine therefore blocked even though the durable task failure still carried the exact attempt-2 request seal:

- attempt: 2
- request bytes: 15,550
- maximum: 14,336
- SHA-256: `3ff87d1bb2d687f5a8100db96a10dad4f1d153088ddde1fed0065b68c345737b`

This was a Workspace recovery-boundary defect, not an Echo Music defect.

## Safety reasoning

An attempt-2 request can only be constructed after an attempt-1 deterministic protocol rejection. The exact request SHA-256, request byte count and boundary uniquely identify the already-observed owner-checklist correction retry.

The fallback is therefore limited to that exact signature and additionally requires:

1. Current phase is `DECIDE`.
2. `UNDERSTAND` is complete and `DECIDE` is incomplete.
3. No active contract exists.
4. No owner approval exists.
5. No completed side effect exists.
6. Durable `state.failure` and `failure.json` match through canonical JSON.
7. Failure code is `PROVIDER_PROTOCOL`.
8. Failure attempt is exactly 2.
9. Request SHA-256, request bytes and maximum bytes match the known failure exactly.
10. Git HEAD, branch, index and full status remain equal to the preserved baseline.
11. All four guarded Echo Music target hashes remain exact.

Any mismatch blocks without archiving, clearing or resuming anything.

## Correction

### Recovery

- Use the legacy per-attempt files when present and hash them into the archive receipt.
- When both are absent, accept only the exact durable attempt-2 signature above.
- Record the recovery basis as one of:
  - `per-attempt-files-and-state-signature`
  - `per-attempt-files`
  - `exact-state-boundary-signature`
- Archive every active failed DECIDE artifact that still exists.
- Record absent legacy receipts explicitly instead of pretending they were archived.
- Clear only the exact failed DECIDE state.
- Preserve the same task, UNDERSTAND attempt, checkpoints, facts, Git state and app bytes.

### Future provider evidence

`attempt-summary.json` now preserves earlier protocol-error records when a later retry exceeds the request boundary. The retry boundary record is appended instead of overwriting the first attempt.

### Owner-facing worksite

The main window now parses the last machine-readable failure object and shows:

- the concrete reason;
- the evidence flags that failed;
- what remained protected;
- the technical blocker code;
- confirmation that no later stage started.

Validated model events are translated into plain physical-work descriptions. Model names and raw validation telemetry remain in the technical log only.

## Offline acceptance requirements

The correction must prove:

1. The exact current failure recovers when the two old per-attempt files are absent.
2. A different request SHA-256 blocks with byte-for-byte state preservation.
3. Recovery with present per-attempt files still works and records their hashes.
4. The first protocol error remains in `attempt-summary.json` when retry 2 is blocked by size.
5. Construction View surfaces the exact Stage-5 blocker in plain language.
6. All previous Workspace safety tests remain green.
7. Fresh extraction reproduces the complete test result.

## Owner-run success condition

The next owner run must:

1. pass offline and real local-model acceptance;
2. install transactionally with exact runtime preservation;
3. pass Echo read-only preflight;
4. recover only the exact known failed retry;
5. preserve UNDERSTAND attempt 1, 49 checkpoints and 207 facts;
6. redraw all four required source targets;
7. controller-stamp all exact owner finish criteria;
8. materialize and independently review the candidate;
9. stop at `READY_FOR_OWNER_APPROVAL` without modifying Echo Music.

No contract may be approved until its exact candidate and sealed line edit are independently reviewed.
