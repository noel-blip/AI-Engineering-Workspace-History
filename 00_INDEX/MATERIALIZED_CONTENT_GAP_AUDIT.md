# Materialized-content gap audit

Source of truth: `90_RECONSTRUCTION_META/EXACT_META_TREE/MATERIALIZED_STATES.csv`.

The reconstruction audit contains **84 materialized/deferred state rows**. The organized GitHub view currently has **49 state trees represented directly** and **35 materialized/deferred rows not represented as their own browsable state/package tree**.

This does **not** mean 35 historical milestones are completely lost. Some are exact partial update packages, rollback-preimage packages, documentation/foundation packages, V7 backups with acceptance uncertainty, R5/R7/R8 update packages whose accepted installed states are already preserved separately, and one deliberately deferred huge current runtime tree.

## Missing browsable content by family

### V4 / V5 exact partial packages
S024-S034 cover v4.0.2, v4.0.5, v4.1.0, v4.1.1, v4.1.3, v4.1.4, v4.1.5, v4.2.0, v4.2.1-R2, v5.0.0 and v5.0.1.

These are exact package artifacts, **not automatically clean full installed trees**.

### Early foundation / documentation material
- S039 — Agent-before-v1.5.3
- S040 — realistic v1.0 replacement package
- S041 — AI Engineering Workspace Documentation package

### V7 backup/candidate material not separately exposed
- S042-S045
- S053-S056

These require status classification from reconstruction provenance before being promoted as accepted/candidate/failed views.

### V7 September R-series update packages
- S069 — R1 package
- S070 — R2 package
- S071 — R3 package
- S072 — R4 package
- S073 — R5 package
- S074 — R6 package
- S075 — R7 package
- S076 — R8 package

Accepted installed-state snapshots for R5, R7 and R8 are already present. The **exact update packages themselves** are still missing from browsable GitHub content. R1-R4 and R6 are the highest-priority historical gaps because their failed/rolled-back journey is otherwise visible only through reconstruction metadata and external evidence.

### Rollback / predecessor material
- B001 — R8 rollback preimages
- B002 — R7 rollback preimages
- B003 — R5 rollback preimages
- M_PRE_R5 — exact managed pre-R5 baseline

### Deliberately deferred current runtime tree
- S077 — full current WorkspaceV7 tree. The audit stopped at 10,001 observed files / 324,845,623 bytes and marked it DEFERRED_EXPENSIVE. The exact R8 managed release is already preserved, so this huge runtime/cache tree must not be mistaken for a missing release.

## Priority import order

1. R1, R2, R3, R4, R6 exact packages + failure/rollback evidence.
2. R5, R7, R8 exact update packages, linked to already-preserved accepted snapshots.
3. B001-B003 + M_PRE_R5 rollback/predecessor material.
4. V4/V5 partial-package family.
5. Foundation/documentation packages S039-S041.
6. Remaining V7 backup/candidate states S042-S045 and S053-S056 after exact status adjudication.
7. Factory Round 1, only after the R-series boundary is complete.

No source tree should be synthesized by applying an overlay to a guessed parent.


## Exact R1-R4 + R6 import completion — 2026-09-23

Exact package trees **S069/R1, S070/R2, S071/R3, S072/R4 and S074/R6** are now imported.
Each contains the byte-exact original ZIP, byte-exact browsable extraction, per-member hash inventory,
status boundary and provenance record. They remain separate from accepted R5/R7/R8 snapshots.

Materialized/deferred rows not represented as their own browsable tree decrease from 35 to **30**.
R5/R7/R8 update-package archives, rollback preimages, V4/V5 partial packages, foundation material,
unresolved V7 backup candidates and the deliberately deferred runtime/cache tree remain later work.


## Exact R5 + R7 + R8 update-package import completion — 2026-09-23

Exact update-package trees **S073/R5, S075/R7 and S076/R8** are now imported and linked to their
already-preserved exact accepted installed snapshots. Each import contains the original byte-exact
ZIP, byte-exact browsable extraction, per-member hash inventory and provenance record.

Materialized/deferred rows not represented as their own browsable state/package tree therefore
decrease from 30 to **27**.

The complete R1→R8 package sequence is now browsable:
R1, R2, R3, R4, R5, R6, R7 and R8 all have exact package artifacts represented, while acceptance
status remains separate from package existence.


## Step 6 rollback/predecessor import completion — 2026-09-23

Exact reconstruction states **B001, B002, B003 and M_PRE_R5** are now represented as browsable GitHub evidence with byte-preserving copies, per-file hashes and provenance.

Materialized/deferred rows not represented as their own browsable state/package tree decrease from **27 to 23**.

This closes the planned rollback/predecessor evidence step. These objects remain explicitly separate from accepted release snapshots.
