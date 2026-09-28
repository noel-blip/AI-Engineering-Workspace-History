# Project State — AI Engineering Workspace v6.2.0

## Current verified production state

- AI Engineering Workspace v6.1.0 is installed at the active Windows path.
- Its installer passed candidate validation, installed-copy validation, 33 offline acceptance tests, and release-manifest verification on the user's laptop.
- The first real v6.1.0 Phase 8 read-only analysis failed safely before contacting Qwen.
- Echo Music source was not modified.

## Exact v6.1.0 failure evidence

The preserved run reports:

```text
Bounded source-selection prompt exceeds the fail-closed limit:
186283 bytes > 98304 bytes
```

The exact failure package contains 1,467 inventory entries and 180 candidates. Candidate composition includes:

- 28 localized `values-*` resource files;
- 32 historical build-report files;
- 6 prior Workspace-analysis files.

The same candidate set omitted:

- `SongEntity.kt`;
- `FormatEntity.kt`.

The exact current file-size inventory also proves the known Phase 8 flow and requested project documents total 165,325 bytes. v6.1.0 permitted only 65,536 selected bytes, so a prompt-only reduction would not close the production path.

## v6.2.0 consolidated correction

v6.2.0 changes the complete read-only analysis path:

1. Rank on objective text rather than procedural rules.
2. Suppress all localized values-resource XML unless localization is requested.
3. Suppress recursive prior-analysis artifacts unless analysis history is requested.
4. Penalize historical reports and Workspace evidence.
5. Reserve canonical documents, base resources, build contracts, and direct path/filename matches.
6. Send a compact candidate index while preserving the full verbose ledger separately.
7. Permit up to 32 selected files and 1 MiB of complete source evidence.
8. Read every selected file completely in bounded 24 KiB chunks.
9. Validate every extracted exact excerpt against its chunk.
10. Build a complete-read evidence ledger and keep the final decision prompt below 96 KiB.

## Closed guarantees retained

- Natural-language work is read-only.
- No model can generate, patch, or repair Echo Music source.
- Immutable execution requires a separately reviewed owner-approved contract.
- Any failed execution gate blocks or rolls back.
- Phone work cannot begin before desktop gates pass.
- Selected source remains byte-for-byte identical in the package.
- The Windows no-argument installer remains unchanged.
- Existing configuration, state, logs, and rollback capability are preserved.

## Evidence still required

1. Transactional installation of the exact v6.2.0 package on Windows.
2. Candidate and installed-copy validation of all 39 tests and manifest.
3. One real Phase 8 read-only analysis using local Qwen.
4. Review of its resulting analysis ZIP before any immutable Echo Music execution contract.

## Next milestone

Install v6.2.0 transactionally. Do not run Phase 8 until the complete installer output is reviewed.
