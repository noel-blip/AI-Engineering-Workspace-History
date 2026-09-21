# Current Stage-5 Durable Signature Correction

The latest Windows owner log proved that the active durable DECIDE failure carries request SHA-256 `7095139b328684257ef9022eec74c0e79f1d0ad3b077c08ebcc56b2424400044`, not only the earlier documented `3ff87d1b...` seal. This release recognizes both exact evidence-backed signatures as a closed set while retaining all phase, approval, side-effect, Git, and four-target byte guards. The current signature is recorded as `durable-owner-checklist-retry-v2`.

# AI Engineering Workspace V7 — Gate 4 Legacy Retry Recovery

Local-only, evidence-first engineering controller for Echo Music.

Release ID: `AI-ENGINEERING-WORKSPACE-V7-GATE4-LEGACY-RETRY-ATTEMPT-OMISSION-RECOVERY-CANDIDATE-20260803`

## Latest exact owner result

The `G4_STAGE5_FIX` owner run completed the safety rehearsals, real local-model acceptance, transactional installation, exact runtime preservation, and Echo Music read-only preflight.

Stage 5 then blocked before changing the task:

- `first_protocol_error_exists: false`
- `retry_boundary_error_exists: false`
- technical code: `CONTRACT_INVALID`
- no later stage started
- nothing was archived or cleared
- Echo Music and the completed inspection stayed untouched

The same durable task remains resumable with UNDERSTAND attempt 1, 49 checkpoints, and 207 facts preserved. No contract, approval, build, phone action, commit, or side effect occurred.

## Proven root cause

The previous Stage-5 correction required `attempt: 2` inside the durable request-boundary details.

The exact failure being recovered was written by `G4_FOUR_PIECE_FIX`. Its preserved provider source proves that its boundary record contained the exact status, kind, request hash, request bytes, and maximum bytes, but did not yet persist an `attempt` field.

Therefore the prior fallback rejected the correct historical failure solely because it expected a field the historical writer never recorded.

## Current correction

Recovery now accepts only either:

1. the exact current shape with explicit `attempt: 2`; or
2. the exact legacy shape where `attempt` is absent but every immutable identity field matches:
   - message: `Provider request exceeds the configured byte boundary.`
   - status: `BLOCKED_PROVIDER_PROTOCOL` when present
   - kind: `request_too_large`
   - request SHA-256: `3ff87d1bb2d687f5a8100db96a10dad4f1d153088ddde1fed0065b68c345737b`
   - request bytes: `15550`
   - maximum bytes: `14336`

Every wrong hash, size, maximum, message, explicit wrong attempt, phase, approval state, side-effect state, Git state, or guarded target hash still blocks without changing anything.

The recovery receipt records `recovery_basis: exact-legacy-state-boundary-signature` and `legacy_attempt_field_missing: true` when that historical shape is used.

## Existing Gate-4 protections retained

- Four mandatory source pieces remain required:
  - KEEP `App.kt`
  - REPAIR `MainActivity.kt`
  - KEEP `CustomEqualizerAudioProcessor.kt`
  - KEEP `EmbeddedArtworkFetcher.kt`
- Immutable owner completion criteria remain controller-owned and exact-set validated.
- Only the one temporary high-refresh-rate diagnostic line may be removed from `MainActivity.kt`.
- Echo Music remains locked before exact owner approval.
- Full technical evidence remains separate from the plain-language Construction View.

## Owner action

From a fresh extraction, run only:

```bat
RUN_OWNER_ACCEPTANCE_INSTALL_AND_RESUME_BASELINE.cmd
```

The launcher must:

1. pass exact Windows acceptance and both real local-model checks;
2. preserve the existing durable runtime exactly;
3. inspect Echo Music read-only;
4. archive only the exact legacy failed DECIDE transaction;
5. preserve the same task, 49 checkpoints, and 207 facts;
6. redraw the complete four-piece plan;
7. independently review and seal it;
8. stop at `BASELINE_RECONCILIATION: READY_FOR_OWNER_APPROVAL`.

Do not approve the resulting contract until independent inspection proves the exact one-line `MainActivity.kt` edit, all three byte-exact ADOPT targets, complete device obligations, rollback, build, commit, and closure rules.

## Documentation

Detailed Workspace Gate 1–8 and Echo Music Phase 1–10 continuity documentation remains shipped. Echo documentation drafts stay inside Workspace until the baseline is clean and are later added through a separate documentation-only Echo task.
