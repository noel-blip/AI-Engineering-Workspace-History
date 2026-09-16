# Strict Release Policy — v4.0.0

The Workspace is fail-closed. `unverified = false` is the governing rule.

## Non-negotiable gates

1. No source mutation without exact evidence, exact target, exact rollback, and owner approval.
2. No model fallback when a deterministic contract is recognized. Contract drift blocks the run.
3. No prompt-wording, line-ending, line-number, or live-machine test dependency may determine correctness.
4. Acceptance tests are hermetic. They may not select the user's live repository conditionally.
5. The active Agent is not touched until compileall, the complete acceptance suite, and the DAISY34 production preflight pass.
6. Installation uses a same-volume staging directory and reversible directory swap.
7. Post-install validation failure restores the previous Agent automatically.
8. Exact mechanical edits, build task resolution, hashing, archive verification, diff scope, and rollback are deterministic.
9. The phone is requested only after desktop verification succeeds.
10. Any runtime failure restores the approved source and pre-build APK, stops remaining checks, and preserves evidence.
11. Historical runtime evidence that predates current source blocks; it cannot authorize duplicate edits, builds, or device runs.
12. No release claim may exceed executed evidence. Synthetic PASS is not production PASS.

## Release claim vocabulary

- `PASS`: the named gate executed and passed.
- `BLOCKED`: evidence or a contract is incomplete; no mutation is authorized.
- `FAILED`: an executed gate failed and rollback status must be recorded.
- `UNVERIFIED`: the gate has not executed. It is never treated as PASS.
