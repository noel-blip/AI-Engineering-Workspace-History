# Native Multimodal Visual Evidence — R4 Transactional Update Plan

**Goal:** safely recover from the R3 installer-control failure, prove the Windows atomic-replace primitive before any live write, and install the already-verified R3 native visual-evidence release only after every gate passes.

## Evidence-driven R4 correction
The real R3 run proved the candidate through the complete **366/366** offline suite, existing local-model acceptance, randomized 96-way spatial vision acceptance, and a real Poco screenshot vision probe. The live preimage was re-verified and a sealed backup was created. At the first replacement, `[IO.File]::Replace($TempDestination, $Destination, $null)` failed with `The path is not of a legal form.` The rollback path used the same call and failed identically. The updater therefore correctly reported `LIVE_WORKSPACE_STATE=UNKNOWN_REQUIRES_EVIDENCE_REVIEW`.

The root cause is the Windows PowerShell 5.1/.NET interop boundary: a bare `$null` bound to a .NET `string` parameter becomes an empty string. `File.Replace` accepts a true null backup path from .NET callers, but an empty string is an illegal path.

R4 does not change the Workspace candidate. It changes only installer control behavior:
- use a real same-directory transient backup path for `File.Replace`;
- test that exact primitive forward and backward in an isolated evidence directory before live-state handling;
- prove all 12 update-owned destinations are still the sealed preimage/absence state before any residue cleanup;
- validate and remove only known R3 temp suffixes with exact expected hashes and sizes;
- then run the ordinary exact release verifier.

## Transactional lifecycle
1. Verify the complete sealed R4 package.
2. Run a production-shaped atomic replacement + rollback probe outside WorkspaceV7.
3. Prove exact old destination state, validate any known failed-R3 temp residues, remove only verified residues, and verify the exact August-5 release.
4. Copy exactly that sealed release into an isolated temporary stage and overlay the unchanged R3 candidate.
5. Run the authorized-device precheck.
6. Run **366/366** offline tests, existing local-model acceptance, randomized spatial vision acceptance, and real-device screenshot vision.
7. Re-verify the live preimage after the long gates.
8. Back up only replaced files.
9. Install the sealed payload using the proven atomic-replace primitive, with per-file precondition and post-write hashes; release manifest last.
10. Repeat the complete installed gates. Any post-install failure uses the same proven primitive to restore the sealed backup, then verifies the exact old release.
11. Seal success evidence only if every gate passes.

## Scope
- Echo Music mutation: forbidden.
- Native-vision payload and target release: unchanged from R3.
- Automatic task resume: disabled because no exact blocked task identity is sealed by this capability update.
- Unknown live state never gets overwritten or auto-normalized.
- No unrelated refactor.

`GOAL_ACHIEVED=YES` is permitted only after every pre-install and post-install gate passes.
