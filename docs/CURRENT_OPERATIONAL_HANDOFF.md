# Current Operational Handoff

## Authoritative status

- Workspace Gates 1–3: closed.
- Gate 4: real DECIDE request-capacity correction pending owner run.
- Gates 5–8: not started.
- Echo Phase 7: closed milestone; its verified dirty/untracked bytes still require one safe baseline reconciliation commit.
- Echo Phase 8: blocked.

## Protected task

- Task: `echo-baseline-reconciliation-20260801-production-facts`
- Current phase: `DECIDE`
- Current failure: `request_too_large`
- UNDERSTAND attempt: 1
- DECIDE attempts observed: 6
- Preserved checkpoints: 49
- Preserved facts: 207
- Rejected contract: `a529ebf33e5315e882517beccc0616f6be7325401332d1fd862f379c4f70d662`
- Required Git HEAD: `3ff05fc21552aec3d044fc2ef84c75a1588fb70d`
- Required status SHA-256: `1f652a48b3c2bb31887c5d3af1d26a13e381df8e441ee66115f621aff334e4b9`
- Approval: none
- Completed side effects: none
- Echo mutation by Workspace: none

## Exact blocker

The fresh real DECIDE request was 14,851 bytes while the preserved safety boundary is 14,336 bytes. Exact SHA-256: `6f770b96fd2801d795dcb770ab9f875b30f9ab1ce5f0b1d5d01e386b41759cf6`.

The owner success criteria were duplicated in both the decision user payload and the closed response schema. The schema already carries the complete exact strings and is the authoritative output restriction.

## Correction

- Remove the duplicate user-payload success strings.
- Preserve all 11 exact criteria once in the closed response schema.
- Send their count and an exact-copy rule in the compact user payload.
- Corrected exact projection: 12,981 bytes.
- Remaining boundary margin: 1,355 bytes.
- Do not increase the request boundary.

## Owner presentation requirement

The primary console is a plain-language construction-site view. Raw test names, model identifiers, JSON, stack traces, event counts, and byte telemetry remain in background logs rather than the main owner experience.

## Single next authorized action

Run `RUN_OWNER_ACCEPTANCE_INSTALL_AND_RESUME_BASELINE.cmd` from a fresh extraction. It must:

1. pass complete Windows acceptance;
2. pass both real local workers;
3. install transactionally and preserve runtime;
4. inspect Echo read-only;
5. quarantine the current failed DECIDE transaction using the existing exact rejection receipt;
6. resume the same task at DECIDE without rerunning UNDERSTAND;
7. stop at a newly sealed `READY_FOR_OWNER_APPROVAL` contract.

Do not type an approval phrase until the new contract and candidate are independently collected and reviewed.
