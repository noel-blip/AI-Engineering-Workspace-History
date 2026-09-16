# AI Engineering Workspace
## Technical Architecture and Engine Contracts

## 1. Purpose

This document is the authoritative technical specification for the AI Engineering Workspace.

It defines:

- Lifecycle phases
- Engine responsibilities
- Engineering Artifact abstraction
- Data contracts
- Approval rules
- Safety rules
- Documentation synchronization
- Completion criteria

Implementation must conform to this specification.

---

## 2. Workspace Identity

**Primary target:** Echo Music Android project  
**Long-term use:** Reusable across software projects  
**Operating principle:** Evidence-based engineering with human ownership

The workspace must automate investigation, analysis, planning, review, engineering changes, build, verification, evaluation, learning, and documentation maintenance.

---

## 3. Engineering Artifact Abstraction

An `EngineeringArtifact` is any item created, modified, investigated, verified, evaluated, or maintained during the software engineering lifecycle.

Artifact examples:

- Source files
- Documentation
- Configuration
- Resources
- Build scripts
- Build outputs
- APKs and AABs
- Logs
- Stack traces
- Test results
- Screenshots
- Reports
- Project state
- Knowledge entries

Every engine must operate on generic engineering artifacts rather than hardcoding one artifact type into the workflow.

Artifact-specific handlers may exist internally, but the engine contract remains artifact-based.

### Minimum Artifact Metadata

Each artifact should eventually expose:

- `artifact_id`
- `artifact_type`
- `project_id`
- `path_or_reference`
- `content_or_metadata`
- `version_or_hash`
- `source`
- `created_at`
- `modified_at`
- `verification_status`
- `relationships`
- `risk_level`

---

## 4. Human and AI Roles

### Project Owner

Defines vision, goal, rules, constraints, success criteria, priorities, approval boundaries, and final acceptance.

### ChatGPT

Acts as engineering architect and reviewer. It may help define briefs, challenge assumptions, review risky plans, and evaluate reports.

### Local AI Model

Assists with source interpretation, engineering analysis, planning, code generation, failure analysis, and debugging hypotheses.

### Rule

No AI model is an authority. AI output remains unverified until supported by project evidence or build/runtime/test results.

---

## 5. Project Orchestrator

The Project Orchestrator controls workflow state and engine order.

It must track:

- Engineering brief
- Current phase
- Current cycle
- Evidence package
- Analysis
- Plan
- Risk
- Review state
- Approval state
- Change state
- Build state
- Verification state
- Evaluation result
- Documentation synchronization state
- Completion state
- Stop reason

The Orchestrator coordinates engines but must not contain specialized engine logic.

---

## 6. Locked Lifecycle

### Phase 1 — UNDERSTAND

- Load workspace documentation
- Load target-project documentation
- Discover engineering artifacts
- Investigate relevant artifacts
- Collect evidence
- Verify evidence
- Record assumptions and unknowns

**Output:** Verified Evidence Package

### Phase 2 — DECIDE

- Root-cause analysis
- Dependency analysis
- Architecture analysis
- Risk analysis
- Trade-off analysis
- Performance analysis
- Regression analysis
- Implementation strategy
- Implementation plan
- Risk assessment
- Conditional engineering review

**Output:** Approved or reviewable Implementation Plan

### Phase 3 — EXECUTE

- Enforce approval
- Build change graph
- Determine change order
- Create change tasks
- Generate proposed changes
- Validate proposed changes
- Back up affected artifacts
- Apply small verified change
- Verify artifact integrity
- Roll back when required

**Output:** Engineering Change Result

### Phase 4 — BUILD & VERIFY

- Build project
- Generate build artifacts
- Capture compiler diagnostics
- Install or launch when permitted
- Run smoke tests
- Validate goal
- Detect regressions
- Capture runtime and test evidence

**Output:** Build and Verification Evidence

### Phase 5 — EVALUATE

