# AI Engineering Workspace — Project State

**Version:** v1.0 Foundation  
**Status:** Active Development  
**Primary target:** Echo Music  
**Current milestone:** Engine Integration  
**Last updated:** July 2026

## Workspace Manifest

### Identity

The project has evolved from an Evidence Collection Agent into an AI Engineering Workspace.

Its purpose is to automate evidence-based software engineering across all Engineering Artifacts while preserving human ownership of goals, constraints, approval, and final acceptance.

### Current Priority

Complete the workspace before resuming active Echo Music feature and bug-fix work.

### Current Objective

Integrate the implemented decision engines into the active workflow, then implement engineering execution, build, verification, evaluation, learning, and documentation synchronization.

---

## Current Repository

```text
Agent/
├── main.py
├── config.json
├── last_project.txt
├── project_loader.py
├── source_finder.py
├── investigation_engine.py
├── orchestrator.py
├── engineering_analysis.py
├── planning_engine.py
├── review_engine.py
└── documentation/
    ├── VISION.md
    ├── WORKSPACE_SPECIFICATION.md
    ├── PROJECT_STATE.md
    ├── CHANGELOG.md
    ├── KNOWLEDGE_BASE.md
    └── INVESTIGATION_LOG.md
```

---

## Integrated and Working

- Open WebUI authentication
- Local Qwen communication
- SSE streaming
- Clean streamed-response reconstruction
- Session conversation memory
- Project selection
- Last-project persistence
- Recursive documentation discovery
- Documentation loading
- Recursive source discovery
- Source-file reading
- Basic filename-based evidence collection
- Structured evidence prompts
- Multi-line requests using `END`

---

## Implemented but Not Integrated

### `orchestrator.py`

Stores the engineering brief, phase, evidence, analysis, plan, review requirement, approval state, completion state, and reports.

Current limitation: It does not yet call engines automatically.

### `engineering_analysis.py`

Provides the `EngineeringAnalysis` data model and report generation for:

- Root cause
- Risks
- Trade-offs
- Strategy
- Assumptions
- Unknowns
- Confidence
- Planning readiness

Current limitation: Fields are not yet populated automatically from AI reasoning.

### `planning_engine.py`

Provides the `ImplementationPlan` data model and report generation for:

- Target files
- Tasks
- Expected outcome
- Verification
- Rollback
- Risks
- Impact
- Review readiness

Current limitation: Fields are not yet populated automatically from analysis.

### `review_engine.py`

Provides risk calculation, plan validation, review requirement, findings, recommendations, and blocking reasons.

Current limitation: The risk model is preliminary.

---

## Designed but Not Implemented

- Generic `EngineeringArtifact` model
- Artifact Discovery Engine
- Persistent Evidence Repository
- Change Engine
- Build Engine
- Verification Engine
- Evaluation Engine
- Learning Engine
- Documentation synchronization
- Automatic build/log/test collection
- Autonomous iteration loop
- Resume interrupted cycles
- Multi-model collaboration

---

## Current Capabilities

The workspace can currently:

- Load project documentation
- Remember the selected project
- Search project files
- Read relevant source evidence
- Send evidence and project context to Qwen
- Maintain a multi-turn session
- Produce evidence-aware engineering responses
- Represent analysis, plans, review state, and workflow state through independent modules

---

## Current Limitations

The workspace cannot yet:

- Execute the full lifecycle automatically
- Discover every artifact type generically
- Expand evidence through dependency traversal
- Populate analysis and plans automatically
- Modify artifacts safely
- Build Echo Music
- Install and launch APKs
- Collect runtime logs automatically
- Run smoke or regression tests
- Evaluate evidence improvement
- Update workspace and Echo Music documentation automatically
- Continue autonomously until success criteria are met

---

## Current Milestone — v1.0 Foundation

### Goal

Connect:

```text
main.py
    ↓
Project Orchestrator
    ↓
Investigation Engine
    ↓
Engineering Analysis Engine
    ↓
Planning Engine
    ↓
Review Engine
    ↓
Approval / Stop
```

### Completion Criteria

- Orchestrator runs the Understand and Decide phases.
- Investigation output enters structured analysis.
- Analysis enters structured planning.
- Plan enters risk review.
- The workspace produces one structured pre-execution report.
- No source or documentation artifacts are modified yet.
- The current v0.9 chat workflow remains recoverable.

---

## Next Engineering Order

1. Verify all existing Python modules.
2. Integrate Orchestrator with Investigation Engine.
3. Add AI-to-structured-analysis parsing.
4. Add analysis-to-plan generation.
5. Integrate Review Engine.
6. Test the complete Understand → Decide workflow.
7. Design the generic `EngineeringArtifact` model.
8. Implement Artifact Discovery.
9. Implement Change Engine.
10. Implement Build, Verification, Evaluation, and Learning.
11. Add documentation synchronization.
12. Resume Echo Music engineering using the workspace.

