# Release Acceptance — v6.0.2

## Required gates

```text
python -m compileall -q .
python workspace_v6_acceptance_test.py
python verify_release.py
```

## Acceptance scenarios

The suite contains 29 scenarios. Scenarios 1–27 retain the v6 contract, rollback, build, verification, Git, installer, model-protocol, and device controls.

New Windows-specific regressions:

28. A selected CRLF source file must be packaged byte-for-byte with the same SHA-256.
29. Contract preflight must hash actual CRLF target bytes and complete one exact transaction without normalization drift.

## Result boundary

A local PASS proves only the packaged offline mechanisms. Production acceptance still requires the exact Windows installer to report success after both candidate and installed-copy validation. Echo Music Phase 8, Gradle, APK, and phone runtime remain separate evidence gates.
