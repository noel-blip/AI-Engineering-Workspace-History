# Release Evidence — AI Engineering Workspace v6.0.2

## Exact v6.0.1 Windows result

- Launcher path resolution: PASS.
- Candidate Python compilation: PASS.
- Candidate acceptance: FAIL with 9 errors and 1 failure.
- Installation: BLOCKED before active-directory replacement.

## Proven root causes

1. `target.txt` expected hash `516AD7B3...` is the SHA-256 of `original content\n`. The observed `88C9F0A3...` is the SHA-256 of `original content\r\n`. The acceptance helper read text with newline normalization and then hashed the normalized value instead of actual bytes.
2. The source package contained `\r\r\n` where the original contained `\r\n`. The analysis packager used Windows text-mode output on an already-CRLF snapshot.

## v6.0.2 implementation evidence

- Contract fixtures use exact byte writes and actual-byte hashes.
- Evidence packaging uses byte writes and post-copy SHA-256 verification.
- Explicit CRLF tests execute on every operating system.
- The v6.0.1 no-argument Windows launcher is retained unchanged in behavior because the user's exact run proved it reaches candidate validation correctly.

## Claims deliberately not made

This document does not claim successful installation on the user's laptop, live Ollama behavior, Echo Music analysis, Gradle success, APK validity, or device runtime. Those require later production evidence.

## Offline candidate gates completed before packaging

```text
python -m compileall -q .
Result: PASS

python workspace_v6_acceptance_test.py
Ran 29 tests
Result: PASS

python verify_release.py
Release: 6.0.2
Managed files: 44
Result: PASS
```

A full `support/install_entrypoint.py` rehearsal against an existing temporary active Workspace also passed candidate validation, directory replacement, installed-copy validation, rollback-backup creation, configuration preservation, runtime-state preservation, log preservation, and exclusion of old production code.
