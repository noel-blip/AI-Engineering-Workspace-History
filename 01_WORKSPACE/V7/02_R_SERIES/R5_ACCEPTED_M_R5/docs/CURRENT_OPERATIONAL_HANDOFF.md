## 2026-08-03 Current durable retry signature

The latest owner run completed 322/322 Windows tests, real local-model acceptance, transactional installation, runtime preservation, and Echo read-only preflight. Stage 5 blocked because the active durable failure uses SHA-256 `7095139b328684257ef9022eec74c0e79f1d0ad3b077c08ebcc56b2424400044`; the prior recovery recognized only `3ff87d1b...`. No task-state or Echo mutation occurred. The next release accepts only those two exact evidence-backed retry seals and must still stop at a newly sealed four-target contract for independent review.

# Current Operational Handoff

## Verified owner state

The latest `G4_STAGE5_FIX` run passed the safety rehearsals, both real local-worker checks, transactional installation, runtime preservation, and Echo Music read-only preflight. Stage 5 blocked before changing the task. The visible output reported both old per-attempt receipt flags false. Echo Music remained untouched and no later stage started.

## Proven correction target

The durable blocker originated in `G4_FOUR_PIECE_FIX`. That historical provider source omitted only the `attempt` key from request-boundary details. The previous recovery patch mistakenly required `attempt: 2`, so its exact-state fallback could never match the real legacy state.

## Current release behavior

The release accepts the missing-attempt shape only when all immutable identity fields match the one known failure:

- request SHA-256 `3ff87d1bb2d687f5a8100db96a10dad4f1d153088ddde1fed0065b68c345737b`
- request bytes `15550`
- maximum bytes `14336`
- exact provider-boundary message
- exact status/kind when present
- canonical `state.failure` and `failure.json` equality
- DECIDE phase with completed UNDERSTAND
- no contract, approval, or side effects
- unchanged Git and all four guarded source hashes

Successful recovery records `exact-legacy-state-boundary-signature` and `legacy_attempt_field_missing: true`, preserves the same task, 49 checkpoints, and 207 facts, then redraws the four-piece plan.

## Exact next action

Run `RUN_OWNER_ACCEPTANCE_INSTALL_AND_RESUME_BASELINE.cmd` from a fresh extraction of `G4_LEGACY_ATTEMPT_FIX.zip`.

Do not approve any resulting contract. Return the final visible output for independent contract inspection.

## 2026-08-03 — Exact independent-review authorization correction

The `G4_CURRENT_SIGNATURE_FIX` owner run passed 324/324 Windows tests, both real local-model checks, transactional installation, runtime preservation, and Echo read-only preflight. Stage 5 archived the exact prior failed DECIDE transaction. The same task resumed with UNDERSTAND attempt 1, 49 checkpoints, and 207 facts, produced all four required targets, and materialized the correct one-line `MainActivity.kt` candidate hash `3fa562336c8bc0fb6a6a0952fdb9b9a67fc13e131f759283083b8efb91d76818`.

The independent reviewer then blocked `App.kt` and `EmbeddedArtworkFetcher.kt` as allegedly unauthorized, despite the exact review request listing both in `owner_adopt_existing_paths` and sealing both as `ADOPT` with equal before/after hashes. The cited fact described artwork extraction and did not support authorization. No contract, approval, Echo mutation, build, phone action, commit, or side effect occurred.

The current correction closes review codes, paths, and supplied fact IDs; makes controller-owned ADOPT authorization explicit; permits one bounded correction only for the exact authorization contradiction; preserves concrete findings as blockers; and adds exact recovery for this evidence-sealed false-review transaction. For guarded baseline reconciliation, the controller now owns stale-artifact removal, exact Gradle execution, fresh APK identity, four-target scope/hashes, rollback, and the grouped device plan presented to the reviewer.

Exact next action: run `RUN_OWNER_ACCEPTANCE_INSTALL_AND_RESUME_BASELINE.cmd` from `G4_REVIEW_AUTHORIZATION_FIX`. Do not approve the resulting contract. Return the complete technical session log for independent contract inspection.

## 2026-08-03 — Concrete independent-review correction

The `G4_REVIEW_AUTHORIZATION_FIX` owner run passed 332/332 Windows tests, both real local-model checks, transactional installation, runtime preservation, Echo read-only preflight, and exact archival of the earlier false-authorization review. The same task resumed with UNDERSTAND attempt 1, 49 checkpoints, and 207 facts; produced all 4/4 required targets and 11/11 owner completion conditions; materialized the exact one-line `MainActivity.kt` candidate SHA-256 `3fa562336c8bc0fb6a6a0952fdb9b9a67fc13e131f759283083b8efb91d76818`; and reached independent review without touching Echo Music.

The reviewer then blocked `EmbeddedArtworkFetcher.kt` using `UNSAFE_STATE_CHANGE`, but the description stated only that the ADOPT target *could potentially* cause unsafe state or unexpected behavior *if not properly tested*. No actual defect was identified. The prior semantic validator rejected authorization contradictions but did not reject hypothetical uncertainty language.

The current correction requires every blocking finding to state an observed defect; treats the exact uncertainty markers proven by the owner run as typed `speculative_review_finding` protocol failures; allows one bounded concrete-review retry; keeps concrete findings blocking; adds exact guarded recovery for the current transaction; and prints the exact finding code, path, and description in the Construction-Site View.

Exact next action: run `RUN_OWNER_ACCEPTANCE_INSTALL_AND_RESUME_BASELINE.cmd` from `G4_CONCRETE_REVIEW_FIX`. Do not approve any resulting contract. Return the complete technical session log for independent inspection.

## 2026-08-04 — ADOPT-context review boundary

The `G4_CONCRETE_REVIEW_FIX` owner run passed 337/337 Windows tests, both real local models, installation, runtime preservation, Echo read-only preflight, exact prior-review archival, same-task continuation, 49 checkpoints, 207 facts, 4/4 targets, 11/11 owner criteria, and exact candidate assembly. The first speculative review was rejected; the bounded correction produced a second speculative finding on owner-authorized `EmbeddedArtworkFetcher.kt` with marker `may`. The final blocker is `PROVIDER_PROTOCOL`, not an Echo defect.

Root cause: ADOPT targets were still sent as Git-HEAD-to-current unified diffs and therefore remained model finding surfaces. The correction reviews only candidate-authored non-ADOPT changes, supplies ADOPT targets as hash-only controller context, restricts facts accordingly, and adds exact guarded recovery for the two-response protocol stop.

Exact next action: run `RUN_OWNER_ACCEPTANCE_INSTALL_AND_RESUME_BASELINE.cmd` from `G4_ADOPT_REVIEW_BOUNDARY_FIX`. Do not approve the resulting contract.
