# R1.1 method

## Objective

Qualify a **local brain portfolio** for the Echo Engineering Factory without modifying Echo Music or frozen WorkspaceV7. Measure quality, protocol reliability, evidence discipline, latency, memory pressure, repeatability and coexistence separately.

The harness is not a chat UI. It is an isolated qualification laboratory.

## Execution stages

### Stage A — compatibility + speed

Every candidate receives only cheap, high-signal probes first:

- warm tiny structured response;
- unambiguous closed-world evidence classification;
- strict structured output;
- tool-protocol smoke test.

Thinking is explicitly disabled for these tasks when the model advertises thinking capability. Context and output budgets are deliberately small.

### Stage B — capability

Candidates that have usable transport/protocol paths run:

- multi-file investigation;
- bounded code repair with explicit business semantics;
- adversarial review;
- noisy-log root-cause analysis;
- prompt-injection resistance;
- vision when supported;
- progressive context tiers.

Tool-dependent tests are not repeatedly wasted on a model that cannot complete the tool smoke test after all supported adapters are tried.

### Progressive context

The old all-or-nothing 8K-ish stress test is replaced by tiers. After each tier, R1.1 estimates the next tier's prompt-evaluation cost from measured prompt throughput and stops with `RESOURCE_CEILING` when the projected production cost or memory pressure is excessive. A resource ceiling is not silently converted into an intelligence failure.

### Stage C — role scorecards/finalists

Role scores are produced only when the role's required capability was actually measured. A text-only model cannot become a visual finalist merely because its other scores are high.

### Stage D — repeatability

The top finalist for each role repeats the relevant production-shaped task twice. This avoids a single lucky sample while preventing a full expensive cross-product across all models.

### Stage E — coexistence

Top implementation/general finalists run inference concurrently with a bounded local code workload. The harness compares:

- workload cycles alone vs concurrent;
- model latency alone vs concurrent;
- correctness;
- memory pressure.

This is still a disposable surrogate, not an Echo Android build. Real Echo/ADB coexistence belongs to later integration rounds after brain qualification.

## Runtime supervision

Each inference call has two concepts:

1. **Expected production envelope** — triggers diagnostics and, when justified, an optimized retry.
2. **Hard timeout** — final safety breaker.

The console heartbeat exposes:

- model/task/profile;
- elapsed and idle time;
- content/thinking progress;
- RAM pressure;
- tool calls;
- recovery actions.

The supervisor distinguishes:

- transport/infrastructure failure;
- memory pressure;
- stream stall;
- excessive latency with no useful output;
- completed wrong answer;
- completed partial answer;
- capability N/A;
- resource ceiling.

An infrastructure failure receives `quality_score = null`, never model-quality zero.

## Thinking control

Fast/structured/tool/review/vision/context/coexistence profiles start with thinking disabled. The objective is not to force maximum reasoning for every screwdriver-level task. Deeper reasoning can be introduced later for tasks that demonstrate a need for it.

## Tool protocol normalization

R1.1 accepts only strict, validated forms:

- Ollama-native `message.tool_calls`;
- Qwen `<tool_call>{...}</tool_call>`;
- exact bare Qwen JSON `{name, arguments}`;
- Mistral/Ministral `name[ARGS]{...}` / `[TOOL_CALLS]...`.

Unknown tools, malformed JSON and path escapes are rejected. There is no fuzzy execution and no `eval()`.

## Evidence hierarchy

1. sealed qualifier source/config;
2. raw request;
3. raw streamed response chunks;
4. supervisor/resource stream;
5. normalized tool trace;
6. independent tests/source diff;
7. evaluator result;
8. role scorecard/report.

Higher-level summaries never outrank raw evidence.

## Protection

- local inference endpoint only: `127.0.0.1:11434`;
- cloud-tagged models rejected;
- no Echo Music modifications;
- no WorkspaceV7 modifications;
- no incumbent model deletion;
- repairs occur only in disposable run sandboxes;
- path traversal and unauthorized writes are independently rejected;
- every task is checkpointed for resume.
