# Current Operational Handoff

## Authoritative status

- Workspace Gates 1–3: closed.
- Gate 4: exact Stage-5 failed-DECIDE recovery correction pending owner run.
- Gates 5–8: not started.
- Echo Phase 7: closed milestone; verified dirty/untracked bytes still require one safe baseline reconciliation commit.
- Echo Phase 8: blocked.

## Protected task

- Task: `echo-baseline-reconciliation-20260801-production-facts`
- Current durable phase: `DECIDE`
- Durable evidence: UNDERSTAND attempt 1, 49 checkpoints, 207 facts.
- Required Git HEAD: `3ff05fc21552aec3d044fc2ef84c75a1588fb70d`
- Required status SHA-256: `1f652a48b3c2bb31887c5d3af1d26a13e381df8e441ee66115f621aff334e4b9`
- Approval: none.
- Contract: none from the latest attempt.
- Completed side effects: none.
- Echo mutation by Workspace: none.

## Latest blocker

The owner run passed 314/314 offline tests, both real local workers, transactional installation, runtime preservation, and Echo read-only preflight. Stage 5 then blocked before changing the task because the recovery routine looked for two historical per-attempt receipts at fixed paths and neither file was present.

The durable task still identifies the exact known failed retry:

- attempt: 2
- bytes: 15,550
- boundary: 14,336
- SHA-256: `3ff87d1bb2d687f5a8100db96a10dad4f1d153088ddde1fed0065b68c345737b`
- task phase: DECIDE
- approval: none
- completed side effects: none
- Echo mutation: none

## Deterministic correction

- Require canonical equality between durable `state.failure` and `failure.json`.
- Accept the exact known attempt-2 boundary signature when legacy per-attempt files are absent.
- Continue hashing and archiving the per-attempt files when present.
- Refuse every different request hash, byte count, boundary, attempt, task phase, approval state, side-effect state, Git state, or guarded target hash.
- Archive only active failed DECIDE artifacts that still exist and record absent receipts explicitly.
- Preserve first-attempt protocol errors in `attempt-summary.json` when a retry later exceeds its request boundary.
- Keep controller-owned owner criteria, deterministic four-target completeness, one target-local fact per target, and final exact-set validation.
- Preserve the same task, UNDERSTAND attempt 1, 49 checkpoints, 207 facts, Git state, target bytes, backups, and evidence.

## Owner presentation

The primary console shows the physical worksite. On any failed stage it now extracts the final machine-readable blocker and prints the exact plain-language reason, evidence flags, protected state, and technical code. Validated model events are translated into physical work language rather than exposing model names or raw telemetry. Full technical evidence remains separate.

## Single next authorized action

Run `RUN_OWNER_ACCEPTANCE_INSTALL_AND_RESUME_BASELINE.cmd` from a fresh extraction of this release. It must recover only the exact sealed 15,550-byte failed retry, preserve the same task and UNDERSTAND evidence, redraw the four-piece plan with controller-owned finish criteria, and stop at a new owner-approval boundary. Do not approve until the contract and candidate are independently inspected.
