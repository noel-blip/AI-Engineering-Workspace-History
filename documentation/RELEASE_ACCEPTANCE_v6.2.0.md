# Release Acceptance — v6.2.0

## Required gates

- [x] Complete replacement package; no overlay patch.
- [x] Python compilation passes.
- [x] Existing immutable execution, rollback, device, Git, Windows launcher, and CRLF behavior remains covered.
- [x] Exact v6.1.0 failed candidate index compacts below 96 KiB.
- [x] Exact v6.1.0 inventory regression keeps the known Phase 8 flow keys.
- [x] Localized `values-*` resources and recursive prior-analysis artifacts are suppressed.
- [x] The exact known 165,325-byte Phase 8 flow passes selection validation.
- [x] Every selected source reconstructs exactly from bounded chunks.
- [x] Every chunk response requires exact excerpt validation.
- [x] Final grounded decision prompt remains below 96 KiB.
- [x] Offline acceptance passes all 39 scenarios.
- [x] Release manifest exactly covers every managed file.
- [x] Fresh-ZIP extraction compiles, tests, and verifies.
- [x] Transactional installer rehearsal preserves config, state, logs, rollback, and installed-copy validation.

## Production boundary

v6.2.0 is not production-verified until the exact package installs successfully on the user's Windows laptop and the real Phase 8 read-only analysis produces either a valid analysis ZIP or new preserved failure evidence.
