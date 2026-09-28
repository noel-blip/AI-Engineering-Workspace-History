# Gate 4 fact-response protocol correction

## Owner-runtime failure evidence

The guarded evidence-expansion release installed successfully and the installed Echo read-only preflight passed. The real baseline task then completed selection of 63 files / 1,591,411 bytes and entered numbered fact extraction.

The first facts request targeted `CHANGELOG.md` records 1–416. Preserved evidence records:

- request size: 37,511 bytes;
- request options: `temperature: 0` only;
- prompt evaluation count: 2,050;
- response root: valid JSON object;
- `facts` item type: string;
- fact checkpoints: 0;
- extracted facts: 0;
- contract and approval paths: null;
- Echo mutation: none.

The provider accepted the root object because the facts contract constrained only `facts` as an array. It did not constrain each array item. The downstream evidence validator then failed when it attempted `raw["start_record"]` on the string.

## Root cause

Two protocol weaknesses combined:

1. `FACT_CONTRACT` had no array-item schema, so schema-constrained generation and deterministic provider validation both allowed arbitrary fact item types.
2. Facts calls used Ollama's default context instead of an explicit context. The 37,511-byte request was evaluated in approximately 2,050 prompt tokens, so the complete numbered records and owner goal were not guaranteed to remain visible.

This was a Workspace provider-protocol defect. It was not an Echo Music defect, missing evidence, Ollama outage, model-identity failure, or runtime verification failure.

## Bounded correction

- `fact_response_contract(first_record, last_record)` generates a closed per-chunk schema.
- Every fact item must be an object containing exactly:
  - integer `start_record`;
  - integer `end_record`;
  - non-empty string `claim`.
- Both record values are bounded to the exact chunk's first and last record.
- The local validator enforces the same nested schema after JSON parsing.
- Plain strings, missing fields, extra fields, booleans-as-integers, empty claims, and out-of-bound records are rejected before fact checkpointing.
- Facts calls request `num_ctx: 8192`; selection retains the same explicit context.
- The existing single bounded protocol-repair retry remains unchanged.

## Real-evidence replay

The exact preserved response:

```json
{"facts":["..."]}
```

is rejected by the corrected contract with:

```text
Provider value facts[0] must be object.
```

The replay proves the observed invalid payload can no longer be checkpointed or passed to `EvidenceCollector.validate_facts`. It does not claim the real lifecycle has completed.

## Regression coverage

New tests prove:

- the exact observed prose-string item is rejected;
- fact objects are closed over exact fields and chunk record boundaries;
- Ollama receives the nested object schema and explicit 8,192-token facts context;
- the single repair retry can recover from the observed prose shape to a valid fact object.

## Unchanged boundaries

This correction does not change:

- Echo Music source or Git state;
- evidence selection, guarded graph expansion, file/byte limits, or source completeness;
- model routing or model identities;
- implementation, review, build, APK, ADB, device, rollback, closure, or installer behavior.

## Construction acceptance

Compilation passed. All 225 discovered tests passed exactly once across three isolated non-overlapping batches. This proves the correction in the construction environment only; owner Windows installation and the real baseline rerun remain required.
