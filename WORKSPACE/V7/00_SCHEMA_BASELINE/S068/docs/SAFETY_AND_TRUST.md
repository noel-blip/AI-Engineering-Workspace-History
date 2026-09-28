# Safety and trust contract

## Owner repository

- Task baseline guards run before any model call.
- Owner repository remains read-only through UNDERSTAND, DECIDE, approval, sandbox execution, build, and device verification.
- Closure is blocked if HEAD, complete status bytes, or index bytes drift.
- Contract targets already staged by the owner are blocked.
- ADOPT is allowed only for exact owner-authorized existing dirty or untracked files; clean, missing, rewritten, or unapproved ADOPT targets are rejected.
- Normal and adopted targets are closed through one target-only commit; unrelated owner state is preserved.

## Paths and commands

- Contract and baseline-guard paths must be normalized relatives inside the configured project root.
- Windows absolute paths, traversal, and symlink escape are rejected.
- Commands are explicit argv arrays; provider text is never interpolated into commands.
- Windows Gradle batch execution uses `cmd.exe` only after strict task-token validation.

## Local evidence and source privacy

- All model calls go directly to the owner's local Ollama endpoint.
- Selected source evidence remains on the owner's machine.
- Exported evidence archives redact detected secret values while recording original local hash/size.

## Device

- V7 does not bypass a phone lock and requires the authorized serial.
- It captures and restores stay-awake and screen-timeout values exactly.
- It never fabricates install success, UI nodes, screenshots, media sessions, package metadata, or Logcat.
- Manual observation requires explicit interaction and a note; noninteractive mode blocks before ADB when a manual step is sealed.

## Configuration and release integrity

- Unknown providers, routes, task keys, baseline hashes, and unsupported actions are rejected.
- The release manifest seals the complete shipped file set, sizes, and SHA-256 values. Runtime/acceptance logs are excluded generated outputs.
- Installation is refused at or inside frozen V6.3, Echo Music, or the release source itself.
