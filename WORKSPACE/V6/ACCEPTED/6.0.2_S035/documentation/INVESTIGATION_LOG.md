# Investigation Log

## 2026-07-29 — Consolidated evidence collection

- Validated `WORKSPACE-V5-PHASE8-EVIDENCE-20260729-233214.zip` as the correct archive.
- Confirmed ZIP integrity, 146 entries, and exact size/SHA-256 agreement for all 145 manifest-listed evidence files.
- Inspected active Workspace source, logs, state, release manifest, Echo Music Phase 8 source boundary, and Echo Music Git state.
- Confirmed a mixed active release: v5 program identity with a v4 manifest, hash mismatches, missing declared files, and unmanifested active modules.
- Confirmed Phase 8 stopped in Workspace implementation generation before approved review, build, desktop verification, or runtime closure.
- Confirmed the evidence does not identify the exact final parser/token exception for every internal model call; no unsupported exact root-cause claim is made.
- Architectural conclusion: the old route authorized incomplete-context source generation and repair chains, so another v5 overlay was rejected.

## 2026-07-29 — v6 consolidated design

- Split the system into a read-only evidence lane and a separate immutable execution lane.
- Removed model-generated source and automatic repair from the production path.
- Added complete target/evidence hashing, one-cycle queue, complete-context blocking review, exact build/artifact verification, deterministic scope verification, rollback, evaluation, learning record, and target-only Git closure.
- Removed legacy task-specific engines and unused production modules.
- Replaced Open WebUI/session dependence with direct stateless local Ollama structured-output requests.

## 2026-07-29 — final offline hardening

- Reworked Gradle execution so the timeout is a real wall-clock bound even when the process prints no output.
- Reworked device verification to reject non-interactive execution before ADB, require an exact verified APK, capture launch-time Logcat, require explicit owner notes, let captured fatal markers override manual PASS, and restore phone power settings.
- Added target-only Git closure coverage for a newly created file while unrelated owner work remains staged.
- Expanded the generic acceptance suite to 26 scenarios.
- Added a complete release manifest and transactional install/rollback proof path.

## Production evidence pending

- Windows transactional installation and active-path validation.
- Live direct Ollama/Qwen protocol.
- Exact Phase 8 read-only analysis ZIP.
- Owner-reviewed immutable contract only if justified by that evidence.
- Real Echo Music Gradle, APK, and grouped device evidence.
