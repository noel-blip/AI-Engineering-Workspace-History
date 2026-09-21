# AI Engineering Workspace V7 — Gate 4 Fact-Response Protocol Correction Candidate

Evidence-first, local-only engineering controller for Echo Music and other Git-backed Android projects.

## Certification position

Gate 3 remains owner-accepted and closed. The guarded evidence-expansion release installed transactionally, passed 221/221 installed-copy tests, and passed the installed Echo Music read-only preflight. The real baseline reconciliation then progressed past exact-key selection and the 80-file evidence boundary, producing 63 complete files / 1,591,411 bytes.

The run failed closed on its first fact-extraction call for `CHANGELOG.md`. The local model returned a JSON `facts` array containing one prose string. The provider accepted that payload because the array item schema was unconstrained; the downstream evidence validator rejected it before any fact checkpoint, contract, approval, build, commit, or Echo mutation.

This candidate applies one bounded correction:

- every fact item is a closed object with exactly `start_record`, `end_record`, and `claim`;
- record numbers are dynamically bounded to the exact current chunk;
- empty claims and extra fields are rejected at the provider boundary;
- facts calls explicitly request an 8,192-token local context instead of the observed default ~2K context;
- one bounded same-model repair retry remains available;
- four regressions raise the complete suite to 225 tests.

The preserved real response is rejected by the corrected local contract with `Provider value facts[0] must be object.`

## Architecture

All model work goes directly to local Ollama at `127.0.0.1:11434`.

- `qwen2.5-coder:14b` — evidence selection, fact extraction, decision, independent review.
- `qwen3.5:9b-q4_K_M` — candidate implementation.

Lifecycle:

```text
UNDERSTAND → DECIDE → owner approval → EXECUTE → BUILD & VERIFY → EVALUATE → LEARN
```

## Owner installation and Gate 4 rerun

Close terminals or editors inside the installed `WorkspaceV7` directory. From a fresh extraction, run:

```bat
powershell -NoProfile -ExecutionPolicy Bypass -File "installer\INSTALL_WORKSPACE_V7.ps1"
```

After `INSTALLATION_ACCEPTANCE: PASS`, run:

```bat
call "C:\Users\91939\Documents\Evidence Collection on Agent\WorkspaceV7\RUN_ECHO_PREFLIGHT.cmd"
cd /d "C:\Users\91939\Documents\Evidence Collection on Agent\WorkspaceV7"
RUN_ECHO_BASELINE_RECONCILIATION.cmd
```

The reconciliation must stop at `READY_FOR_OWNER_APPROVAL`. Do not approve, build, install an APK, connect the phone, or start Phase 8 until the sealed contract is reviewed.

## Non-negotiable boundaries

- No Echo mutation before a sealed contract and exact owner approval.
- No schema loosening, limit increase, or source truncation to bypass evidence failures.
- No cloud provider, API key, router service, or external repository access.
- No runtime claim without preserved evidence.

Construction certification: `python -m compileall -q workspace tests` passed, and all 225 discovered tests passed exactly once across three isolated non-overlapping batches. Owner Windows installation and the real baseline rerun remain pending.
