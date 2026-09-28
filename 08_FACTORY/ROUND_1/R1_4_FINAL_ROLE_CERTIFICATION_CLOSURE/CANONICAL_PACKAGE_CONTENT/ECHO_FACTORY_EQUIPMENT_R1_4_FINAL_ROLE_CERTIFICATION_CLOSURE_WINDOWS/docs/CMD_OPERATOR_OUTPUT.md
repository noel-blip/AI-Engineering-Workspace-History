# CMD operator output — R1.4

R1.4 is intentionally short and role-specific. Expected high-level sequence:

1. `PRECHECK` package + offline acceptance.
2. `PROVENANCE / ENV / BASELINE` sealed R1.3 import.
3. `R1.4 CLOSURE A` Qwen4 Scout fact discipline. `ESCALATE` is expected only if the cheap fast answer is weak.
4. `R1.4 CLOSURE B` Qwen9 Implementer. You should see a deep `DECISION` phase, `write_file`, then a fast `VERIFY` phase with `run_tests`.
5. `R1.4 CLOSURE C` fixed-window coexistence. Baseline workload samples, then repeated Qwen9 and Qwen4 samples. Fast models receive repeated probes instead of shortening the workload window.
6. `CLEANUP` all Ollama model residency is removed and verified.
7. `ROUND 1.4 FINAL ROLE CLOSURE COMPLETE` with PASS or NOT PASSED.

During long work the existing `HEART`, `TOOL`, `RECOVER`, `LOAD`, `UNLOAD`, `PASS`, `PARTIAL`, and `BLOCK` lines remain active. A hard timeout is the final circuit breaker, not the first response to slowness.
