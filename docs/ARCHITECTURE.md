# Architecture

## Control plane

`workspace/orchestrator.py` owns the durable six-phase state machine under `runtime/tasks/<task-id>`.

### UNDERSTAND

1. Inspect exact owner Git branch, HEAD, canonical index state, complete status bytes, staged, dirty, and untracked paths.
2. Enforce optional task-level Git/status/file-hash guards before any model call.
3. Inventory only configured source roots and explicit documents.
4. Decode only supported text, block unsafe links/collisions/drift, enforce exact file/byte limits without truncation, and transactionally preserve selected evidence.
5. Persist sealed selection and fact checkpoints for resumable execution.

### DECIDE

1. Require a decision supported by validated fact IDs.
2. Enforce forbidden scope, exact target acquisition, documentation permission, device-step schema, and all owner-authorized `adopt_existing_paths`.
3. Materialize exact ordinary candidate bytes outside the owner repository; ADOPT targets are never rewritten.
4. Independently review ordinary candidate diffs and exact Git HEAD-to-owner ADOPT diffs.
5. Seal immutable targets, actions, before/after hashes, build/APK/device checks, rollback policy, evidence expectations, and `GOAL_ACHIEVED` conditions; stop for exact approval.

### EXECUTE

1. Revalidate the complete input/integrity/Git chain.
2. Copy the exact owner working tree into a disposable Git repository.
3. Apply only sealed ordinary candidate bytes; verify ADOPT bytes in place.
4. Require sandbox scope and hashes to equal the contract.

### BUILD & VERIFY

1. Fingerprint and remove expected pre-existing artifacts.
2. Run the validated Gradle wrapper/task argv with idle and wall timeouts.
3. Require the current successful build to recreate exact expected artifacts.
4. Verify APK path, extension, archive safety, manifest, package/version identity, metadata tools, hashes, and artifact stability.
5. Recheck source scope and exact target hashes after build.
6. When required, select the exact authorized phone, write/read back temporary settings, install the verified APK, byte-match installed `base.apk`, execute sealed ADB/UI/manual steps, enforce runtime-health/crash overrides, and restore/read back original settings.
7. Persist complete desktop and device receipts on pass or failure.

### EVALUATE

A deterministic gate table must pass. Model prose is not evaluation evidence.

### LEARN

1. Revalidate the complete integrity and Git chain.
2. Create a durable rollback journal before the first owner write.
3. Build a target-only commit with a temporary Git index from the original owner HEAD.
4. Preserve unrelated staged, unstaged, deleted, renamed, and untracked owner state.
5. Restore exact owner state after any injected write/index/commit/ref/receipt failure.
6. Verify final evaluation, learning, closure receipt, final state, evidence bundle, and bundle receipt before issuing `GOAL_ACHIEVED`.

## Local model plane

The only production model adapter is direct loopback Ollama. Routes are purpose-specific and use exact model IDs. Implementation and independent review must use different model IDs. Requests and responses are size-bounded and schema-constrained; connection, idle, wall, HTTP, truncation, wrong-model, and protocol failures create durable evidence and fail closed.

## Trust boundary

The local model can propose. Deterministic controller code alone can read allowed paths, seal/adopt exact bytes, create candidates, run commands, interpret build/APK/ADB evidence, restore state, close verified targets, and issue `GOAL_ACHIEVED`.

## Gate 3 streamed local-model transport

Ollama `/api/chat` requests are schema-constrained, carry top-level `think: false`, and stream NDJSON. The transport preserves independent connection, inactivity, and wall deadlines. The parser preserves the raw stream, requires exact model identity on every event, concatenates only `message.content`, and accepts only a terminal `done=true` event. Thinking remains disabled for these strict JSON transactions so a thinking-capable model cannot consume the transport budget before producing contracted content.

## Evidence-selection authority boundary

The selector may choose only exact inventory keys. It cannot declare evidence missing. Structural missing-role and path coverage are controller-owned deterministic checks; evidence sufficiency is evaluated later from validated fact IDs.
## Bounded evidence-selection interface

The controller now constructs a compact 24-record shortlist. Owner-guarded/adopted paths, configured documents, the build wrapper, and requested-role coverage are deterministic. The model may add integration surfaces only by returning exact keys from a per-call enum schema. Selection requests use an explicit 8,192-token local context; invalid key material is rejected before manifest construction.

## Guarded evidence-graph roots

When a task supplies exact `required_file_sha256` or `adopt_existing_paths`, guarded/ADOPT tasks perform zero automatic symbol-neighbor expansion. Model-selected files and controller-required documents remain complete evidence, but they cannot drag unrelated subsystems into a guarded baseline task. General tasks without explicit owner paths retain two-hop exploration.

## Fact workload boundary

Production fact extraction chunks complete selected text sequentially under two independent limits: at most 4 KiB of exact source bytes and at most 80 numbered source records. The byte limit controls source volume; the record limit controls JSON wrapper and schema-evaluation density. Owner production acceptance derives its workload from the same record-cap constant used by the orchestrator.


## Owner observability boundary

`workspace/live_progress.py` is a non-authoritative view over deterministic controller and local
transport events. It is opt-in through environment variables, writes stdout plus optional JSONL,
and is forbidden from affecting task state or verdicts.
