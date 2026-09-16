# AI Engineering Workspace Project State

**Version:** v2.5.1 Custom Crash Evidence Investigation Release  
**Status:** READY FOR LOCAL INSTALLATION AND REAL DECIDE RERUN

## Real defect corrected

Echo Music uses an application-owned `CrashHandler`. Its fatal Compose failure was logged as:

- `ComposeInternal: Error was captured in composition`
- `java.lang.NullPointerException`
- `MainActivity.kt:627`
- `CrashHandler: App crashed`

The standard `AndroidRuntime: FATAL EXCEPTION` header was absent. v2.5.0 therefore selected the Logcat as runtime evidence but did not recognize its fatal exception or stack trace.

## v2.5.1 correction

- Recognizes both standard AndroidRuntime crashes and application-owned CrashHandler/ComposeInternal fatal sequences.
- Requires a nearby exception class and stack frame, preventing vendor crash-noise false positives.
- Extracts exact Kotlin/Java filename-and-line references from the captured stack.
- Forces the corresponding current source line into DECIDE evidence.
- Requires the decision package to cite both captured runtime evidence and the exact current source line referenced by the stack.
- Preserves safe blocking, deterministic Stage A, bounded Stage B, checkpoints, execution, rollback, build, APK provenance, grouped-device verification, Evaluation, Learning, documentation, and Git closure.

## Exact real evidence now proven offline

The uploaded real Logcat is recognized at lines 29530–29566 as a fatal Compose/CrashHandler sequence. The failure is a `NullPointerException` in `MainActivity.kt:627` during recomposition. The app's CrashHandler then launches CrashActivity and kills the process.

## Next step

Install v2.5.1 and rerun the same Phase 7 runtime-crash investigation with the phone disconnected. Stop at owner approval and independently review the DECIDE package.
