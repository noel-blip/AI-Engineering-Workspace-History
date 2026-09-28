# Release Acceptance — v3.4.4 DAISY34

v3.4.4 fixes the exact production failure where the execution prompt used `PHASE 7 RUNTIME CRASH FIX — COLLECTOR MODE LIVE DISABLE` but deterministic implementation and code-review routing accepted only the literal phrase `runtime crash investigation`. The approved T003 task and current source contract were exact, yet the Workspace fell through to `qwen2.5-coder:14b` and hit its 300-second idle timeout.

The routing contract now recognizes a bounded Collector Mode runtime-crash goal through semantic crash anchors (`runtime crash`, `NullPointerException`, `Screens.getRoute`, or `MainActivity.kt:627`) while still requiring the exact MainActivity target and null-route task contract.

Release gates:

- exact user production `RUNTIME CRASH FIX` prompt selects deterministic implementation with zero model calls;
- exact deterministic code review also uses zero model calls;
- exact one-expression old/new contract is preserved;
- BUILD remains before VERIFY and DEVICE_VERIFY;
- preserved 30 MB Logcat and exact `MainActivity.kt:627` contract pass;
- forced-CP1252 consolidated acceptance passes;
- transactional pre-install and post-install machine validation remain enabled.
