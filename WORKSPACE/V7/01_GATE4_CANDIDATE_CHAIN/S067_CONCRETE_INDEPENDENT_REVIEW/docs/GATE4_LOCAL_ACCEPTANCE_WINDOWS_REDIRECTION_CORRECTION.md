# Gate 4 Local-Acceptance Windows Redirection Correction

## Exact evidence

The model-switch-order candidate passed **249/249 offline tests**. The owner launcher then failed before any local-model probe because `RUN_LOCAL_MODEL_ACCEPTANCE.cmd` passed the literal text `2^>^&1` into PowerShell. PowerShell rejected the caret-escaped ampersand during parsing.

Installation and baseline reconciliation did not start. The currently installed Workspace, Echo Music repository, and the completed 49 checkpoints / 207 facts were untouched.

## Previously missing

The prior static launcher test verified streaming, logging, and exit-code preservation, but did not verify the exact CMD-to-PowerShell redirection syntax. That allowed a Windows-only parser defect to pass offline acceptance.

## Smallest correction

Only the launcher fragment changes:

```text
2^>^&1 | Tee-Object
```

to:

```text
2>&1 | Tee-Object
```

The PowerShell command is already enclosed in double quotes, so CMD does not require caret escapes there. A regression test now requires the correct fragment and rejects the proven bad fragment.

## Preserved boundaries

No provider logic, model order, timeout, task runtime, checkpoint identity, installer behavior, Echo Music source, Git state, build command, device policy, or approval contract changes.

## Exact success condition

The candidate is accepted only when offline acceptance passes, local-model acceptance actually starts and completes, installation reports `RUNTIME_PRESERVATION: PASS`, owner acceptance passes, and the existing task resumes directly at DECIDE without new real Echo UNDERSTAND work.
