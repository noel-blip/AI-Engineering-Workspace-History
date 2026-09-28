# R1 → R1.3 Qualification Bug Ledger

This ledger prevents Round 1 from becoming an endless rewrite cycle. Every previously identified qualifier defect is either closed in R1.3, explicitly preserved as a model/hardware measurement, or deferred because it belongs to a later equipment round.

## R1 defects closed

| Defect | R1.3 closure |
|---|---|
| Silent multi-GB model pulls | Pull output streams live to CMD and is logged. |
| Long inference looked frozen | Heartbeats show model/task/phase, elapsed time, RAM and progress. |
| Timeout became model score 0 | Transport/resource/performance outcomes are separate from completed-answer quality. |
| Same broad profile for every task | Task-specific fast/tool/investigation/edit/review/vision/context/coexist profiles. |
| Tiny tasks could burn thousands of thinking tokens | Fast paths explicitly disable unnecessary thinking. |
| Speed optimization risked removing reasoning capability | Thinking-capable models retain bounded deep escalation on investigation/edit/review and adaptive tasks. |
| Huge default context allocation | Progressive context tiers and task-specific context budgets. |
| Tool protocol assumed one Ollama representation | Strict native, Qwen XML, Mistral `[ARGS]`, exact fenced JSON and exact bare JSON adapters. |
| `.pyc`/`__pycache__` polluted changed-file scoring | Source snapshots ignore generated Python artifacts and bytecode writing is suppressed where appropriate. |
| Hidden repair test contained hidden business semantics | Requirement now explicitly states partial-day/refund boundary semantics; hidden tests vary inputs only. |
| Fact rubric had BLOCKED/UNSUPPORTED ambiguity | Claims use SUPPORTED / CONTRADICTED / NOT_ESTABLISHED with unambiguous evidence. |
| Vision became all-or-nothing | Component scoring; unsupported modality is N/A from metadata. |
| One short synthetic coexistence sample | Repeated production-shaped workload with median/variance gates. |
| Raw response directory was not truly raw | Requests, response stream, final response, thinking/tool events and supervisor/resource evidence are retained. |
| Model residency unmanaged between candidates | Verified unload + memory stabilization before model admission. |
| Final model remained loaded | Verified final `keep_alive=0` cleanup and `/api/ps` empty seal. |

## R1.1 defects closed

| Defect | R1.3 closure |
|---|---|
| Qwen2.5 fenced JSON tool call discarded | Exact fenced-JSON adapter. |
| Tool smoke rewarded redundant obedience rather than competence | Simple competence and dependent-chain tasks split. |
| Context resource ceiling could be scored as full success | Certified tier/coverage is explicit and role-gated. |
| Repeatability looked only at quality score | Correctness + latency variance + recoveries + RAM + hard-failure state. |
| Finalist chosen before stability evidence | Rerank after repeatability and closure passes for newly surfaced finalists. |
| Cheap Scout did not enforce cheapness | Size, latency, evidence and tool gates are hard requirements. |
| Secondary candidates were not independently certified | All finalists are evaluated; primary selection does not stop secondary checks. |
| Goal logic could pass without enough production gates | Final certification requires role coverage, stability/coexistence where applicable, donor-mechanism compatibility, cleanup, provenance and no unresolved qualifier transport failure. |

## R1.2 defects closed

| Defect | R1.3 closure |
|---|---|
| Windows repeat-repair cwd reached 260 characters | Execution repo moved to short LocalAppData work root; evidence path is decoupled from cwd. |
| Prefill silence misclassified as generation stall | Separate prefill/first-event budget derived from prompt size + measured prompt speed. Post-first-event stall remains separate. |
| Initial 83% RAM state accepted as clean | 3 consecutive samples, <=75% load and >=3.5 GiB free before candidate admission. |
| Recovery used one-shot memory check | Recovery now also requires multiple stable samples before reload/retry. |
| Resource/performance inability blocked round forever as infra | Terminal `RESOURCE_CEILING` / `PERFORMANCE_BUDGET_EXCEEDED`; no fake reasoning blame. |
| Qwen9 coexistence failed from one 48.55% sample | 3 baseline + 3 concurrent samples; medians and coefficient-of-variation gate; threshold remains 0.50. |
| Qwen4 fast fact error never got capability escalation | Fact discipline is adaptive; completed weak result can get bounded thinking-capable retry. |
| False test PASS could be hidden by harness rerun | Dedicated claim/receipt task plus repair evaluator hard-fails false PASS after error/failing receipt. |
| Context stress mostly measured prefill/paging | Smaller progressive tiers; medium coverage required for investigator/general, large remains bonus/full coverage. |
| GPU use was not surfaced | Static GPU inventory plus Ollama `/api/ps` `size_vram` telemetry summarized in each streamed call. |

## Mechanisms from donor repositories

R1.3 live compatibility checks cover only mechanisms that a **brain portfolio** must support:

- SWE-agent-style bounded action interface and write confinement;
- Pi/Cline-style model-native tool protocol normalization;
- Aider-inspired progressive context discipline, not the full future repo-map subsystem;
- durable worker handoff followed by a fresh isolated verifier session;
- claim/receipt evidence discipline from Workspace/Superpowers-style practice;
- active runtime supervision/heartbeats/recovery inspired by the Clawd loop;
- fast path + bounded deep reasoning instead of one global thinking mode.

Previously runtime-proven Factory mechanisms are not needlessly rebuilt here: isolated child-process spawn, worker handoff storage, path/capability restrictions, multi-turn loops and context compaction. R1.3 checks the local-brain contracts those mechanisms require. Full orchestration belongs after equipment freeze.

## Explicitly deferred beyond Round 1

- Aider-style whole-repo map/index implementation;
- Android UI hands/eyes (`uiautomator2`, screenshots, hierarchy control);
- semantic memory/embeddings/vector store;
- browser automation;
- worktree/sandbox execution standardization;
- deterministic six-phase Production Factory controller.

Deferring these is deliberate scope control, not missing brain qualification.

## Round-1 stop rule

R1.3 is intended to end the brain-qualification loop. A candidate may finish as `FAILED_RESOURCE`, `FAILED_PERFORMANCE`, `FAILED_RELIABILITY`, `QUALIFIED_EXPERIMENTAL`, `QUALIFIED_RESOURCE_LIMITED`, `CERTIFIED_SECONDARY`, `CERTIFIED_CHEAP_WORKER`, or `CERTIFIED_PRIMARY` without forcing another rewrite.

Another qualifier revision is justified only by a **qualifier defect that materially invalidates the final role coverage/certification evidence**, not because a model simply fails a fair test on this hardware.
