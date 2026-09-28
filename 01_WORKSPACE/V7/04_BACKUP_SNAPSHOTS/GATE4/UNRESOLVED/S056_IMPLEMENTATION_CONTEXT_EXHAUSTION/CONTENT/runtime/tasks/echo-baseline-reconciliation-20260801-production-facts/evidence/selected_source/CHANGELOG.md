# CHANGELOG

This document records completed engineering work on the Echo Music project.

## Rules

* Never record assumptions as facts.
* Record only completed engineering work.
* Preserve chronological history.
* Record investigations separately from fixes.
* Record engineering decisions.
* Record hypotheses and their outcomes.
* Record APK installation separately from build status.

---

# 2026-06-27

## Environment

* Installed Visual Studio Code.
* Installed Continue extension.
* Connected Continue to local Ollama.
* Configured local qwen2.5:7b model.
* Created initial project engineering documentation.

---

## Build Status

PASS

---

## APK Status

PASS

---

## Verification

Verified:

* Project builds successfully.
* APK generation works.
* Local playback works.
* FLAC playback works.

---

## Investigation Milestone

Mapped the complete artwork pipeline.

MediaStore

↓

LocalSongScanner

↓

SongEntity

↓

MediaItemExt

↓

Thumbnail.kt

↓

ThumbnailImage()

↓

AsyncImage (Coil)

---

## Files Modified

* LocalSongScanner.kt
* MediaItemExt.kt

---

## Changes

Added runtime diagnostic logging for artwork generation.

---

## Result

Confirmed:

* LocalSongScanner generates valid artwork URIs.
* SongEntity stores artwork correctly.
* MediaItemExt executes correctly.

---

## Remaining Unknown

Thumbnail.kt

↓

ThumbnailImage()

↓

AsyncImage (Coil)

---

## Next Immediate Task

Investigate Thumbnail.kt.

==================================================================

# 2026-06-30

## Environment

Removed Continue after repeated repository tool failures.

Installed Roo Code.

Configured:

* Ollama
* qwen2.5-coder:7b

Verified:

* Ollama operational.
* qwen2.5-coder operational.
* Tool calling operational.
* Active file context operational.

---

## Investigation Milestone

Determined previous AI workspace failures originated from Continue rather than Ollama or the language model.

---

## Result

Repository-wide AI search still pending.

Album artwork investigation paused during AI workspace migration.

---

## Files Modified

None

---

## Next Immediate Task

Resume artwork investigation after repository search verification.

==================================================================

# 2026-07-01

## Build Status

PASS

Build successful.

---

## APK Status

PASS

Successfully installed latest debug APK on Poco X6 Pro.

---

## Files Modified

* LocalSongScanner.kt
* Thumbnail.kt
* SongEntity.kt

---

## Changes

* Added runtime artwork debugging.
* Added EchoArt logging.
* Added ArtworkPipeline logging.
* Fixed LocalSongScanner compilation issues.
* Fixed Thumbnail.kt unresolved reference errors.
* Successfully rebuilt project.
* Installed updated APK.

---

## Investigation Milestone

Verified:

* LocalSongScanner executes.
* Thumbnail composable executes.
* Runtime logging works.
* EchoArt logs generated.
* ArtworkPipeline logs generated.
* Coil image loading pipeline executes.
* Coil reaches runtime exception during artwork loading.

---

## Hypothesis

Artwork failure occurs after entering the Coil loading pipeline.

---

## Result

Confirmed:

The bug is NOT caused by:

* Build system
* APK installation
* Hilt dependency injection
* LocalSongScanner execution
* Thumbnail execution
* Logging instrumentation

Current root cause still unknown.

---

## Investigation Status

Thumbnail.kt
IN PROGRESS

LocalSongScanner.kt
PENDING (awaiting evidence)

SongEntity.kt
PENDING (awaiting evidence)

Repository / DAO
NOT REQUIRED YET

MediaItem Mapping
NOT REQUIRED YET

---

## Verification

PASS

* Build successful.
* APK installation successful.
* Playback working.
* Runtime logging confirmed.

---

## Next Immediate Task

* Capture the complete first Coil runtime exception.
* Determine exact artwork failure.
* Modify only the required Kotlin file.
* Build.
* Install.
* Verify.
* Remove temporary debugging after successful fix.

==================================================================

# 2026-07-13

## Safety and Rollback

* Recorded the complete pre-change Git state.
* Created recoverable checkpoint branch `codex/checkpoint-artwork-preinvestigation-20260713` at commit `4ed6b68a6c03e4aaed392cc10f8269b715838f9b` without switching the working branch.
* Preserved the existing untracked project records in that checkpoint.

---

