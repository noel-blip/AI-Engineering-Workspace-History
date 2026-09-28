# Workspace Gate 1–8 Detailed Ledger

**Status authority:** exact owner/runtime evidence supersedes older roadmap progress tables.

## Gate 1 — Requirements and traceability freeze
**Status:** `CLOSED`

### Objective
Freeze the complete Workspace safety contract before real product mutation.

### Entry and scope
- Local-only architecture
- six durable phases
- human approval boundary
- deterministic controller authority
- requirements-to-test/evidence mapping

### Principal files
- `workspace/configuration.py`
- `workspace/models.py`
- `workspace/constants.py`
- `workspace/project_init.py`
- `README.md`
- `docs/ARCHITECTURE.md`
- `docs/SAFETY_AND_TRUST.md`

### Verification and fault coverage
- Configuration rejects unknown providers/routes/keys
- all required roles must be configured
- implementation and review models differ
- owner policies can forbid closure

### Exit/current evidence
Gate 2 certification and later owner acceptance demonstrated the frozen requirements are executable.

## Gate 2 — Offline and fault-injection certification
**Status:** `CLOSED`

### Objective
Prove deterministic safety under malformed model output, filesystem/Git drift, process failure, APK faults, device faults, interruption and closure failure.

### Entry and scope
- file/path/symlink/junction/case boundaries
- provider identity and deadlines
- contract/approval integrity
- Git rollback
- fresh APK proof
- ADB restoration
- evidence bundle tamper detection

### Principal files
- `workspace/io_utils.py`
- `workspace/evidence.py`
- `workspace/providers.py`
- `workspace/process_runner.py`
- `workspace/contracts.py`
- `workspace/repository.py`
- `workspace/build_verify.py`
- `workspace/device_verify.py`
- `workspace/evaluator.py`
- `workspace/evidence_bundle.py`
- `tests/`

### Verification and fault coverage
- 204 unique core tests + 3 runner tests in consolidated certification
- later regression suites expanded total coverage
- fault tests intentionally emit failure-shaped output but must end OK

### Exit/current evidence
Closed by consolidated Gate-2 owner acceptance; later Gate-3/4 regressions did not reopen the core gate.

## Gate 3 — Owner Windows environment and real local-model transport
**Status:** `CLOSED`

### Objective
Prove the sealed release on the owner Windows machine with both real local Ollama models and transactional installation.

### Entry and scope
- Windows launchers/PowerShell compatibility
- real qwen2.5 decision/fact probes
- real qwen3.5 implementation probe
- streaming NDJSON
- first-byte/idle/wall deadlines
- installed preflight

### Principal files
- `workspace/providers.py`
- `workspace/local_acceptance.py`
- `workspace/self_test.py`
- `workspace/release_verify.py`
- `installer/INSTALL_WORKSPACE_V7.ps1`
- `RUN_OWNER_ACCEPTANCE_AND_INSTALL.cmd`

### Verification and fault coverage
- owner offline acceptance
- model identity and closed schema
- transactional stage/backup/install
- installed manifest
- Echo read-only preflight

### Exit/current evidence
Closed at CLOSED_OWNER_ACCEPTANCE_PASS after streaming and Windows corrections.

## Gate 4 — Real Echo baseline contract
**Status:** `REOPENED_AT_DECIDE_FOR_CORRECTION`

### Objective
Use the same durable Echo baseline task to gather complete evidence, decide exact targets, materialize a safe candidate and stop before mutation for owner review.

### Entry and scope
- 49 checkpointed chunks
- 207 facts
- 24 decision facts
- 4 exact targets
- three deterministic ADOPT targets
- one bounded MainActivity MODIFY
- independent review
- no side effects

### Principal files
- `workspace/evidence.py`
- `workspace/protocol.py`
- `workspace/providers.py`
- `workspace/orchestrator.py`
- `workspace/contracts.py`
- `RUN_ECHO_BASELINE_RECONCILIATION.cmd`
- `RUN_OWNER_ACCEPTANCE_INSTALL_AND_RESUME_BASELINE.cmd`

### Verification and fault coverage
- selection-key closure
- guarded expansion
- fact schemas/ranges/density
- context capacity
- think=false
- exact paths/fact IDs
- bounded source excerpts
- contract semantic review

