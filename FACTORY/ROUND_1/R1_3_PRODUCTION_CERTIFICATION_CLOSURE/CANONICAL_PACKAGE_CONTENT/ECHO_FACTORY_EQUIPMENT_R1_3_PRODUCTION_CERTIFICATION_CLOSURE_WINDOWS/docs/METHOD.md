# R1.3 Method

## Objective

Freeze a production-usable local brain portfolio for the Echo Factory without confusing model quality, hardware fit, runtime efficiency or qualifier defects.

## Evidence authority

1. sealed raw request / streamed response / tool receipts / resource telemetry;
2. deterministic task evaluation;
3. repeated operational measurements;
4. role scorecards and certification;
5. final report.

Later summaries never outrank raw evidence.

## Capability-preserving speed strategy

- Simple deterministic work starts with small context/output and thinking disabled.
- Tool work gets only the tools/evidence needed.
- Hard investigation/edit/review paths preserve bounded deep-thinking escalation on models that support it.
- A completed weak answer may escalate; transport/resource failure is diagnosed as runtime/hardware, not solved by pretending the model is unintelligent.
- Timeouts remain hard safety breakers, not the first response to slowness.

## Local-model protocol compatibility

The agent loop normalizes Ollama-native calls and the exact dialects observed in the candidate templates: Qwen `<tool_call>`, Mistral `[TOOL_CALLS]name[ARGS]`, exact fenced JSON and exact bare JSON. Unknown tools, fuzzy prose JSON and malformed arguments are rejected.

Normalized assistant/tool history is sent back through Ollama so each installed model template renders its own native dialogue/tool syntax.

## Context

Context certification grows from small to medium to large. Prefill is supervised separately from generation. Medium context coverage is required for Investigator and General Fallback. Large coverage records extra capability but is not used to turn a 16-GB laptop into an artificial stress contest.

## Repeatability and coexistence

Role finalists are reranked after operational repeatability. Implementation/fallback repair requires two fresh warm repetitions. Coexistence uses three baseline and three concurrent engineering-workload samples; median throughput, median model latency, variance and memory must pass unchanged production gates.

## Donor mechanism compatibility

Round 1 tests the bounded tool, protocol, handoff, verifier, context, receipt and adaptive-reasoning contracts required by the mechanisms already harvested from Pi, Cline, Clawd, Aider, SWE-agent, Superpowers, Claude/Qwen-Code and the protected Workspace method. It does not build the later Factory controller.

## Cleanup

At candidate boundaries and final completion/failure, Ollama residency is explicitly unloaded and verified. The final result must prove `/api/ps` contains no locally resident model.
