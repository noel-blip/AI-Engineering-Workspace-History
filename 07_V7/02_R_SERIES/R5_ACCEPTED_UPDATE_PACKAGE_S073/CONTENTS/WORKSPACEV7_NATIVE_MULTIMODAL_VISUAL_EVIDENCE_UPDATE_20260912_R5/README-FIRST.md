# WorkspaceV7 Native Multimodal Visual Evidence — R5

R5 keeps the native-vision implementation proven by the R4 pre-install run and fixes one **existing release-test scoping defect** exposed only after the candidate was installed into the real WorkspaceV7 tree.

The real R4 run proved:
- package integrity and atomic-replace primitive;
- exact old WorkspaceV7 preimage and safe R3-residue cleanup;
- **366/366** isolated tests;
- both local-model routes;
- randomized 96-way spatial vision;
- real Poco screenshot vision;
- transactional installation of all 12 payload files.

The installed suite then failed only `test_release_contains_no_rejected_router_architecture_references`. That test recursively scanned the entire live Workspace root, including `runtime/tasks/.../app/build/...` historical Android build artifacts. The isolated candidate did not contain runtime outputs, so the same test passed pre-install. R4 correctly rolled the live Workspace back and verified the exact August-5 release.

R5 changes only the release-architecture test scope: it now scans **only files owned by `RELEASE_MANIFEST.json`**, matching the release verifier's actual ownership boundary. A regression test proves that a forbidden legacy token under `runtime/` is ignored while the same token in a sealed release-owned file is still detected.

The native-vision implementation is otherwise byte-for-byte identical to R4/R3. Echo Music remains out of scope.

## Before running
- Ollama must be running with the Workspace's required models.
- Exactly one authorized, unlocked Android device must be visible to ADB.
- Do not edit WorkspaceV7 while the updater runs.

Run `RUN_UPDATE.cmd`.

Success exists only when the launcher prints `GOAL_ACHIEVED=YES`.
