# Gate 4 Semantically Invalid Contract Rejection Correction

Date: 2026-08-02
Status: construction verified; owner Windows acceptance and real same-task resume required.

## Exact observed failure

The owner launcher completed all 289 Windows tests, both real Ollama probes, transactional installation, runtime preservation, and Echo read-only preflight. It then called `reject-contract` for the exact unsafe contract:

`a529ebf33e5315e882517beccc0616f6be7325401332d1fd862f379c4f70d662`

Rejection stopped before archiving because the rejection path called the normal `load_contract` function. Normal loading correctly enforces execution semantics and therefore rejected the already-known bad contract for its incomplete manual-observation device plan. The command could not reach the exact-hash rejection logic.

Observed message:

`Owner-sealed device criteria are not represented by exact manual observation steps`

Owner output SHA-256: `c45b4fa2e75b3aab01b2e016af8e7a72f6e267779154628c2e4f5e32b1b54417`.

Echo Music was not modified. The durable task remained at the unapproved pre-EXECUTE boundary.

## Root cause

The same loader was used for two incompatible purposes:

1. **Approval/execution loading** must reject any semantic defect.
2. **Exact pre-execution rejection loading** must be able to read a cryptographically valid but semantically unsafe contract so it can archive and remove it.

Using the approval/execution loader in the rejection command made a correctly fail-closed contract impossible to reject.

## Smallest safe correction

- Added `validate_contract_seal`, which verifies protocol version and the canonical cryptographic seal only.
- Added `load_contract_for_rejection`, restricted to the rejection path.
- Normal `load_contract` still performs full semantic validation and remains unchanged for approval, execution, build, device, evaluation, status, and closure.
- Rejection now additionally requires:
  - exact CLI contract hash;
  - exact durable-state contract hash;
  - matching task ID;
  - matching project ID;
  - matching configured project root;
  - unchanged Git HEAD, branch, status, index, and target before-hashes;
  - no approval and no durable side effect.
- The rejected contract is archived before active artifacts are removed.
- UNDERSTAND checkpoints and facts remain preserved and the same task reopens only DECIDE.

## Regression evidence

The new tests prove:

- normal loading still rejects a semantically invalid contract;
- the rejection-only loader accepts the same exact valid seal;
- an exact semantically invalid contract can be rejected without Echo mutation;
- durable-state contract-hash mismatch blocks without state change.

Construction suite: **292/292 PASS across 18 isolated modules**.

## Owner exit condition

The corrected package is not accepted until the Windows owner launcher proves:

1. 292/292 tests pass;
2. both real local-model probes pass;
3. transactional installation preserves runtime;
4. the exact unsafe contract is archived;
5. the same task resumes at DECIDE without repeating UNDERSTAND;
6. a new contract reaches `READY_FOR_OWNER_APPROVAL`.
