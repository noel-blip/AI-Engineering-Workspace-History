# Operations

## Owner acceptance and installation

1. Start Ollama and confirm both models are installed:
   - `qwen2.5-coder:14b`
   - `qwen3.5:9b-q4_K_M`
2. From a fresh extracted release folder, run:

```bat
RUN_OWNER_ACCEPTANCE_AND_INSTALL.cmd
```

The launcher runs offline acceptance, role-specific real local-model protocol acceptance, transactional installation, and installed Echo Music read-only preflight. It exits on the first failed gate.

## Individual gates

```bat
RUN_OFFLINE_ACCEPTANCE.cmd
RUN_LOCAL_MODEL_ACCEPTANCE.cmd
powershell -NoProfile -ExecutionPolicy Bypass -File installer\INSTALL_WORKSPACE_V7.ps1
RUN_ECHO_PREFLIGHT.cmd
```

## Echo baseline reconciliation

Run:

```bat
RUN_ECHO_BASELINE_RECONCILIATION.cmd
```

The shipped request fails closed unless the exact recorded Git HEAD, complete status SHA-256, and four source-file SHA-256 values match. It authorizes exact-byte `ADOPT` only for the three existing artwork/Dolby files and permits a real modification only for removing the temporary diagnostic from `MainActivity.kt`. The first run performs UNDERSTAND and DECIDE and stops for exact owner approval.

Do not approve from the summary alone. Inspect the sealed target list, actions, hashes, candidate diff, desktop checks, device steps, documentation targets, risks, and exact `GOAL_ACHIEVED` condition.

## Phase 8 gate

`RUN_PHASE8_CONTRACT.cmd` reads the Echo Git working tree. It exits with code 20 while any tracked or untracked path is dirty. When the baseline is clean, it starts the shipped Phase 8 request. Do not bypass the clean-tree guard.

## Approve and resume

```bat
python main.py show-status --config examples\config\workspace.local-ollama.json --task <task-id>
python main.py approve-task --config examples\config\workspace.local-ollama.json --task <task-id> --phrase "APPROVE ..."
python main.py resume-task --config examples\config\workspace.local-ollama.json --task <task-id> --interactive-device
```

When device evidence is required and the phone is unavailable, resume the same task after connecting and unlocking the authorized phone. Do not create a replacement task.

## Exit codes

- `0`: success or `GOAL_ACHIEVED`
- `10`: ready for owner approval
- `11`: waiting for device verification
- `20`: evidence/model/contract blocker or resumable interruption
- `30`: deterministic failure
- `40`: usage error
