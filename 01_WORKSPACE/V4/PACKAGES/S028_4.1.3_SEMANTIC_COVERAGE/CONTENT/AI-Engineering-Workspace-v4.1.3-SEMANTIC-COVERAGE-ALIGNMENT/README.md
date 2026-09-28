# AI Engineering Workspace v4.1.3

## Exact failure

The v4.1.2 installer safely blocked after 77 acceptance tests passed.

Its only failing test proved that DECIDE's new exact-window semantic validator
had drifted from UNDERSTAND's architecture detector:

- UNDERSTAND accepts `preferences[CollectorModeKey]` as preference observation.
- UNDERSTAND accepts `NavHost` / `startDestination` as the live destination
  transition surface.
- v4.1.2 DECIDE rejected both.

The v4.1.2 installer restored both target files, so no release was committed.

## Correction

v4.1.3 keeps every real v4.1.2 protection and aligns DECIDE with UNDERSTAND:

- supporting successful-runtime artifacts still cannot crowd out source evidence;
- unrelated `Switch` / `onCheckedChange` still cannot prove the Collector Mode
  write path;
- exact `ContentSettings.kt` and `Screens.kt` evidence is still retained;
- `preferences[CollectorModeKey]` is accepted as exact observation evidence;
- `NavHost` / `startDestination` is accepted as exact transition evidence.

## Scope

Only these Workspace files are replaced:

- `integrations/ai_collaboration.py`
- `workspace_acceptance_test.py`

No Echo Music source, APK, Git commit, ADB state, or phone state is changed.

The installer is transactional and runs the complete Workspace acceptance suite,
then both the legacy failing regression and the production-shaped Phase 7
selection regression. Any failure restores both files.
