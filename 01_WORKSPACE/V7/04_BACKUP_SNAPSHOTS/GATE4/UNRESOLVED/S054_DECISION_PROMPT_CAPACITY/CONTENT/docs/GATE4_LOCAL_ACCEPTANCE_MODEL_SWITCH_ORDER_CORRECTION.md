# Gate 4 Local-Acceptance Model-Switch Ordering Correction

## Exact evidence

The decision-context candidate passed 247/247 offline tests. Owner local-model acceptance then failed before installation on the production decision probe:

- provider: `ollama-analysis-review`;
- model: `qwen2.5-coder:14b`;
- purpose: `decision`;
- request: 20,583 bytes;
- first-byte deadline: 900.031 seconds;
- response headers/body: none.

The launcher correctly stopped. Installation and baseline reconciliation did not start, so Echo Music was untouched and the prior installed runtime still contains the completed 49 checkpoints and 207 facts.

## Previously missing

The prior candidate added the correct production-sized decision probe, but its acceptance sequence was inefficient:

1. small qwen2.5 analysis probe;
2. qwen3.5 implementation probe;
3. switch back to qwen2.5 for the largest decision probe.

That return switch is proven by the candidate code. The evidence does **not** directly prove whether model reload, RAM pressure, Windows paging, Ollama queueing, or prompt evaluation caused the 900-second header wait.

## Smallest correction

Owner acceptance now groups probes by model:

1. qwen2.5 basic decision probe;
2. qwen2.5 production decision probe;
3. qwen2.5 production facts probe;
4. qwen3.5 implementation probe.

The production decision workload, schema, 8,192 context, 1,024 output bound, 900-second first-byte deadline, model tags, and real Workspace routing are unchanged. This is an acceptance-only scheduling correction, not a new model architecture.

The local-model launcher also streams typed progress while preserving the Python exit code and a complete log.

## Safety boundary

No Echo Music source, task evidence, checkpoint identity, runtime route, model selection, timeout, Git policy, build command, device action, or approval contract is changed.

## Exact success condition

The candidate is accepted only when:

1. offline acceptance passes;
2. the grouped production decision probe completes before the unchanged deadline;
3. the implementation probe passes afterward;
4. installation prints `RUNTIME_PRESERVATION: PASS`;
5. the real task resumes directly at DECIDE with no new UNDERSTAND calls.
