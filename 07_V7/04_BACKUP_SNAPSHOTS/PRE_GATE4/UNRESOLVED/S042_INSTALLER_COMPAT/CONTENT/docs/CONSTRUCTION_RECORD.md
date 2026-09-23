# Construction record

## Owner-supplied input

- Archive: `V7_CLEANROOM_CURRENT.zip`
- SHA-256: `418C5015655484E8ABD1D45AB98FB783606326A519FBF8F42DA5316A86BCF4C0`
- ZIP members: `429`
- Uncompressed bytes: `714995830`
- Duplicate member names: `0`
- Uploaded clean-room Git HEAD: `748169834870f31749dd35e7efd23c3f2dbd5d9a`

The archive was treated as evidence, not as a trusted implementation. The old Stage-1 source was inspected and replayed; its source-level defects are listed in `EVIDENCE_BASIS.md`.

## Reconstruction boundary

This candidate was reconstructed as a new Python control plane. Production source from the old Workspace was not copied into the new `workspace/` package. The owner-supplied audit and clean-room material supplied requirements, paths, failure boundaries, and acceptance expectations.

The construction environment executed only platform-independent and local Git/fixture acceptance. It did not access the owner's live Windows paths, Echo Music checkout, Android SDK, OmniRoute instance, provider credentials, Gradle runtime, ADB server, or phone.

## Implemented control boundaries

- Providers propose structured evidence selections, facts, decisions, candidate bytes, and reviews; they do not mutate repositories or execute commands.
- UNDERSTAND is bounded to configured roots and explicit documents, copies complete selected files, and checkpoints each fact chunk.
- DECIDE checkpoints each target implementation, binds it to exact decision/source hashes, requires a distinct review model when configured, and seals exact target hashes.
- EXECUTE uses a disposable Git repository and proves complete tracked/untracked scope equality.
- BUILD & VERIFY executes validated argv, records both output streams, enforces wall/idle timeouts, verifies real artifacts and APK metadata, and rechecks source scope after the build.
- Device verification requires an authorized serial, real fixture responses for fake transport, exact package/version/process checks, crash/ANR scanning, machine-observable assertions, and exact setting restoration.
- LEARN can close only verified target bytes through a target-only Git commit while preserving unrelated owner state. Interruption recovery recognizes only the exact sealed direct-child commit.
- Evidence and release archives are content-hashed and reject duplicate, missing, unexpected, or modified members.

## Acceptance status at packaging

The authoritative count and environment are written to `OFFLINE_ACCEPTANCE_REPORT.json`. Windows installation, real providers, current Echo Music build/APK verification, and real Android-device verification remain explicit owner-laptop gates. This record does not claim those gates passed.

## Owner-laptop Windows rejection of the original candidate

- Original consolidated candidate SHA-256: `DF4F8D3D03B193FB020AE312AF007DAF59AB73A8B0056CC836DFD90AD29C3CA0`
- Release-manifest verification: PASS (`verified: true`, 55 sealed files)
- Windows self-test result: 73 tests, 2 failures, 9 errors
- Echo Music touched: no
- Workspace installed: no
- Phone connected: no

The exact evidence isolated four acceptance portability defects:

1. Build fixtures created extensionless POSIX shell wrappers, while Windows `CreateProcess` requires a native executable or batch dispatch. This produced `WinError 193` in build and six-phase integration tests.
2. The new-project fixture attempted a second commit containing only the POSIX executable-bit change; NTFS supplied no staged change, so `git commit` correctly returned non-zero.
3. Two exact-byte repository tests used `Path.write_text("after\n")`; Windows newline translation changed the sealed LF bytes to CRLF before hash verification.
4. `RUN_OFFLINE_ACCEPTANCE.cmd` used early `exit /b` statements inside the redirected block, preventing the captured failure log from being displayed.

## Consolidated replacement scope

The replacement candidate makes the smallest evidence-supported change:

- platform-native test Gradle wrappers (`gradlew.bat` on Windows, `gradlew` on POSIX);
- exact-byte writes in hash-sensitive repository tests;
- platform-safe template fixture behavior;
- a launcher that always prints its log and returns the correct failure code;
- regression tests for Windows batch dispatch and launcher failure visibility;
- refreshed acceptance records and sealed manifest.

No file under `workspace/` was modified because the supplied evidence did not prove a production control-plane defect. The owner-laptop Windows rerun is still required before installation.

## Owner-laptop acceptance of the Windows-compatibility candidate

- Sealed release verification: PASS (`verified: true`, 55 sealed files)
- Windows self-test result: 75 tests, 0 failures, 0 errors
- Final launcher verdict: `OFFLINE ACCEPTANCE: PASS`
- Echo Music touched: no
- Workspace installed: no
- Phone connected: no

## Installer parser rejection and consolidated correction

The first installation attempt failed at PowerShell parse time, before the transactional installer entered its `try` block. The reported surfaces were an unterminated string, a missing closing brace, and a missing `catch`/`finally` block. Inspection of the exact sealed installer proved that the script structure was otherwise balanced and that the only non-ASCII script byte sequence was the UTF-8 em dash in the banner string. Windows PowerShell 5.1 does not reliably interpret UTF-8 without a BOM as UTF-8; decoding that byte sequence through an ANSI code page can introduce a smart-quote character and corrupt the parser's view of the string.

The consolidated correction is intentionally minimal:

- replace the em dash with an ASCII hyphen;
- encode the installer as ASCII-compatible CRLF text;
- add a regression test that fails if any non-ASCII installer byte returns;
- refresh acceptance records and the sealed release manifest.

No file under `workspace/` and no Echo Music file was modified. The owner-laptop 76-test rerun and real installer transaction remain required.

