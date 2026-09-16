# Echo Music Phase 1–10 Detailed Mirror

This is the Workspace-side mirror. The Echo-repository draft is under `docs/echo-draft/PHASE_1_10_DETAILED_LEDGER.md`.

## Phase 1 — Project setup
**Status:** `CLOSED_MILESTONE_EVIDENCE`

### Features, customization and behavior
- Windows/Android build environment
- initial engineering documents
- successful arm64FossDebug build
- APK generation/install
- local playback
- FLAC playback

### Principal files/surfaces
- `build.gradle.kts`
- `settings.gradle.kts`
- `gradlew`
- `gradlew.bat`
- `app/build.gradle.kts`
- `CHANGELOG.md`

### Evidence, limitations and next dependency
CHANGELOG 2026-06-27 records environment setup and successful build/APK/local/FLAC verification. Exact final Phase-1 closure commit is not independently identified.

## Phase 2 — Echo Music customization
**Status:** `CLOSED_BUT_PARTIALLY_DOCUMENTED`

### Features, customization and behavior
- Echo branding/customization
- Collector Mode preference and settings toggle
- local-first navigation behavior
- Library/Albums default behavior
- online destinations hidden while Collector Mode is enabled

### Principal files/surfaces
- `app/src/main/kotlin/com/music/echo/constants/PreferenceKeys.kt`
- `app/src/main/kotlin/com/music/echo/ui/screens/settings/ContentSettings.kt`
- `app/src/main/kotlin/com/music/echo/ui/screens/library/LibraryScreen.kt`
- `app/src/main/kotlin/com/music/echo/MainActivity.kt`
- `app/src/main/res/values/strings.xml`

### Evidence, limitations and next dependency
Current source proves these surfaces exist. Project memory associates them with Phase 2, but exact original diff/commit/date is incomplete; no further claim is made.

## Phase 3 — Runtime instrumentation
**Status:** `CLOSED`

### Features, customization and behavior
- EchoArt/ArtworkPipeline/EchoArtworkDiag logging
- scanner/entity/mapping/thumbnail/Coil observation
- runtime evidence before modification

### Principal files/surfaces
- `app/src/main/kotlin/com/music/echo/localmedia/LocalSongScanner.kt`
- `app/src/main/kotlin/com/music/echo/db/entities/SongEntity.kt`
- `app/src/main/kotlin/com/music/echo/extensions/MediaItemExt.kt`
- `app/src/main/kotlin/com/music/echo/ui/player/Thumbnail.kt`

### Evidence, limitations and next dependency
CHANGELOG and investigation documents record staged instrumentation and removal of temporary diagnostics after root-cause proof.

## Phase 4 — Build and deployment stabilization
**Status:** `CLOSED_MILESTONE_EVIDENCE`

### Features, customization and behavior
- repeatable `assembleArm64FossDebug`
- APK install to Poco X6 Pro
- separate build/install/runtime evidence
- compilation correction during instrumentation

### Principal files/surfaces
- `gradlew.bat`
- `app/build.gradle.kts`
- `PROJECT_STATE.md`
- `CHANGELOG.md`

### Evidence, limitations and next dependency
Build and APK success were repeatedly recorded. Exact single closure commit is not fully reconstructed.

## Phase 5 — Album artwork investigation
**Status:** `CLOSED`

### Features, customization and behavior
- complete pipeline map
- same MediaStore audio URI through scanner/entity/MediaItem/Compose
- Coil content fetch opened full audio stream
- StaticImageDecoder attempted image decode
- embedded artwork availability proved independently

### Principal files/surfaces
- `LocalSongScanner.kt`
- `SongEntity.kt`
- `MediaItemExt.kt`
- `Thumbnail.kt`
- `App.kt`
- `artwork_logs.txt`
- `INVESTIGATION_LOG.md`
- `KNOWLEDGE_BASE.md`

### Evidence, limitations and next dependency
Root cause is preserved in current project documents and runtime reports.

## Phase 6 — Embedded artwork fix
**Status:** `CLOSED_RUNTIME_VERIFIED`

### Features, customization and behavior
- numeric MediaStore audio-item URI scope
- MediaMetadataRetriever.embeddedPicture
- null fallback to normal Coil behavior
- cancellation and release
- registration before default content fetchers

