# Release Acceptance — v6.3.0

## Acceptance target

One complete replacement that closes the exact v6.2.0 evidence-citation and incomplete-selection defects without weakening read-only or immutable-execution boundaries.

## Required offline gates

- All Python files compile.
- All 45 acceptance scenarios pass.
- Exact v6.2.0 `LocalSongScanner.kt` SHA-256 fixture is preserved.
- CRLF source is reconstructed byte-for-byte from model-selected record ranges.
- Model-supplied excerpts and invalid record ranges are rejected.
- Decision claims accept only validated fact IDs.
- Exact v6.2.0 incomplete selection is deterministically completed with the missing flow, resources, app build contract, and project documents.
- Exact Phase 8 request completes end-to-end through a deterministic offline protocol client without modifying project files.
- The maximum permitted evidence ledger, selected-file manifest, missing-evidence entries, and Phase 8-sized owner request remain below the grounded decision prompt limit.
- Active launchers leave the Agent directory before pause.
- Release manifest contains every managed file with exact size and SHA-256.
- Fresh ZIP extraction passes compilation, acceptance, and release verification.
- Transactional installer rehearsal validates candidate and installed copies and preserves configuration, state, logs, and rollback.

## Production boundary

v6.3.0 is not production-verified until the exact package installs successfully on the user's Windows laptop and the real Phase 8 read-only analysis completes or produces new preserved failure evidence.
