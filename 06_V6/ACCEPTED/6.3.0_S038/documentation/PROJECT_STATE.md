# Project State — AI Engineering Workspace v6.3.0

## Verified production evidence before this release

- Workspace v6.2.0 installed successfully on the user's Windows laptop.
- Candidate and installed copies each passed 39 acceptance tests and the 51-file manifest.
- The first real v6.2.0 Phase 8 read-only run selected source and began complete-file evidence reading.
- Echo Music source was not modified.
- The run failed safely while validating Qwen's facts for `LocalSongScanner.kt`.

## Exact v6.2.0 failure evidence

The preserved package contains:

- the complete request;
- the 1,470-file inventory;
- the 180-file candidate index;
- the model's five-file selection;
- exact selected source;
- two evidence attempts for `LocalSongScanner.kt`.

Attempt 1 reached the 400-second idle timeout with no output.

Attempt 2 returned six facts. Validation rejected all six:

- three contained ellipses or altered source and were not exact under any newline form;
- three are exact after CRLF-to-LF normalization but failed because the source snapshot uses CRLF and the model returned LF.

The model-selected set also omitted evidence explicitly required by the request:

- `FormatEntity.kt`;
- `SongMenu.kt`;
- `ShowMediaInfo.kt`;
- base strings/resources;
- `app/build.gradle.kts`;
- current project documentation.

## v6.3.0 consolidated correction

1. Replace model-copied excerpts with model-selected numbered record ranges.
2. Reconstruct exact excerpts inside the Workspace from the original source snapshot.
3. Assign deterministic fact IDs.
4. Replace decision-model copied excerpts with fact-ID citations.
5. Materialize final evidence claims from the validated ledger.
6. Enforce explicit request-role coverage after model selection.
7. Expand exact source-symbol neighbors through at most two bounded hops.
8. Record every deterministic selection addition and reason.
9. Permit three bounded evidence attempts.
10. Release the active Agent working directory before CMD pause.

## Retained invariants

- Natural-language work is read-only.
- No model can generate, patch, or repair Echo Music source.
- Immutable execution requires a separately reviewed owner-approved contract.
- Any failed execution gate blocks or rolls back.
- Phone work cannot begin before desktop gates pass.
- Selected source remains byte-for-byte identical in the package.
- Existing configuration, state, logs, and rollback capability are preserved.

## Offline evidence completed

- Python compilation.
- 45 acceptance scenarios.
- Exact v6.2.0 source hash and CRLF replay.
- Exact incomplete-selection regression.
- Full exact Phase 8 offline protocol replay.
- Worst-case grounded decision-prompt boundary at the maximum permitted chunk/fact envelope.
- Release manifest verification.
- Fresh-package extraction validation.
- Transactional installer rehearsal.

## Evidence still required

1. Transactional installation of the exact v6.3.0 package on Windows.
2. Candidate and installed-copy validation of all 45 tests and the release manifest.
3. One real Phase 8 read-only analysis using local Qwen.
4. Review of the resulting analysis ZIP before any immutable Echo Music contract.

## Next milestone

Install v6.3.0 transactionally. Do not run Phase 8 until the complete installer output is reviewed.
