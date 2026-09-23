# Journey status

## Exact accepted snapshot coverage currently committed

- v1.5.3 → v1.6.5
- v2.0.0 → v2.5.1
- v3.4.1 → v3.4.4
- v4.0.0
- v6.0.2 → v6.3.0
- V7 schema-guarded baseline and selected Gate-4 candidate snapshots
- V7 R5, R7 and R8 accepted managed snapshots

## V7 R-series archival coverage

The exact update-package journey **R1 → R8 is now complete and browsable**.

- R1-R4 and R6 are preserved with their non-accepted / failed / rollback status boundaries.
- R5, R7 and R8 preserve both their exact update packages and exact accepted installed snapshots.
- B001, B002 and B003 preserve rollback-preimage packages.
- M_PRE_R5 preserves the exact manifest-controlled pre-R5 predecessor baseline.

## Important remaining gaps / non-accepted material

- v0.x, v1.0 and v1.4 are documented historical milestones, not established complete accepted source trees here.
- v3 has failed candidates in the historical record; only accepted exact snapshots are currently placed under `03_V3/ACCEPTED/`.
- v4.1/v4.2 and v5 include exact partial packages / overlays and mixed lineage; they must not be fabricated into clean full snapshots.
- V7 backup/candidate states S042-S045 and S053-S056 still require explicit classification.
- Foundation/documentation states S039-S041 still require archival placement.
- Factory Round 1 was correctly rolled back from the mistaken old v6.3.0 documentation location and is intentionally not imported yet.

See `00_INDEX/R_SERIES_LEDGER.md`, `00_INDEX/MATERIALIZED_CONTENT_GAP_AUDIT.md` and `00_INDEX/KNOWN_GAPS.md`.