- Compare previous and current evidence
- Determine whether evidence improved
- Determine whether success criteria were met
- Determine whether regressions were introduced
- Determine whether unknowns were reduced
- Decide continue, complete, or stop-and-report

**Output:** Evaluation Result

### Phase 6 — LEARN

- Extract new verified knowledge
- Determine affected projects
- Determine affected documents
- Update workspace documentation
- Update target-project documentation
- Verify documentation consistency
- Preserve engineering history
- Produce final or cycle report

**Output:** Knowledge Update and Engineering Report

---

## 7. Current Implementation Status

### Integrated and Tested — v0.9 Runtime

- Open WebUI authentication
- Chat requests
- SSE streaming
- Clean response reconstruction
- Session conversation memory
- Project selection
- Last-project persistence
- Documentation discovery
- Documentation loading
- Recursive source discovery
- Source-file reading
- Basic filename-based evidence collection
- Structured evidence prompts
- Multi-line input using `END`

### Implemented but Not Integrated — v1.0 Foundation

- `orchestrator.py`
- `engineering_analysis.py`
- `planning_engine.py`
- `review_engine.py`

### Designed but Not Implemented

- Generic Engineering Artifact model
- Artifact Discovery Engine
- Change Engine
- Build Engine
- Verification Engine
- Evaluation Engine
- Learning Engine
- Persistent Evidence Repository
- Documentation synchronization
- Autonomous loop
- Resume interrupted cycles
- Automatic log collection
- Multi-model collaboration

---

## 8. Engine Contracts

### Documentation Engine

**Input:** Project identifiers, document rules  
**Output:** Documentation artifact set and context  
**Responsibilities:** Discover, load, compare, update, and verify documentation.

### Artifact Discovery Engine

**Input:** Project path and artifact-discovery policy  
**Output:** Artifact inventory and relationship candidates  
**Responsibilities:** Discover all relevant engineering artifacts.

### Investigation Engine

**Input:** Engineering brief and artifact inventory  
**Output:** Evidence Package  
**Responsibilities:** Search, read, follow relationships, identify relevant artifacts, and separate facts from assumptions.

### Engineering Analysis Engine

**Input:** Verified Evidence Package  
**Output:** Engineering Analysis  
**Responsibilities:** Root cause, risks, trade-offs, dependencies, strategy, assumptions, unknowns, confidence.

### Planning Engine

**Input:** Engineering Analysis  
**Output:** Implementation Plan  
**Responsibilities:** Ordered tasks, target artifacts, expected outcome, verification plan, rollback plan, risks.

### Review Engine

**Input:** Implementation Plan, rules, constraints  
**Output:** Review Result  
**Responsibilities:** Risk score, policy validation, findings, recommendations, blocking reasons, review requirement.

### Change Engine

**Input:** Approved Implementation Plan and target artifacts  
**Output:** Engineering Change Result  
**Responsibilities:** Change graph, ordering, AI-assisted change generation, validation, backup, apply, integrity checks, rollback.

### Build Engine

**Input:** Changed project  
**Output:** Build Evidence and build artifacts  
**Responsibilities:** Incremental/full builds, diagnostics, artifact location, build history.

### Verification Engine

**Input:** Build artifacts, goal, success criteria  
**Output:** Verification Evidence  
**Responsibilities:** Launch, smoke tests, goal validation, regression checks, runtime evidence.

### Evaluation Engine

**Input:** Previous Evidence, new Evidence, success criteria  
**Output:** Evaluation Result  
**Responsibilities:** Determine improvement, completion, regression, sufficiency, and next action.

### Learning Engine

**Input:** Full cycle state and Evaluation Result  
**Output:** Knowledge Update and documentation changes  
**Responsibilities:** Extract knowledge, update both documentation systems, verify consistency, preserve resumable state.

---

## 9. Structured Data Contracts

Engine communication must use structured objects rather than relying only on free-form prompts.

