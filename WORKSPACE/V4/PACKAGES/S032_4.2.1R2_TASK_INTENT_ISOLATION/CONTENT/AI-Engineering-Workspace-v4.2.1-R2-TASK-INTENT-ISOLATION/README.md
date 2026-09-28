# AI Engineering Workspace v4.2.1-R2 — Task Intent Isolation

## Confirmed defect

The Phase 8 audio-information prompt was not a crash investigation. It named
Collector Mode, navigation, Logcat, fatal exceptions, and no-crash checks only
as closed milestones and grouped regression requirements.

The Workspace nevertheless required the complete Phase 7 Collector-navigation
and runtime-crash evidence surfaces. It stopped before DECIDE with zero model
attempts.

## Root cause

Two independent components used the same global keyword-co-occurrence rule over
the entire owner prompt:

- `engines/investigation_engine.py`
- `integrations/ai_collaboration.py`

That rule could not distinguish active engineering scope from preservation,
verification, rollback, and success clauses. The same unprojected prompt was
also used for source ranking, so closed milestone filenames displaced active
Phase 8 architecture.

## Correction

This release adds `support/task_intent.py` and makes both components share one
deterministic classifier.

Only source ranking and task-protocol classification use the projected active
investigation text. The complete owner prompt remains unchanged for planning,
policy, review, execution, verification, evaluation, and learning.

Phase 7 crash and Collector-transition protocols now require positively scoped
defect/transition language. Logcat capture, fail-fast fatal checks, no-crash
success criteria, and closed Collector Mode milestones cannot activate them.

## Scope

Changed Workspace files only:

- `support/task_intent.py`
- `engines/investigation_engine.py`
- `integrations/ai_collaboration.py`
- `workspace_acceptance_test.py`

No Echo Music source, APK, Git, model, ADB, phone, build, device, evaluation, or
learning behavior is modified by the installer.
