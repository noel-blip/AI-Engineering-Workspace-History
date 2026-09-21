## 2026-07-19 — Full evidence audit and v4 stabilization

The full DAISY34 evidence bundle proved that v3.4.6 failed because one acceptance test conditionally selected the live Windows repository but used a historical first-crash Logcat. Linux validation used a different fixture, so prior PASS claims were not production-equivalent. The release process was redesigned to be hermetic, fail closed, and transactional.

## 2026-07-19 — v3.4.6 Windows pre-install failure

**Observed failure:** `test_runtime_crash_multiline_expression_compiles_and_patches` fell through to the fake model only on Windows.

**Proven cause:** the acceptance fixture constructed `\r\n` explicitly and then used `Path.write_text`; Windows text-mode newline translation produced `\r\r\n`, inserting an extra logical line between every source line. The exact multiline expression was therefore no longer within ±12 lines of `MainActivity.kt:627`.

**Correction:** write the intended CRLF fixture as encoded bytes. Production compiler behavior is unchanged.

## 2026-07-19 — Phase 7 second-crash evidence

**Runtime result:** FAILED. Collector Mode started enabled; disabling it live crashed Echo Music. Restart exposed anonymous Online Home; re-enabling Collector Mode restored local-first Library without another crash.

**Captured exception:** `NullPointerException: Parameter specified as non-null is null`, parameter `screen`, with `ToolbarItemsContainer(FloatingNavigationToolbar.kt:251)`.

**Evidence conclusion:** the prior MainActivity route-set guard was incomplete. Exact `Screens.kt` initialization order proves an eager companion list can capture `Library.INSTANCE` as null when Collector Mode starts enabled. The next candidate must change only `Screens.MainScreens` to a computed getter and must be runtime-verified before closure.

**Workspace defect found:** grouped device failure did not roll back the failed candidate. v3.4.5 adds transactional source and pre-build APK rollback.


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
