# Materialized-content gap audit

Source of truth: `90_RECONSTRUCTION_META/EXACT_META_TREE/MATERIALIZED_STATES.csv`.

The reconstruction audit contains **84 materialized/deferred state rows**.

Current organized-history coverage:

- **61** materialized/deferred state rows are now represented directly as browsable state/package/evidence trees.
- **23** materialized/deferred rows remain not represented as their own browsable tree.

## Completed materialized imports

### V7 R-series packages

The complete exact package sequence **R1 through R8** is now browsable:

- S069 — R1
- S070 — R2
- S071 — R3
- S072 — R4
- S073 — R5
- S074 — R6
- S075 — R7
- S076 — R8

Acceptance remains separate from package existence. R5, R7 and R8 also retain their exact accepted installed snapshots.

### Rollback / predecessor evidence

The following exact evidence objects are now browsable:

- B003 — R5 rollback preimages
- B002 — R7 rollback preimages
- B001 — R8 rollback preimages
- M_PRE_R5 — exact manifest-controlled pre-R5 baseline

These are evidence/preimage objects, not additional accepted releases.

## Remaining browsable-content gaps — 23 rows

### V4 / V5 exact partial packages — 11

S024-S034 cover:

- v4.0.2
- v4.0.5
- v4.1.0
- v4.1.1
- v4.1.3
- v4.1.4
- v4.1.5
- v4.2.0
- v4.2.1-R2
- v5.0.0
- v5.0.1

These are exact package/overlay artifacts. They must not be synthesized into fake complete installed states.

### Early foundation / documentation material — 3

- S039 — Agent-before-v1.5.3
- S040 — realistic v1.0 replacement package
- S041 — AI Engineering Workspace Documentation package

### V7 backup/candidate material — 8

- S042-S045
- S053-S056

These require evidence-grounded status classification before promotion into accepted/candidate/failed views.

### Deliberately deferred current runtime tree — 1

- S077 — full current WorkspaceV7 runtime/cache tree.

The reconstruction audit stopped after observing 10,001 files / 324,845,623 bytes and marked it `DEFERRED_EXPENSIVE`. The exact managed R8 release is already preserved, so this runtime/cache tree must not be mistaken for a missing release.

## Current priority

1. Classify/import remaining V4/V5 exact package/overlay artifacts.
2. Classify remaining V7 backup/candidate states.
3. Import foundation/documentation material S039-S041 where justified.
4. Re-run repository-wide reconstruction coverage verification.
5. Import Factory donor-research journey.
6. Import Factory Round 1 into the correct post-R8 boundary.
7. Final repository-wide verification.

No source tree may be synthesized by applying an overlay to a guessed parent.

## Completion ledger

- R1-R4 + R6 exact packages: **DONE**
- R5/R7/R8 exact update packages: **DONE**
- B001/B002/B003 + M_PRE_R5 rollback/predecessor evidence: **DONE**
- Materialized gap count progression: **35 → 30 → 27 → 23**
