# Workspace Specification — v6.1.0

## Objective

Produce evidence-grounded software changes without allowing incomplete-context local models to improvise source or create patch chains.

## Lane A — Read-only analysis

### UNDERSTAND

1. Inventory eligible project source, documentation, textual reports, and bounded recent Workspace evidence.
2. Preserve the complete eligible inventory in the analysis package.
3. Refuse to continue if the eligible inventory exceeds the global fail-closed safety limit; never silently truncate it.
4. Build one deterministic candidate index using:
   - lexical matches from paths and filenames;
   - camel-case and separator-aware request terms;
   - bounded UTF-8 content matches;
   - canonical project-documentation signals;
   - base strings-resource and build-contract signals;
   - source-reference neighbor promotion;
   - explicit negative-scope penalties;
   - localized-resource suppression unless localization is explicitly requested.
5. Limit the model-visible candidate index to 180 entries.
6. Refuse the model call if the exact selection prompt exceeds 96 KiB.
7. Ask the investigation model to select the smallest complete set of exact candidate keys.
8. Reject unknown, duplicate, oversized, binary, non-UTF-8, or partial evidence.
9. Read and hash every selected file in full.
10. Record full inventory count, candidate count, exact prompt bytes, model metadata, response, and validation errors for each attempt.

### DECIDE

1. Supply the full selected source package to the decision model.
2. Require every factual claim to name a selected key and copy an exact excerpt.
3. Require one bounded target set, exact build task/artifact, desktop criteria, optional grouped device criteria, and a precise success condition.
4. Reject an invented replacement target; a replacement target must have been selected and supplied in full.
5. Return `READY_FOR_CONTRACT`, `BLOCKED_MISSING_EVIDENCE`, or `NO_CHANGE`.
6. Package all evidence and the decision into one ZIP.

This lane cannot import a change engine, build engine, device engine, or Git commit path.

## Lane B — Immutable six-phase execution

### UNDERSTAND

Validate the sealed contract, owner approval, release schema, exact Git HEAD, target staging state, supporting-source hashes, target baselines, complete final text, build definition, verification definition, and review-context size.

### DECIDE

The Workspace does not redesign the solution. It confirms that the exact owner-approved contract is internally coherent and executable.

### EXECUTE

1. Re-read and hash every target or prove an approved create target remains absent.
2. Create one Git checkpoint containing the existing dirty snapshot.
3. Apply each complete final file exactly once.
4. Run one complete-context semantic review.
5. Do not auto-repair. Any blocking review rolls back.

### BUILD & VERIFY

1. Run only the contract's exact Gradle task(s) with a true wall-clock timeout, including when Gradle is silent.
2. Permit one no-source-change retry only for recognized transient Gradle infrastructure failure.
3. Require every expected artifact at its exact path.
4. Verify source hashes, exact source content, review approval, build log, artifact hash/archive integrity, approved target scope, and absence of unrelated Workspace-introduced repository changes.
5. Stop at `WAITING_FOR_DEVICE_VERIFICATION` only after every desktop gate passes.
6. Reject non-interactive device verification before locating ADB or touching the phone.
7. Install only the exact build-verified APK; capture fresh package, window, and launch-time Logcat evidence.
8. Require explicit owner PASS/FAIL plus a non-empty observation note for each criterion; captured package fatal markers override manual PASS.
9. Restore temporary phone power settings in every exit path.

### EVALUATE

A deterministic evaluator checks one cycle, no rollback, every task complete, approved review, exact build success, every expected artifact verified, desktop verification success, device completion when required, and final target hashes.

### LEARN

Record only verified facts in Workspace logs. Project documentation changes require explicit immutable target operations.

### Closure

Commit only contract target paths. A failed Git closure unstages targets and rolls back the transaction. `GOAL_ACHIEVED` is emitted only after closure succeeds.

## Non-negotiable invariants

- No model-generated source.
- No automatic repair source mutation.
- No second engineering cycle.
- No target widening after owner approval.
- No unsupported runtime claim.
- No model call containing an unbounded repository index.
- No silent evidence-inventory truncation.
- No phone request before desktop gates pass.
- No automatic or historical-evidence device pass.
- No ADB access from a non-interactive device run.
- No project-document mutation outside the contract.
- No mixed release files.
