# R8 ADB-resilience transactional update

## Confirmed real failure
The 2026-09-13 autonomous evidence showed the exact R7 release, Echo owner commit, certified APK and visual runtime all passed precheck. Device verification then attempted `adb install -r -g` even though the certified APK identity had already been verified as installed in the preceding real run. The streamed install returned nonzero, and subsequent ADB restoration commands reported `adb.exe: device 'IRK7QGBEMB4D4XAE' not found`.

R7 `_disconnect_text()` matched `device not found` but not the quoted-serial form `device 'SERIAL' not found`, so the established exact-device reconnect path did not recognize that real error shape.

## Smallest safe change
Only three live Workspace files are replaced:
- `workspace/device_verify.py`
- `tests/test_device_faults.py`
- `RELEASE_MANIFEST.json`

Behavioral changes:
- probe installed package path/hash/version before install;
- exact match -> `SKIPPED_EXACT_MATCH`, no `adb install`;
- mismatch/absence -> normal install;
- quoted-serial `device '…' not found` is transport disconnect evidence;
- ambiguous streamed-install failure performs one quick device-state probe; if the exact transport disappeared, wait for the same sealed serial and retry install once;
- no other verifier/navigation/model behavior changes.

## TDD regressions
Three new tests are sealed:
1. quoted-serial not-found reconnects exact device and retries once;
2. exact preinstalled APK skips reinstall and preserves installed-artifact identity/evidence;
3. streamed-install transport loss probes reconnect and retries once.

Expected suite: **439 tests**.

## Acceptance
Preinstall isolated candidate:
- exact target release verification;
- compileall;
- full 439-test suite;
- all real local-model acceptance routes;
- exact R8 ADB-resilience production-shaped probe.

Postinstall live root:
- exact target release verification;
- compileall;
- full 439-test suite;
- exact R8 ADB-resilience probe.

Any postinstall failure triggers automatic rollback to exact R7.
Echo Music mutation is forbidden throughout the update.
