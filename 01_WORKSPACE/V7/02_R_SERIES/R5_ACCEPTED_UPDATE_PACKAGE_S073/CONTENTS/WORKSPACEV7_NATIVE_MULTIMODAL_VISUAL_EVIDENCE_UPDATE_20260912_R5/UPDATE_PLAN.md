# Native Multimodal Visual Evidence — R5 Transactional Update Plan

**Goal:** correct the live-vs-isolated release-test ownership mismatch exposed by R4, then install the already-proven native visual-evidence release under the same transactional safeguards.

## Evidence-driven R5 correction
The R4 pre-install candidate passed **366/366**, local-model acceptance, randomized spatial vision acceptance, and the real Poco screenshot probe. Atomic install then succeeded. During post-install verification, exactly one test failed: `test_release_contains_no_rejected_router_architecture_references`. Its implementation used `release_root.rglob("*")`, so on the live Workspace it inspected historical runtime task/build outputs that are explicitly outside the sealed release boundary. The isolated candidate contains only release-owned files, so the test passed there.

R4 then restored the exact old preimage and reported `ROLLBACK_VERIFICATION=PASS`.

R5 makes the smallest safe Workspace change:
- replace that recursive scan with a scan over paths listed in `RELEASE_MANIFEST.json`;
- add one regression test proving runtime outputs do not count as release architecture while a forbidden token in a manifest-owned file still fails;
- keep every native-vision source/config/device change otherwise byte-for-byte identical.

## Transactional lifecycle
1. Verify the sealed R5 package.
2. Run the production-shaped forward+rollback atomic-replace primitive probe.
3. Verify the exact August-5 live release and reject unknown state.
4. Copy exactly the sealed old release into an isolated stage and overlay the R5 candidate.
5. Run the authorized-device precheck.
6. Run **367/367** offline tests, local-model acceptance, randomized spatial vision, and real-device screenshot vision.
7. Re-verify the live preimage.
8. Back up only replaced files.
9. Install the sealed payload transactionally; release manifest last.
10. Repeat the complete installed gates. Any failure restores the sealed preimage and verifies rollback.
11. Seal success only if every gate passes.

## Scope
- Echo Music mutation: forbidden.
- Native-vision implementation: unchanged except the release-test ownership fix.
- Automatic task resume: disabled; no exact blocked task is sealed by this update.
- Runtime/task evidence remains preserved and is not deleted or rewritten.
- No unrelated refactor.

`GOAL_ACHIEVED=YES` is permitted only after every pre-install and post-install gate passes.
