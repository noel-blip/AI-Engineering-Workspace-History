# Gate 3 owner-Windows failure correction

## Owner evidence

The first consolidated Gate 2 owner-acceptance run verified the sealed release, then stopped during offline acceptance before live-model validation, installation, or Echo Music access. Three modules exposed Windows-specific defects:

1. `test_git_contract_resume_faults.py` wrote exact-LF fixture bytes through `Path.write_text`, which translated them to CRLF on Windows and caused all six rollback fault-injection subcases to fail before reaching their injected checkpoints.
2. `test_provider_process_faults.py` depended on the child Python process's redirected console encoding and required every unavailable loopback port to appear as an immediate connection refusal. Windows instead produced one Unicode-output failure and typed closed-port attempts as connect timeouts.
3. `test_self_test_runner.py` deliberately leaked a descendant process. The isolated runner terminated descendants on POSIX but did not contain normally exiting Windows test modules in a Job Object, so the descendant kept the temporary directory open.

The owner command stopped at `OFFLINE ACCEPTANCE: FAIL - self-test`. The live Ollama checks, transactional installer, installed Echo preflight, baseline reconciliation, and every Echo mutation were not reached.

## Corrective scope

This is one consolidated Gate 3 correction. It does not alter Echo Music, the installed owner Workspace, the six-phase lifecycle, ADOPT semantics, build/APK verification, ADB/device verification, or model routing.

### Exact-byte test fixtures

Windows-sensitive rollback fixtures now use `write_bytes` wherever the contract hashes exact LF bytes. This preserves the intended test invariant instead of testing Python newline translation.

### Literal argv verification

The literal-argument test writes UTF-8 directly through `sys.stdout.buffer`. It still proves spaces, Unicode, and shell metacharacters reach the child as literal argv values, without depending on the Windows redirected-console code page.

### Provider transport typing

The bounded Ollama transport now tracks the active phase:

- connection timeout before request completion → `connect_timeout`;
- timeout while waiting for headers/body progress → `idle_timeout`;
- refused/reset/other HTTP transport error → `connection_or_http_error`.

The owner-level unavailable-port test accepts either legitimate OS outcome (`connect_timeout` or immediate refusal), while deterministic injected tests separately prove both typed records.

### Windows descendant containment

Every isolated test module on Windows is assigned to a kill-on-close Job Object. At the module boundary the job is terminated and awaited, so child and grandchild processes cannot survive, retain the output file, or lock the module's temporary directory. POSIX process-group containment remains unchanged.

## Certification claim

Construction certification proves the corrected source and the complete 208-test suite. The Windows Job Object path remains an explicit owner-machine gate because it cannot be executed on the Linux construction host.

## Required owner outcome

A fresh extraction must reach all of the following in one command:

- release verification PASS;
- 208/208 offline tests PASS on Windows;
- both real Ollama schema checks PASS;
- transactional installation PASS;
- installed Echo read-only preflight PASS;
- `OWNER_ACCEPTANCE: PASS`.

Any failure rejects the candidate before baseline reconciliation.
