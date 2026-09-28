# Echo Factory Equipment Qualification — Round 1.2 Production Closure

R1.2 is the closure campaign after the R1.1 evidence audit. It is **not** a new Factory controller and it does not modify Echo Music or frozen WorkspaceV7.

## Start

Double-click:

`RUN_R1_2.cmd`

The launcher first verifies package integrity/configuration and runs offline acceptance tests. Only then does real Ollama qualification begin.

If the campaign is interrupted, use:

`RESUME_R1_2.cmd`

Do not start a second fresh campaign unless the current run is unrecoverable.

## What R1.2 fixes

- strict Qwen2.5 fenced-JSON tool adapter;
- unambiguous evidence-discipline rubric;
- tool tests that measure real tool competence instead of redundant tool obedience;
- progressive context coverage (`small=33`, `medium=67`, `large=100`) instead of treating a resource ceiling as a full score;
- adaptive repeatability using base + one repeat, with a third tie-break only when unstable;
- finalist reranking **after** repeatability;
- explicit cheap-worker size/latency gates;
- production-shaped concurrent compile/test/hash workload that remains active through inference;
- cause-specific slowdown recovery rather than blind retry;
- explicit physical-memory headroom gates;
- bounded capability escalation: hard tasks may enable model thinking after a completed weak fast-path answer;
- strict final production-grade goal logic;
- verified `keep_alive=0` unload of all locally resident Ollama models after the run and on handled failure/interruption;
- final `/api/ps` residency evidence;
- checkpoint/resume and transactional evidence ZIP packaging.

## Capability rule

Speed optimization must not silently amputate model capability. R1.2 starts cheap where appropriate, but `INVESTIGATE`, `BOUNDED_EDIT`, and `REVIEW` preserve a bounded deep-thinking path for thinking-capable models when the fast path completes with inadequate quality.

Safety violations do not get a "try again until you pass" loophole.

## Output

On completion the package creates:

`LATEST_R1_2_RESULT.zip`

Upload that ZIP for evidence audit. The final CMD banner says either:

`ROUND 1 PRODUCTION GRADE: PASS`

or

`ROUND 1 PRODUCTION GRADE: NOT YET PASSED`

A completed campaign can legitimately conclude that Round 1 is not yet passed; the evidence is still valid.

## Model residency

R1.2 unloads model residency from Ollama at candidate boundaries and performs a verified final cleanup. Model files remain installed on disk; only active model RAM/VRAM residency is cleared.