### Exit/current evidence
The prior contract reached READY_FOR_OWNER_APPROVAL but was rejected because target-002 removed line 463. This release adds exact diagnostic-line semantics, exact owner criteria, complete controller device obligations and exact contract rejection/resume.

### Owner-visible construction-site requirement
The main owner window must describe concrete project work rather than internal test suites or model telemetry. It shows what is being inspected, protected, copied, edited, reviewed, built, installed and verified; what remains untouched; and why any stop is safe. Individual test names, raw JSON, model stream counters and source dumps remain in the technical log. The view is observational only and can never alter a verdict.

### Gate-4 failure chronology retained

1. Selector authored false missing evidence instead of controller-owned completeness.
2. Truncated evidence keys escaped a loose schema.
3. Two-hop expansion widened four guarded roots to hundreds of files.
4. Fact arrays accepted prose instead of closed objects.
5. Production first-byte and record-density boundaries were wrong.
6. CRLF byte accounting was initially tested incorrectly.
7. Qwen 3.5 emitted reasoning-only content until top-level `think:false`.
8. Fact ranges could reverse.
9. DECIDE prompts exceeded safe context and installs risked runtime replacement.
10. Model switching and PowerShell redirection wasted or obscured owner runs.
11. Implementation accepted `file_path` and transformed missing `path` into blank.
12. Implementation prompts exactly exhausted 8,192 context tokens.
13. The bounded line-edit contract still allowed a 462–463 destructive range; independent owner review caught it before approval.
14. Exact contract rejection succeeded, but the post-rejection run reused the stale truncated DECIDE transaction; recovery now quarantines the entire failed planning transaction while preserving UNDERSTAND.
15. The fresh real DECIDE packet was 14,851 bytes against a 14,336-byte boundary because eleven owner success criteria were duplicated in both the user message and closed response schema. The correction preserves them once in the schema, replays the exact packet at 12,981 bytes, and does not raise the boundary.
16. The owner-facing window exposed test and engine telemetry rather than visible project work. Gate 4 now requires a plain-language construction-site view showing inspection, protection, planning, safe-copy assembly, independent review, sealing and safe-stop reasons while full technical evidence remains separate.

## Gate 5 — Real baseline execution and clean closure
**Status:** `NOT_STARTED`

### Objective
After a corrected contract passes independent owner review and exact approval, execute only the sealed baseline reconciliation through clean closure.

### Entry and scope
- disposable repository
- exact ADOPT bytes
- line-462-only diagnostic removal
- fresh arm64FossDebug build
- APK metadata/provenance
- grouped phone verification
- target-only commit
- evidence bundle
- rollback

### Principal files
- `workspace/orchestrator.py`
- `workspace/repository.py`
- `workspace/build_verify.py`
- `workspace/device_verify.py`
- `workspace/evaluator.py`
- `workspace/evidence_bundle.py`

### Verification and fault coverage
- no execution before approval
- no stale APK acceptance
- no unrelated commit
- restore on any closure exception

### Exit/current evidence
Exit only at GOAL_ACHIEVED with the four source targets clean relative to a new verified HEAD.

## Gate 6 — Full Echo Phase-8 lifecycle
**Status:** `NOT_STARTED`

### Objective
Implement read-only local technical audio information through all six phases without touching closed artwork/Dolby/navigation surfaces.

### Entry and scope
- current-source investigation
- real metadata or explicit unknown
- safe persistence choice
- local/online separation
- lazy/cancellable extraction when evidence supports it
- build/device proof
- interruption/resume demonstration

### Principal files
- `examples/requests/echo-phase8-technical-metadata.json`
- `RUN_PHASE8_CONTRACT.cmd`
- `Echo candidate files listed in echo-draft ledger`

### Verification and fault coverage
- withhold/reconnect phone
- restart Ollama/Workspace
- resume same task without repeating provider calls
- no Workspace source change during product task

### Exit/current evidence
Blocked until Gate 5 baseline closure and Echo documentation-only handoff are complete.

## Gate 7 — Stability burn-in and repeatability
**Status:** `NOT_STARTED`

