# Gate 4 Decision-Packet Compaction and Construction-Site View

Date: 2026-08-02  
Status: construction candidate; owner Windows acceptance and same-task runtime resume required.  
Echo Music mutation during construction: none.

## Exact real failure

The post-rejection recovery worked correctly:

- 298/298 Windows tests passed.
- Both real local Ollama models passed.
- Transactional installation passed.
- Runtime preservation passed.
- Echo read-only preflight passed.
- The failed DECIDE transaction was quarantined.
- The same durable task resumed at DECIDE.
- UNDERSTAND remained attempt 1 with 49 checkpoints and 207 facts.

The fresh DECIDE request then stopped before transport:

- request bytes: `14,851`
- configured boundary: `14,336`
- excess: `515`
- request SHA-256: `6f770b96fd2801d795dcb770ab9f875b30f9ab1ce5f0b1d5d01e386b41759cf6`
- failure: `request_too_large`
- Echo mutation: none

## Proven cause

The exact owner success criteria were serialized twice in one decision transaction:

1. once in the user payload under `success`;
2. once in the closed Ollama response schema as the exact enum for `goal_achieved_condition`.

The schema copy is the authoritative safety boundary because it restricts output to the exact owner strings. The second user-payload copy added 2,031 serialized characters and pushed the otherwise bounded request over the 14-KiB transport boundary.

This was not a model-capacity failure, evidence explosion, or reason to increase the boundary. The request was blocked before reaching Ollama.

## Smallest correction

`decision_prompt_payload` no longer duplicates the full success strings. It now sends only:

- `owner_success_criteria_in_schema: true`
- `owner_success_criteria_count: 11`
- a rule requiring every exact schema criterion once without paraphrase.

The complete owner criteria remain present once in the closed response schema and remain independently checked by `_validate_decision`.

Exact replay after correction:

- corrected request bytes: `12,981`
- unchanged boundary: `14,336`
- remaining margin: `1,355`
- corrected request SHA-256: `0cba423ce958ba074038d56fdf78403ffc1623b89eb57aef27f8738bea2c9287`

The boundary was not widened.

## Construction-Site owner view

The earlier Live Workbench still foregrounded test module names, engine names, event counts, bytes, and model telemetry. That is useful evidence but not a watchable explanation of the work.

The new owner launcher enters one plain-language construction-site session. The main window shows:

1. checking the toolbox and rehearsing safety failures;
2. waking the local planner and repair worker;
3. testing a fresh Workspace copy in a staging area;
4. inspecting Echo Music without touching it;
5. quarantining only the failed planning draft;
6. drawing the real repair plan, assembling a safe copy, second inspection, and contract sealing.

Concrete messages describe what is being protected, moved, copied, rejected, assembled, inspected, or sealed. Raw test names, JSON, model names, token/event counts, stack traces, and source code are not the primary display.

All technical output is still preserved in:

- `acceptance-logs/construction-site-<timestamp>.log`
- `runtime/live/baseline-live-<timestamp>.jsonl`
- the ordinary acceptance/provider/task evidence folders.

The visual layer cannot alter a verdict. If display or optional live logging fails, deterministic state and receipts remain authoritative.

## Same-task recovery

The owner launcher uses the existing exact rejected-contract receipt to quarantine the latest `request_too_large` DECIDE transaction. It preserves:

- task ID `echo-baseline-reconciliation-20260801-production-facts`;
- 49 UNDERSTAND checkpoints;
- 207 validated facts;
- current Echo Git identity;
- all four guarded file hashes;
- rejection archives and prior recovery evidence.

It then resumes directly at DECIDE. It does not create a replacement task or rerun UNDERSTAND.

## Required owner result

The candidate is successful only when the owner run proves:

- complete Windows acceptance passes;
- both real local-model probes pass;
- installation and runtime preservation pass;
- read-only Echo preflight passes;
- the capacity-failure DECIDE artifacts are quarantined;
- the exact corrected request remains within 14,336 bytes;
- the same task produces a fresh safe candidate and contract;
- the run stops at `BASELINE_RECONCILIATION: READY_FOR_OWNER_APPROVAL`;
- Echo Music remains untouched before approval.

The new contract still requires independent review before any approval phrase is entered.

## Construction verification

- Python compilation: PASS.
- Isolated offline modules: 20/20 PASS.
- Total tests: 304/304 PASS.
- Exact failure replay: PASS.
- Plain-language construction-site output tests: PASS.
- Full technical raw-log preservation tests: PASS.
- Owner Windows acceptance and real same-task resume remain required.
