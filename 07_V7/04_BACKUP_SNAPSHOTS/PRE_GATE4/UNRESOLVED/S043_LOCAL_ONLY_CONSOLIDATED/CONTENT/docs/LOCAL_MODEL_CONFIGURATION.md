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

The configuration loader fails closed unless all five routes exist, all providers are local Ollama providers, every route has an exact model, high-risk roles are explicitly authorized, and implementation/review model IDs are different.

## Real acceptance

Run:

```bat
RUN_LOCAL_MODEL_ACCEPTANCE.cmd
```

The command calls every unique configured model through the same production Ollama adapter used by engineering tasks. Each model must return exactly:

```json
{"status":"MODEL_OK"}
```

The adapter verifies strict JSON shape and exact returned model identity. A missing model, unavailable Ollama server, malformed response, timeout, or model-identity mismatch blocks acceptance.

## Privacy boundary

Selected source evidence remains on the owner's machine and is sent only to the local Ollama endpoint. Model output is a proposal; deterministic Workspace code retains all mutation and verification authority.
