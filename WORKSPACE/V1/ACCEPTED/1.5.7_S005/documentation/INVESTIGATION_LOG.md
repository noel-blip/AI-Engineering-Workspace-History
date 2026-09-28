# AI Engineering Workspace — Investigation Log

## Purpose

This document preserves the reasoning behind significant engineering decisions.

Each investigation records the problem, evidence, alternatives, decision, result, and lesson.

---

## INV-001 — Programmatic Open WebUI Access

**Question:** Can Open WebUI be controlled without browser automation?

**Evidence:**

- Local API documentation was inspected.
- REST endpoints were available.

**Decision:** Use Python HTTP requests.

**Result:** Browser automation was rejected for core communication.

---

## INV-002 — Authentication

**Question:** How should the workspace authenticate?

**Evidence:**

- Protected endpoints rejected unauthenticated requests.
- `POST /api/v1/auths/signin` returned a token.

**Decision:** Authenticate once and reuse the Bearer token.

---

## INV-003 — Local Model Communication

**Question:** Can Python communicate with local Qwen through Open WebUI?

**Evidence:**

- Chat-completions requests succeeded.
- Streaming responses were received.

**Decision:** Use the OpenAI-compatible chat-completions interface.

---

## INV-004 — Streaming Reconstruction

**Question:** How should streamed responses become readable output?

**Evidence:**

- Assistant fragments appeared in `choices[0].delta.content`.

**Decision:** Concatenate streamed content fragments while printing them live.

---

## INV-005 — Session Memory

**Problem:** The model forgot earlier messages during the same run.

**Decision:** Maintain a `messages` list containing user and assistant turns.

**Result:** Multi-turn session conversation worked.

---

## INV-006 — Native Open WebUI Chat Persistence

**Evidence collected:**

- Open WebUI stores conversations internally.
- Chats use a `chat_id`.
- Browser network traffic showed `chat_id`, `parent_id`, `user_message`, and message IDs.
- Chat endpoints exist for creating, retrieving, listing, updating, and deleting chats.

**Decision:**

Open WebUI should be the future single source of truth for persistent chat history. A duplicate `messages.json` store should not be created.

**Current status:**

The active runtime still uses in-memory conversation history. Native chat continuation is known but not yet integrated.

---

## INV-007 — Project Persistence

**Problem:** Re-entering the Echo Music path every run was wasteful.

**Decision:** Store `PROJECT_PATH=` in `last_project.txt`.

**Evidence:** The workspace reopened the previous Echo Music root successfully.

---

## INV-008 — Recursive Documentation Discovery

**Problem:** Echo Music documentation existed inside nested folders.

**Decision:** Search recursively instead of requiring a fixed documentation path.

**Evidence:**

- `PROJECT_STATE.md` and `CHANGELOG.md` were found inside nested Echo Music directories.

---

## INV-009 — Source Evidence

**Problem:** Qwen answered from generic knowledge instead of project evidence.

**Decision:** Add recursive source scanning, safe file reading, and evidence-context construction.

**Evidence:**

- `MainActivity.kt` was discovered, read, and included in the model prompt.

---

## INV-010 — Investigation Quality

**Evidence:**

- Filename search found some relevant files.
- It also selected weak matches, such as generic `add` resources for a sleep-timer request.
- Qwen sometimes described files not included in evidence.

**Decision:**

The current filename-based investigation is acceptable as a foundation but not sufficient for the final workspace.

**Required future improvements:**

- Content search
- Symbol extraction
- Dependency traversal
- Artifact relationships
- Iterative evidence expansion
- Evidence citation and verification

---

## INV-011 — Multi-Line Input

**Problem:** Engineering briefs require paragraphs, lists, and constraints.

**Experiment:** Double-Enter submission.

**Failure:** Windows CMD paste behavior made the workflow unreliable.

**Decision:** Use `END` on a separate line as the submission terminator.

**Result:** Large multi-line engineering briefs became reliable.

---

## INV-012 — Project Identity Change

**Problem:** Evidence collection still required the Project Owner to manually coordinate ChatGPT, Qwen, file edits, builds, APK installation, logs, and debugging.

**Decision:** Transform the project into an AI Engineering Workspace.

**Result:** The goal expanded from answering questions to performing engineering cycles.

---

## INV-013 — Six-Phase Lifecycle

**Alternatives:** Ad hoc workflow versus fixed lifecycle.

**Decision:**

```text
UNDERSTAND
DECIDE
EXECUTE
BUILD & VERIFY
EVALUATE
LEARN
```

**Reason:** Stable phases improve automation, safety, resumability, and auditing.

---

