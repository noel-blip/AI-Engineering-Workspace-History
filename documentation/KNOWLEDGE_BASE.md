# AI Engineering Workspace — Knowledge Base

## Purpose

This document stores stable, verified engineering knowledge.

It is not chronological. Temporary ideas and unverified claims do not belong here.

---

## Workspace Identity

The AI Engineering Workspace exists to perform evidence-based software engineering, not merely to generate code.

Its first target is Echo Music, but its architecture must remain reusable.

---

## Verified Technical Knowledge

### Open WebUI API

- Open WebUI provides REST APIs.
- Browser automation is unnecessary for core communication.
- Authentication uses `POST /api/v1/auths/signin`.
- Successful authentication returns a JWT Bearer token.
- Chat requests can use `POST /api/v1/chat/completions`.
- Streaming responses use Server-Sent Events.
- Assistant text is available in `choices[0].delta.content`.

### Current Runtime

- Python can authenticate with Open WebUI.
- Python can communicate with the local Qwen model.
- Session message history supports multi-turn conversation.
- The workspace can remember a previously selected project.
- Project documentation can be located recursively.
- Source files can be scanned and read recursively.
- Evidence can be included in prompts sent to Qwen.
- Multi-line terminal requests work reliably using an `END` terminator.

### Current Investigation Limitation

Filename keyword matching is insufficient for deep engineering investigation.

The final workspace needs artifact relationships, dependency traversal, content search, and iterative evidence expansion.

---

## Permanent Engineering Principles

### Evidence Before Assumptions

No important engineering decision should be made without verified evidence.

Unknown is an acceptable result.

### Human Ownership

The Project Owner controls vision, priorities, rules, constraints, success criteria, approval, and final acceptance.

### Small Verified Changes

Changes should be focused, reversible, and verified immediately.

### Safety Before Speed

Unsafe automation is worse than slower verified work.

### Continuous Learning

Every cycle should reduce future repeated investigation.

---

## Engineering Artifact Principle

An Engineering Artifact is any item created, modified, investigated, verified, evaluated, or maintained during software engineering.

Examples include:

- Source code
- Documentation
- Configuration
- Build scripts
- Build outputs
- APKs
- Logs
- Stack traces
- Tests
- Screenshots
- Reports
- Project state
- Knowledge

Every engine should operate on generic artifacts through a common workflow.

Artifact-specific handling may exist internally, but the lifecycle must remain artifact-based.

Source code is only one engineering artifact.

---

## Locked Lifecycle

The workspace lifecycle is:

```text
UNDERSTAND
    ↓
DECIDE
    ↓
EXECUTE
    ↓
BUILD & VERIFY
    ↓
EVALUATE
    ↓
LEARN
```

The Project Orchestrator coordinates the lifecycle. Specialized engines perform the work.

---

## Engine Separation

Investigation discovers evidence.

Engineering Analysis interprets evidence.

Planning decides what should change.

Review determines risk and policy compliance.

Change Engine applies controlled artifact changes.

Build and Verification produce new evidence.

Evaluation decides whether progress occurred.

Learning preserves knowledge and synchronizes documentation.

These responsibilities should not be merged casually.

---

## Risk Policy

### Low Risk

Approval required. Engineering review may be skipped.

### Medium Risk

Engineering review and approval required.

### High Risk

Engineering review, architecture validation, and approval required.

Risk must consider more than file count. It should eventually include architecture sensitivity, playback, database, security, dependencies, irreversibility, and blast radius.

---

## Change Engine Policy

The workspace manages engineering changes, not isolated text patches.

A change may modify, create, rename, delete, or update multiple artifacts.

The Change Engine must provide:

- Change graph
- Dependency order
- Validation
- Backups
- Integrity checks
- Rollback
- Change report

AI models propose changes. The workspace validates and applies them.

---

## Documentation Policy

Documentation is part of engineering, not an afterthought.

The workspace maintains two separate documentation domains:

1. Workspace documentation
2. Target-project documentation

At the end of each cycle, the Learning Engine decides which documents need updates and why.

Documentation changes must be evidence-based and verified.

---

## Documentation Set

The workspace maintains six permanent documents:

- `VISION.md`
- `WORKSPACE_SPECIFICATION.md`
- `PROJECT_STATE.md`
- `CHANGELOG.md`
- `KNOWLEDGE_BASE.md`
- `INVESTIGATION_LOG.md`

A new permanent document should be created only when it has:

- A unique purpose
- A different update cadence
- Clear separation from existing documents

---

## Definition of Success

The workspace succeeds when the Project Owner defines direction and approval while the workspace performs the rest of the engineering cycle with minimal manual coordination.

<!-- AI_WORKSPACE_MANAGED_START:CYCLE_20260715_211552_UTC_KNOWLEDGE_BASE -->
# Verified Learning and Documentation Principles

Permanent workspace knowledge must follow verified execution and evaluation evidence rather than stale documentation text or unsupported model claims. A completed capability must never be documented as missing or pending. The Learning Engine must load all permanent documents before generating updates, reject unknown evidence references, enforce the document maintenance policy, create backups, apply updates transactionally, verify resulting hashes, and preserve a final engineering report.

