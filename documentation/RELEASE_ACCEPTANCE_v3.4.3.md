# Release Acceptance — v3.4.3 DAISY34

v3.4.3 fixes the exact production failure observed after v3.4.2 successfully applied and reviewed the bounded `MainActivity.kt` patch. The generated execution queue contained MODIFY and VERIFY tasks but omitted BUILD because the approved Gradle command appeared inside the desktop verification-plan sentence rather than the owner goal or implementation tasks.

The queue builder now extracts explicit Gradle wrapper commands from verification-plan entries, creates one canonical BUILD task, preserves the original verification requirement, and enforces BUILD before VERIFY.

Release gates:

- exact Phase 7 verification-plan wording creates `assembleArm64FossDebug`;
- BUILD precedes VERIFY and grouped DEVICE_VERIFY;
- deterministic one-expression implementation and review use zero model calls;
- preserved 30 MB Logcat and exact `MainActivity.kt:627` contract pass;
- forced-CP1252 consolidated acceptance passes;
- transactional pre-install and post-install machine validation remain enabled.
