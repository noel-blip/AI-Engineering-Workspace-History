# Evidence basis used for this reconstruction

Input archive supplied by the owner:

- `V7_CLEANROOM_CURRENT.zip`
- SHA-256: `418C5015655484E8ABD1D45AB98FB783606326A519FBF8F42DA5316A86BCF4C0`
- Uploaded clean-room HEAD: `748169834870f31749dd35e7efd23c3f2dbd5d9a`

## Proven defects in the uploaded Stage-1 candidate

The reconstruction did not accept its status files as evidence. Source inspection and replay established that the uploaded candidate:

- left provider implementation paths as stubs;
- did not write requested CREATE/MODIFY bytes;
- scanned unrelated reference material and reproduced the evidence-size failure;
- created a dummy APK when one was missing;
- used a FakeADB that declared success without explicit fixtures;
- used unsafe subprocess behavior susceptible to deadlock/timeouts;
- did not enforce complete tracked/untracked scope;
- could capture unrelated staged state;
- allowed weak contract/hash enforcement;
- hard-coded evidence counts and completion status;
- contained contradictory status files and NUL-corrupted README text;
- could claim `GOAL_ACHIEVED` without real desktop/device gates.

Its old suite replayed 21/22 tests in the construction environment; one hard-coded Windows-path test failed. That test count did not override the source defects.

## Echo Music facts used

The authoritative audit reports established:

- repository path, branch, HEAD, dirty/untracked closed-fix state;
- exact arm64FossDebug build task, APK path, package, version, and launcher assumptions;
- completed artwork, Dolby/EAC3-JOC, and Collector/Online Home milestones;
- unresolved Phase 8 technical-metadata flow;
- exact Phase 8 integration surfaces;
- the V6.3 failure boundary: deterministic evidence expansion reached 1,082,214 bytes against a 1,048,576-byte ceiling before a model decision.

V7 therefore processes selected complete files sequentially and permits a bounded multi-file total rather than concatenating the entire evidence set into one payload.

## What was not available here

This environment did not execute:

- the owner's Windows process tree;
- the current live Echo repository;
- Gradle/Android SDK on the owner laptop;
- OmniRoute or real model routes;
- the Poco phone or ADB.

Those remain explicit local acceptance gates.
