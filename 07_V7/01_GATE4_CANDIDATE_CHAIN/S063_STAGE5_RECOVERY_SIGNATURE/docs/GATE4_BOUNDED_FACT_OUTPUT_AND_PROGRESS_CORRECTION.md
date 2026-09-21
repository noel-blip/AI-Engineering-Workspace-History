# Gate 4 bounded fact output and visible progress correction

## Evidence

The preserved real owner run completed 12 fact checkpoints and 89 validated facts, then failed on `INVESTIGATION_LOG.md` records 1-64. The request was 9,581 bytes with `think: false`. The model streamed 1,005 NDJSON events and 3,860 content characters, produced more than twenty granular and repeated facts, stopped mid-claim without `done=true`, and the transport later failed closed.

## Root cause

The fact response contract bounded source bytes and source records but did not bound the number of returned facts or claim length. The prompt also did not require merging or deduplication. A dense or repeated documentation chunk could therefore trigger an impractically long local-CPU response despite a small input.

## Correction

- Maximum six fact objects per source chunk.
- Maximum 360 characters per claim.
- Facts must be goal-relevant, merged across adjacent supporting records, and omit repeated summaries.
- Ollama facts calls use `num_predict: 1024` while preserving `num_ctx: 8192`, `think: false`, existing timeouts, evidence bytes, and record ranges.
- The orchestrator prints and flushes a visible message when a fact request starts, when a checkpoint is reused, and when a checkpoint is saved.
- Existing durable checkpoints remain valid because source chunks, chunk hashes, selected evidence, task identity, and owner repository guards are unchanged.

## Scope

Only the generic fact-output contract, facts generation options, progress reporting, tests, and documentation changed. No Echo Music source, routing, model identity, evidence selection, build, APK, ADB, Git closure, approval, rollback, or phase behavior was broadened.
