# Construction record

This candidate replaces the rejected mixed-routing architecture with one consolidated local-only architecture.

## Bounded changes

- Removed all non-Ollama provider implementations and configuration paths.
- Added strict local-only configuration validation.
- Added mechanical separation of implementation and independent-review model IDs.
- Added real local-model structured-protocol acceptance.
- Added a one-command owner acceptance and installation launcher.
- Updated launchers and documentation to use `workspace.local-ollama.json`.
- Preserved the six-phase controller, sealed contracts, deterministic build/device gates, rollback, evidence archives, and transactional installer.

## Construction boundary

The construction environment did not access the owner's live Windows paths, Ollama runtime, Echo Music checkout, Android SDK, ADB server, or phone. Those gates remain owner-machine evidence and are executed by the packaged launchers.
