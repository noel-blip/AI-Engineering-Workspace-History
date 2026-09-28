# AI Engineering Workspace v6.0.2 — Read This First

## What this release is

v6 is a **clean consolidated replacement**, not another overlay patch.

It separates engineering into two lanes:

1. **Read-only analysis lane** — local Qwen models may select complete evidence and produce a grounded, bounded decision. This lane cannot write project source, build the app, use ADB, repair code, or commit anything. Its output is one evidence ZIP for owner/architect review.
2. **Immutable execution lane** — execution accepts only a separately prepared, owner-approved JSON contract. The contract already contains the complete final text of every approved target, exact before/after SHA-256 values, complete supporting-source hashes, exact Gradle tasks, expected artifacts, verification rules, rollback rules, and the exact `GOAL_ACHIEVED` condition. Qwen may approve or block the complete package during code review, but it cannot generate or repair source.

The old failure pattern was:

> partial context → model guesses implementation → one symptom is patched → another adjacent failure appears

The v6 pattern is:

> complete evidence → explicit owner decision → one sealed change → complete-context review → exact build → deterministic verification → one grouped phone block only when required → target-only commit or full rollback

## Plain-language terminology

- **Manifest:** the release inventory. It lists every managed file, size, and checksum so mixed-version files cannot hide inside an installation.
- **Checksum / SHA-256:** a file fingerprint. Different content produces a different fingerprint.
- **Immutable contract:** a sealed blueprint containing the exact approved final files. The Workspace is not allowed to improvise.
- **Transaction:** all approved work succeeds, or the Workspace restores the pre-run targets and generated artifacts.
- **Acceptance test:** an offline rehearsal in temporary Git repositories. It proves a specific Workspace mechanism; it does not prove Echo Music runtime behavior.
- **Production replay:** the exact real Windows path, current Echo repository state, installed Ollama models, actual Gradle command, produced APK, and grouped phone evidence when required.

## Install without touching the active Agent early

**v6.0.2 correction:** the no-argument Windows launcher from v6.0.1 is retained because the user's exact run proved it reaches candidate validation. v6.0.2 fixes the newly observed Windows byte-identity failures: CRLF target hashes are computed from real bytes, and selected source is packaged byte-for-byte without CRCRLF corruption.

1. Extract the release ZIP anywhere **outside** the active `Agent` folder.
2. Open the extracted `Agent` folder and double-click `INSTALL_WORKSPACE_V6.cmd`.
3. The installer compiles and tests the candidate before moving the active folder.
4. Existing `config.json`, `runtime/state`, and `workspace_logs` are preserved.
5. The installed copy is compiled, tested, and manifest-verified again.
6. A failed post-install check restores the previous `Agent` directory automatically.

The active path remains:

```text
C:\Users\91939\Documents\Evidence Collection on Agent\Agent
```

## Start the Workspace

```bat
cd /d "C:\Users\91939\Documents\Evidence Collection on Agent\Agent"
python main.py
```

Natural-language input starts only the read-only lane.

## Exact next production milestone

After transactional installation and validation, run the Phase 8 request through the **read-only analysis lane only**:

```text
RUN_PHASE8_READ_ONLY_ANALYSIS.cmd
```

Upload the resulting `ANALYSIS-PACKAGE-....zip` for owner/architect review. Do not execute an Echo Music source change until that package proves the complete target/evidence boundary and a separate immutable contract has been reviewed.

## What is proved now, and what is not

**Proved offline by 29 acceptance tests:** clean release topology, immutable contract rejection rules, exact create/replace transactions, complete-context review, real wall-clock build timeout, source/artifact rollback, deterministic verification, scope drift detection, target-only Git closure for modified and newly created files, preservation of unrelated staged work, read-only analysis packaging, direct stateless Ollama protocol handling, device deferral, non-interactive device rejection before ADB, interactive owner observations, crash override, phone-setting restoration, path anchoring, and transactional installer rollback.

**Not yet proved:** successful v6.0.2 installation on the user's Windows machine, live responses from the installed Qwen/Ollama stack, exact Phase 8 evidence selection, the real Echo Music Gradle build, the produced APK, or phone runtime. Those require the controlled production replay above.
