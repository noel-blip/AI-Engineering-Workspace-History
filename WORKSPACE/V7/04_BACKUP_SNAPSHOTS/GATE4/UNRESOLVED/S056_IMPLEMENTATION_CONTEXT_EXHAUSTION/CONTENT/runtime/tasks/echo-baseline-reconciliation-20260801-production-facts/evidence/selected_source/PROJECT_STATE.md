# Echo Music - Project State

**Last Updated:** 2026-07-13

**Current Blocker:** None for local artwork. Embedded local artwork is fixed and runtime-verified; Dolby Atmos / EAC3 / EAC3-JOC validation is next.

---

# Mission

Build the best-sounding offline Android music player with Spotify-level polish while remaining completely offline, private, fast, stable, and optimized for audiophile listening.

---

# Overall Progress

## Current Development Phase

**Phase 7 – Dolby Atmos Validation**

### Roadmap

* ✅ Phase 1 – Project Setup
* ✅ Phase 2 – Echo Music Customization
* ✅ Phase 3 – Runtime Instrumentation
* ✅ Phase 4 – Build & Deployment Stabilization
* ✅ Phase 5 – Album Artwork Investigation
* ✅ Phase 6 – Album Artwork Fix
* 🔄 Phase 7 – Dolby Atmos Validation (Current)
* ⏳ Phase 8 – Audio Quality Improvements
* ⏳ Phase 9 – UI Polish
* ⏳ Phase 10 – Feature Completion

---

# Current Project Status

## Build

✅ `assembleArm64FossDebug` BUILD SUCCESSFUL

## APK

✅ Diagnostics-free APK installed on Poco X6 Pro

SHA-256: `4A75D24154382052D6876A333B301663534DBC2612A7911170FE4DE331D47276`

## Playback

✅ Local FLAC playback reached MediaSession `PLAYING` with `error=null`

## Artwork

✅ Embedded local artwork verified in local-song rows, album pages, mini player, full player, and the lyrics view

✅ Artwork remained visible after a cold app restart

## Application Stability

✅ No artwork-related crash, ANR, or Coil error in the final verification run

## Known Unrelated Issue

⚠ Disabling Collector Mode live while the Content settings route is open can trigger a pre-existing `MainActivity.kt:619` null-route crash. The preference persists, the app recovers after relaunch, and the original enabled state was restored. The artwork change does not touch this navigation code.

---

# Artwork Resolution

## Root Cause

The scanner, database entity, MediaItem, and composable preserved the same `content://media/.../audio/media/{id}` URI. Coil 3 mapped that URI to `coil3.Uri`; its normal content fetcher opened the entire FLAC/MP3 stream, and `StaticImageDecoder` attempted to decode the audio bytes as an image. Android failed with `ImageDecoder$DecodeException: unimplemented`.

`MediaDataSourceFetcher.Factory` did not fix this because it accepts `android.media.MediaDataSource`, not a String/URI request, and the video decoder only handles `video/*` MIME types.

## Permanent Files Modified

* `App.kt`
* `EmbeddedArtworkFetcher.kt`

## Fix

Registered a narrowly scoped Coil fetcher for MediaStore audio-item URIs. It uses `MediaMetadataRetriever.embeddedPicture` to supply the embedded image bytes, returns `null` when no artwork is available so Coil can retain its normal fallback behavior, propagates cancellation, and always releases the retriever.

## Runtime Evidence

✅ MediaStore returned valid artwork for the affected files.

✅ Diagnostics proved the URI was unchanged through scanner → SongEntity → MediaItem → ThumbnailImage → Coil request.

✅ Baseline Coil failure was captured with its full exception chain.

✅ The fixed request completed successfully for affected local FLAC files.

✅ Local-song list, album page, mini player, full player, restart, FLAC playback, synchronized lyrics, Collector Mode, online Home, and anonymous online search were exercised on-device.

## Temporary Diagnostics

Focused `EchoArtworkDiag` logging was added during investigation and removed after verification. The scanner, MediaItem mapping, and Thumbnail diagnostic files now match their pre-investigation Git versions exactly.

---

# Remaining Risks

* `MediaMetadataRetriever` embedded-art support can vary across Android vendors and uncommon codecs; the fix was runtime-tested on the connected Android 16 Poco device with the affected local library.
* Dolby Atmos / EAC3 / EAC3-JOC behavior was not changed or validated by this artwork task.
* The separate live Collector Mode disable crash should be handled as a focused navigation task.

