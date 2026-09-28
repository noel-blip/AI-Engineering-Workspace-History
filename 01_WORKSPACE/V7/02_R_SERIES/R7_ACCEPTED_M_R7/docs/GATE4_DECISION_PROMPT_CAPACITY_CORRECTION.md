# Gate 4 Decision Prompt Capacity Correction

## Evidence used

The direct diagnostic archive `GATE4_DIRECT_OLLAMA_DECIDE_DIAGNOSTIC_20260802-122821.zip` has SHA-256 `3322b59c17927bc052c080244084f1496c8be286bd9ef9e345499b5cd4d2208c`.

It replayed the exact production request:

- request bytes: 20,583;
- request SHA-256: `c0f0aa834b8b0cb9a82bf56d46ed358161341de2b84edbef480a629d04007e3c`;
- model: `qwen2.5-coder:14b`;
- processor: 100% CPU;
- prompt tokens: 7,143;
- direct timeout: 1,200 seconds;
- response bytes: 0.

The basic direct request passed with HTTP 200 in 18.3 seconds. Ollama's server log then showed production prompt evaluation advancing through 1,024, 2,048, 3,072, 4,096, 5,120, and 6,144 tokens before reaching sampler initialization at the timeout boundary. Free physical memory fell from about 10.3 GiB to about 2.0 GiB, but no crash or out-of-memory event was recorded.

## Previously mistaken or missing

The previous model-switch-order hypothesis was disproved. The exact workload timed out outside Workspace as well. The request was not hanging; it was simply too large for the owner's CPU to finish prompt evaluation before the first-response deadline.

The earlier 48-fact compaction still duplicated the complete JSON schema inside both the `format` field and the system prompt, and sent controller-only hashes and record metadata to DECIDE.

## Correction

1. Reduce the deterministic DECIDE fact cap from 48 to 24.
2. Project model-visible facts to `fact_id`, exact `path`, and validated `claim`.
3. Keep full facts, record ranges, hashes, baseline guards, and the complete manifest in durable controller evidence.
4. Keep the exact closed response schema in Ollama's top-level `format` field and Workspace validation, but do not duplicate it verbatim in the DECIDE prompt.
5. Enforce a hard 14 KiB DECIDE request boundary before transport.
6. Make local-model acceptance exercise the same 24-fact compact projection and record its exact request size.
7. Preserve runtime fingerprints, checkpoint identity, task ID, model routes, Git guards, build contract, device policy, and rollback behavior.

The preserved real Gate 4 workload serializes to 12,446 bytes after correction, compared with the failing 20,583-byte acceptance request and the original 79,228-byte real DECIDE request.

## Offline acceptance condition

The candidate is acceptable only if:

- all offline tests pass from construction and fresh extraction;
- the real replay retains direct fact coverage for every owner-adopt path and `gradlew.bat`;
- the compact real DECIDE request remains at or below 14 KiB;
- oversized DECIDE requests fail before any HTTP transport;
- installation preserves the existing runtime tree exactly;
- the real task resumes at DECIDE with no repeated Echo UNDERSTAND work.

## Runtime unknown

Offline evidence cannot prove the owner CPU will return the corrected DECIDE response within the deadline. That remains the single real owner acceptance unknown. No Echo Music mutation is authorized until the resulting contract is reviewed.
