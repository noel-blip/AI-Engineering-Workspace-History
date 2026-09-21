# Release Evidence — AI Engineering Workspace v6.3.0

## Source evidence inspected

- Exact active v6.2.0 release source.
- Exact v6.2.0 real Phase 8 failure ZIP:
  `20260730-105831-161545-UTC-Echo-Music-Phase-8-read-only-evidence-investigation-only.zip`.
- Exact five-file selection and 180-candidate index.
- Exact two evidence-attempt records.
- Exact CRLF `LocalSongScanner.kt` source with SHA-256:
  `BA5599FB1A4D0244170C998FC15B47A7C35337296BD5E1A1527B93FEEF785636`.
- Exact current Phase 8 flow source from the prior consolidated evidence archive.

## Confirmed defects

1. Model-copied exact excerpts are not reliable evidence identifiers.
2. Raw CRLF source versus LF model strings causes false rejection.
3. Ellipses and small source alterations can pass the model schema but fail exact grounding.
4. A structurally valid model selection can omit evidence roles explicitly required by the owner.
5. The active command launchers paused while their working directory remained inside `Agent`.

## Implemented architecture

- Numbered exact source records.
- Model-selected contiguous record ranges.
- Workspace-generated exact excerpts.
- Deterministic fact IDs.
- Decision fact-ID citations and materialization.
- Explicit request-role coverage.
- Bounded two-hop exact filename-symbol expansion.
- Three bounded evidence attempts.
- `popd` before launcher pause.

## Offline validation

- Python compilation: PASS.
- Acceptance suite: 45/45 PASS.
- Exact v6.2.0 CRLF evidence regression: PASS.
- Exact v6.2.0 incomplete-selection regression: PASS.
- Exact Phase 8 offline protocol replay: PASS.
- Worst-case grounded decision prompt remains below the 96 KiB fail-closed ceiling: PASS.
- Launcher directory-release regression: PASS.
- Release manifest verification: PASS.
- Fresh ZIP extraction verification: PASS.
- Transactional installer rehearsal: PASS.

## Claims deliberately not made

- No claim that v6.3.0 has installed on the user's Windows laptop.
- No claim that live Qwen Phase 8 analysis has completed.
- No claim that an Echo Music target scope is ready.
- No claim of build, APK, or device verification for Phase 8.