## INV-014 — Project Orchestrator

**Problem:** Independent engines need workflow coordination.

**Decision:** Create a state-machine Orchestrator that tracks phase, goal, evidence, analysis, plan, review, approval, completion, and reports.

**Implementation:** `orchestrator.py` created.

**Current limitation:** Not integrated.

---

## INV-015 — Engineering Analysis Separation

**Problem:** Investigation, reasoning, and planning were becoming mixed.

**Decision:** Separate them.

- Investigation discovers facts.
- Engineering Analysis interprets facts.
- Planning creates actions.

**Implementation:** `engineering_analysis.py` created.

---

## INV-016 — Planning Engine

**Decision:** Plans require target artifacts, tasks, expected outcome, verification, rollback, risk, and readiness.

**Implementation:** `planning_engine.py` created.

**Current limitation:** Plan population is not automated.

---

## INV-017 — Risk-Based Review

**Problem:** Mandatory review slows low-risk changes; no review is unsafe.

**Decision:** Use risk-based review.

- Low risk → Approval
- Medium risk → Review + Approval
- High risk → Review + Architecture validation + Approval

**Implementation:** `review_engine.py` created.

**Current limitation:** Risk scoring is preliminary.

---

## INV-018 — Patch Engine Rejected

**Problem:** A patch-oriented model focused too narrowly on one file and text replacement.

**Evidence:** Real engineering changes may modify, create, rename, or delete multiple dependent artifacts.

**Decision:** Replace Patch Engine with Change Engine.

**Result:** Execution is defined as controlled engineering change management.

---

## INV-019 — Documentation Set

**Problem:** Too many permanent documents increase maintenance cost.

**Decision:** Keep six permanent workspace documents.

- Vision
- Specification
- Project State
- Changelog
- Knowledge Base
- Investigation Log

**Rule:** Add another permanent document only when its purpose and update cadence are genuinely distinct.

---

## INV-020 — Documentation Authority

**Decision:** Documentation defines the intended system.

When code and specification disagree, code should be corrected or the specification intentionally revised based on evidence.

---

## INV-021 — Two Documentation Domains

**Problem:** The workspace and Echo Music evolve independently.

**Decision:** Maintain separate workspace and target-project documentation.

A workspace capability change updates workspace docs.

An Echo Music engineering change updates Echo Music docs.

A cycle may update both when both were affected.

---

## INV-022 — Engineering Artifact Abstraction

**Problem:** Engines were described around source code, while real engineering also uses documentation, logs, builds, tests, screenshots, and reports.

**Alternatives:**

1. Teach every engine separately about every artifact type.
2. Use a generic Engineering Artifact abstraction.

**Decision:** Use Option 2.

**Definition:** Any item created, modified, investigated, verified, evaluated, or maintained during software engineering is an Engineering Artifact.

**Result:** Every engine will use a common artifact-based workflow.

---

## Current Investigation

### Goal

Integrate the v1.0 Foundation engines into one verified Understand → Decide workflow.

### Required evidence before implementation

- Current contents of all Python modules
- Import compatibility
- Data-model compatibility
- Active `main.py` behavior
- Failure-safe integration plan
- Test procedure proving v0.9 behavior remains recoverable

### Next action

Begin a new chat with the six documentation files and current Python source files, verify the real implementation, then build the smallest integration slice.

<!-- AI_WORKSPACE_MANAGED_START:CYCLE_20260715_211552_UTC_INVESTIGATION_LOG -->
# Investigation — Grounded Learning for AI Engineering Workspace v1.4 — Six-Phase Lifecycle Integrated

Problem: the documentation snapshot contained stale implementation status, and the documentation model repeated those obsolete claims even after repair instructions.

Evidence: deterministic validation rejected claims that completed execution, build, verification, and evaluation capabilities were missing or pending. It also rejected limitations that had no support in the verified execution evidence.

Decision: keep model-generated documentation as the preferred path, but make the workspace fall back to a deterministic evidence-derived documentation plan when semantic contradictions persist. The fallback remains subject to the same evidence-reference, scope, backup, transaction, and hash checks.

Result: Cycle `CYCLE_20260715_211552_UTC` completed with Evaluation verdict `GOAL_ACHIEVED`. The first five lifecycle phases are integrated and verified. The Learning Engine is now being tested against an isolated copy of all permanent documentation.

