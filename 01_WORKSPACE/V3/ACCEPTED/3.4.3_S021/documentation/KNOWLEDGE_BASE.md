
## v3.4.3 — 2026-07-18
- Build commands may appear in an approved verification sentence, not only in implementation tasks or the owner goal.
- Queue normalization must extract the command into BUILD and also preserve the original sentence as a verification requirement.
- VERIFY must never execute before a required BUILD task has produced structured log and artifact evidence.

## v3.4.2 — 2026-07-18
- Fixed the production T003 deterministic-implementation routing gap.
- Exact `navigationItems.map { it.route }.toSet()` replacement tasks now bypass Ollama and compile locally.
- Added exact production-wording machine preflight and acceptance coverage.

# AI Engineering Workspace — Knowledge Base

## Evidence Selection

Documentation may provide history but cannot substitute for implementation evidence in a code root-cause decision. DECIDE requires architecture-relevant source windows and valid original source-line citations.

## Local-Model Workload Design

A context window is a capacity limit, not an ideal batch size. Large evidence sets must be split into practical Stage-A batches, checkpointed individually, then synthesized from validated facts.

## Structured Output

A response ending because of the model token limit is incomplete even when it contains a valid nested JSON object. Only one complete top-level JSON object is accepted.

## Timeout Policy

Model execution is bounded by separate idle and hard deadlines. Valid slow progress may receive a larger bounded allowance; indefinite execution is prohibited.

## Device Policy

Complete all non-device work first. Request the phone only when the verified APK and one continuous grouped runtime checklist are ready. Capture original settings, enable temporary USB stay-awake, restore settings in a `finally` path, then print the disconnect message.

## Learning Policy

Project facts belong in target-project documentation and evidence repositories. Workspace behavior belongs in deterministic engines and, later, verified training datasets. Automatic model-weight training is not enabled.

## Release Policy

Use complete consolidated releases for structural changes. Small patches are allowed only for isolated, independently verified defects after the release architecture is stable.
