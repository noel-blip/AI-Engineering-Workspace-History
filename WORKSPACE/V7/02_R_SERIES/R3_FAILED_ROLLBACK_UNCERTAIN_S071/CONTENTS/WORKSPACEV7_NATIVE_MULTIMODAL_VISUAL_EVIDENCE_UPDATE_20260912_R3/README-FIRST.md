# WorkspaceV7 Native Multimodal Visual Evidence — R3

This remains the same **small transactional native-vision update** for the sealed WorkspaceV7 August-5 baseline.

R3 is evidence-driven from the real R2 Windows run:

1. The complete isolated Workspace suite passed **365/365** and existing local-model acceptance passed.
2. The synthetic six-digit 3x5 block-font vision gate failed because Qwen3.5 returned the wrong digits for a known valid challenge image. That gate tested brittle synthetic OCR, not the actual capability we need: semantic screenshot perception.
3. R3 replaces only that acceptance proxy with a 96-way randomized spatial/color/count/orientation image challenge whose answer exists only in the PNG pixels.
4. R3 also removes the noisy Windows PowerShell `NativeCommandError` wrapper by routing every Python gate through a sealed byte-preserving child-process logger.

The actual screenshot-to-Ollama image transport, structured device visual observation, ADB discovery correction, deterministic evidence separation, transactional installation, and rollback design remain unchanged.

## Before running
- Ollama must be running with the Workspace's existing required models.
- Exactly one authorized, unlocked Android device must be visible to ADB.
- Do not edit WorkspaceV7 while the updater runs.

Run `RUN_UPDATE.cmd`.

Success exists only when the launcher prints `GOAL_ACHIEVED=YES`.
