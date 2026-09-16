# Local model configuration

The shipped configuration is `examples/config/workspace.local-ollama.json`.

## Role assignment

| Purpose | Model |
|---|---|
| Evidence selection | `qwen2.5-coder:14b` |
| Fact extraction | `qwen2.5-coder:14b` |
| Bounded decision | `qwen2.5-coder:14b` |
| Candidate implementation | `qwen3.5:9b-q4_K_M` |
| Independent review | `qwen2.5-coder:14b` |

All providers must be direct local Ollama routes. High-risk roles require explicit local authorization, and implementation/review model IDs must differ.

## Structured-output contract

The adapter converts each Workspace response contract into a JSON Schema and supplies it directly through Ollama's `format` field. The same schema is embedded in the system prompt. Every structured `/api/chat` request also sends top-level `"think": false`; it is not placed inside `options`. The deterministic validator still rechecks required keys, allowed keys, value types, and actual returned model identity after generation.

If the first response violates the parse/contract boundary, the same model receives one protocol-repair retry. A second violation blocks the run. The adapter does not switch models or accept an unvalidated response.

## Real acceptance

Run:

```bat
RUN_LOCAL_MODEL_ACCEPTANCE.cmd
```

The analysis/decision model must return an exact decision-shaped payload that retains an owner-authorized adopted path. The implementation model must return an exact `ADOPT` change with no replacement content. The acceptance receipt must report schema 5, `structured_thinking: disabled`, and `think: false` for every probe. Missing models, unavailable Ollama, malformed output, timeout, schema failure, identity mismatch, or missing top-level thinking control blocks installation.

Each attempt preserves:

- exact raw Ollama envelope bytes;
- extracted response content;
- SHA-256 and byte count;
- protocol error details when applicable;
- final attempt summary and validated payload on success.

## Privacy boundary

Selected source evidence remains on the owner's machine and is sent only to the local Ollama endpoint. Model output is a proposal; deterministic Workspace code retains all mutation and verification authority.


## Production facts-route acceptance

Owner acceptance validates both unique configured model identities and then executes an additional production-sized structured call through the actual `facts` route. The facts call uses `num_ctx: 8192`, the closed per-record fact schema, the configured 900-second first-byte deadline, 400-second post-progress idle deadline, and 1,200-second wall deadline. Installation does not begin unless this workload passes.
