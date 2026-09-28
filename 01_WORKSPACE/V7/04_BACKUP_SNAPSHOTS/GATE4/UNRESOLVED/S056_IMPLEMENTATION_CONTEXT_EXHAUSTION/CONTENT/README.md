# AI Engineering Workspace V7 — Gate 4 Implementation Context Exhaustion Correction Candidate

Local-only, evidence-first engineering controller for Echo Music.

## Exact evidence now resolved

The preserved real implementation call returned valid JSON prefixes twice, but Ollama terminated both with `done_reason=length`. Attempt 1 used 8,067 prompt tokens plus 125 output tokens; attempt 2 used 8,127 plus 65. Both totals exactly equal the configured 8,192-token context. The retry therefore reduced—not increased—the capacity available to close the JSON object.

## Smallest safe correction

- Owner-authorized ADOPT targets are controller-materialized without model generation.
- The only MODIFY target receives bounded numbered source excerpts rather than the complete 71,004-byte file.
- Existing-file implementation is line-edit only; the controller seals exact region hashes from owner bytes.
- The schema remains closed and is supplied once through Ollama `format`.
- Implementation requests are bounded to 24 KiB with 8,192 context tokens and 768 output tokens.
- A terminal `length` response is preserved and fails without a futile identical retry.
- Missing-file CREATE behavior remains supported.

The preserved real MainActivity payload is 8,938 bytes and contains the exact temporary diagnostic at line 462. The existing 49 checkpoints, 207 facts, task identity, Git baseline, and runtime tree remain protected.

## Owner action

From a fresh extraction, double-click only:

```bat
RUN_OWNER_ACCEPTANCE_INSTALL_AND_RESUME_BASELINE.cmd
```

The launcher must pass all 276 tests and real local-model acceptance before installation. Gate 4 closes only at:

```text
BASELINE_RECONCILIATION: READY_FOR_OWNER_APPROVAL
```

