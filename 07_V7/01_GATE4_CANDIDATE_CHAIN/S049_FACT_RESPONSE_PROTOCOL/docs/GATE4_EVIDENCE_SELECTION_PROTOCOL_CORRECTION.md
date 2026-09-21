# Gate 4 evidence-selection protocol correction

## Owner failure evidence

The first installed baseline-reconciliation run passed all Git and file-hash guards, remained in `UNDERSTAND`, created no contract, and returned `BLOCKED_MISSING_EVIDENCE`. Its reported entries were candidate ranking signals such as `content:all`, `content:app`, `content:build`, and `path:music`, not missing files, roles, logs, or facts.

## Root cause

Two controller defects combined:

1. `missing_evidence` was an unconstrained model-authored string array and any non-empty value immediately blocked the task.
2. The shipped baseline request used semantic topics as `requested_roles`, while deterministic coverage supports only the controller role taxonomy: scanner, data, ui, resource, build, documentation, runtime, and source.

The selector therefore had authority to manufacture a blocking verdict from its own candidate metadata, and the request would later have failed deterministic role coverage even if that false verdict were ignored.

## Correction

- Remove `missing_evidence` from the selection response contract and prompt.
- Keep selection limited to exact candidate keys.
- Retain fail-closed missing-role checks in `EvidenceCollector.complete_selection`.
- Validate every task request role against the closed taxonomy before model access.
- Correct the baseline request to `scanner`, `source`, `ui`, `build`, and `documentation`.
- Preserve semantic topics in the goal and success criteria, where they continue to influence candidate scoring without being confused with structural roles.

## Scope boundary

No changes were made to Echo Music, Ollama routing, streaming transport, implementation/review contracts, Git closure, build/APK verification, ADB/device verification, or installer transaction semantics.

## Success condition

The corrected owner run must pass release verification, the complete offline suite, real local-model probes, transactional installation, and Echo read-only preflight. The subsequent baseline run must advance beyond the false selector block and stop at the sealed owner-approval boundary without modifying Echo Music.
