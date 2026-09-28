# Gate 4 Post-Rejection DECIDE Recovery and Live Workbench Correction

Date: 2026-08-02
Status: candidate pending owner Windows run

## Exact real failure

The preceding owner run passed 292/292 offline tests, both real local-model probes,
transactional installation, runtime preservation, and Echo Music read-only preflight.
It then successfully archived the exact unsafe contract
`a529ebf33e5315e882517beccc0616f6be7325401332d1fd862f379c4f70d662`
and reopened the same durable task at DECIDE.

The immediate resume failed with `BLOCKED_PROVIDER_PROTOCOL` because the active
`decision/decision.json` from the rejected transaction remained in place. `_decide`
therefore revalidated that stale decision instead of requesting a new one. Its already-known
truncated owner criterion (`blocks rather than g`) was correctly rejected by the new validator.

Echo Music was not modified. The task remained at DECIDE with UNDERSTAND complete,
49 checkpoints, 207 facts, no contract, no approval, and no side effects.

## Correction

Contract rejection now invalidates the complete DECIDE transaction. It archives and removes:

- `contract/`
- `candidate/`
- `decision/`
- `provider_calls/decision/`
- `provider_calls/implementation/`
- `provider_calls/review/`
- `failure.json`

UNDERSTAND evidence, selected-source snapshots, 49 fact checkpoints, 207 facts, task identity,
Git baseline, and runtime history remain intact.

A second exact recovery path handles the already-rejected real owner state. It requires:

- the same task ID and project ID;
- current phase DECIDE with UNDERSTAND complete and DECIDE incomplete;
- no approval and no durable side effects;
- the exact `contract_rejection_current.json` hash identity;
- a complete immutable rejection archive and receipt;
- the archived sealed contract with the exact rejected SHA-256;
- unchanged project root, Git HEAD, status hash, index hash, and target bytes.

It quarantines any stale post-rejection DECIDE/provider/failure artifacts into
`post_rejection_recoveries/`, resets only DECIDE state, and permits a genuinely new decision
provider call. It is idempotent when the rejection boundary is already clean.

## Live Workbench

The baseline launcher now enables an owner-facing live workbench. It shows only truthful,
validated operational events:

- current lifecycle phase and attempt;
- preserved checkpoint/fact counts;
- bounded decision evidence count;
- model name and purpose;
- request size and protocol-repair attempt;
- live streamed event count, response bytes, and elapsed time;
- exact target path, ADOPT/MODIFY mode, and checkpoint state;
- candidate materialization, independent review, contract sealing, and owner gate;
- typed safe blockers.

It never displays hidden model reasoning, chain-of-thought, unvalidated prose, or source-code
contents. Events are also written as JSONL under `runtime/live/` and progress logging can never
change the engineering verdict.

## Required owner result

The owner run must:

1. pass all offline and real-model acceptance gates;
2. preserve the runtime tree;
3. recognize the prior exact rejection;
4. quarantine the stale DECIDE transaction;
5. preserve 49 checkpoints and 207 facts;
6. make a new decision provider call;
7. generate the safe line-462-only candidate;
8. independently review it;
9. seal a new complete contract;
10. stop at `BASELINE_RECONCILIATION: READY_FOR_OWNER_APPROVAL`.

No approval is authorized until the new contract is independently collected and reviewed.