### Principal files/surfaces
- `app/src/main/kotlin/com/music/echo/App.kt`
- `app/src/main/kotlin/com/music/echo/utils/EmbeddedArtworkFetcher.kt`

### Evidence, limitations and next dependency
Verified on 2026-07-13 across rows, album, mini/full player, lyrics, cold restart, FLAC, Collector Mode and anonymous online surfaces. Final diagnostics-free APK hash recorded as 4A75D241... in project state.

## Phase 7 — Verified artwork, Dolby/multichannel and Collector navigation baseline
**Status:** `CLOSED_GOAL_ACHIEVED_BUT_PENDING_CLEAN_BASELINE_RECONCILIATION`

### Features, customization and behavior
- remove equalizer stereo-only rejection while retaining PCM16 guard
- preserve multichannel PCM order/data
- computed `Screens.MainScreens` getter to avoid JVM initialization null
- Collector enable/disable live navigation
- online Home reachability
- regression verification of artwork/playback/Dolby

### Principal files/surfaces
- `app/src/main/kotlin/com/music/echo/eq/audio/CustomEqualizerAudioProcessor.kt`
- `app/src/main/kotlin/com/music/echo/ui/screens/Screens.kt`
- `app/src/main/kotlin/com/music/echo/MainActivity.kt`
- `app/src/main/kotlin/com/music/echo/ui/component/FloatingNavigationToolbar.kt`
- `PROJECT_STATE.md`
- `KNOWLEDGE_BASE.md`
- `INVESTIGATION_LOG.md`

### Evidence, limitations and next dependency
Documentation/Git closure commit is 3ff05fc21552aec3d044fc2ef84c75a1588fb70d. Verified implementation bytes for artwork, Dolby and MainActivity remain dirty/untracked and are the guarded baseline reconciliation target.

## Phase 8 — Read-only local technical audio information
**Status:** `NOT_STARTED`

### Features, customization and behavior
- show MIME/container and only evidence-backed codec
- sample rate
- bitrate
- channel count
- bit depth only when reported
- duration
- file size
- explicit unknown/unavailable
- no editing
- no filename inference
- no stale previous-song data
- no local YouTube media-info call

### Principal files/surfaces
- `app/src/main/kotlin/com/music/echo/ui/utils/ShowMediaInfo.kt`
- `app/src/main/kotlin/com/music/echo/ui/menu/SongMenu.kt`
- `app/src/main/kotlin/com/music/echo/db/entities/FormatEntity.kt`
- `app/src/main/kotlin/com/music/echo/db/entities/SongEntity.kt`
- `app/src/main/kotlin/com/music/echo/localmedia/LocalSongScanner.kt`
- `app/src/main/kotlin/com/music/echo/extensions/MediaItemExt.kt`
- `app/src/main/res/values/strings.xml`

### Evidence, limitations and next dependency
The broad V7 request requires evidence across scanner/data/UI. A refined prior design favors lazy cancellable off-main-thread extraction through the existing details route when current source proves no migration is needed. No implementation choice is pre-authorized.

## Phase 9 — UI polish
**Status:** `FUTURE_SCOPE_UNDEFINED`

### Features, customization and behavior
- navigation consistency
- player/mini-player hierarchy
- artwork-led layouts
- lyrics polish
- settings coherence
- animations
- typography
- accessibility
- AMOLED/dark behavior
- responsive layouts
- loading/error/empty states

### Principal files/surfaces
- `All `app/src/main/kotlin/com/music/echo/ui/**` and `app/src/main/res/**` are candidate surfaces only after Gate 8 contract review.`

### Evidence, limitations and next dependency
No exact target list or design contract is approved. File map tags are discovery aids, not modification authorization.

## Phase 10 — Feature completion
**Status:** `FUTURE_SCOPE_UNDEFINED`

### Features, customization and behavior
- prioritized completion of approved audio, library, intelligence, privacy and quality-of-life backlog
- final stability/performance/accessibility/release hardening

### Principal files/surfaces
- `To be selected from verified backlog after Phase 8, burn-in and Phase-9 readiness.`

### Evidence, limitations and next dependency
No exact feature set, ordering or closure contract is approved.
