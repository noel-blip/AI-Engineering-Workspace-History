# Gate 4 Concrete Independent-Review Correction

## Evidence basis

The 2026-08-03 owner session `construction-site-20260803-215431.log` proved that the prior release passed 332 Windows tests, both real local-model acceptance jobs, transactional installation, byte-exact runtime preservation, Echo read-only preflight, exact failed-review archival, four-target planning, controller sealing of all 11 owner completion conditions, bounded MainActivity repair, and safe candidate assembly. The same task retained UNDERSTAND attempt 1, 49 checkpoints, and 207 facts.

The second inspector then blocked the candidate with one finding:

- code: `UNSAFE_STATE_CHANGE`
- path: `app/src/main/kotlin/com/music/echo/utils/EmbeddedArtworkFetcher.kt`
- fact: `82fac14678daeedc6ef5`
- description: a hypothetical claim that the owner-authorized ADOPT target *could potentially* cause unsafe state or unexpected behavior *if not properly tested*.

No contract, owner approval, Echo mutation, build, device operation, commit, or durable side effect occurred.

## Proven defect

The independent-review contract required a concrete supported finding, but deterministic semantic validation only rejected authorization contradictions. It accepted hypothetical uncertainty language as a blocking defect. Therefore the local reviewer could stop the task without identifying an observed compile, integration, behavior, state, fact, placeholder, or verification failure.

This is a Workspace review-protocol defect. It is not evidence of an Echo Music defect.

## Bounded correction

1. Blocking review descriptions are rejected when they contain the narrow uncertainty markers proven by the owner evidence: `could`, `may`, `might`, `possibly`, `potentially`, or `if not`.
2. The rejection is typed as `speculative_review_finding`.
3. Exactly one bounded review correction is allowed for either:
   - an owner-ADOPT authorization contradiction; or
   - a speculative review finding.
4. The correction request tells the reviewer to identify an actual observed defect supported by the supplied candidate and fact, or approve with empty findings.
5. Concrete findings remain blocking. The controller does not force approval and does not suppress compile, integration, state, behavior, fact, placeholder, or verification defects.
6. The current exact speculative transaction is recoverable only when all existing task, phase, approval, side-effect, Git, required-target-byte, candidate, review-request authorization, durable-failure, and review-response guards pass.
7. The Construction-Site View now prints the exact reviewer code, path, and description when independent review blocks the candidate.

## Recovery identity

The exact current recovery requires:

- task `echo-baseline-reconciliation-20260801-production-facts`;
- phase `DECIDE` with completed `UNDERSTAND` and no completed `DECIDE`;
- no active contract, approval, or side effect;
- canonical equality between `state.failure` and `failure.json`;
- the exact observed structured finding;
- exact candidate MainActivity SHA-256 `3fa562336c8bc0fb6a6a0952fdb9b9a67fc13e131f759283083b8efb91d76818`;
- the four-target action matrix with the fetcher sealed as owner-authorized `ADOPT`;
- fetcher authorization basis `OWNER_EXPLICIT_EXACT_CURRENT_BYTES` with equal before/after hashes matching the durable task request;
- unchanged Git identity and all four guarded target hashes.

Any different finding, candidate, target matrix, authorization record, Git state, task state, approval state, side effect, or target bytes fails closed without archival.

## Construction verification

- Python compileall: PASS
- 23 isolated test modules: PASS
- 337 tests: PASS
- Exact current speculative finding replay: PASS
- Exact mismatched-candidate negative replay: PASS
- Prior false-authorization recovery remains PASS
- Concrete unsafe-state finding remains valid and blocking: PASS
- Construction View exact finding display: PASS

Exact Windows owner acceptance and the real local-model probes remain required for this release candidate.
