# AI Engineering Workspace V7 — Gate 4 Decision Prompt Capacity Correction Candidate

Local-only, evidence-first engineering controller for Echo Music.

## Exact evidence now resolved

A direct `curl.exe` replay sent the exact 20,583-byte production DECIDE request to Ollama completely outside Workspace transport. The basic structured request passed in 18.3 seconds, but the production request returned zero bytes for 1,200 seconds.

Ollama's own server log proves the model was not deadlocked. `qwen2.5-coder:14b` was processing a 7,143-token prompt on CPU, slowing from 8.12 to 6.03 prompt tokens/second. It reached sampler initialization only as the 20-minute client deadline expired. This rules out Workspace orchestration, model-switch order, service availability, and basic schema capability as the root cause.

## Smallest safe correction

- Full UNDERSTAND evidence remains unchanged: 49 checkpoints and 207 validated facts.
- DECIDE receives at most 24 deterministic facts rather than 48.
- Each model-visible fact contains only `fact_id`, exact `path`, and validated `claim`.
- Record ranges, excerpt hashes, baseline hashes, and full manifests remain durable controller evidence but are not repeated in the model prompt.
- The exact response schema remains enforced through Ollama's top-level `format` field and deterministic Workspace validation; it is no longer duplicated verbatim inside the DECIDE system message.
- A hard 14 KiB DECIDE request boundary fails fast before another long CPU run.
- The real preserved Gate 4 workload now serializes to 12,446 bytes while retaining direct coverage for every owner-authorized path and the build wrapper.
- Runtime-preserving installation and the single-session accept → install → resume launcher remain unchanged.

## Preserved boundaries

- Echo Music remains untouched until a sealed contract is reviewed and explicitly approved.
- The installed 49 checkpoints and 207 facts must survive installation byte-for-byte.
- No source-selection manifest, model route, Git baseline, build command, APK path, device policy, approval rule, or rollback rule is widened.
- Gate 4 remains read-only.

## Owner action

From a fresh extraction, double-click only:

```bat
RUN_OWNER_ACCEPTANCE_INSTALL_AND_RESUME_BASELINE.cmd
```

Offline-test `[UNDERSTAND]` lines using fixture files such as `app.txt` are expected. After the launcher prints:

```text
OWNER ACCEPTANCE PASSED - RESUMING BASELINE RECONCILIATION
```

the preserved real task must resume directly at DECIDE. Stop only if a real Echo file begins a new UNDERSTAND model-fact run. Do not approve, build, commit, or connect the phone until the generated contract is reviewed.
