# Journey status

## Exact accepted snapshot coverage

- v1.5.3 → v1.6.5
- v2.0.0 → v2.5.1
- v3.4.1 → v3.4.4
- v4.0.0
- v6.0.2 → v6.3.0
- V7 schema-guarded baseline
- V7 R5, R7 and R8 accepted managed snapshots

## Exact incremental/update-package coverage

- V4 S024-S032 — imported and classified as historically accepted incremental packages.
- V5 S033-S034 — imported and classified as historically accepted incremental packages.
- V7 R1-R8 — complete exact package sequence imported.

## V7 backup/candidate coverage

- S042, S043, S045, S053-S056 — exact acceptance-unresolved snapshots preserved.
- S044 — exact backup of accepted controlled schema-guarded baseline preserved separately from canonical S068.
- B001-B003 + M_PRE_R5 — exact rollback/predecessor evidence preserved.
- S077 — explicitly deferred runtime/cache tree; exact managed R8 already preserved.

## Step 8 completeness verification

PASS so far:

- 49/49 historical Git commits
- 31/31 accepted tags
- exact reconstruction metadata tree preserved
- 84/84 materialization rows identified
- 44/47 partial/unconfirmed rows directly browsable
- R8 exact managed endpoint accounted
- pre-Factory boundary clean
- V3 failed/rejected history now catalogued

Remaining pre-Factory reconstruction cleanup:

- S039
- S040
- S041

Factory donor research and Factory Round 1 remain intentionally outside the reconstructed pre-Factory history until those three receive their final disposition.
