# AI Engineering Workspace V7 — Gate 4 Invalid-Contract Rejection Boundary Correction Candidate

Local-only, evidence-first engineering controller for Echo Music.

## Exact owner-review failure now resolved

The previous Gate-4 run safely stopped at `READY_FOR_OWNER_APPROVAL`, but independent
review of the exact sealed contract proved it was not safe to approve:

- MainActivity target-002 deleted lines 462–463, removing both the temporary `Log.d`
  and the required closing brace of `LaunchedEffect(enableHighRefreshRate)`.
- The contract after hash matched the destructive two-line deletion.
- A duplicated goal criterion was truncated to `blocks rather than g`.
- Device proof was reduced to one `launch_activity` step despite the exact grouped
  artwork/Dolby/Collector runtime criterion.

No approval was entered and Echo Music was not modified.

## Smallest safe correction

- The controller identifies the one exact diagnostic line from the owner goal and current
  source. The implementation schema allows only line 462 → line 462 with an empty
  replacement; widened ranges fail before candidate materialization.
- The semantic sealer independently rejects structural-line deletion, overlap, drift and
  nonempty replacement.
- DECIDE may return only the owner's exact success criteria; truncation/paraphrase fails.
- Final contract success criteria are copied from the task request.
- Exact owner device criteria become controller-owned required manual observations in
  addition to deterministic launch and health checks.
- `reject-contract` can archive only the exact known unapproved contract after verifying
  the full Git baseline and target hashes. It preserves all UNDERSTAND evidence and
  reopens only DECIDE in the same durable task.
- The single-session launcher passes acceptance, installs transactionally, rejects the
  exact unsafe contract, and resumes the same task. It stops on any mismatch.

The expected safe MainActivity after SHA-256 is:

`3fa562336c8bc0fb6a6a0952fdb9b9a67fc13e131f759283083b8efb91d76818`

## Permanent continuity documentation

This release includes detailed Gate 1–8, Workspace-file, release/failure, Echo Phase
1–10, source, conflict, governance and current-state records. A complete Echo documentation
draft maps all 1,271 files collected from the owner repository. The draft stays inside
Workspace until Gate 5 closes; it must be added to Echo later as a separate documentation-only
task so the protected baseline is not invalidated.

## Owner action

From a fresh extraction, double-click only:

```bat
RUN_OWNER_ACCEPTANCE_INSTALL_AND_RESUME_BASELINE.cmd
```

The launcher must pass all 292 offline tests and both real local-model probes before
transactional installation. It then archives the exact rejected contract and resumes the
same task at DECIDE without repeating UNDERSTAND.

Stop again at:

```text
BASELINE_RECONCILIATION: READY_FOR_OWNER_APPROVAL
```

Do not enter an approval phrase until the newly sealed contract is independently collected
and reviewed. It must delete MainActivity line 462 only, preserve line 463, carry the full
owner success criteria, and contain the grouped device obligation.

## Rejection-loader correction

The first owner run of the semantic-correction candidate proved one additional Workspace defect: `reject-contract` used the normal execution loader, so the known semantically invalid contract failed semantic validation before exact-hash archival. This release separates seal-only rejection loading from full approval/execution loading. Full semantic validation remains mandatory everywhere except the exact unapproved pre-execution rejection path.

The owner launcher must now pass all **292** tests before installation.