Required conceptual flow:

```text
EngineeringBrief
    ↓
ArtifactInventory
    ↓
EvidencePackage
    ↓
EngineeringAnalysis
    ↓
ImplementationPlan
    ↓
ReviewResult
    ↓
EngineeringChangeJob
    ↓
EngineeringChangeResult
    ↓
BuildEvidence
    ↓
VerificationEvidence
    ↓
EvaluationResult
    ↓
KnowledgeUpdate
    ↓
EngineeringReport
```

---

## 10. Approval Policy

### Low Risk

Plan → Approval → Execute

### Medium Risk

Plan → Engineering Review → Approval → Execute

### High Risk

Plan → Engineering Review → Architecture Validation → Approval → Execute

No engineering change may bypass approval policy.

---

## 11. Safety Rules

The workspace must never:

- Modify artifacts without recoverable backups where applicable
- Apply unvalidated AI output
- Ignore build failures
- Ignore runtime failures
- Ignore regressions
- Continue after critical corruption
- Invent project facts
- Skip evidence collection
- Skip verification
- Destroy recoverable state
- Overwrite documentation without consistency checks
- Mix workspace documentation with target-project documentation
- Claim success without evidence

---

## 12. Documentation Synchronization

Workspace documentation and target-project documentation are separate systems.

At the end of every engineering cycle, the Learning Engine must:

1. Determine which project or projects were affected.
2. Determine which documents require updates.
3. Generate documentation changes.
4. Verify consistency against evidence.
5. Apply approved updates.
6. Preserve prior engineering history.
7. Record what changed and why.

### Workspace Documentation

- `VISION.md`
- `WORKSPACE_SPECIFICATION.md`
- `PROJECT_STATE.md`
- `CHANGELOG.md`
- `KNOWLEDGE_BASE.md`
- `INVESTIGATION_LOG.md`

### Target-Project Documentation

Each target project may maintain its own project state, changelog, knowledge base, and investigation log.

The workspace must never merge the two documentation domains accidentally.

---

## 13. Completion Criteria

The workspace is complete when the Project Owner only needs to provide:

- Goal
- Rules
- Constraints
- Success criteria
- Approval

The workspace must then autonomously:

- Understand
- Investigate
- Analyze
- Plan
- Review
- Execute
- Build
- Verify
- Evaluate
- Learn
- Update documentation
- Repeat

until the goal is achieved or evidence proves that further progress is not currently possible.

<!-- AI_WORKSPACE_MANAGED_START:CURRENT_IMPLEMENTATION_STATUS -->
# Verified Phase 6 Contract — Grounded Learning

Phase 6 now follows this verified contract:

1. Require a `GOAL_ACHIEVED` Evaluation with no remaining work.
2. Load every Markdown document in the documentation directory before constructing the update instruction.
3. Select required documents using the session, milestone, and architecture-change policy.
4. Accept model-generated managed sections only after schema, evidence-reference, scope, and semantic non-contradiction validation.
5. When semantic contradictions persist, synthesize a conservative deterministic plan from completed task and evaluation evidence.
6. Back up every target document, stage all changes, commit them transactionally, restore backups on failure, and verify before/after hashes.
7. Generate a permanent engineering learning report.

Verified cycle evidence:
- P1 / UNDERSTAND: Completed UNDERSTAND. Evidence: Investigation and evidence collection verified.
- P2 / DECIDE: Completed DECIDE. Evidence: Analysis, planning, review, and approval verified.
- P3 / EXECUTE: Completed EXECUTE. Evidence: Git checkpoint and atomic modification verified.
- P4 / BUILD_VERIFY: Completed BUILD_VERIFY. Evidence: Source hash, Gradle build, APK hash, archive integrity, manifest, and dex verified.
- P5 / EVALUATE: Completed EVALUATE. Evidence: Qwen evaluation returned GOAL_ACHIEVED in one validated attempt.