## Runtime Investigation

Verified the artwork URI end to end:

MediaStore audio URI

↓

LocalSongScanner

↓

SongEntity

↓

MediaItem artwork URI

↓

ThumbnailImage / Coil request

The same URI reached Coil unchanged. Baseline Logcat then showed `StaticImageDecoder` failing with `ImageDecoder$DecodeException: unimplemented` because Coil opened the entire FLAC/MP3 audio stream and attempted to decode those audio bytes as an image.

Direct MediaStore probes returned valid JPEG artwork and typed thumbnails for the affected files, proving that the source files and Android media provider contained usable covers.

The earlier `MediaDataSourceFetcher.Factory` experiment was ruled out because that fetcher accepts `android.media.MediaDataSource`, while these requests arrive as String/URI data. Coil's video decoder was also inapplicable to `audio/*` MIME types.

---

## Fix

* Added `EmbeddedArtworkFetcher.kt`.
* Restricted the fetcher to numeric `content://media/{volume}/audio/media/{id}` URIs.
* Used `MediaMetadataRetriever.embeddedPicture` to return embedded artwork bytes to Coil.
* Preserved cancellation, guaranteed retriever cleanup, and returned `null` for missing/unsupported art so Coil retains its existing fallback path.
* Registered the fetcher before Coil's default content fetchers in `App.kt`.

---

## Build and Installation

PASS

* Built `arm64FossDebug` successfully after diagnostic instrumentation.
* Built and installed a fixed candidate successfully.
* Removed temporary diagnostics and built the final APK successfully.
* Installed the diagnostics-free final APK with app data preserved.

Final APK:

`app\build\outputs\apk\arm64Foss\debug\app-arm64-foss-debug.apk`

SHA-256:

`4A75D24154382052D6876A333B301663534DBC2612A7911170FE4DE331D47276`

---

## Runtime Verification

PASS

Verified on the connected Android 16 Poco device:

* Embedded artwork in local-song rows.
* Large artwork and row artwork on a local album page.
* Mini-player artwork.
* Full-player artwork.
* Artwork after a cold app restart.
* Local FLAC playback with MediaSession `PLAYING` and `error=null`.
* Synchronized lyrics while the FLAC was playing.
* Collector Mode remained functional and was restored to its original enabled state.
* Anonymous online Home content and a public `Daft Punk` search returned populated results and remote artwork.
* No artwork-related crash, ANR, Coil error, or embedded-art extraction warning in the final run.

---

## Temporary Diagnostics

Focused logging was temporarily added for scanner thumbnail URL, SongEntity URL, MediaItem artwork URI, ThumbnailImage request data, Coil success, and the complete Coil failure chain.

All temporary `EchoArtworkDiag` instrumentation was removed after verification. The scanner, MediaItem mapping, and Thumbnail diagnostic files match their pre-investigation Git versions.

---

## Separate Observation

Temporarily disabling Collector Mode live from the Content settings screen exposed an unrelated `MainActivity.kt:619` null-route crash. The setting persisted, the app recovered on relaunch, and Collector Mode was restored to its original enabled state. No Collector navigation code was changed during this artwork fix.

---

## Result

VERIFIED

The embedded local artwork regression is fixed on the tested device and library.

<!-- AI_WORKSPACE_MANAGED_START:CYCLE_20260720_134241_UTC_CHANGELOG -->
# 2026-07-19 — Phase 7 Collector Mode Crash Closure

Fixed the second live Collector Mode disable crash by replacing the eager `Screens.MainScreens` companion list with a typed computed getter. The change is limited to `Screens.kt`; the existing `MainActivity.kt` `mapNotNull` guard and `FloatingNavigationToolbar.kt` remain unchanged.

Desktop verification passed for source scope, Gradle build, expected APK path, SHA-256, ZIP integrity, manifest/dex, and repository diff. Grouped runtime verification passed for live disable/re-enable, anonymous Online Home, local-first return, embedded artwork, ordinary local playback, and Dolby EAC3-JOC. The conditional rollback policy was correctly classified as not applicable because no failure occurred.

Evaluation verdict: `GOAL_ACHIEVED`. All approved desktop and grouped runtime engineering tasks completed. The final source state passed semantic review, the explicit build succeeded, deterministic source/artifact/scope verification passed, and the approved device behavior and regression checks passed.

