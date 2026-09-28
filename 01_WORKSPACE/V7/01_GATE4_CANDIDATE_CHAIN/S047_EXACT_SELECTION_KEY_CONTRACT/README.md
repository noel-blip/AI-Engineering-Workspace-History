# AI Engineering Workspace V7 — Gate 4 Exact Selection-Key Contract Correction Candidate

Evidence-first, local-only engineering controller for Echo Music and other Git-backed Android projects.

## Certification position

Gate 3 remains owner-accepted and closed. The previous Gate 4 evidence-selection correction also passed 213/213 Windows tests, both real local Ollama probes, transactional installation, installed-copy verification, and Echo Music read-only preflight.

The next real baseline-reconciliation run failed closed in `UNDERSTAND` because the selection model returned `09f40cc4e`, a shortened suffix of the exact candidate key `1bc71be09f40cc4e` for `EnumDialog.kt`. The preserved request was 526,897 bytes while Ollama evaluated only about 2,050 prompt tokens, proving that the oversized 300-candidate prompt lost the owner goal and early candidates. No contract was created and Echo Music was not modified.

This candidate consolidates the exact-key and prompt-boundary correction:

- the selector schema now restricts every `selected_keys` item to an exact enum of the current candidate keys;
- runtime validation independently rejects shortened, invented, duplicate, empty, or wrong-type keys;
- the candidate shortlist is capped at 24 and deterministically pins owner-guarded/adopted paths, project documents, the build wrapper, and requested-role coverage;
- the selector prompt carries only compact key/path/role records and uses an explicit 8,192-token local context;
- `complete_selection` deterministically includes all controller-required owner paths before model-selected expansion;
- regression coverage reproduces and rejects the exact observed `09f40cc4e` failure.

## Architecture

All model work goes directly to local Ollama at `127.0.0.1:11434`.

- `qwen2.5-coder:14b` — evidence selection, fact extraction, decision, independent review.
- `qwen3.5:9b-q4_K_M` — candidate implementation.

Lifecycle:

```text
UNDERSTAND → DECIDE → owner approval → EXECUTE → BUILD & VERIFY → EVALUATE → LEARN
```

## Owner acceptance

From a fresh extraction, with Ollama running:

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
- No phase-specific patch chain: this is one consolidated Gate 4 correction candidate.
- No cloud provider, API key, router service, or external repository access.
- No runtime claim without preserved evidence.
