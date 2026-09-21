# AI Engineering Workspace — Changelog

## v1.6.0 — Consolidated Release — July 17, 2026

### Consolidation

- Replaced the v1.5.3–v1.5.8 overlay chain with one complete Workspace distribution.
- Removed historical patch-application files from the active installation.
- Added a transactional full installer that preserves configuration, runtime state, logs, and DECIDE checkpoints.

### DECIDE Reliability

- Preserved semantic evidence ranking, architecture coverage, strict citations, evidence deduplication, practical Stage-A batches, resumable checkpoints, timeout telemetry, strict complete JSON parsing, and truncation classification.
- Increased bounded Stage-B output capacity to 4,096 tokens.
- Tightened Stage-B field sizes and item counts to reduce truncation risk.

### Device Verification

- Added a real grouped Android ADB verification engine.
- Desktop work must complete before the phone is requested.
- Captures and restores `stay_on_while_plugged_in` and `screen_off_timeout`.
- Installs and launches only the verified APK recorded by the build task.
- Captures package, window, Logcat, and owner-observation evidence.
- Prints exactly: `You can disconnect the phone now.`

### Learning and Closure

- Learning now targets the selected project’s six permanent documents.
- Final Git closure stages and commits only approved source and updated project-documentation paths.
- Unrelated dirty files remain untouched.

### Verification

- Added offline tests for desktop/device queue separation, target-project documentation discovery, phone-state restoration, and scoped Git closure.
