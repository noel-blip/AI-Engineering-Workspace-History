# AI Engineering Workspace v6.2.0 — Read This First

## Why this release exists

v6.2.0 is a **complete consolidated replacement** for v6.1.0. It is not an overlay patch.

The exact v6.1.0 Windows run installed successfully and passed 33 tests before and after installation. The first real Phase 8 analysis then failed safely before any model call because its candidate prompt measured:

```text
186,283 bytes > 98,304-byte limit
```

The preserved failure package proves the candidate set still contained excessive noise:

- 180 candidates;
- 28 localized `values-*` resource files;
- 32 historical build-report files;
- 6 prior Workspace-analysis files;
- `SongEntity.kt` and `FormatEntity.kt` were absent from the candidate set.

A second independent limit was also exposed by the exact current file sizes. The known Phase 8 flow files and required project documents total **165,325 bytes**, while v6.1.0 allowed only **65,536 selected bytes**. Therefore, merely shrinking the candidate prompt would not have been a complete fix.

## What v6.2.0 changes

### 1. Cleaner candidate discovery

- Ranking uses the owner's objective section instead of procedural rule vocabulary.
- All localized `res/values-*/*.xml` resources are suppressed unless localization is explicitly requested.
- Prior analysis-run artifacts are excluded unless the owner explicitly asks for analysis history.
- Historical reports and Workspace evidence receive strong penalties.
- Canonical documents, base resources, build contracts, and direct filename/path matches are reserved before general score filling.
- The model receives a compact candidate index. The verbose score ledger remains in the evidence ZIP.

### 2. Complete selected-file reading without one oversized prompt

- Up to 32 selected files and 1 MiB of complete UTF-8 evidence may be packaged.
- Every selected file is read fully.
- Complete text is divided into bounded 24 KiB chunks.
- Every chunk is reviewed through the exact structured-output protocol.
- Each extracted fact must include an exact excerpt that is validated against the chunk.
- A validated evidence ledger records complete chunk coverage.
- The final decision receives the compact grounded ledger, not one oversized source dump.
- The final decision prompt is fail-closed at 96 KiB.

### 3. Preserved safety boundaries

Read-only analysis still cannot:

- modify Echo Music;
- build the app;
- use ADB;
- generate or repair source;
- commit Git changes.

Immutable execution still requires a separately reviewed sealed contract.

## Install

1. Extract the release ZIP outside the active `Agent` folder.
2. Open the extracted `Agent` folder.
3. Double-click `INSTALL_WORKSPACE_V6.cmd`.
4. Candidate compilation, 39 acceptance tests, and manifest verification run before replacement.
5. Existing `config.json`, `runtime/state`, and `workspace_logs` are preserved.
6. The installed copy is compiled, tested, and verified again.
7. Any failed post-install gate restores the previous active Workspace.

Active path:

```text
C:\Users\91939\Documents\Evidence Collection on Agent\Agent
```

## Production evidence boundary

**Proved offline:** compilation, 39 acceptance scenarios, exact v6.1.0 failure-candidate compaction, exact v6.1.0 inventory regression, all known Phase 8 flow keys retained, localized-resource and recursive-analysis suppression, 165,325-byte complete-flow acceptance, complete chunk reconstruction, chunk-ledger validation, bounded final decision prompt, immutable execution safety, rollback, Windows launcher contract, CRLF identity, release-manifest verification, fresh-ZIP validation, and transactional installer rehearsal.

**Not yet proved:** installation of v6.2.0 on the user's Windows laptop, live Qwen processing of the real Phase 8 files, or production completion of the Phase 8 analysis. Those require one controlled local run after installation.
