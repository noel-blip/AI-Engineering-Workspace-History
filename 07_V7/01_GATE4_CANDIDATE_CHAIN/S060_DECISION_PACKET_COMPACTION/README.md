# AI Engineering Workspace V7 — Gate 4 Decision-Packet Compaction + Construction-Site View

Local-only, evidence-first engineering controller for Echo Music.

Release ID: `AI-ENGINEERING-WORKSPACE-V7-GATE4-DECISION-PACKET-COMPACTION-AND-CONSTRUCTION-SITE-VIEW-CANDIDATE-20260802`

## Latest exact owner result

The previous owner run proved that post-rejection recovery worked and preserved the same durable task:

- 304/304 Windows tests passed;
- both real local Ollama probes passed;
- transactional installation and runtime preservation passed;
- Echo read-only preflight passed;
- the stale rejected DECIDE transaction was quarantined;
- UNDERSTAND remained attempt 1 with 49 checkpoints and 207 facts;
- Echo Music remained untouched.

Fresh DECIDE then stopped before transport because the exact 11 owner success criteria were serialized twice—once in the user payload and once in the closed response schema. The request was 14,851 bytes against the 14,336-byte boundary.

## Current correction

The complete owner success criteria remain exactly once in the closed response schema. The user payload now carries only their count and a rule to copy every exact schema criterion once. Exact replay:

- failed request: 14,851 bytes / SHA-256 `6f770b96fd2801d795dcb770ab9f875b30f9ab1ce5f0b1d5d01e386b41759cf6`;
- corrected request: 12,981 bytes / SHA-256 `0cba423ce958ba074038d56fdf78403ffc1623b89eb57aef27f8738bea2c9287`;
- unchanged boundary: 14,336 bytes;
- remaining margin: 1,355 bytes.

The boundary was not widened.

## Construction-site owner view

The main CMD window no longer foregrounds raw test names, model engines, schemas, event counts, stack traces, or JSON. It shows the physical work in plain language:

1. checking the toolbox and rehearsing failures;
2. waking the local planner and repair worker;
3. staging and installing a fresh Workspace while preserving the job notebook;
4. inspecting Echo Music without touching it;
5. quarantining only failed planning artifacts;
6. choosing the repair, assembling a safe copy, performing second inspection, and sealing the plan.

Complete technical output is still saved under `acceptance-logs/` and `runtime/live/` for exact diagnosis.

## Owner action

From a fresh extraction, double-click only:

```bat
RUN_OWNER_ACCEPTANCE_INSTALL_AND_RESUME_BASELINE.cmd
```

The launcher must pass the complete Windows safety suite and both real local workers before transactional installation. It then preserves the same task, archives the current `request_too_large` DECIDE failure, resumes directly at DECIDE, and must stop at:

```text
BASELINE_RECONCILIATION: READY_FOR_OWNER_APPROVAL
```

Do not enter an approval phrase. The newly sealed candidate and contract still require independent review proving that MainActivity line 462 alone is removed, line 463 remains, all owner criteria are complete, and grouped device obligations are executable.

## Documentation

Detailed Workspace Gate 1–8 and Echo Music Phase 1–10 continuity documentation remains included. The complete Echo documentation draft stays inside Workspace until the baseline is clean; it must later enter Echo through a separate documentation-only task.
