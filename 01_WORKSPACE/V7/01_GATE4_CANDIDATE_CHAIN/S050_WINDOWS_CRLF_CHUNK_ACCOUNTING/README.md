# AI Engineering Workspace V7 — Gate 4 Production Fact-Workload Correction Candidate

Evidence-first, local-only engineering controller for Echo Music and other Git-backed Android projects.

## Certification position

Gate 3 remains owner-accepted and closed. The prior Gate 4 fact-schema candidate passed 225/225 owner-Windows tests, both real Ollama probes, transactional installation, installed-tree verification, and the Echo Music read-only preflight. The real baseline task then failed twice on the first production facts request: no HTTP response headers or body bytes arrived before the 400-second deadline.

The preserved runtime evidence proves this was not a cold-model guess: `qwen2.5-coder:14b` was loaded at 8,192 context on 100% CPU, while the exact 38,126-byte request waited 400.031 seconds with zero response bytes. An earlier 2,050-token truncated request returned only after 386.550 seconds. The generic tiny owner probe therefore did not represent the real facts workload.

This candidate consolidates the correction:

- separate 900-second first-byte and 400-second stream-idle deadlines under the existing 1,200-second wall deadline;
- 4 KiB complete-source fact chunks instead of one oversized 416-record request;
- at most two optional model-selected keys for guarded tasks;
- no automatic symbol-graph expansion for guarded/ADOPT tasks;
- Android Activity and Gradle-wrapper role classification that avoids unrelated role fillers;
- a real production-sized facts-route probe before installation;
- automatic baseline run/resume and a fresh task ID;
- closed exact selection and fact schemas from the previous corrections remain intact.

No Echo Music file or device state was accessed or modified during construction.

## Architecture

All model work goes directly to local Ollama at `127.0.0.1:11434`.

- `qwen2.5-coder:14b` — evidence selection, fact extraction, decision, independent review.
- `qwen3.5:9b-q4_K_M` — candidate implementation.

Lifecycle:

```text
UNDERSTAND → DECIDE → owner approval → EXECUTE → BUILD & VERIFY → EVALUATE → LEARN
```

## Owner acceptance and Gate 4 rerun

Close terminals, editors, and File Explorer windows inside the installed `WorkspaceV7` directory. From a fresh extraction, run:

```bat
RUN_OWNER_ACCEPTANCE_AND_INSTALL.cmd
```

The owner acceptance now includes a production-sized facts-route probe. Only after `OWNER_ACCEPTANCE: PASS`, run:

```bat
cd /d "C:\Users\91939\Documents\Evidence Collection on Agent\WorkspaceV7"
RUN_ECHO_BASELINE_RECONCILIATION.cmd
```

The launcher starts the fresh corrected task or resumes it automatically. Stop at `BASELINE_RECONCILIATION: READY_FOR_OWNER_APPROVAL`. Do not approve, build, install an APK, connect the phone, or start Phase 8 until the sealed contract is reviewed.

## Non-negotiable boundaries

- No Echo mutation before a sealed contract and exact owner approval.
- No evidence-limit increase, source truncation, cloud provider, API key, or router service.
- First-byte and stream-idle deadlines remain distinct and evidence-recorded.
- No runtime claim without preserved evidence.

Construction certification: `python -m compileall -q workspace tests` passed, and all 231 discovered tests passed in isolated module processes. Owner Windows acceptance and the corrected real baseline run remain pending.
