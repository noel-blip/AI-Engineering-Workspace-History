# Project State — AI Engineering Workspace v6.1.0

## Current verified state

- AI Engineering Workspace v6.0.2 is installed at the active Windows path.
- The v6.0.2 installer passed candidate validation, installed-copy validation, 29 offline acceptance tests, and release-manifest verification on the user's laptop.
- The first real Phase 8 read-only analysis failed safely during model-based source selection. Echo Music source was not modified.
- A direct tiny structured-output diagnostic using the active Workspace client passed in 8.8 seconds with thinking disabled.

## Exact failure evidence

The failed Phase 8 analysis package contains:

- 1,463 eligible inventory entries;
- a 242,863-byte source-selection prompt;
- two empty model responses;
- two identical 400-second idle timeouts.

The same installed model and exact Workspace structured protocol successfully returned `{"status":"MODEL_OK"}` for a tiny request. Therefore, the model, Ollama service, and structured protocol are not generally broken. The unresolved defect is confined to the large source-selection input path.

The exact inventory also proves the old ranking was not reliable:

- 45 localized `values-* / strings.xml` files crowded the beginning of the index;
- `ShowMediaInfo.kt`, a directly relevant Phase 8 UI file, appeared at position 1,153;
- the Workspace sent the full 1,463-entry index to a model request configured for a 32,768-token context.

## v6.1.0 consolidated correction

v6.1.0 replaces the full-index model prompt with a deterministic candidate-discovery stage:

1. Preserve the complete eligible inventory as evidence.
2. Scan paths and bounded file content using request terms, camel-case splitting, canonical project-document signals, base-resource signals, build-contract signals, and source-reference neighbors.
3. Suppress duplicate localized `strings.xml` variants unless localization is explicitly requested.
4. Penalize evidence that the owner explicitly declared closed or out of scope.
5. Send at most 180 bounded candidate entries to the model.
6. Fail before any model call if the candidate prompt exceeds 96 KiB.
7. Record full inventory count, candidate count, prompt bytes, client metadata, response, and validation errors for every attempt.
8. Never silently truncate an eligible inventory larger than the global safety limit.

## Closed guarantees retained from v6.0.2

- Natural-language work is read-only.
- No model can generate, patch, or repair Echo Music source.
- Immutable execution requires a separately reviewed owner-approved contract.
- A failed gate blocks or rolls back the transaction.
- Phone work cannot begin before desktop gates pass.
- Selected source is preserved byte-for-byte.
- The Windows no-argument installer path remains unchanged.

## Evidence still required

1. Transactional installation of the exact v6.1.0 package on the user's Windows laptop.
2. Candidate and installed-copy validation of all 33 acceptance tests and release manifest.
3. One real Phase 8 read-only analysis using the new bounded candidate path.
4. Review of the resulting analysis ZIP before any immutable Echo Music execution contract.

## Next milestone

Install v6.1.0 transactionally. After the installer reports `INSTALLATION SUCCESSFUL`, run only `RUN_PHASE8_READ_ONLY_ANALYSIS.cmd` and preserve the resulting output or failure evidence.
