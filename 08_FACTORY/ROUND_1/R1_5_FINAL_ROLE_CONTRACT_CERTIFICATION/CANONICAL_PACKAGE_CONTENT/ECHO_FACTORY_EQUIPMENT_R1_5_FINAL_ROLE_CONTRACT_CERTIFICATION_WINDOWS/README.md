# Echo Factory — Round 1.5 Final Role Contract Certification

R1.5 is the final Round-1 role closure. It does **not** benchmark generic intelligence and it does **not** hunt for models.

It imports the sealed R1.4 result and runs only the two project-specific role contracts that still lacked fair evidence:

1. **Qwen3.5 4B — Scout**
   - three distinct read-only engineering triage tasks;
   - constrained list/search/read tools only;
   - exact durable handoff output;
   - fast profile first, deep reasoning only after a completed inadequate fast result;
   - latency/RAM are part of the role contract.

2. **Qwen3.5 9B — Implementer**
   - three distinct bounded repairs;
   - receives a pre-scoped Investigator handoff instead of rediscovering the repo;
   - fast patch decision first;
   - deep reasoning only when the fast patch completed but was inadequate;
   - one bounded write scope;
   - controller-run visible + hidden verification.

Already-valid R1.4 evidence is reused for Qwen9 Investigator/Reviewer/Vision, Gemma secondary Reviewer, Qwen2.5 resource-limited specialist status, donor-mechanism compatibility, and other proven mechanisms.

The valid R1.4 fixed-window CPU coexistence measurement is converted into a **host scheduler policy**. Heavy local-model inference and CPU-heavy build/test work are serialized when the measured laptop contention requires it; this is not treated as model stupidity.

## Run

Double-click `RUN_R1_5.cmd`.

If interrupted, use `RESUME_R1_5.cmd`. Do not restart cleanly.

At completion upload `LATEST_R1_5_RESULT.zip`.

## Protected foundation

- Echo Music untouched.
- WorkspaceV7/R8 untouched.
- No model downloads or deletions.
- Existing valid evidence reused only after ZIP CRC, run-manifest and model digest checks.
- All active Ollama models are unloaded and `/api/ps` verified empty on completion/handled failure.

## Stop rule

After fair R1.5 role-contract evidence, Round 1 ends. A genuine model/hardware limitation is accepted. Another Round-1 qualifier is justified only by a material defect that invalidates R1.5 evidence.
