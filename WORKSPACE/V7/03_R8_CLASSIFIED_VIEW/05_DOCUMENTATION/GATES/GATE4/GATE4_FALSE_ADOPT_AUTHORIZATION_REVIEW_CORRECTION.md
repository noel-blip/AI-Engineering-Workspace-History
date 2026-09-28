# Gate 4 Independent Review Authorization and Verification-Plan Correction

Release ID: `AI-ENGINEERING-WORKSPACE-V7-GATE4-INDEPENDENT-REVIEW-AUTHORIZATION-AND-VERIFICATION-PLAN-CORRECTION-CANDIDATE-20260803`

## Evidence-backed owner result

The `G4_CURRENT_SIGNATURE_FIX` owner run passed 324/324 Windows offline tests, both real local-model acceptance jobs, transactional installation, exact runtime preservation, and Echo Music read-only preflight. Stage 5 successfully archived the exact prior failed DECIDE transaction. The same durable task resumed with UNDERSTAND attempt 1, 49 checkpoints, and 207 facts.

The planner then produced all four required targets and the controller materialized the exact safe candidate:

- `App.kt` — `ADOPT`, exact current owner bytes.
- `MainActivity.kt` — `MODIFY`, delete only the temporary high-refresh-rate `Log.d` line.
- `CustomEqualizerAudioProcessor.kt` — `ADOPT`, exact current owner bytes.
- `EmbeddedArtworkFetcher.kt` — `ADOPT`, exact current owner bytes.

The `MainActivity.kt` candidate hash was `3fa562336c8bc0fb6a6a0952fdb9b9a67fc13e131f759283083b8efb91d76818`; the closing brace remained present. Echo Music was not modified.

## Proven Workspace defect

The independent reviewer blocked `App.kt` and `EmbeddedArtworkFetcher.kt` only by claiming their additions were not authorized. That claim contradicted the exact request it received:

- both paths were listed in `owner_adopt_existing_paths`;
- both final targets were sealed as `ADOPT`;
- their `before_sha256` and `after_sha256` values were identical to the exact current owner bytes;
- the owner goal explicitly authorized those ADOPT targets.

The reviewer cited fact `82fac14678daeedc6ef5`, which describes embedded-artwork extraction behavior and does not establish authorization. This is a review protocol/authorization defect, not an Echo Music defect.

## Corrections

1. **Closed review response contract.** Findings require one closed code, one exact target path, one supplied fact ID, and one bounded concrete description. Approved responses require empty findings and fact IDs.
2. **Controller-owned authorization.** The review payload carries an explicit path/action/hash authorization matrix. ADOPT diffs are identified as intentional HEAD-to-current-owner-byte comparisons; additions and new-file shapes cannot be rejected merely as unauthorized.
3. **Exact semantic validation.** Only the precise owner-ADOPT authorization contradiction is treated as invalid review protocol. Concrete compile, integration, behavior, state, placeholder, fact, and verification defects remain blocking.
4. **One bounded review correction.** A schema-valid authorization contradiction may receive exactly one controller-level semantic correction. Any other protocol defect, second contradiction, or concrete finding blocks safely.
5. **Exact current-failure recovery.** Stage 5 can archive only the exact false-review transaction sealed by the evidence hashes in `GATE4_FALSE_ADOPT_AUTHORIZATION_REVIEW_REAL_EVIDENCE_REPLAY.json`. It still requires DECIDE, completed UNDERSTAND, no contract, no approval, no side effects, exact Git identity, and unchanged hashes for all four guarded Echo files.
6. **Controller-owned desktop verification.** A pre-existing APK can no longer serve as build proof. The final plan requires stale artifact removal, the exact configured Gradle command, a newly created and metadata-verified APK, exact four-target scope/hashes, and rollback obligations.
7. **Controller-owned device verification presented to review.** The reviewer receives the actual grouped final device plan rather than the model's weaker preliminary `launch_activity` list.

## Safety boundary

This correction does not approve a candidate, mutate Echo Music, run a build, install an APK, perform phone checks, or close Gate 4. The next owner run must pass Windows acceptance and real local-model checks, preserve the same task/evidence, archive only the exact false-review transaction, and stop at a newly sealed contract for independent owner inspection.