Evaluation verdict: `GOAL_ACHIEVED`. The first five lifecycle phases are integrated and verified. The Learning Engine is now being tested against an isolated copy of all permanent documentation.
<!-- AI_WORKSPACE_MANAGED_END:CURRENT_IMPLEMENTATION_STATUS -->

---

## Evidence Integrity Gate — v1.5.3

### Hybrid investigation

UNDERSTAND must rank candidate artifacts using:

- explicit source references
- filename and path concepts
- source identifiers
- content-term overlap
- multi-term phrase overlap
- artifact type
- stale/generated/archive exclusions

Project records referenced only for later documentation, Learning, evaluation reporting, or Git closure must not displace implementation evidence.

### Evidence windows

Each DECIDE evidence record must contain:

- stable evidence ID
- project-relative path
- artifact kind
- relevance score and selection reason
- original source-line start and end
- total source-file line count
- bounded supplied lines

All displayed citation numbers must be original source-file line numbers.

### Adequacy rule

Before DECIDE, a source-level engineering request must have at least one readable and sufficiently relevant source/configuration artifact marked as required decision evidence. Otherwise the Orchestrator must stop in UNDERSTAND with `BLOCKED`.

### Citation rule

A citation is valid only when:

- the evidence ID exists
- the range is ordered and positive
- the entire range lies inside the supplied source-line window
- the range is not excessively broad
- the claim is meaningful
- every required evidence record is cited
- every planned target has a verified citation

The validator must not silently clamp an out-of-window citation into validity.

### Repair rule

A repair attempt must receive explicit valid bounds and real bounded excerpts for every selected evidence record. Invalid prior ranges must never define the only repair context.

---

## DECIDE Architecture Coverage and Transport Contract — v1.5.4

### Architecture coverage

For Collector Mode live-navigation investigations, UNDERSTAND must establish source evidence for all of these surfaces before DECIDE:

1. preference declaration/persistence key;
2. preference write path;
3. live preference observation path;
4. navigation graph or destination construction;
5. active-destination transition surface;
6. Online Home reachability surface.

File names and full-file matches are insufficient. The final adequacy gate must verify that every required surface is represented in the exact source-line windows supplied to the model.

### Multi-region evidence

A large implementation file may produce multiple evidence IDs when relevant regions are too distant for one bounded window. Each window must preserve:

- project-relative path;
- original source-line bounds;
- coverage tags;
- relevance metadata;
- strict citation containment.

### Local-model transport

The initial DECIDE request must:

- use Ollama native structured output with thinking disabled;
- supply an explicit JSON schema;
- avoid duplicate copies of the complete owner goal;
- use bounded context and output budgets;
- record the prompt size and selected model;
- enforce a bounded per-attempt deadline.

A timed-out attempt must preserve evidence, unload the failed model when possible, and retry once using the configured fallback route. Exhausting the bounded attempts must return `BLOCKED` through the Orchestrator rather than terminate the Workspace as an unhandled failure.

Transport recovery does not authorize EXECUTE. A valid, citation-checked DECIDE package and owner approval remain mandatory.



---

## DECIDE Decomposition, Budget, and Progress Contract — v1.5.5

### Preflight budget

Before every local structured-output request, the Workspace must:

1. conservatively estimate input tokens from UTF-8 payload size;
2. reserve the requested output budget;
3. reserve a fixed safety margin;
4. select the smallest supported context window that fits;
5. refuse transport when the request cannot fit the maximum supported context.

The estimator is deliberately conservative and dependency-free. It is not represented as exact Qwen tokenization.

### Evidence normalization

Overlapping evidence windows from the same source file should be merged only when their bounded union remains safe. The final records must retain original source-line numbering, coverage tags, and project-relative paths. Only a minimal set-cover subset should be marked `REQUIRED`; other relevant records remain available as supporting evidence.

### Two-stage DECIDE

