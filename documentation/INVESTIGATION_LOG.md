# Investigation Log

## 2026-07-30 — v6.2.0 real Phase 8 evidence-citation failure

### Exact production evidence

- v6.2.0 was the active release.
- Source selection completed after one timeout and one successful structured response.
- The model selected five files totaling 248,680 bytes.
- `LocalSongScanner.kt` has SHA-256 `BA5599FB1A4D0244170C998FC15B47A7C35337296BD5E1A1527B93FEEF785636` and uses CRLF line endings.
- Evidence attempt 1 timed out after 400 seconds with zero output.
- Evidence attempt 2 completed and returned six facts.
- All six were rejected by the exact-excerpt gate.
- Facts 1, 3, and 5 used ellipses or altered source.
- Facts 2, 4, and 6 become exact matches only after CRLF/LF normalization.
- The selection omitted required data-flow, UI, resource, build, and documentation evidence.
- No Echo Music source was modified.

### Supported root cause

The protocol incorrectly required a generative model to reproduce exact source bytes. That design cannot guarantee line-ending identity and also permits ellipses or minor rewriting. Independently, the model's valid five-file selection was not checked for explicit request-role completeness.

### Consolidated resolution

v6.3.0 moves excerpt authority into deterministic Workspace code, uses record ranges and fact IDs, enforces explicit request-role coverage, expands exact source-symbol neighbors within bounds, and releases the active folder before command-window pause.


## 2026-07-30 — v6.1.0 real Phase 8 fail-closed prompt overflow

### Exact production evidence

- v6.1.0 installation passed on Windows.
- The real Phase 8 read-only analysis stopped before contacting Qwen.
- Exact failure: `186283 bytes > 98304 bytes`.
- The preserved package contains 1,467 inventory entries and 180 candidates.
- Candidate composition: 28 localized resources, 32 historical build reports, and 6 prior analysis artifacts.
- `SongEntity.kt` and `FormatEntity.kt` are present in the full inventory but absent from the 180-candidate set.
- The known Phase 8 flow and requested project documents total 165,325 bytes, above the v6.1.0 65,536-byte selected-source ceiling.
- Echo Music source was not modified.

### Root cause supported by evidence

The v6.1.0 correction addressed full-inventory submission but remained incomplete in two independent ways:

1. candidate-count bounding did not bound the exact serialized prompt;
2. the final decision architecture still required all selected full text in one prompt under an unrealistically low total-source ceiling.

No claim is made that any one model parameter caused the failure.

### Consolidated resolution

v6.2.0 compacts the candidate prompt, removes demonstrated ranking noise, preserves direct flow matches, and replaces one-shot full-source decision input with validated complete-file chunk reading plus a bounded evidence ledger.

## 2026-07-29 — Consolidated evidence collection

- Validated `WORKSPACE-V5-PHASE8-EVIDENCE-20260729-233214.zip` as the correct archive.
- Confirmed ZIP integrity, 146 entries, and exact size/SHA-256 agreement for all 145 manifest-listed evidence files.
- Inspected active Workspace source, logs, state, release manifest, Echo Music Phase 8 source boundary, and Echo Music Git state.
- Confirmed a mixed active release: v5 program identity with a v4 manifest, hash mismatches, missing declared files, and unmanifested active modules.
- Confirmed Phase 8 stopped in Workspace implementation generation before approved review, build, desktop verification, or runtime closure.
- Confirmed the evidence does not identify the exact final parser/token exception for every internal model call; no unsupported exact root-cause claim is made.
- Architectural conclusion: the old route authorized incomplete-context source generation and repair chains, so another v5 overlay was rejected.

## 2026-07-29 — v6 consolidated design

- Split the system into a read-only evidence lane and a separate immutable execution lane.
- Removed model-generated source and automatic repair from the production path.
- Added complete target/evidence hashing, one-cycle queue, complete-context blocking review, exact build/artifact verification, deterministic scope verification, rollback, evaluation, learning record, and target-only Git closure.
- Removed legacy task-specific engines and unused production modules.
- Replaced Open WebUI/session dependence with direct stateless local Ollama structured-output requests.

## 2026-07-29 — final offline hardening

- Reworked Gradle execution so the timeout is a real wall-clock bound even when the process prints no output.
- Reworked device verification to reject non-interactive execution before ADB, require an exact verified APK, capture launch-time Logcat, require explicit owner notes, let captured fatal markers override manual PASS, and restore phone power settings.
- Added target-only Git closure coverage for a newly created file while unrelated owner work remains staged.
- Expanded the generic acceptance suite to 26 scenarios.
- Added a complete release manifest and transactional install/rollback proof path.

## Production evidence pending

- Windows transactional installation and active-path validation.
- Live direct Ollama/Qwen protocol.
- Exact Phase 8 read-only analysis ZIP.
- Owner-reviewed immutable contract only if justified by that evidence.
- Real Echo Music Gradle, APK, and grouped device evidence.

## 2026-07-30 — v6.0.2 production source-selection failure

- v6.0.2 installed successfully on Windows with candidate and installed-copy validation.
- The first real Phase 8 read-only run failed safely before source selection completed.
- Both model attempts returned no content and reached the 400-second idle timeout.
- The preserved analysis package contained 1,463 inventory entries.
- The exact source-selection prompt reconstructed from the active v6.0.2 code and preserved evidence measured 242,863 UTF-8 bytes.
- The old path ranking placed 45 localized strings variants before normal source files and placed `ShowMediaInfo.kt` at rank 1,153.
- A tiny request through the exact installed Workspace structured client passed in 8.8 seconds with thinking disabled.
- Conclusion: the defect is isolated to the repository-scale source-selection input path. The evidence does not prove that prompt size alone caused the timeout.

## 2026-07-30 — v6.1.0 consolidated source-discovery correction

- Replaced the full-index model prompt with deterministic bounded candidate discovery.
- Preserved full inventory evidence separately.
- Added path/content/reference/resource/document/build signals, locale-duplicate suppression, negative-scope penalties, prompt-size refusal, and complete attempt telemetry.
- Replayed the 1,463-entry failure shape offline with exact available Phase 8 source files; all known required flow files remained in the candidate set and the model prompt stayed below the hard limit.
- Expanded offline acceptance to 33 scenarios.

## Production evidence pending

- Windows transactional installation of v6.1.0.
- Real Phase 8 read-only analysis through the bounded candidate path.
- Owner/architect review of the resulting analysis package.