---

# Current Objective

1. Begin Dolby Atmos / EAC3 / EAC3-JOC runtime validation without disturbing the verified artwork pipeline.
2. Investigate the separate live Collector Mode disable crash as an isolated navigation issue.

---

# Standard Investigation Workflow

1. Investigate one file.
2. Reach a conclusion.
3. Modify only if necessary.
4. Build the project.
5. Install APK.
6. Test on device.
7. Capture logs.
8. Continue to the next file.

Never perform random code modifications.

Never refactor unrelated code.

Never restart investigation without evidence.

---

# Build Commands

## Build

gradlew.bat assembleArm64FossDebug

## Install

adb install -r app\build\outputs\apk\arm64Foss\debug\app-arm64-foss-debug.apk

---

# Artwork Success Criteria

Completed on 2026-07-13:

* ✅ Album artwork loads correctly.
* ✅ No artwork Coil runtime exception remains on the tested device/library.
* ✅ Runtime evidence confirms successful artwork loading.
* ✅ Temporary debugging has been removed.

---

# Long-Term Priority (DO NOT CHANGE)

## Priority 1 — Audio Quality

Primary Goal:

Preserve Dolby Atmos compatibility without bypassing or degrading Poco Dolby processing.

Future Audio Goals:

* Dolby Atmos preservation
* Hi-Res playback
* Gapless playback
* ReplayGain
* Crossfade
* Fade In / Out
* Playback Speed
* Sample Rate Display
* Bit Depth Display
* Codec Information
* Audio Statistics
* Equalizer
* Preamp

---

## Priority 2 — Stability

No crashes.

No ANRs.

Reliable scanning.

Reliable playback.

Reliable artwork.

---

## Priority 3 — Performance

Fast startup.

Smooth scrolling.

Low RAM usage.

Efficient artwork caching.

---

## Priority 4 — Beautiful UI

Material You.

Modern animations.

Responsive layouts.

Large artwork.

Blur effects.

---

# Important Reminder

The primary identity of Echo Music is **Audio Quality**.

Album artwork is no longer the current blocker.

Dolby Atmos development begins immediately after the artwork pipeline becomes fully stable.

Never sacrifice audio quality for visual features.

<!-- AI_WORKSPACE_MANAGED_START:CURRENT_PROJECT_STATE -->
# Phase 7 Closed — Collector Mode Live Disable Crash

As of 2026-07-20 UTC, Phase 7 is verified and closed for the second Collector Mode live-disable crash. The captured `FloatingNavigationToolbar.kt:251` null `screen` was traced to the eager `Screens.MainScreens` companion snapshot reading nested `Screens` singletons during JVM class initialization. `Screens.MainScreens` now uses the exact typed computed getter, preserving Home, Search, Listen Together, and Library ordering.

The bounded source state passed semantic review, the approved `assembleArm64FossDebug` build and APK integrity checks passed, Collector Mode disabled and re-enabled live without the crash, anonymous Online Home remained reachable, local-first behavior returned, and embedded artwork, ordinary local playback, and Dolby EAC3-JOC regression checks passed.

Evaluation verdict: `GOAL_ACHIEVED`. All approved desktop and grouped runtime engineering tasks completed. The final source state passed semantic review, the explicit build succeeded, deterministic source/artifact/scope verification passed, and the approved device behavior and regression checks passed.

