# Operations

## Gate 2 owner acceptance and installation

1. Start Ollama and confirm both models are installed:
   - `qwen2.5-coder:14b`
   - `qwen3.5:9b-q4_K_M`
2. Use a **fresh extraction** of this release.
3. Run exactly:

```bat
RUN_OWNER_ACCEPTANCE_AND_INSTALL.cmd
```

The launcher runs, in order:

1. sealed release verification;
2. the complete offline reliability suite;
3. real role-specific structured protocol checks against both Ollama models;
4. transactional replacement installation with backup of the previous V7;
5. installed Echo Music read-only preflight.

It exits on the first failed gate. A failure does not authorize baseline reconciliation.

## Individual diagnostic gates

```bat
RUN_OFFLINE_ACCEPTANCE.cmd
RUN_LOCAL_MODEL_ACCEPTANCE.cmd
powershell -NoProfile -ExecutionPolicy Bypass -File installer\INSTALL_WORKSPACE_V7.ps1
RUN_ECHO_PREFLIGHT.cmd
```

Use individual gates only for diagnosis after a failed owner command. Do not substitute them for the complete owner acceptance sequence.

## Echo baseline reconciliation

Only after `OWNER_ACCEPTANCE: PASS`, run:

```bat
RUN_ECHO_BASELINE_RECONCILIATION.cmd
```

The shipped request fails closed unless the exact recorded Git HEAD, complete status SHA-256, and four source-file SHA-256 values match. It authorizes exact-byte `ADOPT` only for the three existing artwork/Dolby files and permits a real modification only for removing the temporary diagnostic from `MainActivity.kt`. The first run performs UNDERSTAND and DECIDE and stops for exact owner approval.

Do not approve from the summary alone. Inspect the sealed target list, actions, hashes, candidate diff, desktop checks, device steps, documentation targets, risks, rollback, and exact `GOAL_ACHIEVED` condition.

## Phase 8 gate

`RUN_PHASE8_CONTRACT.cmd` reads the Echo Git working tree. It exits with code 20 while any tracked or untracked path is dirty. When the verified baseline is clean, it starts the shipped Phase 8 request. Do not bypass the clean-tree guard.

## Approve and resume

```bat
python main.py show-status --config examples\config\workspace.local-ollama.json --task <task-id>
python main.py approve-task --config examples\config\workspace.local-ollama.json --task <task-id> --phrase "APPROVE ..."
python main.py resume-task --config examples\config\workspace.local-ollama.json --task <task-id> --interactive-device
```

When device evidence is required and the phone is unavailable, resume the **same durable task** after connecting and unlocking the authorized phone. Do not create a replacement task.

## Exit codes

- `0`: acceptance success or `GOAL_ACHIEVED`
- `10`: ready for owner approval
- `11`: waiting for device verification
- `20`: evidence/model/contract blocker or resumable interruption
- `30`: deterministic failure
- `40`: usage error

## Slow local-model operation

The owner acceptance command may take substantial time on CPU. It now includes a production-sized facts-route probe in addition to both configured model checks. Do not restart Ollama or interrupt while work is progressing. The Workspace uses a 30-second connection deadline, a 900-second first-byte/header deadline, a 400-second post-progress idle deadline, and a 1,200-second total deadline. A failure receipt identifies provider, model, purpose, timeout phase, elapsed duration, and partial stream evidence.

## Gate 4 retry rule

Install this candidate transactionally, then rerun `RUN_ECHO_BASELINE_RECONCILIATION.cmd`. A correct first pass stops at owner approval. Do not approve or proceed to Phase 8 until the contract is independently reviewed.
## Gate 4 exact-key owner rerun

Fresh-extract this candidate and run `RUN_OWNER_ACCEPTANCE_AND_INSTALL.cmd`. After `OWNER_ACCEPTANCE: PASS`, run `RUN_ECHO_BASELINE_RECONCILIATION.cmd`. Stop at `READY_FOR_OWNER_APPROVAL`; do not enter approval until the contract is reviewed.

## Gate 4 guarded-expansion owner rerun

Run full `RUN_OWNER_ACCEPTANCE_AND_INSTALL.cmd` because transport semantics and the owner facts probe changed. After `OWNER_ACCEPTANCE: PASS`, run `RUN_ECHO_BASELINE_RECONCILIATION.cmd`. The launcher automatically starts the fresh corrected task or resumes it from durable state. Stop at `READY_FOR_OWNER_APPROVAL`.

## Gate 4 fact-protocol owner rerun

Install this candidate transactionally, run the installed Echo read-only preflight, then rerun `RUN_ECHO_BASELINE_RECONCILIATION.cmd`. The correction changes the facts schema and facts context only; generic qwen3.5 implementation acceptance does not need repetition for this diagnostic install. Stop at `READY_FOR_OWNER_APPROVAL`; do not approve until the sealed contract is reviewed.

## Structured-thinking acceptance receipt

`RUN_LOCAL_MODEL_ACCEPTANCE.cmd` must report schema `workspace-v7-local-model-acceptance-7`, `structured_thinking: disabled`, `think: false`, `fact_output_max_items: 6`, `fact_claim_max_chars: 360`, `fact_num_predict: 1024`, and the deterministic fact semantics list (`ascending_record_range`, `non_blank_claim`, `unique_fact_identity`, `single_exact_error_protocol_repair`). If any probe times out, emits malformed JSON, returns the wrong model identity, or does not produce that receipt, installation must not begin.

## Guarded one-session correction workflow

For a correction release that must preserve an existing task, run only:

```bat
RUN_OWNER_ACCEPTANCE_INSTALL_AND_RESUME_BASELINE.cmd
```

The launcher starts reconciliation only after owner acceptance and installation succeed. A valid cross-install resume prints `RUNTIME_PRESERVATION: PASS`. For the current Gate 4 task, any new `[UNDERSTAND] model facts started:` line after installation indicates checkpoint preservation failed and the run must be stopped.


## Construction-site owner view

Run the single guarded launcher:

```bat
RUN_OWNER_ACCEPTANCE_INSTALL_AND_RESUME_BASELINE.cmd
```

The main window deliberately hides individual test names, model identities, token/event counters, raw JSON and source dumps. It presents the physical engineering job in plain language: rehearsing safety rails, waking local workers, staging a fresh toolbox, inspecting Echo Music read-only, quarantining the failed draft, reusing the completed inspection, drawing the smallest plan, assembling a safe copy, performing an independent comparison and sealing the plan.

Full technical output is retained at `acceptance-logs/construction-site-<timestamp>.log`. Truthful structured events are retained under `runtime/live/`. The display never invents percentages, never exposes hidden reasoning and cannot change the engineering verdict.

## Current Gate 4 decision-packet correction

The prior owner run safely blocked before Ollama because the exact owner success criteria appeared twice in the request, producing 14,851 bytes against the unchanged 14,336-byte safety envelope. This release keeps those criteria once in the closed schema and reproduces the exact packet at 12,981 bytes. Run only the one-session construction-site launcher above. Stop at `READY_FOR_OWNER_APPROVAL`; do not approve until the new contract and candidate are independently inspected.
