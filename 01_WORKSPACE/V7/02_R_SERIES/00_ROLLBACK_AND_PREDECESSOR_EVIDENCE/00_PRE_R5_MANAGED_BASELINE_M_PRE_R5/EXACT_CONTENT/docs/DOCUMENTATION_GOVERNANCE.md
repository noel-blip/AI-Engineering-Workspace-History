# Documentation Governance

1. Never rewrite or delete historical evidence to make the story look cleaner. Append a superseding record and retain the old source.
2. Every factual statement carries one of: VERIFIED_RUNTIME, VERIFIED_SOURCE, VERIFIED_GIT, VERIFIED_REPORT, HISTORICAL_MEMORY, PROPOSED_FUTURE, UNKNOWN.
3. Runtime claims require exact logs/receipts/device identity and artifact identity.
4. Build claims require the exact command, exit code and fresh artifact proof.
5. A phase/gate may be called closed only when its exact exit condition is preserved.
6. Current-state files must be updated after each accepted contract, execution, build/device gate, closure or rollback.
7. Machine-readable maps and human ledgers must agree; release tests should require their presence.
8. Echo draft documents remain outside the Echo repository until the protected baseline is clean.
9. Documentation-only commits must not include product source changes.
10. Missing evidence remains UNKNOWN; no model may “complete” history by plausibility.
11. Source maps are regenerated from bytes/hashes, not manually maintained path lists.
12. Fresh-model handoff always states: evidence used, current gate/phase, closed milestones, open blocker, prohibited actions and one next action.

## Confidence definitions
- **VERIFIED_RUNTIME** — Direct device/runtime output or durable task receipt.
- **VERIFIED_SOURCE** — Current source bytes or deterministic source inventory.
- **VERIFIED_GIT** — Git commit, ref, status, index, or bundle evidence.
- **VERIFIED_REPORT** — Preserved engineering report with hashes/evidence references.
- **HISTORICAL_MEMORY** — Project memory not independently reconstructed from current files.
- **PROPOSED_FUTURE** — Owner vision or future design; not implemented proof.
- **UNKNOWN** — Evidence is incomplete or conflicting; no assumption is permitted.
