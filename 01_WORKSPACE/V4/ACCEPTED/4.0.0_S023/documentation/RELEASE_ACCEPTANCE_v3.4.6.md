# Release Acceptance — v3.4.6 DAISY34

## Scope

This release corrects the Windows-only CRLF construction defect in the offline multiline runtime-crash acceptance fixture. It preserves the complete v3.4.5 second-crash recovery implementation: deterministic MainScreens initialization-cycle analysis, one-property Screens.kt patching, semantic review, BUILD-before-VERIFY scheduling, and transactional source plus pre-build APK rollback after device failure.

## Exact fix

The fixture previously passed an already-CRLF string to `Path.write_text`. On Windows, text-mode newline translation expanded it to CRCRLF. v3.4.6 writes the intended CRLF bytes directly, keeping the multiline expression at the exact captured source window.

## Acceptance

- 112/112 consolidated tests pass under forced CP1252;
- multiline CRLF decision, patch, and review use zero model calls;
- exact DAISY34 second-crash machine simulation passes;
- release manifest integrity passes;
- current Agent remains untouched on any pre-install failure.
