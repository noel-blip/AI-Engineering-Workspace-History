# Gate 4 fact-record-density correction

## Proven owner-runtime failure

The Windows CRLF correction passed 232/232 owner offline tests, all three real local-model probes including the production facts probe, transactional installation, installed-tree verification, Echo Music read-only preflight, and `OWNER_ACCEPTANCE: PASS`. The real guarded baseline then selected the corrected 11-file / 138,966-byte evidence set and failed on the first `CHANGELOG.md` facts request after the full 900-second first-byte deadline.

The preserved `GATE4_REAL_11_FILE_FACT_TIMEOUT_EVIDENCE.zip` bundle proves:

- the selector completed successfully in 666.204 seconds;
- the first selected fact source chunk was 4,094 source bytes but contained 283 numbered records;
- JSON record wrappers expanded the exact request to 21,552 bytes;
- `qwen2.5-coder:14b` was loaded at 8,192 context and 100% CPU;
- no HTTP headers or response bytes arrived in 900.031 seconds;
- no fact checkpoint, contract, approval, completed phase, side effect, Git operation, build, APK action, ADB action, or Echo mutation occurred.

## Exact defect

The production controller bounded fact chunks only by source bytes. Sparse Markdown with many short lines could therefore fit hundreds of numbered records into one 4 KiB source chunk. Each record is serialized with `record`, `line`, and `text` fields, so request cost grows with both source bytes and record count.

Owner acceptance exercised exactly 80 records and passed, but production did not enforce that same record-count boundary. The accepted probe was therefore not equivalent to the real 283-record request.

## Consolidated correction

- Add a single production constant: 80 numbered records per facts chunk.
- Preserve the existing 4 KiB source-byte boundary.
- Flush a chunk when either boundary would be exceeded.
- Preserve every source byte and record in sequential order; no truncation, omission, summarization, or evidence-limit increase.
- Make the real orchestrator pass both exact limits.
- Make owner local-model acceptance derive its 80-record workload from the same production constant.
- Version the owner model-acceptance receipt so the new equivalence is visible.

Against the exact preserved first chunk, the correction produces four complete requests:

| Records | Source bytes | Serialized request bytes |
|---:|---:|---:|
| 1–80 | 1,095 | 7,624 |
| 81–160 | 1,131 | 7,810 |
| 161–240 | 1,219 | 7,941 |
| 241–283 | 649 | 5,373 |

No provider timeout was increased. No selection, fact schema, routing, build, Git closure, installer, device, or Echo Music behavior was broadened.

## Verification boundary

Construction verification requires compilation, the complete isolated suite, exact dense-record regressions, fresh-extraction manifest verification, fresh-extraction tests, ZIP safety checks, Windows launcher checks, and deterministic ZIP recreation. Owner verification still requires full owner acceptance followed by resuming the durable baseline task to `READY_FOR_OWNER_APPROVAL`.
