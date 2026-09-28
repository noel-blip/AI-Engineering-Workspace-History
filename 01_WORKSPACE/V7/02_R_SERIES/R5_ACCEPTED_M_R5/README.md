# AI Engineering Workspace V7 — Gate 4 ADOPT-Context Review Boundary

Local-only, evidence-first engineering controller for Echo Music.

Release ID: `AI-ENGINEERING-WORKSPACE-V7-GATE4-ADOPT-CONTEXT-REVIEW-BOUNDARY-AND-REPEATED-PROTOCOL-RECOVERY-CANDIDATE-20260804`

## Latest exact owner result

The `G4_CONCRETE_REVIEW_FIX` owner run passed 337/337 Windows tests, both real local-model checks, transactional installation, byte-exact runtime preservation, Echo read-only preflight, same-task recovery, 49 checkpoints, 207 facts, all 4/4 required targets, all 11/11 owner finish conditions, and exact bounded candidate assembly.

The first reviewer response was rejected as hypothetical. After the single bounded correction, the reviewer again reported a hypothetical `UNSAFE_STATE_CHANGE` on owner-authorized `EmbeddedArtworkFetcher.kt`; the final marker was `may`. The durable task stopped safely at DECIDE. No contract, approval, Echo mutation, build, phone action, commit, or side effect occurred.

## Proven root cause

The defect was not merely uncertainty wording. The independent-review packet still exposed ADOPT targets as Git-HEAD-to-current diffs. ADOPT means preserve exact current owner bytes, not create a new candidate change. The model was therefore repeatedly asked to review historical owner work as though it were newly authored.

## Current correction

- Independent semantic review is limited to candidate-authored non-ADOPT targets.
- ADOPT targets are hash-only controller-verified context with no unified diff and no finding path.
- Review facts are restricted to candidate-authored target rationale facts.
- Controller-owned build, grouped-device, rollback, and finish plans remain reviewable.
- Concrete candidate defects remain blocking.
- The exact current repeated speculative-review transaction is recoverable only under canonical task/failure, attempts, evidence, two provider transactions, candidate, authorization, Git, and four-target byte guards.
- The same task, UNDERSTAND attempt 1, 49 checkpoints, and 207 facts remain mandatory.

For this task the reviewer may inspect only the bounded `MainActivity.kt` repair. The exact current bytes of `App.kt`, `CustomEqualizerAudioProcessor.kt`, and `EmbeddedArtworkFetcher.kt` remain sealed ADOPT context and are verified deterministically before build and closure.

## Construction verification

- Python compileall: PASS
- Modules represented: 23/23 PASS (process/timing-sensitive tests class-isolated where required)
- Tests: 342/342 PASS
- Release verification and fresh extraction verification: performed during package sealing
- Exact Windows owner acceptance and real local-model checks: pending for this release

## Owner action

From a fresh extraction, run only:

```bat
RUN_OWNER_ACCEPTANCE_INSTALL_AND_RESUME_BASELINE.cmd
```

The launcher must archive only the exact repeated speculative-review transaction, preserve the same task and evidence, reconstruct the same four-target candidate, review only candidate-authored changes, and stop at `BASELINE_RECONCILIATION: READY_FOR_OWNER_APPROVAL` or an exact safe blocker.

Do not approve any resulting contract until its candidate bytes, hashes, desktop plan, grouped device plan, rollback, documentation targets, and all 11 owner completion conditions are independently inspected.
