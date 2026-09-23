# AI Engineering Workspace V7 — Local-Only Consolidated Candidate

Evidence-first engineering controller for Echo Music and other Git-backed Android projects.

## Architecture decision

This release is **local-only**. All model work is sent directly to the owner's Ollama server at `127.0.0.1:11434`.

Configured models:

- `qwen2.5-coder:14b` — evidence selection, fact extraction, bounded decision, independent review.
- `qwen3.5:9b-q4_K_M` — candidate implementation.

Implementation and review are mechanically required to use different model IDs. No credentials, routing server, remote model integration, or model-launched process is part of this release.

## Engineering lifecycle

```text
UNDERSTAND → DECIDE → owner approval → EXECUTE → BUILD & VERIFY → EVALUATE → LEARN
```

Models may select evidence, extract validated facts, make a bounded decision, propose exact candidate bytes, and review the candidate. They never receive repository, Git, Gradle, APK, ADB, or shell authority. Deterministic Python code enforces those operations.

## Start here

From a fresh extraction on Windows:

```bat
RUN_OWNER_ACCEPTANCE_AND_INSTALL.cmd
```

That one launcher performs, in order:

1. release verification and the full offline suite;
2. real structured-JSON checks against both configured Ollama models;
3. transactional installation into the separate `WorkspaceV7` folder;
4. installed Echo Music read-only preflight.

It stops immediately on the first failed gate.

## Non-negotiable behavior

- No source mutation before a sealed contract and exact owner approval.
- No silent evidence truncation or invented facts.
- No model-authored commands or direct mutation authority.
- No owner-repository closure until sandbox build and required device gates pass.
- No model-authored `GOAL_ACHIEVED`.
- No reuse of the implementation model as the independent reviewer.
- No modification of frozen V6.3 during installation.

## Owner paths

- Echo Music: `C:\Users\91939\Downloads\Echo-Music-main\Echo-Music-main`
- Frozen V6.3: `C:\Users\91939\Documents\Evidence Collection on Agent\Agent`
- V7 installation: `C:\Users\91939\Documents\Evidence Collection on Agent\WorkspaceV7`

See `docs/OPERATIONS.md` and `OFFLINE_ACCEPTANCE_REPORT.json` for exact gates and current evidence.
