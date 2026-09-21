# Release Evidence — AI Engineering Workspace v6.2.0

## Input evidence

1. v6.1.0 installed successfully on Windows and passed 33 candidate and installed-copy tests.
2. The real Phase 8 analysis failed before the model call at `186283 bytes > 98304 bytes`.
3. The exact failure package contains 1,467 inventory entries and 180 candidates.
4. Candidate composition includes 28 localized resources, 32 build reports, and 6 prior analysis artifacts.
5. `SongEntity.kt` and `FormatEntity.kt` are present in inventory but missing from the candidate set.
6. Exact known Phase 8 file sizes total 165,325 bytes, exceeding the old 65,536-byte selection ceiling.
7. Echo Music source was not modified by the failed read-only run.

## Implemented correction

- Objective-only lexical ranking when a structured objective section exists.
- Generic suppression of all localized values-resource XML.
- Generic suppression of prior analysis artifacts unless requested.
- Historical-report and Workspace-evidence penalties.
- Reserved direct filename/path matches and canonical contracts.
- Compact model-visible candidate serialization with full verbose ledger retained separately.
- 32-file / 1 MiB complete selected-source allowance.
- Deterministic 24 KiB chunking with exact reconstruction and 48-chunk ceiling.
- Per-chunk structured evidence extraction and exact excerpt validation.
- Complete-read evidence ledger.
- 96 KiB final grounded decision prompt ceiling.

## Offline proof

```text
Python compilation: PASS
Offline acceptance: 39/39 PASS
Exact v6.1 failed candidate fixture: PASS
Exact v6.1 inventory fixture: PASS
165,325-byte known flow chunking: PASS
Release manifest: PASS
Fresh ZIP extraction: PASS
Transactional installer rehearsal: PASS
```

## Remaining unknowns

- Windows installation of v6.2.0.
- Live local-Qwen behavior across the complete real Phase 8 chunk sequence.
- Final Phase 8 analysis status and selected evidence.
- Any Echo Music implementation result.

No runtime or app-fix claim is made without those local results.
