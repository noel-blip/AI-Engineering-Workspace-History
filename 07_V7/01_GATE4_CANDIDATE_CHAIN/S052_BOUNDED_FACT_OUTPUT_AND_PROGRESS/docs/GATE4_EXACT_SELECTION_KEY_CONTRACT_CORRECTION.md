# Gate 4 exact selection-key contract correction

## Owner failure evidence

The corrected installed Workspace passed 213/213 Windows tests, both real Ollama model probes, transactional installation, and Echo read-only preflight. The subsequent baseline run passed every Git and file-hash guard, remained in `UNDERSTAND`, created no contract or approval, completed no phase, and performed no side effect.

The selector returned `09f40cc4e`. The candidate inventory proves that the intended `EnumDialog.kt` record had exact key `1bc71be09f40cc4e`; the model copied only its trailing nine hexadecimal characters. The preserved selector request was roughly 467 KB and contained 300 verbose candidates. Ollama reported `prompt_eval_count: 2050`, and the response reasoned only about a late-list UI file, proving that the owner goal and early candidate region were not reliably visible.

## Root cause

Three boundaries were incomplete:

1. The JSON schema constrained `selected_keys` only as an array, not as exact candidate-key strings.
2. The selector prompt was unbounded for the effective local context and included ranking reasons, symbols, and references for 300 files.
3. Owner-guarded and owner-authorized paths were not independently forced into the completed evidence selection.

## Correction

- Build a dynamic selection contract whose `selected_keys.items.enum` is exactly the current shortlist keys.
- Enforce non-empty, unique, exact string items again in controller validation.
- Cap the shortlist at 24 records.
- Pin every `required_file_sha256` path, every `adopt_existing_paths` path, configured project document, build wrapper, and top candidates for each requested role.
- Reduce each model-visible candidate to `key`, `path`, and `role`.
- Set `num_ctx: 8192` for selection requests so the compact prompt remains fully visible.
- Add controller-required paths to the final evidence manifest regardless of optional model expansion.

## Regression proof

Construction executed 218 unique tests with zero failures or errors. New tests prove:

- the exact observed suffix `09f40cc4e` is rejected;
- the Ollama schema contains the exact candidate enum, `minItems: 1`, and `uniqueItems: true`;
- guarded owner paths remain in a bounded shortlist even below the score cutoff;
- controller-required owner paths are added deterministically;
- selector payloads remain compact and omit score-reason/symbol/reference bloat.

## Scope boundary

No Echo Music source, model routing, streaming transport, fact/decision/implementation/review semantics, Git closure, build/APK verification, ADB/device verification, or installer transaction behavior was changed.

## Owner-runtime success condition

A fresh owner run must pass release verification, all 218 Windows tests, both real local-model probes, transactional installation, and Echo read-only preflight. The next baseline reconciliation must advance beyond selection and stop at the sealed owner-approval boundary without mutating Echo Music.
