# Architecture

## Control plane

`workspace/orchestrator.py` owns the six-phase state machine. State is written atomically under `runtime/tasks/<task-id>`.

### UNDERSTAND

1. Capture exact owner Git HEAD, branch, index hash, status bytes, staged, dirty, and untracked paths.
2. Inventory only configured source roots and explicit documents.
3. Ask a provider to select keys from metadata—not full repository bytes.
4. Add deterministic build/document/role/symbol-neighbor coverage.
5. Enforce file/byte limits without truncating.
6. Copy selected files byte-exactly and process every file sequentially in numbered chunks.
7. Validate provider facts against exact record ranges and excerpt hashes.
8. Persist a selection manifest and one validated checkpoint per chunk so quota/interruption resumes without repeating completed calls.

### DECIDE

1. Require a decision supported by known fact IDs.
2. Reduce approved scope to exact acquired target paths and enforce forbidden scope, documentation permission, checks, and device-step schema.
3. Request one candidate target at a time.
4. Persist each valid implementation checkpoint bound to the decision hash and exact before hash.
5. Materialize candidate bytes outside the owner repository and derive before/after hashes mechanically.
6. Run a blocking independent review, bound to the exact decision/candidate digest, when requested.
7. Require the review's actual model to differ from every implementation actual model.
8. Seal an immutable contract and stop for exact owner approval.

### EXECUTE

1. Recheck the owner HEAD, complete status hash, and index hash.
2. Copy the exact owner working tree—including legitimate dirty/untracked state—into a disposable repository.
3. Apply only sealed target bytes.
4. Require complete tracked plus untracked diff equality with the exact target set.

### BUILD & VERIFY

1. Execute a validated Gradle wrapper/task argv.
2. Drain stdout and stderr concurrently.
3. Enforce wall and idle timeouts and terminate the process tree.
4. Verify expected artifact existence, nonzero size, ZIP integrity, APK metadata, package/version contract, and hashes.
5. Recheck post-build source scope and exact target hashes.
6. When required, install the exact verified APK and execute sealed ADB/UIAutomator steps.
7. Crash, ANR, process death, package mismatch, missing evidence, or failed restoration overrides any manual PASS.

### EVALUATE

A deterministic gate table must pass. Provider prose is not an evaluation input.

### LEARN

Only verified facts are recorded. Verified target bytes are transactionally closed into the owner repository. A temporary Git index builds a target-only commit while preserving unrelated staged, unstaged, deleted, renamed, and untracked owner state. A durable closure intent/receipt permits interruption recovery only when the exact sealed direct-child commit is recognized. The final evidence archive is content-hashed and secret-redacted.

## Provider plane

Adapters exist for:

- OpenAI-compatible endpoints, including an owner-configured OmniRoute endpoint;
- local Ollama;
- explicit local process providers using JSON request/response files.

Routes are purpose-specific. Low-risk local models can handle selection and fact extraction while distinct stronger models handle decision, implementation, and review. Each cloud route can restrict returned actual model IDs. Quota/unavailability causes route fallback or a durable blocker; it never changes engineering policy.

## Trust boundary

The provider can propose. The controller alone can:

- read owner paths allowed by a profile;
- create candidate files;
- run commands;
- interpret build/APK/ADB evidence;
- close verified bytes to the owner repository;
- issue `GOAL_ACHIEVED`.
