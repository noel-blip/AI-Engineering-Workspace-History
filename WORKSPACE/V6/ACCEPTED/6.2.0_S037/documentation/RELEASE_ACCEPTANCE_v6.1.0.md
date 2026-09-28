# Release Acceptance — v6.1.0

## Required gates

- [x] All Python files compile.
- [x] Existing v6.0.2 safety behavior remains covered.
- [x] 33 generic offline acceptance tests pass.
- [x] The exact previous Phase 8 inventory shape is reproduced offline with 1,463 entries.
- [x] The new candidate path retains all known Phase 8 flow files in the bounded index.
- [x] Localized `values-* / strings.xml` duplicates are excluded unless localization is requested.
- [x] The exact reconstructed Phase 8 selection prompt is reduced below the 96 KiB hard limit.
- [x] The model-visible prompt does not contain the full repository inventory.
- [x] Oversized candidate prompts fail before any model call.
- [x] Full inventory evidence is retained separately.
- [x] Release-manifest verification passes.
- [x] Fresh-ZIP extraction, compilation, acceptance, and manifest verification pass.
- [x] Transactional installer rehearsal validates both candidate and installed copies.

## Production gate not claimed

v6.1.0 is not production-verified until the exact package installs successfully on the user's Windows laptop and the real Phase 8 read-only analysis produces either a valid analysis ZIP or new preserved failure evidence.
