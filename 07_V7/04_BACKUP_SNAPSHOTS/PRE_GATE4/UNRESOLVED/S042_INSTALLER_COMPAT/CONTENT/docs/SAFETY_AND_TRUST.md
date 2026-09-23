# Safety and trust contract

## Owner repository

- Read-only through UNDERSTAND, DECIDE, approval, sandbox execution, build, and device verification.
- Closure is blocked if HEAD, status bytes, or index bytes drift.
- Contract targets already staged by the owner are blocked.
- Closure stores original target bytes and restores them on any exception.
- A target-only commit uses a temporary index; only target entries in the real index are aligned afterward.

## Paths

- Contract paths must be relative and normalized.
- Windows absolute paths are rejected even when validation runs on another platform.
- Parent traversal and symlink escape are rejected.
- Evidence discovery is restricted to configured source roots and explicit documents.

## Commands

- Commands are explicit argv arrays.
- `shell=True` is not used by the generic runner.
- Windows Gradle batch execution uses `cmd.exe` only after every task token passes a strict character allowlist.
- Provider text is never interpolated into a command.

## Credentials and source secrets

- Provider keys are referenced only by environment-variable name.
- Literal credentials are unsupported in Workspace configuration.
- Cloud/high-risk provider calls block when a sensitive source payload is detected unless the provider is explicitly authorized.
- Local evidence remains on the owner's machine.
- Exported evidence archives replace detected secret values with `<REDACTED>` and record the original local hash/size.

## Device

- V7 does not bypass a phone lock.
- It requires an authorized serial.
- It captures and restores stay-awake and screen-timeout values exactly.
- It never fabricates install success, UI nodes, screenshots, media sessions, package metadata, or Logcat.
- Manual observation requires explicit interaction and a note; noninteractive mode blocks before ADB when a manual step is sealed.

## Configuration and release integrity

- Workspace configuration can forbid owner closure and target-only commits; a task request cannot override that policy.
- Unknown provider IDs, unsupported fields, literal provider secrets, and unsafe external-provider argv templates are rejected.
- The release manifest seals the complete shipped file set, sizes, and SHA-256 values. Runtime and acceptance logs are generated outputs and are excluded deliberately.
- Installation is refused at or inside the frozen V6.3 Workspace, Echo Music, or the release source itself.