Verified lifecycle evidence:
- T001 / READ_SOURCE: Read and confirm the current source state of app/src/main/kotlin/com/music/echo/ui/screens/Screens.kt. Evidence: app/src/main/kotlin/com/music/echo/ui/screens/Screens.kt | SHA-256 E4DCF8C25F21E77987EC66F29FFDBC6888D2B15056F3DFAC046494D066F8E561 | 49 line(s)
- T002 / GIT_CHECKPOINT: Create a verified Git checkpoint before source changes. Evidence: Checkpoint ai-workspace/checkpoint/20260720-191155-before-execution; Commit b893ef0212829a03320b38a7a6dd9f67939c6531; Repository C:\Users\91939\Downloads\Echo-Music-main\Echo-Music-main
- T003 / CODE_REVIEW: Review the current source state against every approved behavior, API, privacy, and scope constraint. Evidence: Semantic code review: APPROVED; Review model: deterministic-main-screens-init-current-state-review; Review summary: The current Screens.kt source contains exactly one typed computed MainScreens getter, no eager snapshot, and preserves the approved Home, Search, ListenTogether, Library order.
- T004 / BUILD: Run approved Gradle task(s): assembleArm64FossDebug Evidence: Gradle tasks: assembleArm64FossDebug; Exit code: 0; Build log: C:\Users\91939\Documents\Evidence Collection on Agent\Agent\workspace_logs\builds\20260720-191156-assembleArm64FossDebug.log; Transient retry used: False; Artifact: app/build/outputs/apk/arm64Foss/debug/app-arm64-foss-debug.apk | SHA-256 29F6228C8805B4124C11FD87F83C2D6E37CD1BAFB525679D8AC4086561500F09 | expected=True | updated=False
- T005 / VERIFY: Verify all approved desktop success criteria in one evidence pass. Evidence: Source exists: app/src/main/kotlin/com/music/echo/ui/screens/Screens.kt: 1312 bytes; Source hash: app/src/main/kotlin/com/music/echo/ui/screens/Screens.kt: E4DCF8C25F21E77987EC66F29FFDBC6888D2B15056F3DFAC046494D066F8E561; Semantic post-implementation code review: The current Screens.kt source contains exactly one typed computed MainScreens getter, no eager snapshot, and preserves the approved Home, Search, ListenTogether, Library order.; Build log exists: C:\Users\91939\Documents\Evidence Collection on Agent\Agent\workspace_logs\builds\20260720-191156-assembleArm64FossDebug.log; Gradle build result: BUILD SUCCESSFUL; Artifact exists: C:\Users\91939\Downloads\Echo-Music-main\Echo-Music-main\app\build\outputs\apk\arm64Foss\debug\app-arm64-foss-debug.apk | 77486709 bytes; Artifact SHA-256: 29F6228C8805B4124C11FD87F83C2D6E37CD1BAFB525679D8AC4086561500F09; Artifact archive integrity: 1565 entries; APK structure: manifest=True, dex=True; Recorded generated artifacts allowed: app/build/outputs/apk/arm64Foss/debug/app-arm64-foss-debug.apk; Approved target files changed: No source change was required by the approved verification-only lifecycle.; No unintended repository files changed: Only approved source changes and recorded generated artifacts differ from the checkpoint.; Approved verification requirements recorded: 1 requirement(s): Desktop: review the one-property Screens.kt diff, run gradlew.bat assembleArm64FossDebug, verify the expected APK, SHA-256, archive integrity, manifest/dex, and repository scope.
- T006 / DEVICE_VERIFY: Run all approved device/runtime checks in one grouped phone block. Evidence: Revalidated device report: C:\Users\91939\Documents\Evidence Collection on Agent\Agent\workspace_logs\device\20260720-134241-254439-UTC-revalidated-device-report.json; Preserved Logcat: C:\Users\91939\Documents\Evidence Collection on Agent\Agent\workspace_logs\device\20260719-114316-212174-UTC-logcat.txt; Source device report: C:\Users\91939\Documents\Evidence Collection on Agent\Agent\workspace_logs\device\20260719-114316-212174-UTC-device-report.json; Current verified APK SHA-256: 29F6228C8805B4124C11FD87F83C2D6E37CD1BAFB525679D8AC4086561500F09; Preserved Logcat fatal scan: PASS (C:\Users\91939\Documents\Evidence Collection on Agent\Agent\workspace_logs\device\20260719-114316-212174-UTC-logcat.txt); Preserved package evidence: C:\Users\91939\Documents\Evidence Collection on Agent\Agent\workspace_logs\device\20260719-114316-212174-UTC-package.txt; Preserved window evidence: C:\Users\91939\Documents\Evidence Collection on Agent\Agent\workspace_logs\device\20260719-114316-212174-UTC-window.txt; Temporary phone settings restoration: VERIFIED; ADB and phone state were not touched during evidence reuse.
<!-- AI_WORKSPACE_MANAGED_END:CYCLE_20260720_134241_UTC_CHANGELOG -->
