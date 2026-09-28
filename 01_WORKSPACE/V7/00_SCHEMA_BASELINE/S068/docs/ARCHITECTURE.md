# Architecture

## Control plane

`workspace/orchestrator.py` owns the durable six-phase state machine under `runtime/tasks/<task-id>`.

### UNDERSTAND

1. Inspect exact owner Git HEAD, branch, index hash, complete status bytes, staged, dirty, and untracked paths.
2. Enforce optional task-level `required_git_head`, `required_status_sha256`, and `required_file_sha256` guards before any model call.
3. Inventory only configured source roots and explicit documents.
4. Select complete evidence files, enforce file/byte limits without truncation, and extract facts from exact numbered records.
5. Persist selection and fact checkpoints for resumable execution.

### DECIDE

1. Require a decision supported by validated fact IDs.
2. Enforce forbidden scope, exact target acquisition, documentation permission, device-step schema, and all owner-authorized `adopt_existing_paths`.
3. For each adopted path, require implementation action `ADOPT`; reject rewriting, content fields, clean files, missing files, or unapproved ADOPT actions.
4. For ordinary targets, materialize exact candidate bytes outside the owner repository.
5. Independently review normal candidate diffs and, for ADOPT targets, the exact Git HEAD-to-current-owner diff.
6. Seal immutable targets, actions, before/after hashes, checks, rollback policy, and `GOAL_ACHIEVED` conditions; stop for exact approval.

### EXECUTE

1. Recheck owner HEAD, complete status hash, and index hash.
2. Copy the exact owner working tree into a disposable Git repository.
3. Apply only normal sealed candidate bytes. ADOPT targets are verified in place and are never rewritten.
4. Require the sandbox diff to equal all non-ADOPT targets and independently verify every ADOPT path hash.

### BUILD & VERIFY

1. Run validated Gradle wrapper/task argv with wall and idle timeouts.
2. Verify expected artifacts, ZIP integrity, APK metadata, package/version contract, and hashes.
3. Recheck source scope and exact normal/adopted target hashes after build.
4. When required, install the exact verified APK and execute sealed ADB/UIAutomator/manual-observation steps.
5. Crash, ANR, process death, package mismatch, missing evidence, or failed restoration overrides any PASS.

### EVALUATE

A deterministic gate table must pass. Model prose is not evaluation evidence.

### LEARN

Verified target bytes are closed transactionally. A temporary Git index builds a target-only commit from the original owner HEAD. Normal targets use verified sandbox bytes; ADOPT targets use the exact already-present owner bytes after sandbox/build/device verification. Unrelated staged, unstaged, deleted, renamed, and untracked owner state remains outside the commit. Interruption recovery recognizes only the exact sealed direct-child commit.

## Local model plane

The only production model adapter is direct local Ollama. Routes are purpose-specific and use exact model IDs. Implementation and independent review must use different model IDs. Unavailability or malformed structured output creates a durable blocker.

## Trust boundary

The local model can propose. Deterministic controller code alone can read allowed paths, seal/adopt exact bytes, create candidates, run commands, interpret build/APK/ADB evidence, close verified targets, and issue `GOAL_ACHIEVED`.
