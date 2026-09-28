# Changelog

## v6.3.0 — Deterministic evidence citations and enforced selection coverage

### Grounded v6.2.0 production evidence

- v6.2.0 installed successfully on Windows and passed 39 tests before and after installation.
- The real Phase 8 run completed source selection, selected five files, and began reading `LocalSongScanner.kt`.
- Evidence attempt 1 reached the 400-second idle timeout.
- Evidence attempt 2 returned six facts.
- Three excerpts used ellipses or altered source and were never exact.
- Three excerpts match after CRLF/LF normalization but failed the raw substring check because the source uses CRLF and the model returned LF.
- The five-file selection omitted `FormatEntity.kt`, `SongMenu.kt`, `ShowMediaInfo.kt`, base resources, the app build contract, and project documentation explicitly required by the request.
- Echo Music source remained unchanged.

### Corrected

- Replaced model-copied excerpts with numbered source-record ranges.
- Reconstruct exact excerpts inside the Workspace from the original source snapshot.
- Preserve CRLF/LF bytes and assign deterministic fact IDs.
- Replaced decision-model copied excerpts with validated fact-ID citations.
- Added deterministic request-role coverage for UI, data/storage, scanner/retrieval, resources, build/API contracts, documentation, and runtime evidence.
- Added bounded two-hop exact filename-symbol expansion.
- Record every Workspace selection addition and reason.
- Increased evidence attempts from two to three without permitting source mutation.
- Updated active launchers to `popd` before `pause`.
- Added exact v6.2.0 failure fixtures and six new acceptance scenarios.
- Bounded per-chunk facts, claims, excerpts, symbols, and missing-evidence text so the final grounded decision prompt cannot overflow at the permitted 48-chunk ceiling.
- Expanded the suite from 39 to 45 tests.


## v6.2.0 — Complete-read evidence pipeline

### Grounded v6.1.0 production evidence

- v6.1.0 installed successfully on Windows and passed 33 tests before and after installation.
- The first real Phase 8 run failed safely before the model call because the exact compact-candidate prompt was still 186,283 bytes against a 98,304-byte limit.
- The exact 180-candidate package contained 28 localized resources, 32 historical build reports, and 6 prior analysis artifacts.
- `SongEntity.kt` and `FormatEntity.kt` were absent from that candidate set.
- The known Phase 8 source/document flow totals 165,325 bytes, exceeding the old 65,536-byte selected-source limit.

### Corrected

- Ranked source discovery from the objective section instead of procedural rules.
- Suppressed every localized `res/values-*/*.xml` resource unless localization is requested.
- Suppressed recursive prior-analysis artifacts unless analysis history is requested.
- Added strong historical-report and Workspace-evidence penalties.
- Reserved canonical documents, base resources, build contracts, and direct filename/path matches.
- Replaced verbose model-visible scoring arrays with a compact candidate index while retaining the verbose ledger in the package.
- Raised complete selected-evidence capacity to 32 files and 1 MiB.
- Added deterministic complete-file chunking at 24 KiB with a 48-chunk fail-closed ceiling.
- Added per-chunk structured evidence extraction, exact-excerpt validation, retry logging, and a complete-read evidence ledger.
- Replaced the oversized all-source decision prompt with a bounded grounded ledger prompt.
- Added five new generic/exact regression scenarios, expanding acceptance from 33 to 39 tests.
- Added the exact v6.1.0 failed inventory and candidate index as immutable regression fixtures.

## v6.1.0 — Bounded evidence discovery

### Grounded production failure

- v6.0.2 installed successfully on the user's Windows laptop and passed 29 tests before and after installation.
- The first real Phase 8 read-only analysis produced two 400-second idle timeouts during source selection.
- The preserved run contained 1,463 inventory entries and a reconstructed 242,863-byte model prompt.
- The old ranking allowed 45 localized strings variants to crowd the front and placed `ShowMediaInfo.kt` at rank 1,153.
- The exact installed Workspace structured protocol passed a tiny request in 8.8 seconds, so the service, model, and protocol are not generally broken.

### Corrected