---

## Documentation Policy

### Every significant engineering session

Update `INVESTIGATION_LOG.md`.

### Every completed milestone

Update:

- `PROJECT_STATE.md`
- `CHANGELOG.md`
- `KNOWLEDGE_BASE.md`

### Only when permanent architecture changes

Update:

- `VISION.md`
- `WORKSPACE_SPECIFICATION.md`

Workspace and target-project documentation must remain separate.

---

## Definition of Success

The Project Owner provides:

- Goal
- Rules
- Constraints
- Success criteria
- Approval

The workspace performs:

- Artifact discovery
- Investigation
- Analysis
- Planning
- Review
- Change execution
- Build
- Verification
- Evaluation
- Learning
- Documentation synchronization
- Iteration

until the goal is achieved or evidence proves that progress should stop.

<!-- AI_WORKSPACE_MANAGED_START:CURRENT_PROJECT_STATE -->
# Current Verified State — AI Engineering Workspace v1.4 — Six-Phase Lifecycle Integrated

As of 2026-07-15 UTC, the workspace recorded the `AI Engineering Workspace v1.4 — Six-Phase Lifecycle Integrated` cycle as `GOAL_ACHIEVED`.

Cycle `CYCLE_20260715_211552_UTC` completed with Evaluation verdict `GOAL_ACHIEVED`. The first five lifecycle phases are integrated and verified. The Learning Engine is now being tested against an isolated copy of all permanent documentation.

Verified completed work:
- P1 / UNDERSTAND: Completed UNDERSTAND. Evidence: Investigation and evidence collection verified.
- P2 / DECIDE: Completed DECIDE. Evidence: Analysis, planning, review, and approval verified.
- P3 / EXECUTE: Completed EXECUTE. Evidence: Git checkpoint and atomic modification verified.
- P4 / BUILD_VERIFY: Completed BUILD_VERIFY. Evidence: Source hash, Gradle build, APK hash, archive integrity, manifest, and dex verified.
- P5 / EVALUATE: Completed EVALUATE. Evidence: Qwen evaluation returned GOAL_ACHIEVED in one validated attempt.

Scope and limitations:
- Phone and runtime behavior were not verified by this desktop-only evidence set.

Current lifecycle status: UNDERSTAND, DECIDE, EXECUTE, BUILD & VERIFY, EVALUATE, and LEARN are connected for the verified engineering scope. The next milestone is to run new real engineering goals through the complete cycle and expand runtime/device automation only when the approved goal requires it.
<!-- AI_WORKSPACE_MANAGED_END:CURRENT_PROJECT_STATE -->

---

## Current Verified State — v1.5.3 Evidence Integrity Hardening

**Date:** 2026-07-17

**Status:** Offline acceptance passed in an isolated repository. Windows-local acceptance remains required before rerunning the real Echo Music Phase 7 cycle.

### Verified changes

- Investigation now ranks artifacts using filename, path, identifier, phrase, and source-content evidence.
- Project documentation named only for later Learning or Git closure no longer consumes DECIDE source-evidence slots.
- DECIDE can use up to four bounded source windows instead of blindly using the first two filename mentions.
- Supplied evidence preserves original source-file line numbers.
- Citations outside an explicitly supplied source-line window are rejected without silent clamping.
- Citation repair receives valid evidence IDs, valid source-line bounds, and bounded real excerpts.
- An evidence-adequacy gate blocks DECIDE when a source-level engineering request has only documentation or weak implementation evidence.
- Generated, archived, cache, and Workspace-log folders are excluded from source discovery.

### Acceptance evidence

- Python compilation passed for all active Workspace modules.
- The complete existing v1.5.2 offline suite remained green.
- Four new Phase 7 regression tests passed.
- Total offline acceptance tests passed: 14.
- Echo Music source, APK, Git state, ADB state, and phone state were not touched.

### Next engineering order

1. Install this Workspace version with rollback available.
2. Run the acceptance suite from Windows CMD.
3. Rerun the Phase 7 UNDERSTAND → DECIDE investigation without connecting the phone.
4. Review the selected evidence and decision package before approval.
5. Continue desktop work, then request one grouped phone block only when ready.

---

## Current Verified State — v1.5.4 DECIDE Coverage and Timeout Recovery

**Date:** 2026-07-17

**Status:** Offline acceptance passed. Windows-local acceptance is required before another real Echo Music Phase 7 rerun.

### Failure investigated

