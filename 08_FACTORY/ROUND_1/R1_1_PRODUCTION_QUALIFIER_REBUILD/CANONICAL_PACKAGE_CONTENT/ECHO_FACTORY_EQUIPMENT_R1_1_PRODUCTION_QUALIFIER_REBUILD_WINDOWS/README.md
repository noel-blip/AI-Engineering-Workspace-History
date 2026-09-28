# Echo Factory Equipment Qualification — R1.1 Production Qualifier Rebuild

This package replaces the first Round-1 qualifier after the ~7-hour baseline exposed multiple evaluator, protocol, observability and performance-control defects.

## Run in the morning

Double-click:

`RUN_R1_1.cmd`

That is the only normal start action.

The launcher:

1. verifies Python and Ollama;
2. runs the full offline acceptance suite;
3. starts the local-only qualification campaign;
4. keeps the CMD window open at the end;
5. writes the final evidence bundle to both `runs\<timestamp>.zip` and the easy-to-find alias `LATEST_R1_1_RESULT.zip`.

If Windows, CMD, Python or the machine interrupts the run, do **not** start from zero. Double-click:

`RESUME_R1_1.cmd`

Completed tasks are checkpointed and skipped. If only final ZIP packaging failed, resume retries packaging only and does not reload or retest any model.

## Models

The normal roster remains:

- installed Qwen3.5 9B incumbent (custom tag is discovered by prefix);
- Qwen2.5-Coder 14B incumbent;
- Qwen3.5 4B;
- Gemma4 12B;
- Ministral-3 14B.

Missing non-incumbent candidates can be pulled with live visible progress if at least 28 GiB free disk remains. Existing models are never deleted.

## What changed from R1

R1.1 is not a shorter timeout patch. It is a rebuilt execution/evaluation path:

- thinking explicitly disabled for trivial work;
- task-specific context and output budgets;
- streaming inference evidence;
- live CMD heartbeats;
- active slowdown diagnosis/recovery before hard timeout;
- model load/unload and memory recovery control;
- Qwen/Mistral tool-protocol adapters;
- fair repair/evidence/vision evaluators;
- progressive context ceilings;
- repeatability and coexistence stages;
- raw evidence + source provenance;
- checkpoint/resume.

See `docs\R1_BASELINE_AUDIT.md` for the evidence-backed reason for every major change.

## What to send back

After completion upload:

`LATEST_R1_1_RESULT.zip`

Do not manually summarize the scores. Final Round-1 brain certification is based on the raw evidence.

The package includes `OFFLINE_ACCEPTANCE_RECEIPT.json`; this proves the rebuild passed its offline harness tests, not the still-pending real Windows/model campaign.
