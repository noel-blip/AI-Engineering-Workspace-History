# Gate-5 Native Vision Integration

This release integrates the latest recoverable Aug-10 Gate-5 autonomous Echo Music verifier/navigation subsystem into the verified Sept-12 R5 native-vision Workspace baseline.

## What is preserved

- R5 local Ollama routes and native screenshot-image transport.
- R5 randomized visual challenge and real-device visual probe.
- R5 `%LOCALAPPDATA%\\Android\\Sdk` ADB discovery.
- R5 manifest-owned release scans.
- R5 transactional install/rollback semantics.

## What is added

- Autonomous Echo Music device verification and Android media-source probing.
- Generic target semantics for local-model navigation.
- Controller-owned `echo_autonomous_verification` device steps.
- Evaluator evidence gating for autonomous product verification.
- Aug-10 retry/recovery semantics where recurrence is model evidence rather than an automatic app-defect verdict.

## Native screenshot bridge

Every real `LocalModelEchoNavigationPlanner` decision now requires a persisted screenshot path and SHA-256 in the navigation state. The planner reads the exact PNG bytes, verifies their hash, and sends those bytes through the configured `visual` route together with the bounded deterministic UI projection. The one bounded semantic repair attempt reuses the exact same verified image bytes.

The model can use pixels to interpret layout, grouping, icons, artwork, dialogs, and other visual cues. It still cannot author coordinates or deterministic product facts. UI hierarchy, closed candidate IDs, ADB/device state, MediaSession evidence, and media-source evidence remain independent deterministic surfaces.

## Safety boundary

This Workspace update does not modify Echo Music source. A full Echo Music Gate-5 replay is a separate task after this release is installed and verified.
