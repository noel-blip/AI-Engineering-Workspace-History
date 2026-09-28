# AI Engineering Workspace — Final Vision

## Purpose

The AI Engineering Workspace is a local, reusable, evidence-based software engineering system.

It is not a code generator, an Open WebUI wrapper, or a file-access chatbot.

Its purpose is to perform the complete engineering lifecycle across all engineering artifacts while keeping the Project Owner in control of vision, constraints, approval, and final decisions.

The first target project is Echo Music. The workspace must later be reusable for other software projects.

---

## Human Roles

### Project Owner

Defines:

- Product vision
- Engineering goal
- Rules
- Constraints
- Success criteria
- Approval policy
- Priorities
- Final acceptance

### ChatGPT — Engineering Architect and Reviewer

Helps:

- Define complete engineering briefs
- Challenge weak assumptions
- Review architecture
- Review medium- and high-risk plans
- Identify missing evidence
- Improve the workspace
- Evaluate final reports

ChatGPT should not be required as a manual message-transfer intermediary during every engineering cycle.

---

## Core Concept: Engineering Artifacts

An Engineering Artifact is any item created, modified, investigated, verified, evaluated, or maintained during the software engineering lifecycle.

Examples include:

- Source code
- Documentation
- Configuration
- Build files
- Build outputs
- APKs and AABs
- Runtime logs
- Crash reports
- Stack traces
- Test results
- Screenshots
- Engineering analysis
- Implementation plans
- Risk reviews
- Investigation reports
- Project state
- Knowledge
- Any future artifact type

Every engine works with the generic Engineering Artifact abstraction.

The workspace does not treat Kotlin, Markdown, logs, screenshots, and APKs as unrelated systems. They are different artifact types processed through the same evidence-based lifecycle.

---

## Final Engineering Flow

```text
You + ChatGPT
        │
Define Goal
Define Rules
Define Constraints
Define Success Criteria
Define Approval Policy
        │
        ▼
Project Orchestrator
        │
        ▼
────────────────────────────────────────────
PHASE 1 — UNDERSTAND
────────────────────────────────────────────
        │
        ├── Load Workspace Documentation
        ├── Load Target-Project Documentation
        ├── Discover Engineering Artifacts
        ├── Investigate Relevant Artifacts
        ├── Collect Evidence
        └── Verify Evidence
        │
        ▼
────────────────────────────────────────────
PHASE 2 — DECIDE
────────────────────────────────────────────
        │
        ├── Engineering Analysis
        │      ├── Root Cause Analysis
        │      ├── Dependency Analysis
        │      ├── Architecture Analysis
        │      ├── Risk Analysis
        │      ├── Trade-off Analysis
        │      ├── Performance Analysis
        │      ├── Regression Analysis
        │      ├── Unknown Detection
        │      └── Implementation Strategy
        │
        ├── Create Implementation Plan
        ├── Risk Assessment
        │
        ├── Low Risk
        │      └── Approval Gate
        │
        └── Medium / High Risk
               │
               ▼
        Engineering Review
               │
        ┌──────┴─────────┐
        │                │
     Approved       Needs Changes
        │                │
        ▼                └──► Engineering Analysis
  Approval Gate
        │
        ▼
────────────────────────────────────────────
PHASE 3 — EXECUTE
────────────────────────────────────────────
        │
        ├── Build Change Graph
        ├── Determine Change Order
        ├── Create Artifact Change Tasks
        ├── Generate Proposed Changes
        ├── Validate Proposed Changes
        ├── Create Backups
        ├── Apply Small Verified Change
        ├── Verify Artifact Integrity
        └── Support Rollback
        │
        ▼
────────────────────────────────────────────
PHASE 4 — BUILD & VERIFY
────────────────────────────────────────────
        │
        ├── Build Project
        ├── Generate Artifacts
        ├── Install / Launch When Permitted
        ├── Run Smoke Tests
        ├── Validate Goal
        ├── Detect Regressions
        ├── Collect Build Evidence
        ├── Collect Runtime Evidence
        └── Collect Test Evidence
        │
        ▼
────────────────────────────────────────────
PHASE 5 — EVALUATE
────────────────────────────────────────────
        │
        ▼
Compare Previous Evidence
        VS
Current Evidence
        │
        ├── Evidence Improved?
        ├── Goal Reached?
        ├── Regressions Introduced?
        ├── Unknowns Reduced?
        └── Another Cycle Justified?
        │
   ┌────┴───────────────┐
   │                    │
 Continue          Stop / Complete
 Engineering            │
   │                    ▼
   └──────────────► Generate Report
                         │
                         ▼
────────────────────────────────────────────
PHASE 6 — LEARN
────────────────────────────────────────────
                         │
                         ├── Extract New Knowledge
                         ├── Determine Affected Projects
                         ├── Determine Affected Documents
                         ├── Update Workspace Documentation
                         ├── Update Target-Project Documentation
                         ├── Verify Documentation Consistency
                         ├── Preserve Engineering History
                         └── Return Results
```

