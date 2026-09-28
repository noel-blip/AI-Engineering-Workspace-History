# Native Multimodal Visual Evidence + Windows ADB Discovery — R2 Update Plan

**Goal:** Add genuine Qwen3.5 screenshot vision to WorkspaceV7 while preserving deterministic evidence, and correct the proven Windows ADB discovery defect that blocked R1.

## Transactional lifecycle
1. Verify the update package and all control/payload hashes.
2. Verify the exact sealed August-5 WorkspaceV7 preimage.
3. Copy exactly that sealed release into an isolated temporary stage.
4. Overlay the candidate payload and verify the new release manifest.
5. Run the authorized-device precheck. ADB discovery checks PATH, configured SDK roots, and `%LOCALAPPDATA%\Android\Sdk`.
6. Run the complete isolated offline suite with **365 tests**, existing local-model acceptance, randomized image-only Qwen3.5 vision acceptance, and a real-device screenshot vision probe.
7. Re-verify the live preimage after the long gates.
8. Back up only files that will be replaced.
9. Install each sealed payload file transactionally, with per-file precondition and post-write hashes; publish the release manifest last.
10. Repeat complete installed gates. Any post-install failure triggers rollback and release verification.

## Scope
- Echo Music mutation: forbidden.
- Automatic task resume: disabled because no exact blocked task identity is sealed by this capability update.
- Existing screenshot integrity, UIAutomator, ADB state, MediaSession, logcat, evidence provenance, and six-phase architecture remain authoritative deterministic channels.
- Vision output is semantic evidence, not deterministic ground truth.

## R2-only corrections
- Add one regression test proving `%LOCALAPPDATA%\Android\Sdk\platform-tools\adb.exe` discovery.
- Preserve complete native Python stderr/stdout into each gate log even under Windows PowerShell `ErrorActionPreference=Stop`.
- No unrelated refactor.

`GOAL_ACHIEVED=YES` is permitted only after every pre-install and post-install gate passes.
