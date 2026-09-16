# Project State — AI Engineering Workspace v6.0.2

## Current status

**v6.0.1 installation was safely blocked during candidate prevalidation on the user's Windows laptop. The active Workspace was not swapped. The exact failure exposed two Windows newline defects: acceptance fixtures hashed normalized text instead of real bytes, and read-only analysis packaging rewrote CRLF source as CRCRLF. v6.0.2 is the consolidated correction and is not yet installed.**

## Evidence baseline

- The v6.0.1 Windows launcher correction worked: Python resolved both candidate and active paths and entered candidate validation.
- Candidate compilation passed.
- The 27-test suite stopped with 9 errors and 1 failure.
- Nine errors shared one exact fingerprint pair: expected LF bytes `516AD7...` but found CRLF bytes `88C9F0...`.
- The remaining failure compared original `\r\n` bytes with packaged `\r\r\n` bytes.
- The installer failed before the active-directory swap stage, so the old active Workspace remained in place.

## Closed design decisions

- Natural-language requests are read-only.
- Qwen cannot generate, patch, or automatically repair project source.
- Execution requires one separately reviewed, owner-approved immutable JSON contract.
- Source and evidence identity are byte-based, not line-ending-normalized.
- Read-only evidence packages must preserve selected source byte-for-byte on Windows, Linux, and macOS.
- One contract creates one ordered engineering cycle with no repair cycle or scope widening.
- Any failed gate blocks installation or rolls back execution.

## v6.0.2 correction

1. Acceptance fixtures are written as exact UTF-8 bytes.
2. Contract preflight hashes the actual bytes read from target files.
3. Read-only analysis packages selected source with byte writes and verifies the copied SHA-256.
4. Explicit CRLF regression scenarios run even on non-Windows hosts.
5. The Windows launcher is unchanged from the exact v6.0.1 launcher that successfully reached prevalidation on the user's laptop.

## Open production evidence

1. Transactional installation of the exact v6.0.2 package on the user's Windows machine.
2. Candidate and installed-copy compilation, 29-test acceptance, and manifest verification.
3. Live direct Ollama structured-output behavior.
4. Exact Phase 8 read-only analysis against the current Echo Music repository.
5. Owner/architect review before any immutable execution contract.

## Next milestone

Install v6.0.2 transactionally. Do not run Phase 8 unless the installer reports `INSTALLATION SUCCESSFUL` and the active installed copy passes all post-install gates.
