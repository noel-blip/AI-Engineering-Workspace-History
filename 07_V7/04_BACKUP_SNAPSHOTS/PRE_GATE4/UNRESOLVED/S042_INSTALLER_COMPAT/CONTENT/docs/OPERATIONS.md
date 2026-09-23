# Operations

## 1. Install and verify

Extract the release ZIP. From CMD:

```bat
powershell -NoProfile -ExecutionPolicy Bypass -File installer\INSTALL_WORKSPACE_V7.ps1
```

The installer targets a separate V7 folder, verifies the release manifest, runs the offline suite, and rolls back its own destination on failure. It does not touch V6.3 or Echo Music.

## 2. Read-only Echo preflight

From the installed V7 folder:

```bat
RUN_ECHO_PREFLIGHT.cmd
```

This reads Git state, wrapper presence, and existing artifact metadata only. It performs no provider call, build, install, or source mutation.

## 3. Configure providers

Copy:

```text
examples\config\workspace.omniroute-and-ollama.json
```

to an owner-controlled configuration file. Replace the three model placeholders with model IDs that have independently passed tiny structured-JSON tests. Create an OmniRoute endpoint key and set it only in the current PowerShell/CMD environment as `OMNIROUTE_API_KEY`.

The template routes local Ollama only for selection/facts. Decision, implementation, and review require tested stronger actual model IDs, with review distinct from every implementation model. Keep `allowed_actual_models` synchronized with tiny protocol-test evidence.

## 4. Start a task

```bat
python main.py run-task ^
  --config C:\path\workspace.json ^
  --profile examples\projects\echo-music.json ^
  --request examples\requests\echo-phase8-technical-metadata.json
```

Expected safe stop:

```text
READY_FOR_OWNER_APPROVAL
```

Review:

- `runtime\tasks\<task-id>\evidence`
- `decision\decision.json`
- `decision\review.json`
- `candidate\files`
- `contract\sealed-contract.json`

## 5. Approve

Use only the phrase printed by `show-status`:

```bat
python main.py approve-task --config C:\path\workspace.json --task <task-id> --phrase "APPROVE ..."
```

## 6. Resume

```bat
python main.py resume-task --config C:\path\workspace.json --task <task-id>
```

When device evidence is required and the phone is unavailable, the task stops at `WAITING_FOR_DEVICE_VERIFICATION`. Connect/unlock the authorized phone and resume the same task. Do not create another task or patch.

## 7. Verify evidence

```bat
python main.py verify-evidence --archive runtime\evidence_bundles\<task-id>.zip
```

## Exit codes

- `0`: command succeeded or task reached `GOAL_ACHIEVED`.
- `10`: contract ready for owner approval.
- `11`: waiting for exact device verification.
- `20`: evidence/provider/quota/contract blocker or resumable interruption.
- `30`: deterministic failure.
- `40`: CLI usage error.

## Resume discipline

Resume the same task ID. UNDERSTAND reuses only chunk checkpoints whose source-chunk hash still matches. DECIDE reuses only target checkpoints bound to the same decision and before hash. Closure resume accepts only the exact sealed direct-child commit. Any drift blocks rather than replaying a side effect.

## Workspace policy

The top-level configuration may set `apply_verified_state` or `commit_verified_state` to `false`. A request cannot override those prohibitions. This is the recommended mode for provider smoke tests and initial disposable-project acceptance.
