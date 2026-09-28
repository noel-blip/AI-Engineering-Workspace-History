# Gate 4 production fact-workload correction

## Proven owner-runtime failure

The fact-response protocol candidate passed 225/225 owner-Windows offline tests, both real local-model protocol checks, transactional installation, installed release verification, and the Echo Music read-only preflight. The real guarded baseline task then resumed twice and failed on the first `CHANGELOG.md` facts request before receiving HTTP response headers.

The preserved `GATE4_REPEATED_HEADERS_TIMEOUT_EVIDENCE.zip` bundle proves:

- provider: `ollama-analysis-review`;
- model: `qwen2.5-coder:14b`;
- purpose: `facts`;
- request size: 38,126 bytes;
- requested context: 8,192 tokens;
- selected evidence: 63 files / 1,591,411 bytes;
- source chunk: `CHANGELOG.md`, records 1-416;
- response headers: none;
- partial response bytes: zero;
- elapsed time: 400.031 seconds;
- Ollama state: 10 GB model, 100% CPU, context 8,192;
- completed phases and side effects: none.

The earlier preserved fact-response bundle proves the same source request without explicit context returned after 386.550 seconds, but Ollama evaluated only 2,050 prompt tokens and produced the invalid prose-string fact shape. Therefore the 8,192-context correction exposed the complete prompt but also exposed a production first-byte latency that the generic 400-second stream-idle deadline and tiny owner-acceptance probe did not model.

## Exact defects

1. Waiting for the first HTTP response headers was incorrectly governed by the stream-idle timeout.
2. The first fact request bundled all 416 `CHANGELOG.md` records into one 38 KB JSON request.
3. Guarded tasks still accepted up to 24 optional model-selected seeds and the prior one-hop rule had already produced 63 files.
4. `MainActivity.kt` and `gradlew.bat` were misclassified as generic source files, causing unrelated UI/build role fillers.
5. Owner local-model acceptance used only tiny structured probes and could not expose the production facts-route latency.
6. The baseline launcher could only start a task, forcing a separate manual resume command after a safe provider failure.

## Consolidated correction

- Introduce an independent 900-second first-byte/header deadline.
- Preserve the 400-second idle deadline for inactivity after streaming begins.
- Preserve the 1,200-second total wall deadline.
- Record header-wait failures as `first_byte_timeout`, not `idle_timeout`.
- Bound production fact source chunks to 4 KiB without truncating or omitting source records.
- Cap ordinary optional selection at six keys and guarded optional selection at two exact keys; guarded selection may return zero optional keys.
- Disable automatic symbol-neighbor expansion for guarded/ADOPT tasks; general investigations retain two hops.
- Classify Android `*Activity*` paths as UI and `gradlew`/`gradlew.bat` as build evidence so the exact guarded baseline satisfies those roles without unrelated fillers.
- Add a production-sized facts-route probe to owner local-model acceptance using the real facts schema, 8,192 context, and configured transport deadlines.
- Give the corrected baseline request a fresh task ID.
- Make the baseline launcher automatically choose `run-task` or `resume-task` from durable state.

No Echo Music source, build, APK, Git index, commit, ADB state, or phone state is changed by this correction.

## Deterministic replay

Against the preserved owner inventory:

- old selected manifest: 63 files / 1,591,411 bytes;
- exact controller-required baseline paths: 11 files / 138,966 bytes;
- old model response limited to its first two keys adds no file because both are already required documents;
- corrected role classification satisfies scanner, source, UI, build, and documentation without unrelated fillers;
- corrected first fact source chunk: 4,094 bytes / records 1-283;
- corrected serialized request using the exact closed fact schema: 21,542 bytes;
- evidence file and byte boundaries remain 80 files / 16 MiB.

This replay proves the controller-side reduction and transport semantics. It does not claim that the owner model completed the corrected real task; that remains the next owner-runtime gate.

## Verification boundary

Construction verification requires compilation, the complete isolated module suite, fresh-extraction manifest verification, fresh-extraction compilation/tests, ZIP path/integrity checks, and Windows launcher ASCII/CRLF checks. Owner verification still requires full owner acceptance and a real baseline run reaching `READY_FOR_OWNER_APPROVAL`.