The v1.5.3 real Phase 7 rerun ranked real Echo Music sources, selected four bounded windows, and then timed out after 900 seconds while waiting for `qwen3.5:9b-q4_K_M` through Ollama's non-streaming structured-output endpoint. No DECIDE package was produced. Echo Music was not modified.

The run also exposed that the v1.5.3 adequacy rule was too weak: it proved that some relevant source evidence existed, but it did not prove the owner's five requested navigation coverage areas in the exact supplied line windows.

### Verified v1.5.4 safeguards

- Architecture set-cover selects files that collectively cover the required engineering surfaces before generic score ordering.
- Large files may produce multiple bounded evidence records for distant relevant regions.
- Adequacy is revalidated against coverage tags attached to the supplied source-line windows.
- The complete owner goal remains authoritative for deterministic gates, while the model transport receives a bounded non-duplicated prompt.
- Initial DECIDE output uses an explicit JSON schema.
- First-attempt DECIDE deadline: 360 seconds.
- Fallback DECIDE deadline: 480 seconds.
- A timeout produces a permanent decision-protocol evidence log and unloads the failed model before fallback.
- Exhausted bounded attempts stop the Orchestrator as `BLOCKED`; they do not crash the Workspace process.

### Acceptance evidence

- Python compilation passed for all active Workspace modules.
- Existing execution, review, build, verification, rollback, evaluation, and learning acceptance coverage remained green.
- Three new DECIDE transport/coverage tests passed.
- Total offline acceptance tests passed: 17.
- No phone or ADB work was performed.

### Next engineering order

1. Install the v1.5.4 patch with a rollback archive.
2. Pass the Windows-local acceptance suite.
3. Rerun Phase 7 UNDERSTAND → DECIDE with the phone disconnected.
4. Review the selected coverage windows and decision package before approval.
5. Complete desktop execution before implementing and invoking the grouped device block.



---

## Current Verified State — v1.5.5 DECIDE Pipeline Reliability

**Date:** 2026-07-17

**Status:** Offline acceptance passed. Windows-local acceptance and one real Phase 7 DECIDE rerun remain required. Phone and ADB work are still intentionally excluded.

### Real failure investigated

The v1.5.4 Phase 7 rerun correctly selected implementation evidence and stopped safely, but it assembled eight source windows into a 52,147-character DECIDE prompt while reserving only an 8,192-token model context. Both local models reached their bounded deadlines. No Echo Music source, Git, APK, ADB, or phone state changed.

### Verified v1.5.5 safeguards

- Overlapping evidence windows from the same source file are merged when the union remains safely bounded.
- Only a minimal architecture-covering evidence subset is marked `REQUIRED`; additional useful windows remain supporting evidence.
- Every model request receives a conservative preflight token estimate, output reserve, safety margin, and selected context window.
- Oversized evidence is split into bounded Stage-A batches rather than sent as one monolithic prompt.
- Stage A extracts implementation facts only, validates every citation against original source-line bounds, and records unresolved questions.
- Stage B receives compact validated facts instead of raw source windows and produces the final decision package.
- Completed Stage-A batches are persisted under `workspace_logs/decision_checkpoints` and reused when evidence and the owner goal are unchanged.
- Ollama structured output now streams internally so the Workspace records first-output latency, response progress, prompt throughput, and generation throughput.
- Separate adaptive idle and hard deadlines are calculated from prompt size, output reserve, model size, and recorded laptop performance. Hard deadlines remain bounded to one hour.
- Model performance history is persisted under `workspace_logs/model_performance.json` and influences later deadlines.
- Transport, timeout, invalid JSON, and invalid Stage-A payload failures preserve evidence and stop safely as `BLOCKED` after the finite fallback policy.
- Stage-B citations must reuse exact Stage-A validated evidence ranges and collectively cover the required architecture surfaces.

### Acceptance evidence

- All active Python modules compiled successfully.
- Twenty-two offline acceptance tests passed.
- New tests cover evidence overlap handling, minimal required evidence, context-budget batching, resumable checkpoints, adaptive fallback, double-timeout blocking, and streamed progress telemetry.
- The suite used temporary repositories and fake model transports only.
- Echo Music and all device state remained untouched.

### Next engineering order

1. Install the v1.5.5 overlay with rollback available.
2. Pass the Windows-local acceptance suite.
3. Rerun the Phase 7 UNDERSTAND → DECIDE request with the phone disconnected.
4. Verify Stage-A batch sizes, checkpoint output, telemetry, and the final citation-valid decision package.
5. Only after desktop execution succeeds, implement the separate grouped ADB/device engine.


---

## Current Verified State — v1.5.6 Stage-A Throughput and Truncation Reliability

**Date:** 2026-07-17

**Status:** Offline acceptance passed. Windows-local acceptance and a resumed real Phase 7 DECIDE run remain required. Phone and ADB work remain excluded.