Verified lifecycle evidence:
- T001 / READ_SOURCE: Read and confirm the current source state of app/src/main/kotlin/com/music/echo/ui/screens/Screens.kt. Evidence: app/src/main/kotlin/com/music/echo/ui/screens/Screens.kt | SHA-256 E4DCF8C25F21E77987EC66F29FFDBC6888D2B15056F3DFAC046494D066F8E561 | 49 line(s)
- T002 / GIT_CHECKPOINT: Create a verified Git checkpoint before source changes. Evidence: Checkpoint ai-workspace/checkpoint/20260720-191155-before-execution; Commit b893ef0212829a03320b38a7a6dd9f67939c6531; Repository C:\Users\91939\Downloads\Echo-Music-main\Echo-Music-main
- T003 / CODE_REVIEW: Review the current source state against every approved behavior, API, privacy, and scope constraint. Evidence: Semantic code review: APPROVED; Review model: deterministic-main-screens-init-current-state-review; Review summary: The current Screens.kt source contains exactly one typed computed MainScreens getter, no eager snapshot, and preserves the approved Home, Search, ListenTogether, Library order.
- T004 / BUILD: Run approved Gradle task(s): assembleArm64FossDebug Evidence: Gradle tasks: assembleArm64FossDebug; Exit code: 0; Build log: C:\Users\91939\Documents\Evidence Collection on Agent\Agent\workspace_logs\builds\20260720-191156-assembleArm64FossDebug.log; Transient retry used: False; Artifact: app/build/outputs/apk/arm64Foss/debug/app-arm64-foss-debug.apk | SHA-256 29F6228C8805B4124C11FD87F83C2D6E37CD1BAFB525679D8AC4086561500F09 | expected=True | updated=False
- T005 / VERIFY: Verify all approved desktop success criteria in one evidence pass. Evidence: Source exists: app/src/main/kotlin/com/music/echo/ui/screens/Screens.kt: 1312 bytes; Source hash: app/src/main/kotlin/com/music/echo/ui/screens/Screens.kt: E4DCF8C25F21E77987EC66F29FFDBC6888D2B15056F3DFAC046494D066F8E561; Semantic post-implementation code review: The current Screens.kt source contains exactly one typed computed MainScreens getter, no eager snapshot, and preserves the approved Home, Search, ListenTogether, Library order.; Build log exists: C:\Users\91939\Documents\Evidence Collection on Agent\Agent\workspace_logs\builds\20260720-191156-assembleArm64FossDebug.log; Gradle build result: BUILD SUCCESSFUL; Artifact exists: C:\Users\91939\Downloads\Echo-Music-main\Echo-Music-main\app\build\outputs\apk\arm64Foss\debug\app-arm64-foss-debug.apk | 77486709 bytes; Artifact SHA-256: 29F6228C8805B4124C11FD87F83C2D6E37CD1BAFB525679D8AC4086561500F09; Artifact archive integrity: 1565 entries; APK structure: manifest=True, dex=True; Recorded generated artifacts allowed: app/build/outputs/apk/arm64Foss/debug/app-arm64-foss-debug.apk; Approved target files changed: No source change was required by the approved verification-only lifecycle.; No unintended repository files changed: Only approved source changes and recorded generated artifacts differ from the checkpoint.; Approved verification requirements recorded: 1 requirement(s): Desktop: review the one-property Screens.kt diff, run gradlew.bat assembleArm64FossDebug, verify the expected APK, SHA-256, archive integrity, manifest/dex, and repository scope.
- T006 / DEVICE_VERIFY: Run all approved device/runtime checks in one grouped phone block. Evidence: Revalidated device report: C:\Users\91939\Documents\Evidence Collection on Agent\Agent\workspace_logs\device\20260720-134241-254439-UTC-revalidated-device-report.json; Preserved Logcat: C:\Users\91939\Documents\Evidence Collection on Agent\Agent\workspace_logs\device\20260719-114316-212174-UTC-logcat.txt; Source device report: C:\Users\91939\Documents\Evidence Collection on Agent\Agent\workspace_logs\device\20260719-114316-212174-UTC-device-report.json; Current verified APK SHA-256: 29F6228C8805B4124C11FD87F83C2D6E37CD1BAFB525679D8AC4086561500F09; Preserved Logcat fatal scan: PASS (C:\Users\91939\Documents\Evidence Collection on Agent\Agent\workspace_logs\device\20260719-114316-212174-UTC-logcat.txt); Preserved package evidence: C:\Users\91939\Documents\Evidence Collection on Agent\Agent\workspace_logs\device\20260719-114316-212174-UTC-package.txt; Preserved window evidence: C:\Users\91939\Documents\Evidence Collection on Agent\Agent\workspace_logs\device\20260719-114316-212174-UTC-window.txt; Temporary phone settings restoration: VERIFIED; ADB and phone state were not touched during evidence reuse.

Next phase: continue with Phase 8 audio-quality work without disturbing the verified artwork, multichannel playback, or Collector Mode navigation contracts.
<!-- AI_WORKSPACE_MANAGED_END:CURRENT_PROJECT_STATE -->
