# AI Engineering Workspace v4.1.1 — Runtime Evidence Role Fix

## Confirmed defect

The Phase 7 request names two Logcats with opposite semantic requirements:

- `Runtime evidence:` is the original crash capture and must contain the
  relevant fatal exception and stack frame.
- `Preserved verified device Logcat:` is the successful verification capture
  and must be readable and free of a relevant fatal block.

The old UNDERSTAND gate treated every named large Logcat as crash evidence. It
therefore rejected the clean successful-run Logcat precisely because it was
clean.

## Exact correction

Only two Workspace files change:

1. `engines/investigation_engine.py`
   - assigns semantic roles from explicit request labels;
   - requires a fatal block only from `crash_required`;
   - accepts `no_fatal_block_found` as the correct readable state for
     `clean_verification`;
   - blocks missing clean evidence;
   - blocks a successful-run Logcat if it contains a relevant fatal block;
   - reports each role in external evidence status;
   - no longer counts a readable clean Logcat as unreadable.

2. `workspace_acceptance_test.py`
   - adds positive and negative role-aware UNDERSTAND tests.

No Echo Music source, request, runtime parser, APK, Git commit, ADB state, or
phone state is changed.

## Validation

The transactional installer verifies the complete collected critical state,
then runs:

1. Python compilation;
2. the full existing Workspace acceptance suite;
3. the exact production Phase 7 request through the real UNDERSTAND path using
   the preserved original crash Logcat, clean successful-run Logcat, report,
   package evidence, window evidence, and current Echo Music repository.

Any mismatch or failure restores both replaced Workspace files.