Evidence basis for this principle:
- P1 / UNDERSTAND: Completed UNDERSTAND. Evidence: Investigation and evidence collection verified.
- P2 / DECIDE: Completed DECIDE. Evidence: Analysis, planning, review, and approval verified.
- P3 / EXECUTE: Completed EXECUTE. Evidence: Git checkpoint and atomic modification verified.
- P4 / BUILD_VERIFY: Completed BUILD_VERIFY. Evidence: Source hash, Gradle build, APK hash, archive integrity, manifest, and dex verified.
- P5 / EVALUATE: Completed EVALUATE. Evidence: Qwen evaluation returned GOAL_ACHIEVED in one validated attempt.
<!-- AI_WORKSPACE_MANAGED_END:CYCLE_20260715_211552_UTC_KNOWLEDGE_BASE -->

---

## Evidence Integrity Rules — v1.5.3

1. A filename mentioned in an engineering brief is not automatically decision evidence.
2. Project records required only after success belong to project context and Learning, not the root-cause citation set.
3. Source-level defects require source or configuration evidence before DECIDE.
4. Evidence must be selected by relevance to the engineering question, not prompt order.
5. Every supplied excerpt must retain its original source-file line numbers.
6. A citation is valid only when its entire range was actually supplied to the model.
7. Invalid citations must be repaired from real bounded evidence; ranges must never be silently invented or clamped into validity.
8. If evidence is inadequate, the correct result is BLOCKED in UNDERSTAND—not a speculative DECIDE package.
9. Offline acceptance must reproduce the real failure shape before a real project rerun.
10. Runtime verification remains separate and must not be claimed from desktop evidence.

---

## Verified Knowledge — DECIDE Timeout and Evidence Coverage (2026-07-17)

- A non-streaming local Ollama structured request can remain silent until its HTTP read deadline; silence is not evidence of progress or correctness.
- Increasing a deadline alone is not a valid recovery strategy. The request must be bounded, logged, and routed through a finite fallback policy.
- Generic JSON mode does not encode the Workspace decision contract. Supplying the actual JSON schema reduces protocol ambiguity and allows the prompt itself to remain smaller.
- Evidence adequacy cannot be inferred from high relevance scores or named files. It must be checked against the architecture surfaces required by the owner and against the exact line windows sent to the model.
- Large source files require multi-region evidence; one contiguous window can omit the code that joins state observation, navigation construction, and destination transitions.
- A model transport failure is a Workspace orchestration failure, not an Echo Music defect. It must never trigger an Echo Music workaround or source modification.



---

## Verified Knowledge — Local DECIDE Reliability (2026-07-17)

1. Character count is not a model context guarantee. Every local-model request needs an input estimate, output reserve, and safety margin before transport.
2. A large evidence set should be decomposed by reasoning stage, not merely granted a longer HTTP timeout.
3. Raw source interpretation and final engineering synthesis are separate responsibilities. Citation-valid extracted facts form a safer boundary between them.
4. Completed source interpretation is reusable only when the owner goal and evidence bytes have identical fingerprints.
5. Local-model progress requires streamed transport. A non-streaming HTTP call cannot distinguish active generation from a stalled process.
6. Idle timeout and hard timeout solve different failures: idle timeout detects loss of progress; hard timeout prevents an active request from consuming unlimited time.
7. Deadline selection should learn from measured prompt throughput, output throughput, and first-token latency on the actual machine.
8. Adaptive does not mean unlimited. The v1.5.5 DECIDE hard deadline is always bounded to one hour per attempt.
9. Supporting evidence may supply a missing architecture fact even when another minimal set-cover record is marked `REQUIRED`; architecture completeness is validated globally after Stage A.
10. Device automation remains a separate milestone and must not be mixed into a patch whose failure surface is local-model decision transport.


---

## v1.5.6 Learned Rule — Context Capacity Is Not a Throughput Target

1. A request fitting a model context window does not mean it is operationally appropriate for the local machine.
2. Batch sizing must consider measured prompt-evaluation speed and first-output latency, not only maximum context capacity.
3. `done_reason=length` means the model output was truncated at the generation ceiling; it must be classified before schema validation.
4. Never scan incomplete structured output for a valid nested object. Only a complete top-level payload can authorize engineering decisions.
5. Output reservation must scale with the number of required records and required fields.
6. Preserve protocol evidence and correct the diagnosis from exact metadata rather than assuming model noncompliance.

---

## v1.5.7 Learned Rule — Global Goals Are Not Per-Evidence Labels

1. A global architecture requirement describes what the complete investigation must cover; it does not authorize assigning every surface to every evidence window.
2. Structured-output schemas should constrain categorical fields before generation, not rely only on post-generation rejection.
3. Every Stage-A evidence ID requires an explicit allowed-surface map.
4. Deterministic validation must continue checking the evidence-ID-to-surface relationship even when the model receives an enum-constrained schema.
5. A complete response with invalid metadata is a semantic-contract failure, not a timeout or truncation failure.
6. Fallback prompts must include exact deterministic validation feedback; generic retry text wastes local inference time and may repeat the same error.
7. Valid completed batches should survive a prompt-contract hotfix when their source bytes, goal, citations, and checkpoint schema remain compatible.
