# AI Engineering Workspace v6.3.0 — Read This First

## Why this release exists

v6.3.0 is a **complete consolidated replacement** for v6.2.0. It is not an overlay patch.

The exact v6.2.0 package installed successfully on the user's Windows laptop. Its candidate and installed copies each passed 39 offline acceptance tests and the 51-file release manifest. The first real Phase 8 read-only run then progressed through source selection and began complete-file evidence reading. It failed safely on the first selected file, `LocalSongScanner.kt`.

The preserved v6.2.0 failure package proves two independent protocol defects:

1. The model was asked to copy exact source excerpts. It returned ellipses or slightly altered source for three facts.
2. The source file uses CRLF line endings. Three other returned excerpts match after line-ending normalization but failed the byte-sensitive substring check because the model returned LF.

The same package also proves the model-selected five-file set was incomplete for the owner's explicit request. It omitted `FormatEntity.kt`, `SongMenu.kt`, `ShowMediaInfo.kt`, base strings, the app build contract, and the current project documents.

## What v6.3.0 changes

### 1. The model no longer reproduces source text

- Every source chunk is exposed as numbered exact records.
- The model returns only a claim and a contiguous record range.
- The Workspace reconstructs the exact excerpt from the original source snapshot.
- CRLF/LF bytes remain unchanged.
- Ellipses, paraphrased source, unsupported fields, invalid ranges, and oversized ranges are rejected.
- A deterministic fact ID is assigned to every validated fact.

### 2. The decision model cites fact IDs

- The decision model no longer copies excerpts.
- It cites only validated fact IDs from the evidence ledger.
- The Workspace expands those IDs back into exact file, line, claim, and excerpt evidence.
- Unknown or duplicate fact IDs block the decision.

### 3. Explicit evidence coverage is enforced

After the model chooses an initial set, the Workspace deterministically adds only evidence required by the owner's written request:

- requested project documentation;
- base strings/resources;
- the app build/API contract;
- any missing requested evidence role;
- exact source-symbol neighbors up to two bounded hops.

Every addition and reason is recorded in `02-selection.json`. For the exact v6.2.0 Phase 8 selection regression, this adds the missing `FormatEntity.kt`, `SongMenu.kt`, `ShowMediaInfo.kt`, resources, build contract, and project documents while remaining within the 32-file / 1 MiB boundary.

### 4. Retry and Windows folder-lock hardening

- Evidence reading permits three bounded attempts: one runtime failure plus two structured correction opportunities.
- `RUN_PHASE8_READ_ONLY_ANALYSIS.cmd` and `START_WORKSPACE_V6.cmd` leave the active `Agent` directory before displaying `Press any key`, so a completed run cannot keep the active folder as its shell working directory.

## Safety boundaries retained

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
4. Candidate compilation, 45 acceptance tests, and manifest verification run before replacement.
5. Existing `config.json`, `runtime/state`, and `workspace_logs` are preserved.
6. The installed copy is compiled, tested, and verified again.
7. Any failed post-install gate restores the previous active Workspace.

Active path:

```text
C:\Users\91939\Documents\Evidence Collection on Agent\Agent
```

## Evidence boundary

**Proved offline:** all earlier immutable-execution, rollback, build, device, Git, Windows launcher, CRLF, candidate-bounding, complete-file chunking, and installer guarantees; exact v6.2.0 failure-source hash replay; CRLF record-range extraction; system-generated exact excerpts; fact-ID decision materialization; deterministic completion of the exact incomplete v6.2.0 selection; release-before-pause launcher behavior; a full exact Phase 8 read-only protocol replay using an offline deterministic client; and a worst-case 48-chunk grounded-decision prompt remaining below its fail-closed byte ceiling.

**Not yet proved:** installation of v6.3.0 on the user's Windows laptop or completion of the real Phase 8 analysis through the live Qwen models. Those require one controlled local installation and one real read-only run.