---

## Final Engine Responsibilities

### Project Orchestrator

Controls the lifecycle, phase order, state, approvals, retries, stopping conditions, and engine coordination.

### Documentation Engine

Loads, compares, updates, and verifies workspace and target-project documentation.

### Artifact Discovery Engine

Discovers engineering artifacts across the project, including source code, documentation, configuration, logs, reports, tests, and build outputs.

### Investigation Engine

Investigates artifacts, follows relationships, collects evidence, and identifies assumptions and unknowns.

### Evidence Repository

Stores verified evidence from documentation, source code, builds, runtime behavior, tests, investigations, decisions, and previous cycles.

### Engineering Analysis Engine

Performs root-cause, dependency, architecture, risk, trade-off, performance, and regression analysis.

### Planning Engine

Converts verified analysis into an executable plan with scope, ordered tasks, target artifacts, verification strategy, rollback strategy, and expected outcome.

### Review Engine

Calculates risk, checks rules and constraints, blocks unsafe plans, and routes medium- and high-risk work through engineering review.

### Change Engine

Manages multi-artifact engineering changes, dependency order, backups, validation, application, integrity checks, and rollback.

### Build Engine

Builds the project, generates artifacts, captures compiler output, and records build evidence.

### Verification Engine

Launches the application, performs smoke tests, validates the goal, checks regressions, and collects runtime evidence.

### Evaluation Engine

Compares previous and current evidence to decide whether progress occurred, another cycle is justified, or the workspace must stop.

### Learning Engine

Extracts stable knowledge, updates both workspace and target-project documentation, verifies consistency, and preserves resumable engineering state.

### AI Collaboration Layer

Consults one or more AI models for investigation, analysis, planning, review, change generation, and failure analysis. AI output remains unverified until confirmed by evidence.

---

## Final Outcome

The Project Owner should no longer act as the middleman between ChatGPT, Qwen, source files, builds, APK installation, runtime logs, debugging, and documentation.

The Project Owner defines direction.

The workspace performs engineering.

The workspace maintains the complete engineering ecosystem, not only source code.

<!-- AI_WORKSPACE_MANAGED_START:CURRENT_VISION_STATUS -->
# Vision Update — Model-Independent Learning

The six-phase workspace vision now includes a model-independent completion guarantee for LEARN. Language models remain collaborators for documentation wording, but the workspace owns semantic validation and can synthesize a conservative evidence-grounded update when a model repeatedly contradicts verified state.

Cycle `CYCLE_20260715_211552_UTC` completed with Evaluation verdict `GOAL_ACHIEVED`. The first five lifecycle phases are integrated and verified. The Learning Engine is now being tested against an isolated copy of all permanent documentation.

Verified completed work:
- P1 / UNDERSTAND: Completed UNDERSTAND. Evidence: Investigation and evidence collection verified.
- P2 / DECIDE: Completed DECIDE. Evidence: Analysis, planning, review, and approval verified.
- P3 / EXECUTE: Completed EXECUTE. Evidence: Git checkpoint and atomic modification verified.
- P4 / BUILD_VERIFY: Completed BUILD_VERIFY. Evidence: Source hash, Gradle build, APK hash, archive integrity, manifest, and dex verified.
- P5 / EVALUATE: Completed EVALUATE. Evidence: Qwen evaluation returned GOAL_ACHIEVED in one validated attempt.

Scope and limitations:
- Phone and runtime behavior were not verified by this desktop-only evidence set.

This preserves the long-term objective: the Project Owner defines goals, constraints, success criteria, and approval, while the workspace autonomously preserves verified engineering knowledge without requiring manual prompt transfer or manual document rewriting.
<!-- AI_WORKSPACE_MANAGED_END:CURRENT_VISION_STATUS -->
