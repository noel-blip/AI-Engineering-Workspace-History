
## v3.4.4 — 2026-07-19
- The v3.4.3 production queue correctly contained BUILD before VERIFY, but T003 still selected `qwen2.5-coder:14b` and timed out.
- Exact cause: `_runtime_crash_request` and deterministic code review required the literal goal phrase `runtime crash investigation`; the executed owner prompt used `PHASE 7 RUNTIME CRASH FIX`.
- The target, exact task description, crash evidence, and source contract were all correct; source modification never occurred and the checkpoint was the only repository action.
- Correction: semantic runtime-crash goal recognition plus exact production-prompt no-model acceptance and machine-preflight coverage.

## v3.4.2 — 2026-07-18
- Fixed the production T003 deterministic-implementation routing gap.
- Exact `navigationItems.map { it.route }.toSet()` replacement tasks now bypass Ollama and compile locally.
- Added exact production-wording machine preflight and acceptance coverage.

# AI Engineering Workspace — Investigation Log

## July 17, 2026 — Phase 7 Workspace Reliability Investigation

### Failure sequence

1. Documentation occupied implementation evidence slots.
2. Evidence readiness did not prove architecture coverage.
3. A monolithic DECIDE request exceeded practical local-model capacity.
4. Stage-A output was truncated and misclassified.
5. Stage-A surface labels were underspecified.
6. Stage-B output was truncated at 1,200 tokens.

### Verified corrections

- Source/document separation and semantic ranking.
- Architecture-coverage gate.
- Practical evidence batching and checkpoint resume.
- Complete top-level JSON requirement and explicit truncation classification.
- Evidence-specific surface contracts.
- 4,096-token bounded Stage-B output with tighter schema.
- Grouped ADB verification, phone-state restoration, target-project Learning, and scoped Git closure.

### Safety outcome

Every failed Phase 7 DECIDE attempt stopped before Echo Music modification. No build, APK installation, phone request, project-document update, or Git closure was performed from an invalid decision.
