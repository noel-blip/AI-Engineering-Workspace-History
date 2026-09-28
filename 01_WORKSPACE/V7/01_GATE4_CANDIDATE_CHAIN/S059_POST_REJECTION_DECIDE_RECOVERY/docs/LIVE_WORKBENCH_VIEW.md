# Live Workbench View

The Live Workbench is an owner-facing observability layer for long Workspace operations.

## What it shows

- six-phase lifecycle transitions;
- task and attempt identity;
- evidence/checkpoint/fact counts;
- local model, route purpose, request bytes, streamed event count, response bytes, and elapsed time;
- exact target paths and controller action mode;
- candidate, review, contract, build, device, evaluation, rollback, and owner-gate milestones;
- typed blockers and durable log location.

## What it never shows

- hidden reasoning or chain-of-thought;
- raw source code unless a separate evidence artifact is intentionally opened;
- unvalidated provider prose;
- secrets or credentials;
- fabricated percentages or guessed completion times.

## Activation

`RUN_ECHO_BASELINE_RECONCILIATION.cmd` sets `WORKSPACE_LIVE_VIEW=1` and a timestamped
`WORKSPACE_LIVE_LOG` path. Console events are concise. The same structured events are appended
to JSONL in `runtime/live/`.

Progress output is non-authoritative: failure to write the optional live log does not alter the
engineering verdict. Durable state, receipts, hashes, contracts, and evidence bundles remain the
authoritative record.