### Exact real-run evidence

The v1.5.5 real Phase 7 rerun selected seven valid implementation windows but packed all of them into one Stage-A request. The model request was estimated at 13,644 tokens. Ollama reported 10,468 evaluated prompt tokens, 12.38 prompt tokens/second, first output after 860.95 seconds, and completion after 1,088 seconds. The response ended with `done_reason=length` at exactly 700 generated tokens and was truncated mid-JSON.

The v1.5.5 parser then scanned the incomplete response and accepted a complete nested fact object as though it were the top-level response, producing the misleading validation error `Stage-A facts must be a list.` The fallback 14B model emitted no output before the 900-second idle deadline. Echo Music remained untouched.

### Verified v1.5.6 safeguards

- Stage-A batching uses a practical 3,600 estimated-input-token target in addition to the hard context-fit gate.
- A single semantic evidence window may exceed the practical target only when it still fits the hard context budget; unrelated windows are not added to it.
- Stage-A output reservation scales with the number of required evidence records, from 700 to 1,200 tokens.
- Structured output parsing accepts only one complete top-level JSON object, with optional single Markdown JSON fencing.
- Incomplete outer JSON can no longer be mistaken for a valid nested fact object.
- Ollama `done_reason=length` is classified explicitly as output truncation before JSON/schema validation.
- Truncated output is preserved in the decision-protocol log and retried through the finite fallback policy.
- Checkpoint versioning invalidates incompatible v1.5.5 Stage-A batch layouts.

### Acceptance evidence

- All active Python modules compiled successfully.
- Twenty-seven offline acceptance tests passed.
- New tests cover Phase-7-shaped practical batching, strict top-level parsing, fenced JSON compatibility, adaptive Stage-A output reserves, and deterministic truncation classification.
- The final overlay archive was applied to a fresh v1.5.5 installation and retested.
- Echo Music source, Git, APK, ADB, and phone state were not modified.

### Next engineering order

1. Install v1.5.6 with rollback available.
2. Pass Windows-local acceptance.
3. Rerun the same Phase 7 goal with the phone disconnected.
4. Confirm multiple Stage-A batches complete and checkpoint individually.
5. Review the final DECIDE package before any Echo Music execution approval.
6. Implement the grouped ADB/device engine only after desktop execution succeeds.

---

## Current Verified State — v1.5.7 Stage-A Surface Contract Reliability

**Date:** 2026-07-17

**Status:** Offline acceptance passed. Windows-local acceptance and resumed Phase 7 DECIDE remain required. Echo Music and phone state remain untouched.

### Exact real-run evidence

The v1.5.6 Phase 7 rerun correctly split seven evidence windows into seven practical Stage-A batches. Batches 1 and 2 completed with Qwen3.5 and were validated and checkpointed. Batch 3 returned complete structured responses from both configured models, but both were rejected because facts cited E5 while assigning architecture-surface labels not allowed by E5's evidence manifest.

E5 allowed `navigation_graph`, `preference_observation_path`, and `preference_write_path`. The primary response additionally assigned `preference_declaration`, `live_destination_transition`, and `online_home_reachability`; the fallback additionally assigned `live_destination_transition` and `online_home_reachability`. The deterministic gate correctly blocked the run. No Echo Music source, build, Git, APK, ADB, or phone operation occurred.

### Verified v1.5.7 safeguards

- Stage-A prompts now distinguish overall investigation surfaces from the exact surface labels permitted for each evidence ID.
- Every batch prints an `ALLOWED SURFACES BY EVIDENCE ID` contract.
- Batch-specific JSON schemas constrain evidence IDs, surface labels, and source-line numeric bounds before generation.
- The deterministic evidence-ID-to-surface validator remains authoritative.
- A fallback request receives the exact prior validation errors instead of a generic retry instruction.
- Valid v1.5.6 Stage-A checkpoints remain compatible, allowing the real rerun to resume after batches 1 and 2 instead of repeating them.

### Acceptance evidence

- All active Python modules compiled successfully.
- Thirty offline acceptance tests passed.
- New tests cover per-evidence prompt constraints, batch-specific structured schemas, exact validation feedback to fallback, and v1.5.6 checkpoint compatibility.
- Echo Music source, Git, build, APK, ADB, and phone state were not modified.

### Next engineering order

1. Install v1.5.7 with rollback available.
2. Pass Windows-local acceptance.
3. Rerun the same Phase 7 goal with the phone disconnected.
4. Confirm batches 1 and 2 resume from `DECIDE_E77304730011CCA0C5DE.json` and batch 3 is regenerated under the corrected surface contract.
5. Review the final DECIDE package before any Echo Music execution approval.
6. Implement the grouped ADB/device engine only after desktop execution succeeds.
