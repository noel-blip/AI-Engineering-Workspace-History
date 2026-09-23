# Acceptance matrix

## Construction-environment suite

The packaged `OFFLINE_ACCEPTANCE_REPORT.json` records the exact executed count, duration, Python version, platform, and pass/fail result. At packaging, the complete suite contains **76 tests** and passed in the construction environment.

The suite covers:

- cross-platform Windows/Posix absolute-path rejection;
- symlink/root traversal protections;
- unsealed/invalid contracts;
- before/after hash enforcement;
- exact candidate byte writes and CRLF preservation;
- exact approval phrase;
- deadlock-safe stdout/stderr handling;
- wall/idle timeout termination;
- stderr flood behavior;
- isolated snapshots and generated-output exclusions;
- complete tracked/untracked scope detection;
- owner staged/unstaged/deleted/untracked preservation;
- target-only commit closure, owner-drift block, and exact post-interruption closure recognition;
- strict provider response contracts;
- external JSON process provider and required request/response placeholders;
- provider quota fallback and durable phase resume;
- actual-model allowlists, distinct review identity, and sensitive-payload block;
- bounded evidence selection, deterministic role expansion, complete sequential chunks, exact fact ranges, and no repeated completed fact calls;
- missing/failing build and artifact behavior;
- platform-native Gradle wrapper fixtures and explicit Windows `.bat` dispatch through `cmd.exe`;
- APK archive/metadata/package/version verification;
- explicit fixture-only ADB;
- device state restoration, crash/ANR/process-death override, and manual-observation block;
- evidence archive integrity, binary preservation, and secret redaction;
- release-manifest set/hash enforcement;
- offline CMD failure-log visibility even when release verification or self-test fails;
- ASCII-only Windows PowerShell installer compatibility;
- new-project template boundary;
- complete six-phase fixture transaction and resumability;
- post-build unapproved-file block;
- configuration policy blocks for closure and unknown provider routes.

## Required owner-laptop acceptance

1. Release manifest verification.
2. Full 76-test suite on Windows.
3. Installer transaction into a fresh V7 destination and installed-tree verification.
4. Read-only Echo preflight with exact current Git state.
5. Tiny structured call through every configured provider route and actual-model identity verification.
6. Disposable Android fixture build and APK metadata gate.
7. Fake-device tests on Windows.
8. Grouped real-phone acceptance using a disposable test task.
9. Only then a real Echo Phase 8 contract.

No missing gate may be replaced with a screenshot-only or model-authored PASS.

## Owner Windows evidence already collected

The original candidate release tree verified successfully on the owner laptop, but its 73-test run ended with **2 failures and 9 errors**. The failures were traced to acceptance portability rather than an Echo Music defect or evidence of a production `workspace/` defect:

- POSIX `gradlew` shell fixtures were executed directly on Windows and raised `WinError 193`;
- an executable-bit-only fixture commit had no staged change on NTFS;
- exact after-state test bytes were written through Windows newline translation;
- the CMD launcher exited before printing the captured failure log.

Those surfaces were repaired in the prior full replacement candidate. The owner-laptop rerun then passed all 75 tests and printed `OFFLINE ACCEPTANCE: PASS`.

The subsequent installer attempt failed during PowerShell parsing before any installation operation. The exact installer contained one non-ASCII UTF-8 em dash without a BOM; Windows PowerShell 5.1 can misdecode that byte sequence through the active ANSI code page and corrupt string parsing. This consolidated candidate makes the installer ASCII-only and adds the 76th regression test. Its Windows offline rerun and installer transaction remain unclaimed until the owner returns complete evidence.
