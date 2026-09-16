# Release Acceptance — v3.4.1 DAISY34

This release corrects the exact v3.4.0 production failure: a final Stage-A batch containing only optional supporting evidence produced no citation-valid facts and was incorrectly treated as fatal.

The validator now permits an empty Stage-A payload only when all records in that batch are non-required Phase-7 supporting evidence. It still blocks when:

1. any required record lacks a citation-valid fact;
2. a fact uses invalid lines or an unsupported surface;
3. the global Phase-7 architecture surfaces remain incomplete;
4. the runtime exception/source contract cannot be proved;
5. a local model call is attempted on the deterministic crash path.

The DAISY34 gate remains bound to the exact `MainActivity.kt` hash, exact 30,011,498-byte Logcat hash, Python 3.12.10 executable, Windows console contract, deterministic DECIDE compiler, exact implementation patch, and deterministic code review.

The current `Agent` is renamed only after all pre-install gates pass. Post-install failure restores the previous `Agent` automatically.
