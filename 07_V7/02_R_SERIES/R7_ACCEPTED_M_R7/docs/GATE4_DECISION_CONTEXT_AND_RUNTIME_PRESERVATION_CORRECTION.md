# Gate 4 Decision Context and Runtime-Preservation Correction

## Evidence basis

The preserved real task completed UNDERSTAND with 49 checkpointed chunks and 207 validated facts. DECIDE then returned a structurally accepted but semantically unusable object:

- status `BLOCKED_MISSING_EVIDENCE`;
- no blockers;
- an invented fact ID;
- object-shaped desktop checks;
- no target paths.

Provider transport evidence recorded a 79,228-byte request, 1,172 streamed events, about 919 seconds of processing, and `prompt_eval_count=2050`. No Echo Music mutation, contract, build, commit, or device action occurred.

## Root causes

1. DECIDE did not set an explicit Ollama context size. The provider therefore accepted the large request but the model evaluated only its default-sized context, silently omitting most decision evidence.
2. The DECIDE compact contract constrained root field types but not exact status values, exact fact IDs, exact paths, nested array item types, or status/blocker consistency.
3. The orchestrator converted a blocked status to `MISSING_EVIDENCE` before rejecting unknown fact IDs and empty blockers.
4. Transactional installation replaced the installed `runtime` tree. Task checkpoints were durable within one installation but were not preserved across a correction install.
5. Owner acceptance probed selection, facts, and implementation, but did not execute a production-sized decision probe.

## Correction

### Bounded decision input

UNDERSTAND remains complete. A deterministic relevance selector creates `evidence/decision_facts.json` with at most 48 validated facts. It guarantees at least one direct fact for every exact owner target and the build wrapper, then ranks the remaining facts against the owner goal and success criteria. The full 207-fact file remains unchanged and authoritative.

### Explicit local-model limits

Every DECIDE request sends:

- `think: false`;
- `num_ctx: 8192`;
- `num_predict: 1024`.

### Closed decision protocol

The response schema now closes:

- status to `READY_FOR_IMPLEMENTATION` or `BLOCKED_MISSING_EVIDENCE`;
- fact IDs to the exact supplied decision-fact enum;
- targets to exact selected non-build paths;
- checks, risks, blockers, and goal conditions to bounded nonblank strings;
- device steps to a typed object contract;
- blocked status to at least one blocker;
- ready status to zero blockers.

The controller validates fact identities before status handling. One exact same-model protocol-repair retry remains available; no controller-generated blocker or fact is invented.

### Runtime-preserving installation

Before replacing the installed Workspace, the installer fingerprints the current `runtime` tree by relative path, byte length, and SHA-256. After the new release is moved into place, the previous runtime is copied from the transactional backup and fingerprinted again. Any mismatch restores the previous installation and fails acceptance.

### One-session operation

`RUN_OWNER_ACCEPTANCE_INSTALL_AND_RESUME_BASELINE.cmd` runs owner acceptance and guarded installation, resumes the baseline task only after success, and keeps the terminal open at the end.

## Unchanged boundaries

No Echo Music source, repository state, APK, device, model routing, evidence manifest, fact chunking, build command, approval policy, or rollback contract is changed by this correction.

## Success condition

This correction is accepted only when:

1. offline acceptance passes;
2. both local models and the production-sized decision probe pass;
3. installation prints `RUNTIME_PRESERVATION: PASS`;
4. the real task resumes at DECIDE without new UNDERSTAND calls;
5. Gate 4 produces a sealed contract ready for owner review, or names concrete evidence blockers without modifying Echo Music.