`Stage A — Source Fact Extraction`

- Operates on bounded evidence batches.
- Extracts implementation facts and unknowns only.
- Does not propose a correction.
- Validates evidence IDs, original source-line ranges, architecture surfaces, and meaningful claims before persistence.
- Saves every completed batch under a goal/evidence fingerprint.

`Stage B — Decision Synthesis`

- Receives only compact citation-valid Stage-A facts, unknowns, evidence bounds, the investigation summary, and the owner goal.
- Must reproduce the static failure path before asserting root cause.
- Must cite every `REQUIRED` evidence item.
- Must propose the smallest safe correction, verification, grouped device policy when required, risks, rollback, and expected outcome.

### Resume contract

A Stage-A checkpoint is reusable only when:

- Workspace checkpoint version matches;
- complete owner goal hash matches;
- evidence paths, line bounds, and source bytes match.

Any evidence or goal change creates a different checkpoint key. Stage B is rerun so final decisions always reflect the current request.

### Progress and deadline contract

Ollama structured output must stream internally. The client must record:

- first-output latency;
- response characters/chunks;
- prompt evaluation tokens and duration when provided;
- output tokens and duration when provided;
- prompt and output throughput;
- selected context and output budget;
- idle and hard deadline values;
- timeout kind and termination evidence.

Idle timeout detects absence of transport progress. Hard timeout bounds total execution even while progress continues. Deadline calculation may use historical machine/model performance but must remain finite; v1.5.5 caps each attempt at 3,600 seconds.

### Failure contract

Oversized input, invalid Stage-A citations, malformed JSON, idle timeout, hard timeout, or exhausted fallback attempts must preserve evidence and stop as `BLOCKED`. None of these failures authorizes source modification or device work.


---

## Stage-A Practical Throughput and Complete-JSON Contract — v1.5.6

### Practical batch budget

Stage-A packing MUST satisfy both:

1. the selected model context preflight including output reserve and safety margin; and
2. the configured practical estimated-input target for local throughput.

The default practical target is 3,600 estimated input tokens. A single semantic evidence window may exceed this target only when it still satisfies the hard context preflight. Additional records MUST NOT be packed into that oversized single-window batch.

### Output reserve

Stage-A output reservation MUST scale with the number of required evidence records in the batch and remain bounded between 700 and 1,200 tokens.

### Structured-output integrity

- A successful response MUST be one complete top-level JSON object.
- One complete Markdown JSON fence MAY be normalized.
- The parser MUST NOT scan an incomplete response for nested objects.
- `done_reason=length` MUST be classified as output truncation before JSON or schema validation.
- Truncated responses MUST be preserved in protocol evidence and MUST NOT authorize partial engineering facts.
- Retry and fallback remain finite and evidence-preserving.

---

## Stage-A Evidence/Surface Contract — v1.5.7

### Prompt contract

Each Stage-A request MUST include:

- an overall architecture-surface list marked as context-only;
- an explicit `ALLOWED SURFACES BY EVIDENCE ID` map;
- a rule that each fact's `surface` must be one of the labels allowed for its cited evidence ID;
- `supporting` as the fallback label when no permitted architecture surface applies.

### Schema contract

The structured schema for each Stage-A batch MUST constrain:

- `evidence_id` to IDs present in that batch;
- `surface` to the union of permitted labels for that batch plus `supporting`;
- source-line integers to the batch's numeric source-line envelope.

The deterministic validator MUST still enforce exact per-record line bounds and the evidence-ID-to-surface relationship.

### Retry contract

When a complete payload fails deterministic validation, the next bounded attempt MUST receive the exact validation errors. It MUST NOT receive only generic retry language.

### Resume compatibility

v1.5.7 retains the v1.5.6 Stage-A checkpoint contract. Previously validated batches MAY resume when the goal and evidence fingerprints match exactly. Invalid or incomplete batches MUST be regenerated.
