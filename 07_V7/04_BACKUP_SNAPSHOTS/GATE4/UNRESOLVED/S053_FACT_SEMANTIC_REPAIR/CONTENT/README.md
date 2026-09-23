# AI Engineering Workspace V7 — Gate 4 Fact Semantic-Repair Correction Candidate

Local-only, evidence-first engineering controller for Echo Music.

## Exact Gate 4 defect corrected

The real baseline task successfully preserved 30 fact checkpoints and 144 validated facts, then `MainActivity.kt` chunk 15 returned a schema-valid but impossible range: `start_record=1089`, `end_record=1070`.

The prior compact contract bounded both numbers independently, but did not enforce their relationship. Because the cross-field check lived later in `EvidenceCollector.validate_facts`, the provider's existing single repair retry could not see or correct the error.

This candidate makes the fact contract complete:

- `start_record <= end_record` is enforced inside provider validation;
- claims must contain non-whitespace text;
- duplicate `(start_record, end_record, claim)` facts are rejected;
- the existing single same-model repair retry receives the exact deterministic validation error;
- the original fact prompt explicitly requires ascending, in-chunk, unique ranges.

No invalid fact is auto-swapped or guessed. If the one repair response is still invalid, the task fails closed with both raw attempts preserved.

## Resume behavior

The task ID, selected-source manifest, chunk identities, checkpoint hashes, model routes, timeouts, and output limits are unchanged. The existing 30 durable checkpoints remain valid. On resume, the Workspace reuses them and restarts only the failed `MainActivity.kt` chunk 15.

## Unchanged boundaries

- No Echo Music source mutation before sealed contract plus exact owner approval.
- No model, route, timeout, context, evidence, build, APK, Git, device, installer, or rollback change.
- No source truncation and no evidence-limit increase.
- Phone remains unnecessary for Gate 4 contract generation.

## Owner action

From a fresh extraction:

```bat
RUN_OWNER_ACCEPTANCE_AND_INSTALL.cmd
```

Only after `OWNER_ACCEPTANCE: PASS`:

```bat
cd /d "C:\Users\91939\Documents\Evidence Collection on Agent\WorkspaceV7"
RUN_ECHO_BASELINE_RECONCILIATION.cmd
```

The launcher resumes the existing task. Stop at `BASELINE_RECONCILIATION: READY_FOR_OWNER_APPROVAL`; do not approve, build, commit, or connect the phone until the sealed contract is reviewed.
