# Release Acceptance — v4.0.0 Strict Stabilization

## Evidence basis

This release was rebuilt from the full one-shot evidence bundle collected on DAISY34, including:

- every retained Workspace source snapshot from v1.5.3 through v3.4.6;
- install, decision, build, verification, and device logs;
- the real 30,011,498-byte first-crash Logcat;
- the real 17,341,104-byte second-crash Logcat and device report;
- the exact current Echo source and repository state;
- the exact v3.4.6 installer failure.

## Exact v3.4.6 failure corrected

The v3.4.6 acceptance test selected the live Windows Echo repository when that path existed, but selected a synthetic fixture on non-Windows systems. The live repository already contained the first `mapNotNull` guard while the test supplied the historical first-crash Logcat. The deterministic compiler correctly did not reapply the obsolete edit, the test fell through to `fake-model`, and pre-install validation failed. v4 makes acceptance hermetic and classifies historical evidence against newer source as a fail-closed stale-evidence BLOCK.

## v4 hardening

- strict no-model fallback for recognized deterministic crash contracts;
- historical crash plus newer source blocks without targets, build, or device verification;
- hermetic acceptance fixtures; no conditional live-repository selection;
- exact second-crash deterministic DECIDE, implementation, review, queue, build, and rollback contracts;
- independent JVM initialization-cycle proof;
- request-file execution with the final `END` already included;
- explicit project path; no project-selection prompt;
- Python transactional installer with prevalidation, staging, reversible swap, postvalidation, and automatic restoration;
- installer rollback acceptance tests for both pre-install and post-install failures;
- release manifest integrity and clean-extraction replay.

## Release boundary

The Workspace candidate is validated for the defined gates. The Echo `Screens.kt` correction is not claimed runtime-successful until it passes the grouped phone block on the installed APK.
