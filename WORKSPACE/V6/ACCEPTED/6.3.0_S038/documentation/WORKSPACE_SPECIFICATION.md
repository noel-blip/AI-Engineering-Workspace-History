# Workspace Specification — v6.3.0

## Objective

Produce evidence-grounded software changes without allowing incomplete-context local models to improvise source or create patch chains.

## Lane A — Read-only analysis

### UNDERSTAND: inventory and bounded candidates

1. Inventory eligible project source, project documents, bounded textual reports, and bounded recent Workspace evidence.
2. Preserve the complete inventory in the analysis package.
3. Refuse oversized inventories; never silently truncate.
4. Rank from the owner's objective section when present.
5. Build a bounded candidate index from path, filename, content, document, resource, build-contract, negative-scope, and source-reference signals.
6. Suppress localized `values-*` resources unless localization is requested.
7. Suppress prior analysis artifacts unless analysis history is requested.
8. Keep at most 180 model-visible candidates and 96 KiB exact prompt bytes.
9. Record the complete verbose candidate ledger separately.

### UNDERSTAND: initial model selection plus deterministic coverage

1. The investigation model chooses only exact candidate keys.
2. Reject unknown, duplicate, binary, non-UTF-8, over-count, or over-size selections.
3. Derive evidence roles explicitly requested by the owner: UI/call site, data/storage, scanner/retrieval, resources, build/API contract, documentation, and runtime/report evidence.
4. Add missing explicit roles deterministically.
5. Add canonical project documents when documentation is requested.
6. Add base resources and the app build contract when requested.
7. Expand exact filename-symbol references through at most two bounded source hops.
8. Record every Workspace-added file, score, role, and reason.
9. Keep the final set at or below 32 files and 1 MiB.

### UNDERSTAND: complete selected-source reading

1. Read and hash every selected file completely.
2. Package every selected file byte-for-byte.
3. Split complete source into chunks of at most 24 KiB, with at most 48 chunks.
4. Represent each chunk as numbered exact source records.
5. The model returns claims plus contiguous record ranges; it never reproduces source text.
6. Validate file key, chunk index, response shape, record bounds, fact count, and reconstructed excerpt length.
7. Reconstruct exact excerpts from original records while preserving CRLF/LF bytes.
8. Assign deterministic fact IDs.
9. Permit at most three bounded attempts per chunk.
10. Record every raw attempt and materialized valid response.

### DECIDE

1. Supply the selected manifest and validated fact catalog.
2. The decision model cites only fact IDs; it never copies excerpts.
3. Reject unknown, empty, or duplicate fact IDs.
4. Materialize final claims from exact validated ledger evidence.
5. Require `BLOCKED_MISSING_EVIDENCE` whenever an integration surface, API contract, runtime state, or success criterion remains unproved.
6. `READY_FOR_CONTRACT` requires a bounded target set, exact build task/artifact, desktop checks, necessary grouped device checks, risks, and a precise `GOAL_ACHIEVED` condition.
7. Refuse decision prompts above 96 KiB.
8. Package inventory, candidate ledger, selection expansion, exact selected source, evidence ledger, decision, and manifest into one ZIP.

This lane cannot import a change engine, build engine, device engine, or Git commit path.

## Lane B — Immutable six-phase execution

### UNDERSTAND

Validate the sealed contract, owner approval, exact Git HEAD, target staging state, evidence hashes, target baselines, complete final text, build definition, verification definition, and review-context size.

### DECIDE

Confirm only that the exact owner-approved contract is internally coherent and executable. Do not redesign it.

### EXECUTE

1. Re-read and hash every target or prove an approved create target remains absent.
2. Create one Git checkpoint containing the existing dirty snapshot.
3. Apply each complete final file exactly once.
4. Run one complete-context semantic review.
5. Do not auto-repair. Any blocking review rolls back.

### BUILD & VERIFY

1. Run only exact Gradle tasks with a real wall-clock timeout.
2. Permit one no-source-change retry only for recognized transient Gradle infrastructure failure.
3. Require every expected artifact at its exact path.
4. Verify source hashes, source content, review approval, build log, artifact integrity, approved scope, and absence of unrelated Workspace-introduced changes.
5. Stop at `WAITING_FOR_DEVICE_VERIFICATION` only after every desktop gate passes.
6. Reject non-interactive device verification before locating ADB or touching the phone.
7. Install only the exact build-verified APK and capture fresh package/window/Logcat evidence.
8. Require explicit owner PASS/FAIL plus a non-empty observation note; captured package fatal markers override manual PASS.
9. Restore temporary phone settings in every exit path.

### EVALUATE, LEARN, and closure

A deterministic evaluator checks one cycle, no rollback, completed tasks, approved review, exact build success, verified artifacts, desktop success, required device completion, and final target hashes. Record only verified facts. Commit only contract targets. Emit `GOAL_ACHIEVED` only after closure succeeds.

## Non-negotiable invariants

- No model-generated source.
- No automatic repair mutation.
- No second engineering cycle.
- No target widening after approval.
- No unsupported runtime claim.
- No unbounded repository-index model call.
- No silent inventory truncation.
- No partial-file evidence presented as complete evidence.
- No model-copied source excerpt used as authoritative evidence.
- No final decision from unknown fact IDs.
- No phone request before desktop success.
- No automatic or historical-evidence device pass.
- No project-document mutation outside the contract.
- No mixed release files.
