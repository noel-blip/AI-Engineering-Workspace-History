# WorkspaceV7 Native Multimodal Visual Evidence — R4

R4 keeps the exact R3 Workspace payload and target release. It repairs only the transactional installer control path after the real R3 Windows run proved the candidate itself through **366/366** offline tests, local-model acceptance, the randomized spatial vision challenge, and the real Poco screenshot vision probe.

The R3 install then failed before the first replacement because Windows PowerShell 5.1 converted the `$null` third argument of `[IO.File]::Replace(...)` into an empty string. `.NET File.Replace` rejected that empty backup path as illegal, and the rollback path repeated the same call.

R4 therefore:

1. Uses a real same-directory transient backup path for every `File.Replace` call; no nullable PowerShell-to-.NET string interop is used.
2. Runs a production-shaped forward **and rollback** atomic-replace probe in the package evidence directory before touching WorkspaceV7.
3. Before cleaning anything from the failed R3 attempt, proves every update-owned live destination is still the exact sealed August-5 preimage.
4. Removes only recognized R3 temp files whose hashes and sizes exactly match either the sealed candidate or sealed preimage. Unknown or partially installed state fails closed.
5. Re-runs the normal exact release verification, isolated 366-test/model/device gates, backup, install, and complete post-install gates.

The native-vision payload itself is byte-for-byte identical to R3. Echo Music remains out of scope.

## Before running
- Ollama must be running with the Workspace's existing required models.
- Exactly one authorized, unlocked Android device must be visible to ADB.
- Do not manually delete the R3 `.native-vision-update-tmp` / `.rollback-tmp` files; R4 validates them before cleanup.
- Do not edit WorkspaceV7 while the updater runs.

Run `RUN_UPDATE.cmd`.

Success exists only when the launcher prints `GOAL_ACHIEVED=YES`.
