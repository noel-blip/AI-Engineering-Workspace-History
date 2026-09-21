# AI Engineering Workspace V7 — Gate 4 Guarded Evidence-Expansion Correction Candidate

Evidence-first, local-only engineering controller for Echo Music and other Git-backed Android projects.

## Certification position

Gate 3 remains owner-accepted and closed. The prior Gate 4 exact-key release passed 218/218 owner Windows tests, both real local Ollama probes, transactional installation, installed-copy verification, Echo Music read-only preflight, and `OWNER_ACCEPTANCE: PASS`.

The next real baseline-reconciliation run passed exact-key selection but failed closed in `UNDERSTAND`: deterministic two-hop symbol expansion from all 24 selected files produced 317 files, exceeding the configured 80-file boundary. The byte boundary was not exceeded. No contract, approval, phase completion, build, commit, device action, or Echo mutation occurred.

This candidate applies one bounded correction:

- guarded/ADOPT tasks use only their exact owner paths as symbol-expansion roots;
- guarded expansion is one direct hop and is not recursive;
- model-selected files and controller-required documents remain complete evidence but cannot expand unrelated subsystem graphs;
- general tasks without explicit owner paths retain existing two-hop exploration;
- existing 80-file and 16 MiB limits remain unchanged and fail closed;
- three regressions raise the complete suite to 221 tests.

A replay against the preserved real Echo inventory and exact model response reduces the observed evidence set from 317 files to 63 files and 1,591,411 bytes.

## Architecture

All model work goes directly to local Ollama at `127.0.0.1:11434`.

- `qwen2.5-coder:14b` — evidence selection, fact extraction, decision, independent review.
- `qwen3.5:9b-q4_K_M` — candidate implementation.

Lifecycle:

```text
UNDERSTAND → DECIDE → owner approval → EXECUTE → BUILD & VERIFY → EVALUATE → LEARN
```

## Owner installation and Gate 4 rerun

Close terminals or editors inside the installed `WorkspaceV7` directory. From a fresh extraction, run:

```bat
powershell -NoProfile -ExecutionPolicy Bypass -File "installer\INSTALL_WORKSPACE_V7.ps1"
```

After `INSTALLATION_ACCEPTANCE: PASS`, run:

```bat
call "C:\Users\91939\Documents\Evidence Collection on Agent\WorkspaceV7\RUN_ECHO_PREFLIGHT.cmd"
cd /d "C:\Users\91939\Documents\Evidence Collection on Agent\WorkspaceV7"
RUN_ECHO_BASELINE_RECONCILIATION.cmd
```

The reconciliation must stop at `READY_FOR_OWNER_APPROVAL`. Do not approve, build, install an APK, connect the phone, or start Phase 8 until the sealed contract is reviewed.

## Non-negotiable boundaries

- No Echo mutation before a sealed contract and exact owner approval.
- No limit increase or source truncation to bypass evidence failures.
- No cloud provider, API key, router service, or external repository access.
- No runtime claim without preserved evidence.
