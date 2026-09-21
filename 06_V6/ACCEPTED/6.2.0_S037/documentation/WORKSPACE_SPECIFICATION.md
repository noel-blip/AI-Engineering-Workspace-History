# Workspace Specification — v6.2.0

## Objective

Produce evidence-grounded software changes without allowing incomplete-context local models to improvise source or create patch chains.

## Lane A — Read-only analysis

### UNDERSTAND: inventory and candidate discovery

1. Inventory eligible project source, documentation, textual reports, and bounded recent Workspace evidence.
2. Preserve the complete eligible inventory in the analysis package.
3. Refuse inventories above the global fail-closed limit; never silently truncate.
4. Extract the owner's objective section for lexical ranking when present.
5. Build a deterministic candidate set using:
   - path and filename matches;
   - camel-case and separator-aware objective terms;
   - bounded UTF-8 content matches;
   - canonical project-document signals;
   - base-resource and build-contract signals;
   - source-reference neighbor promotion;
   - direct path/filename reservation;
   - explicit closed-scope penalties.
6. Suppress all localized `res/values-*/*.xml` files unless localization is explicitly requested.
7. Suppress prior analysis-run artifacts unless analysis history is explicitly requested.
8. Penalize historical reports and Workspace evidence.
9. Keep at most 180 model-visible candidates.
10. Give the model a compact index while preserving the verbose score ledger separately.
11. Refuse the selection call if its exact prompt exceeds 96 KiB.
12. Record exact candidate count, prompt bytes, model metadata, response, and errors.

### UNDERSTAND: complete selected-source reading

1. Permit at most 32 selected files and 1 MiB total complete UTF-8 evidence.
2. Reject unknown, duplicate, binary, non-UTF-8, or out-of-limit selections.
3. Read and hash every selected file completely.
4. Package every selected file byte-for-byte.
5. Split complete source into deterministic chunks of at most 24 KiB.
6. Permit at most 48 chunks.
7. Review every chunk with the structured-output investigation protocol.
8. Require every extracted fact to contain an exact excerpt from that chunk.
9. Validate file key, chunk index, excerpt identity, fact count, and response shape.
10. Retry one invalid structured response only; a second failure blocks the run.
11. Record every chunk attempt and create one complete-read evidence ledger.

### DECIDE

1. Supply the selected-file manifest and validated complete-read ledger to the decision model.
2. Refuse the decision call if the exact prompt exceeds 96 KiB.
3. Require every factual claim to name a selected key and copy an exact validated excerpt.
4. Require one bounded target set, exact build task/artifact, desktop criteria, optional grouped device criteria, rollback, and precise success condition.
5. Reject invented replacement targets; replacement targets must be selected project files.
6. Return `READY_FOR_CONTRACT`, `BLOCKED_MISSING_EVIDENCE`, or `NO_CHANGE`.
7. Package the inventory, candidate ledger, complete selected source, chunk evidence ledger, decision, and manifest into one ZIP.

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

1. Run only the contract's exact Gradle tasks with a real wall-clock timeout.
2. Permit one no-source-change retry only for recognized transient Gradle infrastructure failure.
3. Require every expected artifact at its exact path.
4. Verify source hashes, source content, review approval, build log, artifact integrity, approved scope, and absence of unrelated Workspace-introduced changes.
5. Stop at `WAITING_FOR_DEVICE_VERIFICATION` only after every desktop gate passes.
6. Reject non-interactive device verification before locating ADB or touching the phone.
7. Install only the exact build-verified APK and capture fresh package/window/Logcat evidence.
8. Require explicit owner PASS/FAIL plus a non-empty observation note; captured package fatal markers override manual PASS.
9. Restore temporary phone settings in every exit path.

### EVALUATE

A deterministic evaluator checks one cycle, no rollback, every task complete, approved review, exact build success, every expected artifact verified, desktop success, device completion when required, and final target hashes.

### LEARN

Record only verified facts in Workspace logs. Project-document changes require explicit immutable target operations.

### Closure

Commit only contract targets. Failed Git closure unstages targets and rolls back. Emit `GOAL_ACHIEVED` only after closure succeeds.

## Non-negotiable invariants

- No model-generated source.
- No automatic repair mutation.
- No second engineering cycle.
- No target widening after approval.
- No unsupported runtime claim.
- No unbounded repository-index model call.
- No silent inventory truncation.
- No partial-file evidence presented as complete evidence.
- No final decision from unvalidated excerpts.
- No phone request before desktop success.
- No automatic or historical-evidence device pass.
- No project-document mutation outside the contract.
- No mixed release files.
