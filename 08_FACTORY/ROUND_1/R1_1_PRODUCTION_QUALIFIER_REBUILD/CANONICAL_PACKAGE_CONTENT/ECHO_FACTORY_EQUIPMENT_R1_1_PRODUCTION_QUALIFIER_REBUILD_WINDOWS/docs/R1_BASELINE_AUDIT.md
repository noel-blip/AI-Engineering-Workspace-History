# R1 baseline forensic audit — why the rebuild exists

Source evidence: `20260919_201442.zip`

- SHA-256: `892b781d9864967b064307607ff8326eb52530c34df62a4dbe618da72c47700a`
- ZIP members: 251
- Uncompressed bytes: 11,801,909
- ZIP CRC test: clean
- Approximate campaign wall clock: 20:14:42 → 03:09:55 local time, about **6 h 55 m 13 s**.

## Where R1 time went

The baseline run spent roughly 50 minutes acquiring three missing models and then qualified five candidates sequentially. The per-model task evidence showed repeated multi-minute tiny tasks and six hard timeout waits totalling about **2 h 20 m**. The single long-context benchmark consumed about **121.6 minutes** across candidates.

Examples from the preserved R1 evidence:

- Qwen3.5 9B structured output: ~793 s for a tiny schema task.
- Qwen3.5 4B structured output: ~769 s.
- Qwen3.5 9B fact task: hard timeout at 1200 s.
- Qwen3.5 4B fact task: ~1094 s.
- Gemma4 repair: ~1610 s including a timeout.
- All but Ministral timed out on the old long-context test; Ministral completed in ~1295 s but answered incorrectly.

## R1 qualifier defects confirmed by evidence

1. **Thinking was not explicitly controlled.** Tiny tasks on thinking-capable Qwen models generated thousands of internal evaluation tokens.
2. **Hard timeout acted as the dominant response to pathological slowness.** The harness did not diagnose and recover while the request was running.
3. **Tool protocol handling was too narrow.** Qwen2.5-Coder emitted tool intentions as JSON/text and Ministral emitted its model-native `[ARGS]` form, but the harness only accepted `message.tool_calls`.
4. **The repair diff scorer included generated Python cache artifacts.** Running tests could make the perfect diff condition impossible.
5. **The hidden repair check encoded a business rule that the prompt had not stated explicitly.** Hidden cases must test unseen inputs, not hidden requirements.
6. **The evidence-discipline rubric used ambiguous status semantics.** The rebuild uses `SUPPORTED / CONTRADICTED / NOT_ESTABLISHED` with explicit definitions.
7. **Vision scoring was all-or-nothing.** Gemma's `E-42` transcription error erased otherwise correct visual observations. R1.1 scores components independently.
8. **Text-only models were penalized for vision.** R1.1 determines N/A from model metadata.
9. **Coexistence was a short synthetic RAM exercise, not a meaningful engineering workload comparison.** R1.1 measures a bounded code compilation/hash workload both alone and concurrently.
10. **Model residency was unmanaged.** Large adjacent models could contaminate cold-load and memory measurements. R1.1 explicitly unloads, waits for memory recovery, then cold-loads each candidate.
11. **`RAW_RESPONSES` were not truly raw.** R1.1 stores request JSON, full NDJSON response streams, final aggregate, supervisor events, tool traces and resource time series.
12. **Downloads and long calls appeared frozen in CMD.** R1.1 streams pulls and emits periodic heartbeat/status lines.
13. **No checkpoint/resume.** A late crash could have forced a full rerun. R1.1 checkpoints every completed task and has a dedicated resume launcher.
14. **Harness provenance was incomplete.** R1.1 seals its exact source/config/launchers into every evidence run.
15. **The automatic role certifications were overconfident.** R1.1 produces finalists and scorecards; permanent Factory admission still requires evidence review.

## Design principle adopted

A timeout remains a final safety circuit breaker. It is not the first performance response. The runtime now has an expected-time envelope, live progress monitoring, resource observation, soft diagnostic triggers, cancellation of clearly pathological calls, an optimized retry profile, clean model residency, and only then a hard timeout.
