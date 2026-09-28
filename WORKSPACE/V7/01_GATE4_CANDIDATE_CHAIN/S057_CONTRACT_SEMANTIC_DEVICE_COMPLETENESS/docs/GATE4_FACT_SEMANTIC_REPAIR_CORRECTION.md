# Gate 4 fact semantic-repair correction

## Evidence

The owner task `echo-baseline-reconciliation-20260801-production-facts` completed 30 durable chunks and stored 144 facts. `MainActivity.kt` chunk 15 covered records 1050–1119. The local model returned six schema-valid fact objects, but the second object used `start_record=1089` and `end_record=1070`. The provider marked the response PASS because each integer independently satisfied the schema. The later evidence validator rejected the reversed interval before checkpoint creation. Echo Music remained untouched.

## Root cause

The compact fact contract did not express all deterministic semantic rules. Cross-field order, whitespace-only claims, and duplicate fact identity were checked only after `OllamaProvider.call_json` had returned, outside its bounded same-model protocol-repair loop.

## Correction

The fact contract now carries deterministic semantic rules for ascending integer fields, non-blank claims, and unique fact identity. Local provider validation applies those rules before returning a payload. The existing one-time protocol repair receives the exact validation error and may correct or omit the unsupported fact. A second invalid response still fails closed and preserves both raw attempts.

The source prompt also states that every range must be ascending, inside the current chunk, and unique. No automatic range swapping or inferred correction exists.

## Preservation

No task ID, selected manifest, source chunk, chunk hash, checkpoint format, timeout, model, route, build, Git, APK, device, approval, or rollback behavior changed. The 30 existing checkpoints therefore remain reusable.
