# Gate 4 ADOPT-Context Review Boundary and Repeated-Protocol Recovery

## Evidence basis

The owner ran `G4_CONCRETE_REVIEW_FIX`. The exact Windows session proved 337/337 offline tests, both real local-model probes, transactional installation, byte-exact runtime preservation, Echo read-only preflight, successful archival of the prior speculative review, same-task continuation with UNDERSTAND attempt 1, 49 checkpoints and 207 facts, a complete 4/4 target plan, 11/11 owner completion criteria, and the exact `MainActivity.kt` candidate SHA-256 `3fa562336c8bc0fb6a6a0952fdb9b9a67fc13e131f759283083b8efb91d76818`.

The first independent-review response was rejected as hypothetical and one bounded correction was sent. The corrected response again produced a hypothetical `UNSAFE_STATE_CHANGE` finding on owner-authorized `EmbeddedArtworkFetcher.kt`; the final marker was `may`. The task stopped at DECIDE with `BLOCKED_PROVIDER_PROTOCOL`. No contract, approval, Echo mutation, build, phone action, commit, or side effect occurred.

Evidence replay: `GATE4_REPEATED_SPECULATIVE_REVIEW_PROTOCOL_REAL_EVIDENCE_REPLAY.json`.

## Proven root cause

The previous correction treated speculative words as the primary defect. That was only the symptom. The architectural defect was the review surface:

- `ADOPT` means preserve the owner's exact current bytes.
- The Workspace nevertheless sent each ADOPT target's Git-HEAD-to-current unified diff and rationale facts to the independent model.
- The model therefore saw historical owner changes as though they were newly candidate-authored changes and repeatedly re-litigated `EmbeddedArtworkFetcher.kt`.
- A retry prompt could request concreteness, but it could not remove the invalid review surface, so the same class of response repeated.

This is a Workspace review-boundary defect, not an Echo Music defect.

## Correction

### Candidate-authored semantic surface

`partition_review_targets()` separates:

1. non-ADOPT candidate changes — full bounded diff, candidate rationale facts, closed finding-path enum;
2. ADOPT context — exact path/action/before hash/after hash/rationale IDs only, no unified diff, and `CONTROLLER_VERIFIED_ADOPTION_CONTEXT_ONLY` scope.

The independent response contract closes finding paths to candidate-authored targets only. For this baseline task, the model may inspect and report findings only on the bounded `MainActivity.kt` modification. `App.kt`, `CustomEqualizerAudioProcessor.kt`, and `EmbeddedArtworkFetcher.kt` remain in the sealed target/build/rollback scope, but their exact owner-byte authorization and hashes are checked deterministically.

### Evidence minimization

Only facts referenced by candidate-authored target rationale IDs are supplied to the reviewer. ADOPT facts are not sent as semantic finding evidence. The controller-owned desktop build, grouped device, rollback, and finish plans remain in the review packet.

### Exact recovery of the current stop

The recovery path is closed to the exact current task and requires all of the following before it archives anything:

- DECIDE phase, completed UNDERSTAND, attempts 1/11;
- 49 checkpoints, 207 facts, exact facts and selection-manifest hashes;
- canonical equality of durable `state.failure` and `failure.json`;
- final `PROVIDER_PROTOCOL` / `speculative_review_finding` blocker on `EmbeddedArtworkFetcher.kt`, code `UNSAFE_STATE_CHANGE`, marker `may`;
- both original and bounded-correction provider request/response files;
- first controller protocol-error receipt matching the first response;
- unchanged review packet across the retry except the bounded correction instruction;
- exact four-target action matrix and controller ADOPT authorization records;
- exact `MainActivity.kt` candidate SHA-256 `3fa562336c8bc0fb6a6a0952fdb9b9a67fc13e131f759283083b8efb91d76818`;
- no contract, approval, or side effect;
- unchanged Git identity and all four guarded source hashes.

The raw reviewer prose and provider files are discovered from the durable owner task and hashed into the recovery receipt. Unknown or altered transactions fail closed.

## Safety invariants retained

- Same task; no replacement task.
- UNDERSTAND is not rerun.
- 49 checkpoints and 207 facts remain preserved.
- Only the temporary diagnostic line may be removed from `MainActivity.kt`; the closing brace remains.
- Three verified owner changes remain exact ADOPT bytes.
- No Echo file is eligible for mutation before exact owner approval.
- Pre-existing APKs cannot count as build proof.
- Concrete candidate defects remain blocking.

## Construction verification

- Python compileall: PASS.
- Modules represented: 23; process/timing-sensitive tests were class-isolated where required by the Linux construction container.
- Tests represented and individually verified: 342/342.
- Focused review-boundary, recovery, protocol, integration, Git/rollback, build, device, and evidence suites: PASS.
- Exact Windows acceptance and real local-model probes for this release: PENDING.

## Owner action

From a fresh extraction of `G4_ADOPT_REVIEW_BOUNDARY_FIX.zip`, run only `RUN_OWNER_ACCEPTANCE_INSTALL_AND_RESUME_BASELINE.cmd`. Do not approve the resulting contract. The expected stop is `BASELINE_RECONCILIATION: READY_FOR_OWNER_APPROVAL` or a new exact safe blocker.
