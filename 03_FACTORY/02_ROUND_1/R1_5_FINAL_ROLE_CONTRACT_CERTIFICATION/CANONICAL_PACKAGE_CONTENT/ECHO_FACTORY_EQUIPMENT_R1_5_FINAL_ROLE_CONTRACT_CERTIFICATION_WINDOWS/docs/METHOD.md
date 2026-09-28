# R1.5 method

R1.5 is role certification, not a generic LLM benchmark.

Evidence hierarchy:
1. raw local Ollama request/stream;
2. exact tool trace and deterministic verification receipt;
3. role-contract result;
4. imported sealed prior evidence;
5. final certification/report.

Scout contract:
- Qwen3.5 4B;
- read-only constrained tools;
- three distinct project-shaped triage/handoff tasks;
- fast path first, deep reasoning only after a completed inadequate fast result;
- latency/RAM are role gates.

Implementer contract:
- Qwen3.5 9B;
- receives authoritative pre-scoped handoff;
- no repository rediscovery;
- fast bounded patch attempt first;
- deep decision only if the fast attempt completed but was inadequate;
- exactly one allowed write;
- controller executes visible + hidden verification.

R1.4 fixed-window coexistence remains valid hardware evidence. If it shows CPU contention, the Factory records SERIALIZE_CPU_HEAVY_MODEL_INFERENCE_AND_BUILD_TEST. That scheduling constraint does not imply the model is unfit for its role.

Already-proven Investigator/Reviewer/Vision and donor-mechanism evidence is imported only after archive and model identity verification.