### Objective
Prove Workspace V7 repeats successful and failed workflows without source changes or unexplained verdicts.

### Entry and scope
- fresh extraction acceptance
- installed-manifest verification
- completed-task idempotency
- synthetic failure/rollback
- unseen Echo contract-only task
- laptop/Ollama restart recovery

### Principal files
- `workspace/self_test.py`
- `workspace/release_verify.py`
- `workspace/state_store.py`
- `workspace/orchestrator.py`
- `installer/INSTALL_WORKSPACE_V7.ps1`

### Verification and fault coverage
- three consecutive certification runs
- zero Workspace source changes
- no orphan process/runtime
- all receipts consistent

### Exit/current evidence
Exit after three consecutive clean certification runs.

## Gate 8 — Phase-9 readiness review and V7 freeze
**Status:** `NOT_STARTED`

### Objective
Freeze the proven Workspace before broad UI-polish work.

### Entry and scope
- exact Phase-9 goal
- forbidden scope
- contract-only rehearsal
- clean baseline
- complete rollback
- documentation/current-state update
- release freeze

### Principal files
- `docs/echo-draft/UI_UX_CUSTOMIZATION_AND_POLISHING_VISION.md`
- `docs/CURRENT_OPERATIONAL_HANDOFF.md`
- `WORKSPACE_STATUS.json`
- `RELEASE_MANIFEST.json`

### Verification and fault coverage
- no open Workspace-system defect
- executable contract
- source/evidence maps current
- V7 immutable freeze

### Exit/current evidence
Exit authorizes Phase 9 on a frozen, known-good Workspace.

### Gate 4 addendum — exact rejection of a semantically invalid seal

Owner evidence proved the unsafe contract could not be rejected because full semantic validation ran before exact-hash archival. Gate 4 now requires two distinct boundaries: full semantic validation for approval/execution, and cryptographic-seal plus state/Git/target identity validation for rejection. The same task must reopen DECIDE without repeating UNDERSTAND.


### Gate 4 addendum — owner-required target completeness

A real owner run proved that an allowed-path enum is not a complete-scope guarantee: the planner returned three valid ADOPT targets while omitting the mandatory `MainActivity.kt` MODIFY. Gate 4 now requires deterministic derivation of every exact source target from the guarded baseline, a required target-local fact for each path, closed-schema required-item enforcement, independent controller completeness validation, and complete exact owner success criteria. Review cannot compensate for an incomplete plan because it evaluates only the candidate it receives. The active incomplete unapproved contract must be discovered and quarantined without manual hash copying, while approval, side effects, Git drift, target drift, or a complete contract block recovery.

### Gate 4 addendum — controller-owned completion criteria

A real four-target decision proved that an exact enum plus `minItems`/`maxItems` is not sufficient reason to make a local model reproduce long immutable owner text. The model emitted one of eleven criteria, deterministic validation correctly blocked it, and the verbose retry error exceeded the request boundary. Gate 4 now treats the owner `GOAL_ACHIEVED` checklist as controller-owned sealed input: raw model output is preserved, the exact ordered criteria are stamped before validation, a normalization receipt is written, and the final persisted decision remains exact-set validated against the task request. Retry hints may identify the failed field and count but must not repeat schema-owned values. The exact failed DECIDE transaction must be archived before another provider call while UNDERSTAND remains untouched.

### Gate 4 addendum — independent review cannot reinterpret owner authorization

The 2026-08-03 real owner run produced all four mandatory targets, all eleven owner completion criteria, and the exact safe `MainActivity.kt` one-line deletion. The independent reviewer nevertheless blocked `App.kt` and `EmbeddedArtworkFetcher.kt` solely as allegedly unauthorized even though the review request explicitly listed both as owner-authorized ADOPT targets with exact equal before/after hashes. Gate 4 now requires a closed review response protocol, exact controller authorization matrix, supplied-fact-only citations, and deterministic rejection of owner-authorization contradictions. One bounded semantic correction is permitted only for that exact contradiction; any concrete compile, integration, behavior, state, placeholder, fact, or verification finding remains blocking. The reviewer must receive the controller-owned stale-artifact, exact-build, fresh-APK, four-target, rollback, and grouped-device verification plan rather than model-authored preliminary checks.
