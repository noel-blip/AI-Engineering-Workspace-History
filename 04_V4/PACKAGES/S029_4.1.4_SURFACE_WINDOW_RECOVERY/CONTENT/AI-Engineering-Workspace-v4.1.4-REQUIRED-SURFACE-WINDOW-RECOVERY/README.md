# AI Engineering Workspace v4.1.4

## Exact evidence

The read-only v4.1.4 collector proved:

- UNDERSTAND was adequate.
- DECIDE selected `ContentSettings.kt` windows 103–212 and 1188–1259.
- Neither selected window contained the Collector Mode write operation.
- The exact write operations are at lines 658 and 670.
- The file contains many unrelated `onCheckedChange` callbacks, so generic
  density ranking exhausted the per-file window budget elsewhere.

## Correction

Normal bounded selection remains unchanged.

Only when a required architecture surface is still missing afterward, the
Workspace searches already selected current source files for one exact semantic
anchor using the existing strict validator and adds a tiny bounded recovery
range. It never trusts file-level coverage alone and never widens every window.

## Scope

Only:

- `integrations/ai_collaboration.py`
- `workspace_acceptance_test.py`

No Echo Music source, APK, Git commit, ADB state, or phone state is changed.

The installer validates the entire collected state, runs the full Workspace
acceptance suite, and runs the strengthened dense-switch regression plus an
exact current-source snapshot test. Any failure restores both files.
