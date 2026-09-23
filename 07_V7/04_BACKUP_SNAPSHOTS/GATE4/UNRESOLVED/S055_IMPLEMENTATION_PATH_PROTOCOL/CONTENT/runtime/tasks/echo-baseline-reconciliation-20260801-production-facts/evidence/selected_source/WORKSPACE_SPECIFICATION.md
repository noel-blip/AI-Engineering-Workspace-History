# Echo Music Engineering Workspace Specification

## Repository

`C:\Users\91939\Downloads\Echo-Music-main\Echo-Music-main`

## Approved Build

Command:

`gradlew.bat assembleArm64FossDebug`

Expected APK:

`app\build\outputs\apk\arm64Foss\debug\app-arm64-foss-debug.apk`

## Required Lifecycle

1. UNDERSTAND — collect source, runtime, repository, and documentation evidence.
2. DECIDE — establish an evidence-cited root cause or stop safely.
3. EXECUTE — apply the smallest approved change only.
4. BUILD & VERIFY — run only the approved build, verify the expected artifact, hashes, archive structure, source scope, and required device behavior.
5. EVALUATE — declare success only when every approved criterion is supported by completed task evidence.
6. LEARN — update permanent documents transactionally and close only approved paths in Git.

## Safety Contracts

- Evidence is required before implementation.
- Root causes must not be assumed.
- Unrelated source, formatting, dependencies, generated files, and documentation must not be modified.
- A Git checkpoint and pre-build artifact snapshot are required before a source-changing cycle.
- The phone must not be touched before desktop verification succeeds.
- Captured fatal runtime evidence overrides an owner-entered PASS.
- Conditional rollback policies are not runtime tests; they are not applicable when no failure occurs.
- Preserved device evidence may be reused only when the current verified APK path and hash, approved requirements, report chronology, package/window evidence, restored settings, and successful-run Logcat all match exactly.
- Evaluation, Learning, documentation, and final Git closure are mandatory for a completed milestone.
