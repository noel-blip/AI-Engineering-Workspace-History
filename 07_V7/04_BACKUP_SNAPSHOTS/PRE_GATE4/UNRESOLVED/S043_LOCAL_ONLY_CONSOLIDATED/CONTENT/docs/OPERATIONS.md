# Operations

## Owner acceptance and installation

1. Start Ollama and confirm both models are installed:
   - `qwen2.5-coder:14b`
   - `qwen3.5:9b-q4_K_M`
2. From a fresh extracted release folder, run:

```bat
RUN_OWNER_ACCEPTANCE_AND_INSTALL.cmd
```

The launcher runs offline acceptance, real local-model protocol acceptance, transactional installation, and installed Echo Music read-only preflight. It exits on the first failed gate.

## Individual gates

```bat
RUN_OFFLINE_ACCEPTANCE.cmd
RUN_LOCAL_MODEL_ACCEPTANCE.cmd
powershell -NoProfile -ExecutionPolicy Bypass -File installer\INSTALL_WORKSPACE_V7.ps1
RUN_ECHO_PREFLIGHT.cmd
```

`RUN_ECHO_PREFLIGHT.cmd` reads Git state, wrapper presence, and existing artifact metadata only. It does not call a model, build, install an APK, or modify Echo Music.

## Echo Music task gate

`RUN_PHASE8_CONTRACT.cmd` intentionally fails closed while the current Echo Music working tree remains an unresolved dirty baseline. Do not bypass this guard. The next engineering milestone is a separate evidence-backed baseline reconciliation, not Phase 8.

## Approve and resume

```bat
python main.py show-status --config examples\config\workspace.local-ollama.json --task <task-id>
python main.py approve-task --config examples\config\workspace.local-ollama.json --task <task-id> --phrase "APPROVE ..."
python main.py resume-task --config examples\config\workspace.local-ollama.json --task <task-id>
```

When device evidence is required and the phone is unavailable, resume the same task after connecting and unlocking the authorized phone. Do not create a replacement task.

## Exit codes

- `0`: success or `GOAL_ACHIEVED`
- `10`: ready for owner approval
- `11`: waiting for device verification
- `20`: evidence/model/contract blocker or resumable interruption
- `30`: deterministic failure
- `40`: usage error