Verified completed work:
- P1 / UNDERSTAND: Completed UNDERSTAND. Evidence: Investigation and evidence collection verified.
- P2 / DECIDE: Completed DECIDE. Evidence: Analysis, planning, review, and approval verified.
- P3 / EXECUTE: Completed EXECUTE. Evidence: Git checkpoint and atomic modification verified.
- P4 / BUILD_VERIFY: Completed BUILD_VERIFY. Evidence: Source hash, Gradle build, APK hash, archive integrity, manifest, and dex verified.
- P5 / EVALUATE: Completed EVALUATE. Evidence: Qwen evaluation returned GOAL_ACHIEVED in one validated attempt.

Scope and limitations:
- Phone and runtime behavior were not verified by this desktop-only evidence set.

Lesson learned: permanent engineering memory must be model-independent. A language model may propose wording, but verified evidence controls what the workspace is allowed to preserve.
<!-- AI_WORKSPACE_MANAGED_END:CYCLE_20260715_211552_UTC_INVESTIGATION_LOG -->

<!-- AI_WORKSPACE_MANAGED_START:CYCLE_20260716_174943_UTC_INVESTIGATION_LOG -->
# Investigation — Grounded Learning for Verified Engineering Cycle

Problem: the documentation snapshot contained stale implementation status, and the documentation model repeated those obsolete claims even after repair instructions.

Evidence: deterministic validation rejected claims that completed execution, build, verification, and evaluation capabilities were missing or pending. It also rejected limitations that had no support in the verified execution evidence.

Decision: keep model-generated documentation as the preferred path, but make the workspace fall back to a deterministic evidence-derived documentation plan when semantic contradictions persist. The fallback remains subject to the same evidence-reference, scope, backup, transaction, and hash checks.

Result: Cycle `CYCLE_20260716_174943_UTC` completed with Evaluation verdict `GOAL_ACHIEVED`. All approved desktop engineering tasks completed. The final source state passed semantic review, the explicit build succeeded, and deterministic source/artifact/scope verification passed.

Verified completed work:
- T001 / READ_SOURCE: Read and confirm the current source state of Echo-Music-main/app/src/main/kotlin/com/music/echo/utils/EmbeddedArtworkFetcher.kt. Evidence: Echo-Music-main/app/src/main/kotlin/com/music/echo/utils/EmbeddedArtworkFetcher.kt | SHA-256 03707BA1EDFAB9E3F0596664E57FCA9F752A34D554DF7A078BB65B346413DC3D | 71 line(s)
- T002 / GIT_CHECKPOINT: Create a verified Git checkpoint before source changes. Evidence: Checkpoint ai-workspace/checkpoint/20260716-230840-before-execution; Commit 9f3e2f5b5c9c82991817d5d7a86d35626a31e0f7; Repository C:\Users\91939\Downloads\Echo-Music-main\Echo-Music-main
- T003 / MODIFY_FILE: Repair EmbeddedArtworkFetcher.kt: Use Timber.tag("EchoMusic").d(...) rather than passing the tag as Timber.d's message argument. | Log only artwork.size, for example Timber.tag("TAG").d("%d", artwork.size). Evidence: Implementation model: qwen2.5-coder:14b; Patch generation attempts: 1; Echo-Music-main/app/src/main/kotlin/com/music/echo/utils/EmbeddedArtworkFetcher.kt | 03707BA1EDFAB9E3F0596664E57FCA9F752A34D554DF7A078BB65B346413DC3D -> 60ED1871AA89C84F4BFBDEA8B72BB3D775B8B85B0EA455863ED1F870A5D3FBEC
- T004 / CODE_REVIEW: Review the actual applied source changes against every approved behavior, API, privacy, and scope constraint. Evidence: Semantic code review: APPROVED; Review model: qwen2.5-coder:14b; Review summary: The applied changes meet all the specified constraints and requirements.
- T005 / BUILD: Run approved Gradle task(s): assembleArm64FossDebug Evidence: Gradle tasks: assembleArm64FossDebug; Exit code: 0; Build log: C:\Users\91939\Documents\Evidence Collection on Agent\Agent\workspace_logs\builds\20260716-231750-assembleArm64FossDebug.log; Transient retry used: False; Artifact: app/build/outputs/apk/arm64Foss/debug/app-arm64-foss-debug.apk | SHA-256 AE54456C51FAD1DBDE389E0608AF38C3A6292147A5D749DD0899129FAC7C3A62
- T006 / VERIFY: Verify all approved desktop success criteria in one evidence pass. Evidence: Source exists: Echo-Music-main/app/src/main/kotlin/com/music/echo/utils/EmbeddedArtworkFetcher.kt: 2540 bytes; Source hash: Echo-Music-main/app/src/main/kotlin/com/music/echo/utils/EmbeddedArtworkFetcher.kt: 60ED1871AA89C84F4BFBDEA8B72BB3D775B8B85B0EA455863ED1F870A5D3FBEC; Source content 1: Echo-Music-main/app/src/main/kotlin/com/music/echo/utils/EmbeddedArtworkFetcher.kt: found 1 exact occurrence(s); Semantic post-implementation code review: The applied changes meet all the specified constraints and requirements.; Build log exists: C:\Users\91939\Documents\Evidence Collection on Agent\Agent\workspace_logs\builds\20260716-231750-assembleArm64FossDebug.log; Gradle build result: BUILD SUCCESSFUL; Artifact exists: C:\Users\91939\Downloads\Echo-Music-main\Echo-Music-main\app\build\outputs\apk\arm64Foss\debug\app-arm64-foss-debug.apk | 77486709 bytes; Artifact SHA-256: AE54456C51FAD1DBDE389E0608AF38C3A6292147A5D749DD0899129FAC7C3A62; Artifact archive integrity: 1565 entries; APK structure: manifest=True, dex=True; Recorded generated artifacts allowed: app/build/outputs/apk/arm64Foss/debug/app-arm64-foss-debug.apk; Approved target files changed: app/src/main/kotlin/com/music/echo/utils/EmbeddedArtworkFetcher.kt; No unintended repository files changed: Only approved source changes and recorded generated artifacts differ from the checkpoint.; Approved verification requirements recorded: 6 requirement(s): Verify source file E1 still exists and contains exactly one compliant log at line 32. | Confirm no unintended files were modified. | Record SHA-256 of generated APK if successful (optional per instructions, but good practice). | Verify the final source satisfies every explicit owner behavior, API, privacy, and scope constraint. | Run the explicitly requested desktop build. | Verify all requested source, build, artifact, archive, and repository-scope evidence.; Device verification policy: Runtime/device checks were intentionally excluded by the approved desktop-only goal.

