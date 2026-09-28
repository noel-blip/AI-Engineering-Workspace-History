# AI Engineering Workspace — Changelog

## Purpose

This document records engineering milestones. A version represents a meaningful capability or architectural milestone, not every minor edit.

---

## v0.1 — Local Foundation

**Objective:** Establish a local Python workspace.

**Implemented:**

- Initial Python project structure
- Configuration loading
- Open WebUI investigation

**Verified:**

- Open WebUI exposes usable REST APIs.

**Outcome:**

Browser automation was unnecessary.

---

## v0.2 — Authentication

**Implemented:**

- `POST /api/v1/auths/signin`
- JWT Bearer token handling

**Verified:**

- Authentication returned HTTP 200 and a usable token.

**Outcome:**

The workspace could access protected Open WebUI endpoints.

---

## v0.3 — AI Communication

**Implemented:**

- Chat-completions request flow
- OpenAI-compatible payload
- Streaming requests

**Verified:**

- Local Qwen responded successfully.

---

## v0.4 — Clean Streaming

**Implemented:**

- SSE parsing
- `choices[0].delta.content` extraction
- Clean streamed output

**Outcome:**

Transport-level JSON was hidden from the user.

---

## v0.5 — Session Conversation Memory

**Implemented:**

- In-session message history
- Multi-turn Qwen conversations

**Outcome:**

The agent could remember information during one run.

---

## v0.6 — Project Selection and Persistence

**Implemented:**

- Project-folder selection
- `last_project.txt`
- Reuse of the previous project

**Verified:**

- The Echo Music root reopened automatically.

---

## v0.7 — Project Context and Source Access

**Implemented:**

- `project_loader.py`
- `source_finder.py`
- `investigation_engine.py`
- Recursive documentation discovery
- Recursive source scanning
- File reading
- Evidence-context construction

**Verified:**

- `PROJECT_STATE.md` and `CHANGELOG.md` were discovered inside nested Echo Music folders.
- `MainActivity.kt` was located and read.

---

## v0.8 — Evidence-Aware Engineering Requests

**Implemented:**

- Investigation before model response
- Relevant-file collection
- Evidence context sent to Qwen
- Structured investigation summary

**Verified:**

- Qwen answered using `MainActivity.kt` and other selected files.

**Known weakness:**

- File selection remained primarily filename-based.
- Qwen could still introduce unsupported assumptions.

---

## v0.9 — Structured Prompting and Multi-Line Input

**Implemented:**

- Structured sections:
  - Project context
  - Investigation summary
  - Source evidence
  - Engineering task
  - Evidence rules
- Multi-line request input using `END`
- Guardrail against modifying code unless explicitly requested

**Verified:**

- Multi-line investigation briefs were accepted in Windows CMD.
- Evidence-aware playback investigation completed successfully.

**Known weakness:**

- Evidence retrieval can select semantically weak filename matches.
- The active workflow remains an investigation/chat workflow.

---

## v1.0 Foundation — Modular Engineering Workspace

**Status:** In progress

**Implemented but not integrated:**

- `orchestrator.py`
- `engineering_analysis.py`
- `planning_engine.py`
- `review_engine.py`

**Architecture completed:**

- Six-phase lifecycle
- Risk-based review
- Approval gate
- Small verified changes
- Change Engine concept
- Engineering Artifact abstraction
- Workspace and target-project documentation separation
- Documentation synchronization requirement

**Documentation completed:**

- `VISION.md`
- `WORKSPACE_SPECIFICATION.md`
- `PROJECT_STATE.md`
- `CHANGELOG.md`
- `KNOWLEDGE_BASE.md`
- `INVESTIGATION_LOG.md`

**Engineering impact:**

The project changed from a source-code investigation assistant into a planned AI Engineering Workspace that manages the entire engineering ecosystem.

---

## Current Milestone

Integrate the existing engines into a working:

```text
UNDERSTAND
    ↓
DECIDE
    ↓
RISK REVIEW
    ↓
APPROVAL / STOP
```

No execution engine should be added until this vertical slice is verified.

---

## Next Milestones

- Generic Engineering Artifact model
- Artifact Discovery Engine
- Change Engine
- Build Engine
- Verification Engine
- Evaluation Engine
- Learning Engine
- Documentation synchronization
- Autonomous engineering loop
- Echo Music engineering through the workspace

<!-- AI_WORKSPACE_MANAGED_START:CYCLE_20260715_211552_UTC_CHANGELOG -->
# Milestone — AI Engineering Workspace v1.4 — Six-Phase Lifecycle Integrated

Completed on 2026-07-15 UTC.

Cycle `CYCLE_20260715_211552_UTC` completed with Evaluation verdict `GOAL_ACHIEVED`. The first five lifecycle phases are integrated and verified. The Learning Engine is now being tested against an isolated copy of all permanent documentation.

