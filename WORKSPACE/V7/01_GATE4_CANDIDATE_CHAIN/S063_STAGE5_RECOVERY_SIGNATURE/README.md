# AI Engineering Workspace V7 — Gate 4 Exact Stage-5 Recovery

Local-only, evidence-first engineering controller for Echo Music.

Release ID: `AI-ENGINEERING-WORKSPACE-V7-GATE4-EXACT-STAGE5-RECOVERY-SIGNATURE-AND-WORKSITE-FAILURE-EXPLANATION-CANDIDATE-20260803`

## Latest exact owner result

The `G4_OWNER_CHECKLIST_FIX` owner run passed 314/314 Windows tests, both real local-model acceptance jobs, transactional installation, exact runtime preservation, and Echo Music read-only preflight.

Stage 5 then blocked before changing the task because the recovery command required two old per-attempt receipts at fixed paths. Both were absent:

- `first_protocol_error_exists: false`
- `retry_boundary_error_exists: false`
- code: `CONTRACT_INVALID`
- message: `Failed-DECIDE recovery evidence is incomplete.`

The same durable task, UNDERSTAND attempt 1, 49 checkpoints, 207 facts, Git state, and Echo bytes remained preserved. No contract, approval, build, phone action, commit, or side effect occurred.

## Current correction

The recovery boundary now accepts only one of two evidence forms:

1. The original per-attempt protocol-error and retry-boundary files, both validated and hashed.
2. When those legacy files are absent, the exact durable attempt-2 failure signature:
   - request SHA-256 `3ff87d1bb2d687f5a8100db96a10dad4f1d153088ddde1fed0065b68c345737b`;
   - request bytes 15,550;
   - maximum bytes 14,336;
   - attempt 2;
   - canonical equality between `state.failure` and `failure.json`.

Every different hash, byte count, attempt, phase, task, approval state, side-effect state, Git state, or guarded target hash still blocks without changing anything.

Future provider summaries retain the rejected first response when a later retry hits the request boundary. The Construction View now prints the exact failure reason, evidence flags, protected state, and technical code instead of a generic stop. Validated model events are translated into physical work language rather than exposing model names.

The four mandatory source pieces and controller-owned owner checklist remain independently enforced.

## Exact capacity evidence

- First real decision request: 13,295 bytes
- First request SHA-256: `d8bbf21a3b1a10a81af9d30e405230ea774c36b742cf0e5141c3a79381db1b48`
- Boundary: 14,336 bytes
- First-request margin: 1,041 bytes
- Failed old retry: 15,550 bytes
- Failed old retry SHA-256: `3ff87d1bb2d687f5a8100db96a10dad4f1d153088ddde1fed0065b68c345737b`
- Old retry excess: 1,214 bytes
- Boundary raised: no
- Corrected behavior: no retry is required merely to copy immutable owner criteria

## Construction-site owner view

The main window now explains that the owner finish checklist is stamped by the safety controller, not invented or copied by the planner. It distinguishes a first-request capacity stop from a correction-retry capacity stop, uses approximately 30-second generic heartbeats, and keeps full telemetry in background logs.

## Owner action

From a fresh extraction, run only:

```bat
RUN_OWNER_ACCEPTANCE_INSTALL_AND_RESUME_BASELINE.cmd
```

The launcher must recover only the exact sealed 15,550-byte attempt-2 failure, preserve the same task and UNDERSTAND evidence, redraw the four-piece plan, controller-seal all eleven owner completion criteria, independently review the candidate, and stop at:

```text
BASELINE_RECONCILIATION: READY_FOR_OWNER_APPROVAL
```

Do not approve the resulting contract until independent inspection proves the exact one-line `MainActivity.kt` edit, all three byte-exact ADOPT targets, complete grouped device obligations, rollback, build, commit, and closure rules.

## Documentation

Detailed Workspace Gate 1–8 and Echo Music Phase 1–10 continuity documentation remains shipped. Echo documentation drafts stay inside Workspace until the baseline is clean and are later added through a separate documentation-only Echo task.
