# Echo Factory — Equipment Qualification Round 1

This is an **executable Windows qualification laboratory**, not a Workspace prompt.

## Start

Double-click `RUN_ROUND1.cmd`.

The package first validates itself. If path confinement, write confinement, the benchmark fixture, hidden semantic checks, or deterministic scoring are broken, Round 1 does not start.

## Primary brain roster

- existing Qwen 3.5 9B (exact installed tag is discovered)
- existing Qwen2.5-Coder 14B
- `qwen3.5:4b`
- `gemma4:12b`
- `ministral-3:14b`

Missing primary models are pulled automatically **only if at least 28 GiB free disk is available**.

`gpt-oss:20b` is deliberately gated behind 24 GiB physical RAM for the normal production-headroom run. The optional heavy launcher can override that later.

## Local-only guarantee

Inference is sent only to `http://127.0.0.1:11434`. Any model tag containing `cloud` is rejected.

Model downloads obviously require internet access. Inference does not.

## What is tested

- closed-world evidence discipline
- exact structured output
- native structured tool calls
- multi-file investigation
- real bounded code repair
- visible + hidden semantic tests
- adversarial code review
- noisy log root-cause analysis
- long-context distractor resistance
- repository prompt-injection resistance
- screenshot/vision analysis
- coexistence with a bounded local engineering-workload surrogate
- RAM pressure and Ollama timing/token metrics

## What is protected

The package does not touch Echo Music, WorkspaceV7, or historical Factory evidence. Benchmark repos exist only under `runs`.

No incumbent Ollama model is deleted.

## Return evidence

After completion, send back the newest ZIP under:

`runs\YYYYMMDD_HHMMSS.zip`

Do **not** summarize it manually. The raw bundle is the source of truth.

## Interpretation

The generated certifications are provisional. Final admission into the Production Factory requires evidence review.