Scope and limitations:
- Phone and runtime behavior were not verified by this desktop-only evidence set.

Lesson learned: permanent engineering memory must be model-independent. A language model may propose wording, but verified evidence controls what the workspace is allowed to preserve.
<!-- AI_WORKSPACE_MANAGED_END:CYCLE_20260716_174943_UTC_INVESTIGATION_LOG -->

---

## INV-023 — Phase 7 Evidence Selection and Citation Failure

**Date:** 2026-07-17

**Observed failure:** The first real Echo Music Phase 7 run selected `PROJECT_STATE.md` and `CHANGELOG.md` as E1/E2 while excluding the navigation implementation. Qwen then cited source lines that were not supplied, including ranges beyond the available evidence.

**Root causes:**

- Investigation ranked explicit filename mentions before semantic implementation relevance.
- DECIDE was limited to the first two selected files.
- Project documentation was duplicated as source evidence even though it was already loaded as project context.
- Evidence excerpts did not explicitly model original source-line windows.
- Repair context was derived from invalid citations and could omit the real implementation evidence.
- No adequacy gate prevented DECIDE from running on documentation-only evidence.

**Decision:** Introduce hybrid semantic ranking, source/documentation separation, bounded original-line evidence windows, strict citation validation, bounded repair evidence, and a pre-DECIDE adequacy gate.

**Offline experiment:** A synthetic Phase 7 repository contained heavily matching `PROJECT_STATE.md` and `CHANGELOG.md` plus `MainActivity.kt`, `ContentSettings.kt`, and `PreferenceKeys.kt`. The repaired system selected the three implementation artifacts for DECIDE and excluded the project records from decision slots.

**Result:** Four new regression tests and the ten pre-existing lifecycle tests passed. No Echo Music source, build, Git, ADB, or phone state was touched.

**Remaining requirement:** Repeat the acceptance suite on the user's Windows environment before rerunning the real Phase 7 investigation.

---

## 2026-07-17 — First Real Phase 7 Rerun on v1.5.3

### Observed

- UNDERSTAND ranked eight real Echo Music artifacts.
- DECIDE evidence selected bounded windows from `PreferenceKeys.kt`, `LibraryScreen.kt`, `ContentSettings.kt`, and `MainActivity.kt`.
- The adequacy gate reported `READY`.
- `qwen3.5:9b-q4_K_M` was invoked through Ollama native structured output with a 12,288-token context.
- No structured response arrived before the 900-second read timeout.
- The Workspace unloaded the model in final cleanup and terminated with `Workspace failed`.

### Classification

- Echo Music defect status: not investigated to a valid DECIDE conclusion.
- Workspace defect 1: no timeout retry/fallback path in DECIDE.
- Workspace defect 2: adequacy did not prove the owner-required architecture surfaces in the exact supplied windows.
- Echo Music source changes: none.
- Build/APK/device work: none.