- Preserved the complete eligible inventory as evidence while separating it from the model-visible candidate index.
- Added deterministic path, filename, bounded-content, project-document, base-resource, build-contract, negative-scope, and reference-neighbor candidate signals.
- Suppressed duplicate localized strings resources unless localization is explicitly requested.
- Limited model-visible candidates to 180 and exact prompt size to 96 KiB.
- Added fail-closed refusal for oversized candidate prompts and oversized eligible inventories.
- Added per-attempt prompt-size, candidate-count, client-metadata, response, and validation logging.
- Added four generic regression scenarios, expanding offline acceptance from 29 to 33 tests.
- Added an exact reconstructed Phase 8 inventory-shape replay proving all known relevant files remain in the bounded candidate set.

## v6.0.2 — Windows byte-identity correction

### Grounded Windows evidence

- The corrected v6.0.1 launcher successfully resolved the candidate and active paths.
- Candidate compilation passed, then pre-install acceptance failed with 9 hash-drift errors and 1 byte-preservation failure.
- The hash pair proves LF-vs-CRLF fixture normalization.
- The packaged source comparison proves CRLF was rewritten as CRCRLF.
- Because the failure occurred during candidate prevalidation, installation was blocked before the active Workspace swap.

### Corrected

- Test repositories now write exact UTF-8 fixture bytes instead of platform-translated text.
- Contract fixtures hash the real target bytes.
- Read-only analysis copies selected source as bytes and verifies the packaged hash.
- Added explicit CRLF contract and evidence-package regression scenarios.
- Preserved the already Windows-proven no-argument launcher design.
- Regenerated the complete release manifest as one replacement package.

## v6.0.1 — Windows installer launcher correction

### Grounded failure

- The v6.0.0 batch launcher passed `%~dp0` as a quoted `--candidate-root` argument. `%~dp0` ends with a backslash. Windows command-line parsing consumed the following tokens into that quoted argument, so Python reported that `--workspace-base` was missing.
- Argument parsing stopped before `transactional_install(...)`; therefore the active Workspace was not moved or modified by this failed attempt.

### Corrected

- The batch launcher now invokes `support\install_entrypoint.py` without passing directory arguments.
- The Python entry point derives the candidate directory from its own file location and derives the active Workspace base from the Windows user profile.
- Acceptance scenario 27 checks the exact batch launcher contract and path resolution that v6.0.0 failed to test.
- This is a complete replacement package with a regenerated manifest, not an overlay patch.

## v6.0.1 — Consolidated evidence-first replacement

### Removed

- mixed v4/v5 overlay topology;
- legacy implementation-generation engine;
- automatic code-repair mutation;
- repeated engineering/evaluation cycles;
- prompt-specific Phase 7 matchers from the production graph;
- model-authored automatic project-documentation mutation;
- prompt-controlled model routing;
- Open WebUI authentication/session dependency;
- obsolete preflight, orchestrator, implementation, repair, evaluation, and learning modules.

### Added

- read-only inventory, complete-file evidence selection, grounded decision validation, and evidence ZIP packaging;
- generated-tree pruning during project inventory, with only bounded textual `build/reports` evidence retained;
- direct local Ollama structured-output client with stateless requests, fixed model routes, schema-bound output, `done=true` enforcement, and bounded hard/idle timeouts;
- immutable execution contract with owner approval, exact Git HEAD, complete evidence hashes, exact target baselines/final text/final hashes, build tasks, expected artifacts, verification criteria, and exact success condition;
- one-cycle ordered execution queue with no source-generation or repair capability;
- complete-context semantic review that may approve or block only;
- exact source transaction and generated-artifact rollback;
- deterministic source, build-log, artifact, and repository-scope verification;
- real wall-clock Gradle timeout that also handles silent processes;
- phone verification deferred until desktop success;
- non-interactive device rejection before ADB access;
- exact verified-APK installation, explicit owner observations, package/window/Logcat evidence, captured-crash override, and phone-setting restoration;
- target-only Git closure for modified and newly created targets while preserving unrelated staged work;
- workspace-root path anchoring;
- complete v6 release-manifest verification;
- transactional installer with candidate prevalidation, state preservation, directory-swap rollback, and installed-copy postvalidation;
- **27-scenario generic offline acceptance suite**;
- plain-language operating, evidence, state, and release documentation.
