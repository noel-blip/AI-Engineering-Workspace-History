# Current Operational Handoff

## Authoritative status

- Workspace Gates 1–3: closed.
- Gate 4: controller-owned goal-criteria correction pending owner run.
- Gates 5–8: not started.
- Echo Phase 7: closed milestone; verified dirty/untracked bytes still require one safe baseline reconciliation commit.
- Echo Phase 8: blocked.

## Protected task

- Task: `echo-baseline-reconciliation-20260801-production-facts`
- Current durable phase: `DECIDE`
- Durable evidence: UNDERSTAND attempt 1, 49 checkpoints, 207 facts.
- Required Git HEAD: `3ff05fc21552aec3d044fc2ef84c75a1588fb70d`
- Required status SHA-256: `1f652a48b3c2bb31887c5d3af1d26a13e381df8e441ee66115f621aff334e4b9`
- Approval: none.
- Contract: none from the latest attempt.
- Completed side effects: none.
- Echo mutation by Workspace: none.

## Latest blocker

The real four-piece DECIDE request was accepted by transport and the local planner completed its response. The planner copied only one of the eleven exact owner `GOAL_ACHIEVED` criteria. Deterministic validation rejected that shortened checklist. The single repair retry then exceeded the request boundary because the full ten-item missing list was copied into the repair prompt despite already existing in the closed schema.

Exact failed retry:

- bytes: 15,550
- boundary: 14,336
- excess: 1,214
- SHA-256: `3ff87d1bb2d687f5a8100db96a10dad4f1d153088ddde1fed0065b68c345737b`

## Deterministic correction

- Treat immutable owner completion criteria as controller-owned data.
- Preserve raw planner output and record any normalization through a hash-only receipt.
- Stamp the exact ordered owner criteria before deterministic validation.
- Keep final exact-set validation against the task request.
- Never repeat schema-owned arrays in protocol-repair prompts.
- Archive the exact current failed DECIDE transaction before retry.
- Preserve the same task, 49 checkpoints, 207 facts, Git state, target bytes, backups, and evidence.
- Continue enforcing all four exact source targets and one target-local fact per target.

## Owner presentation

The primary console shows the four physical app pieces, the controller-owned finish checklist, concrete planning/assembly/inspection work, accurate safe-stop timing, and approximately 30-second generic heartbeats. Full technical evidence remains separate.

## Single next authorized action

Run `RUN_OWNER_ACCEPTANCE_INSTALL_AND_RESUME_BASELINE.cmd` from a fresh extraction of this release. It must archive only the exact failed DECIDE attempt, redraw the same four-piece task, controller-seal the complete owner finish checklist, and stop at a new owner-approval boundary. Do not approve until the contract and candidate are independently inspected.
