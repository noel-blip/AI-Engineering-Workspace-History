# Workspace V7 R-series

This is the Workspace V7 R-series. It is **not Factory Round 1**.

## Sequence

- R1 — attempt
- R2 — failed before installation
- R3 — failed; rollback state uncertain
- R4 — failed; rollback passed
- R5 — accepted
- R6 — failed and rolled back to R5
- R7 — accepted
- R8 — accepted/final preserved Workspace endpoint

`00_ROLLBACK_AND_PREDECESSOR_EVIDENCE/` keeps the predecessor/rollback material used to prove the transitions.

Accepted managed snapshots and update packages are kept separately when both exist, so a package is not confused with the installed managed state.
