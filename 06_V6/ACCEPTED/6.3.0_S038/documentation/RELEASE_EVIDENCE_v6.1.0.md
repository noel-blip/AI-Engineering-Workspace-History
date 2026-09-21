# Release Evidence — AI Engineering Workspace v6.1.0

## User-machine evidence used

1. v6.0.2 installed successfully on Windows after passing 29 candidate and installed-copy acceptance tests.
2. The first real Phase 8 read-only analysis produced two 400-second idle timeouts during source selection.
3. The preserved analysis package contained 1,463 inventory entries and empty responses for both attempts.
4. Reconstructing the exact v6.0.2 source-selection prompt produced 242,863 UTF-8 bytes.
5. The old rank order placed 45 localized strings-resource variants at the front and placed `ShowMediaInfo.kt` at rank 1,153.
6. The active v6.0.2 Ollama client and exact structured-output protocol passed a tiny request in 8.8 seconds with thinking disabled.

## What those facts prove

The Ollama service, installed model, and structured JSON protocol are operational. The failed production path is the large, poorly ranked source-selection input. The evidence does not prove that prompt size alone caused the timeout, so v6.1.0 does not encode that unsupported claim. Instead, it removes the invalid full-index design and bounds the entire input path.

## v6.1.0 implementation evidence

- Complete inventory remains in `01-inventory.json`.
- Model-visible candidates are written separately to `01-candidate-index.json`.
- Candidate discovery uses path, filename, bounded content, canonical documentation, base-resource, build-contract, negative-scope, and reference-neighbor signals.
- Localized strings variants are suppressed unless localization is explicitly requested.
- Candidate count is limited to 180.
- Exact selection prompt bytes are limited to 96 KiB.
- Every selection attempt logs full inventory count, candidate count, prompt bytes, model metadata, response, and errors.
- Inventories above the global safety limit fail closed instead of being silently truncated.

## Exact regression replay

A reconstructed repository using all 1,463 paths from the failed analysis inventory plus the exact available Phase 8 source files produced:

- candidate count: 180;
- exact final prompt bytes: 62,306;
- localized strings variants in candidate set: 0;
- `LocalSongScanner.kt`: candidate rank 3;
- `SongMenu.kt`: candidate rank 5;
- `app/build.gradle.kts`: candidate rank 9;
- `ShowMediaInfo.kt`: candidate rank 8;
- `SongEntity.kt`: candidate rank 11;
- `FormatEntity.kt`: candidate rank 12;
- canonical project documents and base `strings.xml`: retained.

## Offline acceptance

The final release must report:

```text
Ran 33 tests
OK
WORKSPACE V6 OFFLINE ACCEPTANCE: PASS
```

The final ZIP is then freshly extracted and the compilation, 33-test suite, release manifest, and transactional installer are replayed against that extracted copy.
