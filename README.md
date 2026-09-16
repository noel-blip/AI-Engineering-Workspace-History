# AI Engineering Workspace V7 — Gate 4 Evidence-Selection Protocol Correction Candidate

Evidence-first, local-only engineering controller for Echo Music and other Git-backed Android projects.

## Certification position

Gate 3 is owner-accepted and closed: 209/209 Windows tests, both real local Ollama structured-protocol probes, transactional installation, installed-copy certification, Echo Music read-only preflight, and `OWNER_ACCEPTANCE: PASS` all succeeded.

The first guarded Echo baseline-reconciliation run then failed closed in `UNDERSTAND`. The selector copied candidate relevance signals such as `content:all` and `path:music` into a free-form `missing_evidence` array. The shipped baseline request also used semantic topics (`artwork`, `audio`, `navigation`, `diagnostic`) where the controller expected its closed evidence-role taxonomy. No contract was created and Echo Music was not modified.

This candidate consolidates the complete Gate 4 selection-boundary correction:

- evidence selection returns only exact candidate keys and a reasoning summary;
- missing-evidence decisions are deterministic controller responsibilities;
- task requests reject unsupported or duplicate evidence roles before any model call;
- the Echo baseline request uses only supported evidence roles: `scanner`, `source`, `ui`, `build`, and `documentation`;
- regression tests reject the exact observed `content:*` / `path:*` false-missing pattern.

## Architecture

All model work goes directly to local Ollama at `127.0.0.1:11434`.

- `qwen2.5-coder:14b` — evidence selection, fact extraction, decision, independent review.
- `qwen3.5:9b-q4_K_M` — candidate implementation.

Lifecycle:

```text
UNDERSTAND → DECIDE → owner approval → EXECUTE → BUILD & VERIFY → EVALUATE → LEARN
```

## Owner acceptance

From a fresh extraction, with Ollama already running:

```bat
RUN_OWNER_ACCEPTANCE_AND_INSTALL.cmd
```

After `OWNER_ACCEPTANCE: PASS`, run:

```bat
RUN_ECHO_BASELINE_RECONCILIATION.cmd
```

The reconciliation must stop at `READY_FOR_OWNER_APPROVAL`. Do not approve, build, install an APK, or start Phase 8 until the sealed contract is reviewed.

## Non-negotiable boundaries

- No Echo mutation before a sealed contract and exact owner approval.
- No model-authored missing-evidence verdicts.
- No unsupported evidence roles.
- No silent evidence truncation or invented facts.
- No model shell, Git, Gradle, APK, ADB, or repository-mutation authority.
- No `GOAL_ACHIEVED` until every desktop, device, scope, rollback, commit, and evidence gate passes.
