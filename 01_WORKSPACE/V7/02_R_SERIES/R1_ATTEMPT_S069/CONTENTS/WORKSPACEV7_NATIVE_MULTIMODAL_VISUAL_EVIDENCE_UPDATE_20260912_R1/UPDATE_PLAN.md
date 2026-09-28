# WorkspaceV7 Native Multimodal Visual Evidence — Transactional Update Plan

**Goal:** Add genuine screenshot-pixel input to the existing local Ollama/Qwen3.5 path and persist strict structured visual evidence without weakening deterministic verification.

**Architecture:** The current screenshot/PNG integrity path stays authoritative for bytes, dimensions, hashes, ADB/UI state, and other deterministic facts. The new visual layer attaches the exact PNG bytes to Ollama `/api/chat`, validates a closed response schema, and labels the result semantic evidence rather than ground truth. No Echo Music source file is modified by this update.

## Transaction

1. Verify this update package and the exact live WorkspaceV7 release preimage.
2. Require exactly one authorized ADB device before spending time on full acceptance.
3. Copy only the sealed current release files into an isolated stage and overlay the candidate payload.
4. Verify candidate release integrity and Python compilation.
5. Run the complete isolated offline test suite and require exactly 364 tests.
6. Run all existing local-model protocol acceptance.
7. Run a randomized image-only Qwen3.5 challenge whose answer exists only in PNG pixels.
8. Run a real Android screenshot → Qwen3.5 → structured-observation probe with deterministic screenshot/UI/window provenance.
9. Re-verify the live preimage after the long gates, then back up only files that will be replaced.
10. Install changed/new files atomically, re-checking each exact live precondition immediately before its write, with the release manifest installed last.
11. Re-run release verification, the complete 364-test suite, all local-model acceptance, randomized vision, and the real-device visual probe.
12. On any post-install failure, restore every replaced file, remove every created file, verify the old release, and stop.
13. Print `GOAL_ACHIEVED=YES` only after all gates pass. No old Echo task is automatically resumed because this update does not seal a specific currently blocked task identity.
