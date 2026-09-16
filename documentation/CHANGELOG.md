# Changelog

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
