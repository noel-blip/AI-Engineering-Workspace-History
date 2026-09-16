# AI Engineering Workspace v6.1.0 — Read This First

## What changed

v6.1.0 is a **complete consolidated replacement** for v6.0.2. It is not an overlay patch.

The real v6.0.2 Phase 8 analysis proved that the model-selection path was still sending an unreliable repository index:

- 1,463 entries;
- 242,863 prompt bytes;
- 45 localized `strings.xml` duplicates near the front;
- a directly relevant UI file at rank 1,153;
- two 400-second idle timeouts.

A separate diagnostic proved the same installed model and exact Workspace structured protocol can answer a tiny request correctly. Therefore, v6.1.0 changes the source-selection input path instead of changing Echo Music or blaming the model without evidence.

## Plain-language design

The Workspace still has two strict lanes:

1. **Read-only analysis** — investigates and creates one evidence ZIP. It cannot edit Echo Music, build, use ADB, repair code, or commit Git changes.
2. **Immutable execution** — applies only a separately reviewed sealed contract containing exact final file contents, hashes, build tasks, artifacts, checks, rollback, and `GOAL_ACHIEVED` rules.

## New bounded source-selection path

1. Keep the complete eligible repository inventory as evidence.
2. Search paths and bounded file contents deterministically.
3. Promote canonical project documents, base resources, build contracts, and files that reference relevant implementation symbols.
4. Exclude duplicate localized `strings.xml` variants unless localization is explicitly requested.
5. Keep at most 180 model-visible candidates.
6. Refuse to call the model if the exact prompt exceeds 96 KiB.
7. Record prompt size, candidate count, model metadata, response, and errors for every attempt.

The model no longer receives the raw full repository index.

## Install

1. Extract the release ZIP outside the active `Agent` folder.
2. Open the extracted `Agent` folder.
3. Double-click `INSTALL_WORKSPACE_V6.cmd`.
4. Candidate compilation, 33 acceptance tests, and manifest verification run before the active folder is replaced.
5. Existing `config.json`, `runtime/state`, and `workspace_logs` are preserved.
6. The installed copy is compiled, tested, and verified again.
7. Any failed post-install gate restores the previous active Workspace.

Active path:

```text
C:\Users\91939\Documents\Evidence Collection on Agent\Agent
```

## Next production step

After the installer reports `INSTALLATION SUCCESSFUL`, run only:

```text
RUN_PHASE8_READ_ONLY_ANALYSIS.cmd
```

Do not run an immutable execution contract. Upload the resulting analysis ZIP or preserve the complete failure output.

## Evidence boundary

**Proved offline:** compilation, 33 acceptance scenarios, bounded candidate discovery, exact prior failure-shape replay, prompt hard limit, full-inventory preservation, no full-index model call, immutable execution safety, rollback, device gating, Git closure, Windows launcher contract, CRLF byte identity, release manifest, fresh-ZIP validation, and transactional installer rehearsal.

**Not yet proved:** successful v6.1.0 installation on the user's Windows laptop or a successful real Phase 8 analysis using the local Qwen model. Those require the next controlled production run.