Verified completed work:
- P1 / UNDERSTAND: Completed UNDERSTAND. Evidence: Investigation and evidence collection verified.
- P2 / DECIDE: Completed DECIDE. Evidence: Analysis, planning, review, and approval verified.
- P3 / EXECUTE: Completed EXECUTE. Evidence: Git checkpoint and atomic modification verified.
- P4 / BUILD_VERIFY: Completed BUILD_VERIFY. Evidence: Source hash, Gradle build, APK hash, archive integrity, manifest, and dex verified.
- P5 / EVALUATE: Completed EVALUATE. Evidence: Qwen evaluation returned GOAL_ACHIEVED in one validated attempt.

Scope and limitations:
- Phone and runtime behavior were not verified by this desktop-only evidence set.

Engineering impact: the workspace can preserve a verified cycle in permanent documentation after evaluation, with deterministic policy validation, recoverable backups, transactional writes, document hash verification, and an engineering learning report.
<!-- AI_WORKSPACE_MANAGED_END:CYCLE_20260715_211552_UTC_CHANGELOG -->

---

# v1.5.3 — Evidence Integrity Hardening

**Date:** 2026-07-17

### Changed

- Replaced filename-order investigation with hybrid semantic evidence ranking.
- Separated lifecycle documentation references from implementation decision evidence.
- Increased bounded DECIDE evidence capacity from two files to four targeted source windows.
- Added original source-line window metadata to every evidence record.
- Made citation-range validation strict; out-of-window line references are now blocked rather than normalized.
- Added bounded citation-repair evidence with explicit valid ranges.
- Added a pre-DECIDE evidence-adequacy gate.
- Made project scanning deterministic and excluded stale/cache/archive paths.
- Updated the CLI identity to AI Engineering Workspace v1.5.3.

### Added tests

- Phase 7 navigation evidence outranks PROJECT_STATE.md and CHANGELOG.md.
- Large-file evidence windows preserve original line numbers.
- Unsupplied citation ranges are rejected.
- Documentation-only evidence cannot authorize a source-level fix.
- Repair prompts expose valid evidence bounds.

### Verification

- All active Python modules compiled successfully.
- Fourteen offline acceptance tests passed in an isolated environment.
- No Echo Music or device work was performed.

---

# v1.5.4 — DECIDE Coverage and Timeout Recovery

**Date:** 2026-07-17

### Trigger

The first real Echo Music Phase 7 rerun completed file ranking and then blocked for 900 seconds in a non-streaming Ollama structured request. The run terminated as a Workspace failure. The same run also proved that v1.5.3 could report `Evidence adequacy gate: READY` without deterministically demonstrating all owner-required navigation surfaces in the supplied source-line windows.

### Changed

- Added Collector Mode live-navigation architecture coverage tags for preference declaration, preference writing, preference observation, navigation graph construction, active-destination transition surfaces, and Online Home reachability.
- Replaced top-score-only selection with greedy architecture set-cover before generic relevance filling.
- Added multi-region evidence windows for large source files so distant relevant implementation regions can receive separate evidence IDs and original source-line bounds.
- Made the final adequacy gate validate coverage in the actual supplied line windows, not merely in full files or filenames.
- Removed duplicate full-goal text from the investigation summary.
- Reduced project-record context and bounded the owner goal only for model transport while deterministic gates retain the complete goal.
- Replaced generic JSON mode for the initial DECIDE request with an explicit Ollama JSON schema.
- Reduced DECIDE context/output budgets to bounded values appropriate for local execution.
- Added per-attempt deadlines, model fallback, timeout evidence logs, and safe model unloading.
- Changed unrecoverable DECIDE transport/protocol failures from a top-level Workspace crash to an evidence-preserving `BLOCKED` stop.

### Added tests

- Multi-region Phase 7 evidence windows cover every required architecture surface.
- A first DECIDE timeout retries with the configured fallback model.
- Two DECIDE timeouts stop safely as `BLOCKED` without crashing the Workspace.
- The compact DECIDE prompt avoids duplicated owner-goal content.

### Verification

- All active Python modules compiled successfully.
- Seventeen offline acceptance tests passed.
- Tests used temporary repositories and fake model transports only.
- Echo Music source, Git state, APK, ADB state, and phone state were not modified.



---

# v1.5.5 — DECIDE Pipeline Reliability

**Date:** 2026-07-17

### Trigger

The v1.5.4 real Phase 7 rerun selected eight implementation evidence windows and built a 52,147-character DECIDE request for an 8,192-token context. `qwen3.5:9b-q4_K_M` and `qwen2.5-coder:14b` both reached bounded deadlines. The Workspace stopped safely, but no engineering decision was produced.

### Changed

