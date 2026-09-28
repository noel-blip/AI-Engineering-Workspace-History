# Echo Factory — Round 1.4 Final Role Certification Closure

This is the **final surgical Round-1 qualifier update**. It does not rerun the broad R1/R1.1/R1.2/R1.3 campaign and it does not hunt for new models.

It imports the sealed R1.3 result and reruns only evidence that the R1.3 audit proved invalid:

1. **Qwen3.5 4B Scout evidence discipline** — fast path remains cheap, but the deep path now has a real thinking/output budget.
2. **Qwen3.5 9B Implementer repeatability** — role-shaped execution uses the already-proven Investigator handoff, reserves deep reasoning for the patch decision, then performs bounded write + receipt-based verification.
3. **Qwen3.5 9B / Qwen3.5 4B coexistence** — identical fixed workload windows with continuous inference pressure. Fast inference can no longer shorten the measurement window.

All valid R1.3 evidence is reused only after archive CRC, run-manifest hashes, model name and model digest checks. Donor-mechanism compatibility from R1.3 is reused byte-for-byte because it already passed runtime verification.

## Run

Double-click `RUN_R1_4.cmd`.

If interrupted, run `RESUME_R1_4.cmd`. Do not start another clean run.

At completion upload `LATEST_R1_4_RESULT.zip`.

## Round-1 stop rule

R1.4 is the final qualifier revision. If a role fairly fails after these corrected measurements, accept the model/hardware limitation or change the equipment roster. Do **not** rewrite the benchmark to force a pass. Another qualifier revision is justified only if evidence review finds a material qualifier defect that invalidates the result.

## Protected foundation

- Echo Music is untouched.
- WorkspaceV7/R8 is untouched.
- No incumbent or candidate model is deleted.
- R1.4 performs no automatic model pulls.
- All active Ollama models are unloaded and `/api/ps` verified empty on normal completion and handled failure.
