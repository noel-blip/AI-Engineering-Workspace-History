# Construction record

This consolidated candidate preserves the guarded ADOPT baseline architecture and fixes the real local-model protocol defect exposed on the owner laptop.

## Evidence that exposed the defect

The guarded candidate passed 98/98 offline tests, then the real `qwen3.5:9b-q4_K_M` implementation probe failed because the returned JSON object omitted the required root key `changes`. The failure package preserved the request and envelope hash, but not the raw Ollama envelope or response content. Therefore the exact malformed response could not be reconstructed safely.

## What was previously wrong or missing

- The Ollama adapter used `format: "json"`, which guaranteed only a JSON object and did not enforce the Workspace contract's required root keys.
- The contract schema was not sent through Ollama's JSON-Schema structured-output interface.
- Protocol failures preserved only response byte count and SHA-256, leaving the actual malformed response unavailable for review.
- There was no bounded same-model protocol-repair attempt.

## Bounded Workspace changes

- Translate every compact Workspace response contract into an Ollama JSON Schema.
- Send that schema in the API `format` field and repeat it in the system prompt.
- Permit exactly one same-model repair retry after parse/contract failure; no provider substitution and no continuation after a second failure.
- Preserve the exact raw response envelope, extracted response content, per-attempt protocol error, hashes, and attempt summary for success or failure.
- Preserve exact actual-model identity checks and all existing fail-closed validation after structured generation.
- Retain guarded ADOPT, exact Git/status/file-hash preconditions, local-only routing, model separation, six phases, sealed approval, deterministic builds/devices, rollback, evidence archives, and transactional installation.

## Construction boundary

The construction environment did not access the owner's live Windows Workspace, Ollama runtime, Echo Music checkout, Android SDK, ADB server, or phone. The new real-model acceptance and installation remain unclaimed until returned owner evidence passes.
