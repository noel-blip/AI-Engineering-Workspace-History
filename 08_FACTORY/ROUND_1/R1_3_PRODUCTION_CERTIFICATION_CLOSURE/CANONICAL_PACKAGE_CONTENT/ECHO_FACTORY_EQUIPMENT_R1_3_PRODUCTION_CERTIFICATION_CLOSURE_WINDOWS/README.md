# Echo Factory Equipment Qualification — R1.3 Production Certification Closure

R1.3 is a **targeted closure campaign** for Round 1 local-brain certification. It is not a new Factory controller, and it does not modify Echo Music or frozen WorkspaceV7.

It embeds the exact sealed R1.2 result from run `20260920_151729`. On startup it verifies the baseline ZIP SHA-256, ZIP CRC, internal qualification manifest, and current model name/digest before reusing any result. Only evidence explicitly audited as valid is imported. Invalidated or missing evidence is rerun under the corrected R1.3 machinery.

## Start

Double-click:

`RUN_R1_3.cmd`

If Windows, Python, Ollama, the package, or offline acceptance tests fail, the real model campaign does not start.

If anything interrupts the campaign, run:

`RESUME_R1_3.cmd`

Do **not** start another fresh campaign. R1.3 checkpoints completed tasks, repeatability samples and coexistence evidence.

## What this closes

- Windows `MAX_PATH` contamination: model tool execution uses a short `%LOCALAPPDATA%\EchoFactory\R13\work\...` working root while evidence remains fully preserved.
- Prefill is no longer confused with generation stall. First-event budgets are based on prompt size plus measured prompt-evaluation speed; post-first-event stall detection is separate.
- Candidate/model transitions require a genuinely stable memory baseline, not one lucky sample.
- Recovery also requires stable RAM before a retry.
- Resource/performance ceilings are terminal hardware/runtime outcomes, **not fake model-quality zeros** and not endless infrastructure blockers.
- Small tasks start fast, but thinking-capable models keep bounded deep-reasoning paths for investigation, implementation and review. Capability is not amputated merely to improve speed.
- Qwen, Mistral/Ministral, exact fenced-JSON and Ollama-native tool calls are normalized through strict adapters; unknown/fuzzy commands are never executed.
- The Qwen2.5 fenced-JSON behavior observed in earlier rounds is covered.
- Fact discipline uses unambiguous claims.
- Tool competence and dependent tool chaining are measured separately.
- Generated Python artifacts cannot pollute source blast-radius scoring.
- Repair requirements are explicit; hidden tests hide inputs, not business requirements.
- A model that claims tests passed after a failing/error test receipt receives a hard evidence-discipline failure.
- Vision capability is scored by components; non-vision models are N/A rather than fake failures.
- Context qualification is progressive (`small → medium → large`), prefill-aware and role-gated. A resource ceiling does not become a fake 100.
- Cheap Scout certification has real size, latency and tool-quality requirements.
- Repeatability uses fresh operational samples, latency variance, recovery count and memory pressure; repair requires two fresh warm repeats.
- Finalists are reranked after repeatability and both primary and secondary candidates are independently certified.
- Coexistence uses 3 baseline + 3 concurrent engineering-workload samples and median/variance gates rather than one noisy threshold crossing.
- Every selected brain is checked against the Round-1 donor-mechanism contracts: bounded tools, model-native protocol normalization, progressive context, durable fresh handoff, fresh independent verifier, claim/receipt consistency, adaptive reasoning and active runtime supervision.
- The Pi/Cline process-spawn machinery and Clawd context-compaction mechanisms already have prior Factory runtime evidence. R1.3 validates the **local-brain contracts they depend on** rather than rebuilding the future Factory controller inside Round 1.
- Final cleanup sends `keep_alive=0` to every locally resident Ollama model, verifies `/api/ps` is empty, waits for memory recovery, and records the receipt. Model files remain installed on disk.

## Production principle

R1.3 optimizes **maximum correct engineering output per unit time**, not raw speed. A slow model is not called intellectually wrong merely because the laptop cannot run it efficiently. Completed wrong answers, resource ceilings, performance ceilings, transport failures and evidence-discipline violations are separate dimensions.

Timeouts remain final safety circuit breakers. Before reaching them, the supervisor distinguishes prefill, active generation, post-event stall, memory pressure and recoverable runtime state.

## Donor/repository scope

Round 1 proves brain-side contracts relevant to the equipment portfolio. It deliberately does **not** expand into repo maps, Android UI automation, semantic memory, browser control, worktree orchestration or the full deterministic Factory controller. Those belong to later equipment rounds after the brains are frozen.

See `docs/DONOR_SCOPE_AND_COMPATIBILITY.json` and `docs/R1_3_BUG_LEDGER.md`.

## Output

On completion, the package creates an easy-to-find copy beside the launcher:

`LATEST_R1_3_RESULT.zip`

Upload that exact ZIP. A completed run may still legitimately say:

`ROUND 1 PRODUCTION GRADE: NOT YET PASSED`

Round 1 is passed only if the real Windows + Ollama evidence closes every production gate. Offline acceptance of this package does not pre-certify the models.
