# AI Engineering Workspace V7 — Gate 3 Streaming-Transport Owner Acceptance Candidate

Evidence-first, local-only engineering controller for Echo Music and other Git-backed Android projects.

## Current certification position

This release consolidates the five Gate 2 core-reliability work packages into one candidate:

1. file and evidence boundaries;
2. local-model provider and process failures;
3. Git, contract, rollback, interruption, and resume;
4. build and APK verification;
5. ADB and device verification.

The first consolidated owner run exposed Windows-only portability and containment defects; the next owner run proved those corrections with **208/208 tests passing on Windows**. That run then exposed a separate local-model transport defect: non-streaming qwen3.5 generation exceeded the 400-second no-progress threshold although the exact request completed successfully in 690.643 seconds when replayed with streaming. This candidate preserves the 204 Gate 2 core tests and adds five release/Gate 3 hardening tests: **209 unique offline tests**. It remains pending one fresh owner-laptop acceptance run before the guarded Echo baseline task is allowed.

## Gate 3 corrections

- `docs/GATE3_OWNER_WINDOWS_FAILURE_CORRECTION.md` records the Windows portability and descendant-containment correction.
- `docs/GATE3_STREAMING_TRANSPORT_CORRECTION.md` records the proven non-streaming timeout root cause and the bounded streaming correction.

## Architecture

This release is local-only. All model work goes directly to the owner's Ollama server at `127.0.0.1:11434`.

- `qwen2.5-coder:14b` — evidence selection, fact extraction, bounded decision, independent review.
- `qwen3.5:9b-q4_K_M` — candidate implementation.

Implementation and review must use different model IDs. Models never receive Git, Gradle, APK, ADB, shell, or repository-mutation authority.

## Engineering lifecycle

```text
UNDERSTAND → DECIDE → owner approval → EXECUTE → BUILD & VERIFY → EVALUATE → LEARN
```

## Core reliability guarantees enforced by the controller

- Supported text is decoded completely and hashed exactly; unsupported, binary, ambiguous, unsafe, unreadable, symlinked, junctioned, or case-colliding evidence blocks before model calls.
- Local-model calls use schema-constrained streamed Ollama output, bounded request/response sizes, independent connect/idle/wall deadlines, exact per-event model identity, final `done=true`, one same-model protocol-repair retry, and durable raw NDJSON attempt evidence.
- Contract, approval, facts, decisions, candidates, task state, Git baseline, and evidence-chain tampering block deterministically.
- Owner closure uses a durable rollback journal and restores target bytes, branch, ref, index, modes, staged state, and unrelated owner work after injected closure failures.
- Expected APKs are removed before the build; only artifacts recreated by the current successful sealed build may pass.
- APK archive safety, exact package/version identity, artifact replacement, Windows batch invocation, and complete desktop receipts are enforced.
- Device selection distinguishes absent, offline, unauthorized, wrong, and ambiguous devices; settings are written/read back/restored; the installed APK is byte-matched to the desktop artifact; crash/ANR/native/process-death evidence overrides apparent PASS.

## Guarded baseline reconciliation

A guarded task may declare `adopt_existing_paths`. For those exact dirty or untracked files, the implementation model must return `ADOPT`; the controller seals the current owner bytes without rewriting them, verifies those bytes through sandbox/build/device flow, independently reviews the Git HEAD-to-working-tree diff, and includes them in the final target-only commit.

Task-level guards can require an exact Git HEAD, complete status SHA-256, and per-file SHA-256 values before any model call. A mismatch blocks without touching the project.

## Start here

From a fresh extraction on Windows, with Ollama running:

```bat
RUN_OWNER_ACCEPTANCE_AND_INSTALL.cmd
```

This runs release verification, the complete offline suite, real role-specific protocol checks against both Ollama models, transactional installation, and installed Echo Music read-only preflight.

After owner acceptance passes, do **not** start Phase 8. The next gate is the guarded baseline reconciliation contract:

```bat
RUN_ECHO_BASELINE_RECONCILIATION.cmd
```

It stops at the sealed owner-approval gate before any Echo Music mutation. `RUN_PHASE8_CONTRACT.cmd` remains dynamically blocked while the Echo working tree is dirty.

## Non-negotiable behavior

- No source mutation before a sealed contract and exact owner approval.
- No silent evidence truncation, unsafe decoding, or invented facts.
- No model-authored commands or direct mutation authority.
- No owner-repository closure until sandbox build and required device gates pass.
- No model-authored `GOAL_ACHIEVED`.
- No reuse of the implementation model as the independent reviewer.
- No modification of frozen V6.3 during installation.
- No protocol or transport failure without durable local evidence.
- No stale APK, wrong installed APK, missing restoration proof, or incomplete evidence may pass.

## Owner paths

- Echo Music: `C:\Users\91939\Downloads\Echo-Music-main\Echo-Music-main`
- Frozen V6.3: `C:\Users\91939\Documents\Evidence Collection on Agent\Agent`
- V7 installation: `C:\Users\91939\Documents\Evidence Collection on Agent\WorkspaceV7`
