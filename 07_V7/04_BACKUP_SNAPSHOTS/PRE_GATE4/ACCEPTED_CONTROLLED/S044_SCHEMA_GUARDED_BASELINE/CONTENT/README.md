# AI Engineering Workspace V7 — Local-Only Schema-Guarded Baseline Candidate

Evidence-first engineering controller for Echo Music and other Git-backed Android projects.

## Architecture

This release is local-only. All model work goes directly to the owner's Ollama server at `127.0.0.1:11434`.

- `qwen2.5-coder:14b` — evidence selection, fact extraction, bounded decision, independent review.
- `qwen3.5:9b-q4_K_M` — candidate implementation.

Implementation and review must use different model IDs. Models never receive Git, Gradle, APK, ADB, shell, or repository-mutation authority.

## Engineering lifecycle

```text
UNDERSTAND → DECIDE → owner approval → EXECUTE → BUILD & VERIFY → EVALUATE → LEARN
```

## Guarded baseline reconciliation

A guarded task may declare `adopt_existing_paths`. For those exact dirty or untracked files, the implementation model must return `ADOPT`; the controller seals the current owner bytes without rewriting them, verifies those bytes through sandbox/build/device flow, independently reviews the Git HEAD-to-working-tree diff, and includes them in the final target-only commit.

Task-level guards can require an exact Git HEAD, complete status SHA-256, and per-file SHA-256 values before any model call. A mismatch blocks without touching the project.

## Structured local-model protocol

Every Ollama request now sends the Workspace response contract as an actual JSON Schema in the API `format` field and repeats that schema in the system prompt. A single same-model repair retry is allowed only after a schema/protocol failure. Both attempts are preserved byte-for-byte with response content, hashes, and an attempt summary. Failure remains fail-closed after the retry.

## Start here

From a fresh extraction on Windows:

```bat
RUN_OWNER_ACCEPTANCE_AND_INSTALL.cmd
```

This runs release verification, the full offline suite, real role-specific protocol checks against both Ollama models, transactional installation, and installed Echo Music read-only preflight.

After installation, the current Echo baseline task starts with:

```bat
RUN_ECHO_BASELINE_RECONCILIATION.cmd
```

It stops at the sealed owner-approval gate before any Echo Music mutation. `RUN_PHASE8_CONTRACT.cmd` remains dynamically blocked while the Echo working tree is dirty.

## Non-negotiable behavior

- No source mutation before a sealed contract and exact owner approval.
- No silent evidence truncation or invented facts.
- No model-authored commands or direct mutation authority.
- No owner-repository closure until sandbox build and required device gates pass.
- No model-authored `GOAL_ACHIEVED`.
- No reuse of the implementation model as the independent reviewer.
- No modification of frozen V6.3 during installation.
- No protocol failure without raw local evidence preservation.

## Owner paths

- Echo Music: `C:\Users\91939\Downloads\Echo-Music-main\Echo-Music-main`
- Frozen V6.3: `C:\Users\91939\Documents\Evidence Collection on Agent\Agent`
- V7 installation: `C:\Users\91939\Documents\Evidence Collection on Agent\WorkspaceV7`
