# Gate 4 Windows CRLF chunk-accounting test correction

## Proven owner-Windows failure

The production fact-workload candidate reached owner offline acceptance and failed before model probes or installation. The failing regression created 416 LF-terminated records with `Path.write_text(text)` and then compared chunk byte accounting against the original in-memory LF string.

On Windows, text-mode writing translated each `\n` to `\r\n`. The file therefore contained 25,792 bytes while the in-memory LF string contained 25,376 bytes. The exact difference was 416 bytes, one carriage-return byte for each of the 416 records. The evidence collector counted the actual file bytes correctly; the fixture expected the wrong byte identity.

The owner acceptance command stopped immediately at `OFFLINE ACCEPTANCE: FAIL - self-test`. It did not run local-model acceptance, did not install this candidate, and did not touch Echo Music. The subsequent baseline command ran against the previously installed fact-protocol release and correctly reported that the old task already existed.

## Correction

- Write the LF fixture with `write_bytes(text.encode("utf-8"))` so the fixture bytes are deterministic on every platform.
- Compare aggregate chunk byte counts with the exact fixture bytes, not with text before a platform-dependent write.
- Add a separate explicit 416-record CRLF fixture written as bytes.
- Require every CRLF chunk to remain at or below 4 KiB.
- Require aggregate chunk byte counts to equal the exact CRLF source byte count.
- Require reconstruction from all chunk records to reproduce the exact CRLF source bytes.

No production Workspace controller code, provider transport, model routing, selection logic, fact schema, installer behavior, Echo Music source, Git state, build output, or device state changed in this correction.

## Verification boundary

Construction verification covers compilation and 232 isolated tests, including both deterministic LF and explicit CRLF chunk-accounting regressions. Owner Windows acceptance remains required because the previous failure occurred only on the owner Windows filesystem/runtime.
