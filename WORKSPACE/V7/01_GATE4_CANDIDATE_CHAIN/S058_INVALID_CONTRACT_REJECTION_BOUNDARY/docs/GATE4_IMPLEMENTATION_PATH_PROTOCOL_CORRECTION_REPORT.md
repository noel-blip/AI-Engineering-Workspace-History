# Gate 4 Implementation-Path Protocol Correction Report

## Scope

This candidate changes only the AI Engineering Workspace Gate 4 implementation-provider boundary. Echo Music source, build, device verification, approval, execution, evaluation, and learning are not performed by construction.

## Proven failure

The preserved decision was valid and named four exact Echo Music targets. The first per-target implementation request was for `app/src/main/kotlin/com/music/echo/App.kt`, but qwen3.5 returned `file_path` instead of the required `path`, invented `/android/app/src/main/java/com/music/jiosaavn/MainActivity.kt`, used prose instead of validated fact IDs, and supplied incompatible content. The previous implementation contract validated only that `changes` was an array, so the malformed object was recorded as provider `PASS`. `parse_proposed_changes` then read the missing `path` through `raw.get("path", "")`, producing the blank path shown in the failure.

The same request contained 23,036 user-message characters, while Ollama reported `prompt_eval_count: 2050`. Implementation had no explicit context option. This did not create the blank string directly, but it materially explains the unrelated output and is corrected inside the same Gate 4 boundary.

## Smallest correction

1. Added a dynamic, per-target implementation response contract.
2. Closed `path` over the controller's one exact target.
3. Closed `rationale_fact_ids` over the 24 decision-cited facts visible to implementation.
4. Closed object keys and ADOPT output so generated content cannot accompany owner-authorized adoption.
5. Added nested-array contract generation and deterministic local validation.
6. Kept one same-model protocol-repair retry and preserved both attempts on repeated failure.
7. Added an independent parser guard for missing, null, blank, or non-string paths and malformed fact-ID arrays.
8. Set implementation `num_ctx` to 8192, matching the existing bounded local decision/fact context policy.
9. Upgraded local-model acceptance so qwen3.5 must pass the exact closed ADOPT implementation schema before installation.

## Changed executable files

- `workspace/protocol.py`
- `workspace/providers.py`
- `workspace/orchestrator.py`
- `workspace/local_acceptance.py`

## Tests

- New Gate 4 regression module: 15/15 PASS.
- Final directly affected suites: 71/71 PASS (`test_gate4_implementation_protocol`, `test_providers_evidence`, `test_orchestrator_integration`, `test_local_acceptance`).
- Previous owner Windows baseline: 251/251 PASS before this delta.
- Candidate owner Windows acceptance expects 266 tests and runs before installation.
- Linux sandbox process-timeout tests were not used as a patch signal: the same failures reproduce byte-for-byte on the untouched original tree and concern output buffering/process timing outside this change.

## Preservation and rollback

The existing transactional installer fingerprints and preserves the complete installed runtime tree, including the task ID, 49 fact checkpoints, 207 facts, and current DECIDE state. A pre-installation backup is retained. Any offline or local-model acceptance failure prevents installation.

## Remaining real-world gate

Gate 4 is not declared closed by construction. Closure requires the owner launcher to pass all 266 Windows offline tests, pass both real local Ollama model probes, preserve the installed runtime exactly, and resume the existing task directly at DECIDE until it reports `READY_FOR_OWNER_APPROVAL`.
