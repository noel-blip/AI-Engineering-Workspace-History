# Gate 4 Implementation Context Exhaustion Correction Report

## Status

Construction candidate: `AI-ENGINEERING-WORKSPACE-V7-GATE4-IMPLEMENTATION-CONTEXT-EXHAUSTION-CORRECTION-CANDIDATE-20260802`  
Echo Music mutation during construction: **none**  
Overall Gate 4: **open until the owner run reaches `BASELINE_RECONCILIATION: READY_FOR_OWNER_APPROVAL`**

## Exact evidence

The preserved real implementation call failed twice after the path-contract correction. Both outputs were valid JSON prefixes, not arbitrary prose:

| Attempt | Request bytes | Prompt tokens | Output tokens | Total | Ollama reason |
|---|---:|---:|---:|---:|---|
| 1 | 27,110 | 8,067 | 125 | 8,192 | `length` |
| 2 | 27,455 | 8,127 | 65 | 8,192 | `length` |

Attempt 1 raw envelope SHA-256: `571db0702068b4ca3bdd17964b0246623dcc1be2ef00d283350146bd795e2bd9`  
Attempt 2 raw envelope SHA-256: `b68610e34ea0fb70eb6e10bdae0a7561d9f6f7b3d82fbff9b19c4bb49e0ca702`

The second repair prompt consumed 60 additional prompt tokens and reduced available output from 125 to 65 tokens. Therefore another same-capacity retry could not close the JSON object.

## Proven root cause

`IMPLEMENTATION_CONTEXT_EXHAUSTION`: the provider sent complete target source, decision data, fact records, and duplicated schema into an 8,192-token total context. Ollama exhausted that context before finishing either strict JSON object. The previous blank-path correction worked; this was the next independent boundary.

## Smallest safe correction

1. **Controller-owned ADOPT:** the three owner-authorized ADOPT targets are sealed directly from exact current owner bytes, path, before hash, and target-local fact IDs. They no longer consume implementation-model calls.
2. **Bounded MODIFY context:** existing files expose deterministic numbered source windows selected from the owner goal and target-local validated facts, not complete source text.
3. **Line-edit-only MODIFY:** the model returns exact line ranges and replacement text. Whole-file replacement is forbidden for existing targets.
4. **Controller-sealed hashes:** exact region hashes are computed from current owner bytes after provider validation; the model cannot author them.
5. **Capacity boundary:** implementation requests are capped at 24 KiB with `num_ctx=8192` and `num_predict=768`.
6. **No schema duplication:** the exact closed schema remains in Ollama's top-level `format` field and independent Workspace validation, but is not repeated in the prompt.
7. **Typed length exhaustion:** `done_reason=length` preserves partial evidence and fails immediately instead of launching a futile repair at the same exhausted capacity.
8. **Capability preservation:** missing targets still use closed `CREATE` + complete `create_text`.

## Real preserved workload projection

For the only non-ADOPT target, `MainActivity.kt`:

- complete source: 71,004 bytes / 1,418 lines;
- new implementation payload: 8,938 bytes;
- bounded excerpts: 6,455 bytes across six windows;
- exact temporary diagnostic line 462 is present in the 454–470 window;
- response schema: 985 bytes;
- transport boundary: 24,576 bytes;
- target-local decision facts: 2.

No checkpoint, fact, task ID, Git baseline guard, model route, timeout, installer rollback rule, build command, device rule, or Echo Music source byte was changed.

## Verification

- Python compilation: PASS.
- Focused Gate 4 / provider / orchestration / adoption suites: **89/89 PASS**.
- Complete discovered test inventory: **276 tests across 17 isolated modules; every module PASS**. The package owner launcher reruns the canonical Windows isolated runner before installation.
- Exact real failure replay: PASS.
- Real MainActivity bounded projection: PASS.
- Controller ADOPT bypass: PASS.
- Length-exhaustion typed non-retry behavior: PASS.
- CREATE capability preservation: PASS.

## Rollback

Installation remains transactional. The existing `WorkspaceV7` tree and runtime fingerprint are backed up before replacement and restored on any installation or runtime-preservation mismatch. Echo Music is not touched before explicit owner approval of a sealed contract.
