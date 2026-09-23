# Repository map

- `01_V1/` — accepted exact v1.5.3 through v1.6.5 snapshots.
- `02_V2/` — accepted exact v2.0.0 through v2.5.1 snapshots.
- `03_V3/` — accepted exact v3.4.1 through v3.4.4 snapshots.
- `04_V4/` — accepted exact v4.0.0 snapshot currently committed.
- `05_V5/` — no clean accepted full snapshot currently committed; see gap ledger.
- `06_V6/` — accepted exact v6.0.2 through v6.3.0 snapshots.
- `07_V7/00_SCHEMA_BASELINE/` — exact schema-guarded V7 baseline.
- `07_V7/01_GATE4_CANDIDATE_CHAIN/` — exact reconstructed Gate-4 candidate snapshots, ordered by reconstruction state id.
- `07_V7/02_R_SERIES/` — accepted exact R5, R7 and R8 snapshots plus an R-series status ledger.
- `08_FACTORY/` — Factory-era import status. Round 1 will be added only after its source/evidence set is classified correctly.
- `90_RECONSTRUCTION_META/` — exact reconstruction provenance, timelines, source maps, unresolved-history records and verification reports.

Older historical branches and all tags remain preserved separately.


## R-series package completeness

`07_V7/02_R_SERIES/` now preserves the complete exact package sequence R1 through R8. Accepted
installed snapshots R5/R7/R8 remain separate exact trees; their source update packages are stored
in sibling `*_ACCEPTED_UPDATE_PACKAGE_*` folders so accepted snapshot tree identities remain unchanged.


## Rollback and predecessor evidence

`07_V7/02_R_SERIES/00_ROLLBACK_AND_PREDECESSOR_EVIDENCE/` preserves exact B001/B002/B003 rollback-preimage packages and the exact manifest-controlled `M_PRE_R5` predecessor baseline. These are evidence objects, not additional accepted releases.