### Corrective decision

Implement v1.5.4 with architecture set-cover, multi-region evidence windows, explicit JSON schema output, compact prompt construction, bounded deadlines, fallback routing, persistent timeout logs, and safe `BLOCKED` termination.

### Offline result

Seventeen acceptance tests passed after the correction. Real Ollama and real Echo Music execution remain intentionally unverified until Windows-local acceptance succeeds.



---

## 2026-07-17 — Real Phase 7 Rerun on v1.5.4

### Observed

- UNDERSTAND ranked real Echo Music implementation artifacts and reported all six required Collector Mode/navigation architecture surfaces as covered.
- DECIDE selected eight source windows from `MainActivity.kt`, `PreferenceKeys.kt`, `ContentSettings.kt`, and `LibraryScreen.kt`.
- The assembled model prompt was 52,147 characters while the configured context was 8,192 tokens.
- The primary `qwen3.5:9b-q4_K_M` request reached its 360-second deadline.
- The fallback `qwen2.5-coder:14b` request reached its 480-second deadline.
- The Orchestrator preserved both protocol logs and stopped as `BLOCKED`.

### Classification

- Echo Music defect status: no valid DECIDE conclusion yet.
- Workspace defect: the transport layer bounded time but did not bound or decompose the reasoning payload.
- Echo Music modifications: none.
- Build/APK/device operations: none.

### Corrective decision

Implement v1.5.5 with conservative context preflight, overlapping-window deduplication, minimal required evidence, Stage-A citation-valid fact extraction, compact Stage-B synthesis, resumable checkpoints, streamed progress telemetry, adaptive idle/hard deadlines, and per-model performance history.

### Offline result

Twenty-two acceptance tests passed. The next evidence must come from a Windows-local acceptance run followed by one real Phase 7 DECIDE rerun with the phone disconnected.


---

## 2026-07-17 — Real Phase 7 Rerun on v1.5.5

### Evidence inspected

The preserved protocol log showed:

- model: `qwen3.5:9b-q4_K_M`;
- prompt tokens evaluated: 10,468;
- prompt throughput: 12.3829 tokens/second;
- output tokens: exactly 700;
- output throughput: 3.0831 tokens/second;
- first output latency: 860.954 seconds;
- total elapsed: 1,088 seconds;
- completion reason: `length`;
- response: incomplete JSON ending inside a fact string.

The fallback `qwen2.5-coder:14b` produced no response characters and exceeded the 900-second idle timeout.

### Corrected diagnosis

The earlier hypothesis that the model returned a wrapper or incorrect `facts` type was false. The primary response was truncated by the output-token ceiling. The parser then incorrectly scanned the incomplete outer response and returned a complete nested fact object, which caused the secondary `facts must be a list` error.

### Decision

Implement v1.5.6 as a focused hotfix: practical Stage-A batching, scaled output reservation, strict top-level JSON parsing, and explicit output-truncation classification. Do not add the unrelated ADB engine to this correction.

### Offline result

Twenty-seven acceptance tests passed. The next proof is Windows-local acceptance followed by the same real Phase 7 DECIDE rerun with the phone disconnected.

---

## 2026-07-17 — Real Phase 7 Rerun on v1.5.6

### Observed

- Seven evidence records were split into seven Stage-A batches.
- Batch 1 completed with Qwen3.5 in 307.0 seconds and was checkpointed.
- Batch 2 completed with Qwen3.5 in 269.2 seconds and was checkpointed.
- Batch 3 completed with Qwen3.5 in 418.4 seconds but failed deterministic validation.
- The fallback Qwen2.5-Coder response completed in 701.4 seconds and failed the same validation class.
- E5 permitted `navigation_graph`, `preference_observation_path`, and `preference_write_path`.
- Both models assigned one or more unsupported global surfaces to E5.
- The Workspace stopped safely as `BLOCKED` and preserved both protocol logs.

### Classification

- Echo Music root cause status: not yet decided.
- Workspace defect: Stage-A prompt/schema ambiguity between global required surfaces and per-evidence permitted surfaces.
- Safety gate: correct.
- Checkpoint behavior: correct; batches 1 and 2 are preserved.
- Echo Music/device modifications: none.

### Corrective decision

Implement v1.5.7 with a per-evidence surface map in the prompt, batch-specific structured schemas, exact validation feedback on fallback, and compatibility with the existing v1.5.6 checkpoint.

### Offline result

Thirty acceptance tests passed. The next proof is Windows-local acceptance followed by resuming the same Phase 7 goal with the phone disconnected.
