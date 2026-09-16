# Construction-Site Workbench View

The owner-facing view exists to make the engineering job watchable without requiring coding knowledge.

## Primary question answered

The main window answers: **What is physically happening to Echo Music and the Workspace right now?**

It shows concrete actions such as:

- inspecting the existing app;
- reusing completed evidence;
- locking the original repository;
- selecting the smallest repair;
- keeping verified files byte-for-byte;
- preparing one tiny edit in a safe copy;
- comparing before and after with a second inspector;
- sealing the plan;
- removing an old APK before a future build;
- compiling and packaging a fresh APK;
- installing it on the exact phone;
- checking artwork, Dolby playback, Collector Mode, Online Home, crashes, and ANRs;
- restoring settings or rolling back when a gate fails;
- packing final evidence.

## Main-screen rules

The main screen prioritizes:

- what object is being handled;
- what is being protected;
- what changed;
- what did not change;
- why the Workspace paused;
- what remains before the next safety gate.

It does not foreground:

- Python test names;
- raw counters such as `9 tests passed`;
- engine/provider identifiers;
- schemas, tokens, event counts, or byte telemetry;
- source dumps;
- stack traces;
- hidden model reasoning;
- fabricated percentages or guessed completion times.

## Two-layer evidence model

### Layer 1 — Construction-site console

Plain-language stages and periodic truthful heartbeats. No fake progress percentage is used when the remaining duration is unknown.

### Layer 2 — Technical evidence

Complete raw output remains available for exact diagnosis:

- `acceptance-logs/construction-site-<timestamp>.log`
- individual acceptance logs;
- provider requests/responses;
- task state and receipts;
- `runtime/live/*.jsonl`.

The technical layer remains authoritative. The visual layer is observational and cannot turn a failure into a pass.

## Activation

`RUN_OWNER_ACCEPTANCE_INSTALL_AND_RESUME_BASELINE.cmd` launches `workspace.construction_site`.

`RUN_ECHO_BASELINE_RECONCILIATION.cmd` sets:

- `WORKSPACE_LIVE_VIEW=1`
- `WORKSPACE_LIVE_STYLE=construction`
- a timestamped `WORKSPACE_LIVE_LOG`.

The same lower-level event system can still use its concise technical format when construction style is not enabled.

## Controller-owned finish checklist

The owner’s immutable `GOAL_ACHIEVED` criteria are not planning prose. The construction view therefore reports when the safety controller stamps the exact ordered owner checklist onto the decision after raw model output is preserved. It shows counts, not the long criteria text, and states that the planner cannot shorten or redefine completion.

A request-capacity stop must identify whether it occurred before the first model transport or while preparing the single correction retry. After a completed first response, the view must never claim that the planner received nothing.
