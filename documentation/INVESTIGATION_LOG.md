
## v3.4.3 — 2026-07-18
- The v3.4.2 production run applied and reviewed the exact one-expression patch, then entered VERIFY without a BUILD task.
- Verification correctly rejected the missing structured build evidence and rollback restored `MainActivity.kt` to SHA-256 `87A8F98F7D32CAC76040217C9653C6A7E1BAA2C608C2698A6BBE130302FD39E3`.
- Root cause: queue construction scanned implementation tasks and the owner goal for Gradle commands, but not verification-plan entries.
- Correction: verification-plan Gradle commands now create one canonical BUILD task before VERIFY.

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
