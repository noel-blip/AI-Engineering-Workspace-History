# WorkspaceV7 Native Multimodal Visual Evidence — R2

This is a **small transactional update** for the sealed WorkspaceV7 August-5 baseline.

R2 contains the original native-Qwen3.5-vision candidate plus two evidence-driven corrections discovered during the failed R1 pre-install run:

1. `workspace.device_verify.find_adb()` now discovers the standard Windows user SDK at `%LOCALAPPDATA%\Android\Sdk\platform-tools\adb.exe`.
2. The PowerShell updater pre-creates every Python gate log and preserves native stderr before evaluating the process exit code, so a traceback cannot disappear.

No Echo Music files are modified. No production Workspace file is written until the exact old release, isolated candidate, full offline suite, local-model acceptance, randomized vision probe, and real-device vision probe all pass. Post-install failure rolls back.

## Before running
- Ollama must be running with the Workspace's existing required models.
- Exactly one authorized, unlocked Android device must be visible to ADB.
- Do not edit WorkspaceV7 while the updater runs.

Run `RUN_UPDATE.cmd`.

Success exists only when the launcher prints `GOAL_ACHIEVED=YES`.
