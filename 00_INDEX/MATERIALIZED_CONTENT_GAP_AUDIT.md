# Materialized-content gap audit

Source of truth: `90_RECONSTRUCTION_META/EXACT_META_TREE/MATERIALIZED_STATES.csv`.

The reconstruction audit contains **84 materialized/deferred state rows**.

Current organized-history coverage:

- **80** rows are represented directly as browsable state/package/evidence trees.
- **4** rows remain without their own browsable tree.

## Closed import groups

- V7 R1-R8 exact package sequence — **DONE**
- R5/R7/R8 accepted snapshot linkage — **DONE**
- B001/B002/B003 rollback preimages + M_PRE_R5 — **DONE**
- V4/V5 exact incremental packages S024-S034 — **DONE**
- V7 backup/candidate snapshots S042-S045 and S053-S056 — **DONE**

## Remaining four rows

### Foundation/documentation material — 3

- S039 — Agent-before-v1.5.3
- S040 — realistic v1.0 replacement package
- S041 — AI Engineering Workspace Documentation package

### Deliberately deferred runtime/cache tree — 1

- S077 — full current WorkspaceV7 runtime/cache tree, marked `DEFERRED_EXPENSIVE`.

S077 is not a missing managed release. The exact managed R8 release is already preserved; S077 represents the large current runtime/cache filesystem.

## Step 7 classification semantics

V4/V5 S024-S034 are exact historically accepted **incremental packages**, not fabricated complete installed states.

V7 S042/S043/S045/S053/S054/S055/S056 are exact backup/candidate snapshots with manifest PASS evidence but unresolved acceptance-to-source linkage.

V7 S044 is an exact backup of the accepted controlled schema-guarded baseline; its controlled identity matches S068 while unmanaged backup additions remain preserved.

## Next

1. Resolve/import S039-S041 foundation/documentation material.
2. Perform reconstruction-wide coverage verification and decide whether S077 requires any archival representation beyond its deferred record.
3. Import Factory donor-research journey.
4. Import Factory Round 1 at the correct post-R8 boundary.
5. Final repository-wide verification.

No source tree may be synthesized from a guessed parent.