- Added conservative dependency-free input-token estimation, explicit output reservation, safety margins, and adaptive 8,192/12,288/16,384 context selection.
- Added deterministic preflight blocking for requests that cannot fit the maximum supported context.
- Added safe merging of overlapping evidence windows and minimal set-cover marking for `REQUIRED` records.
- Replaced monolithic DECIDE with Stage A fact extraction and Stage B decision synthesis.
- Added strict Stage-A evidence-ID, source-line range, surface, and claim validation.
- Removed source excerpts from Stage-B transport; only compact validated facts are sent.
- Added evidence/goal fingerprints and resumable Stage-A checkpoints.
- Added streamed Ollama structured-output transport for first-token and progress visibility.
- Added adaptive idle and hard deadlines based on request size, model size, and recorded local throughput, with a one-hour maximum hard bound.
- Added persistent per-model/per-stage performance telemetry.
- Preserved finite fallback routing and safe `BLOCKED` termination.
- Updated the CLI identity to AI Engineering Workspace v1.5.5.

### Added tests

- Overlapping evidence does not duplicate model input or create unsafe giant windows.
- Minimal required evidence still covers every required architecture surface.
- Large evidence is divided into context-safe Stage-A batches.
- Completed Stage-A work is reused after a rerun.
- A first model timeout falls back without losing completed work.
- Two model timeouts block safely.
- Streaming structured output records progress and throughput metadata.
- Stage-B citations are rejected unless they reuse exact Stage-A validated evidence ranges.

### Verification

- All active Python modules compiled successfully.
- Twenty-two offline acceptance tests passed.
- The actual overlay archive was applied to a fresh v1.5.4 installation and retested before release.
- No Echo Music source, Git, build, APK, ADB, or phone state was modified.


---

# v1.5.6 — Stage-A Throughput and Truncation Reliability

**Date:** 2026-07-17

### Trigger

The v1.5.5 real Phase 7 rerun produced one 13,644-estimated-token Stage-A batch. Qwen3.5 evaluated 10,468 prompt tokens, produced its first output after 860.95 seconds, and ended at the configured 700-token output ceiling with `done_reason=length`. The JSON was incomplete. The parser incorrectly extracted a nested fact object and reported a schema-shape error instead of output truncation. The fallback 14B model reached its idle deadline without output.

### Changed

- Added a 3,600 estimated-input-token practical Stage-A batch target while preserving the hard context-fit gate.
- Added batch-size-aware Stage-A output reservation between 700 and 1,200 tokens.
- Replaced nested-object scanning with strict complete top-level JSON parsing.
- Retained compatibility with one complete Markdown-fenced JSON object.
- Added deterministic `done_reason=length` detection before JSON and schema validation.
- Added explicit `output_truncated` telemetry and protocol evidence.
- Updated checkpoint compatibility and CLI identity to v1.5.6.

### Added tests

- A Phase-7-shaped seven-window request is split into at least three practical Stage-A batches.
- Incomplete outer JSON cannot be accepted through a complete nested fact object.
- Complete Markdown-fenced JSON remains accepted.
- Stage-A output reservation scales with required records.
- `done_reason=length` is classified as truncation before schema validation.

### Verification

- All active Python modules compiled successfully.
- Twenty-seven offline acceptance tests passed.
- The final overlay archive was applied to a fresh v1.5.5 installation and retested.
- Echo Music source, Git, build, APK, ADB, and phone state were not modified.

---

# v1.5.7 — Stage-A Surface Contract Reliability

**Date:** 2026-07-17

### Trigger

The v1.5.6 real Phase 7 rerun successfully checkpointed Stage-A batches 1 and 2. Batch 3 produced complete JSON from both Qwen models, but both assigned global architecture surfaces to E5 that were not permitted by E5's evidence coverage. The strict validator correctly blocked the decision, but the prompt and schema did not constrain the model strongly enough before generation.

### Changed

- Added batch-specific Stage-A JSON schemas with explicit evidence-ID enums, allowed-surface enums, and source-line numeric bounds.
- Added an `ALLOWED SURFACES BY EVIDENCE ID` section to every Stage-A prompt.
- Marked the overall architecture-surface list as context-only rather than a permitted-label list.
- Added explicit rules prohibiting surfaces not listed for the cited evidence ID.
- Added exact deterministic validation feedback to the bounded fallback request.
- Preserved the v1.5.6 checkpoint format so completed real batches remain resumable.
- Updated CLI identity to v1.5.7.

### Added tests

- Stage-A prompts expose only the permitted surface labels for each evidence ID.
- Batch schemas constrain evidence IDs, surface labels, and source-line bounds.
- Fallback requests receive the exact unsupported-surface validation error.
- v1.5.6 Stage-A checkpoints remain compatible.

### Verification

- All active Python modules compiled successfully.
- Thirty offline acceptance tests passed.
- The final overlay archive was applied to a fresh v1.5.6 installation and retested.
- No Echo Music source, Git, build, APK, ADB, or phone state was modified.
