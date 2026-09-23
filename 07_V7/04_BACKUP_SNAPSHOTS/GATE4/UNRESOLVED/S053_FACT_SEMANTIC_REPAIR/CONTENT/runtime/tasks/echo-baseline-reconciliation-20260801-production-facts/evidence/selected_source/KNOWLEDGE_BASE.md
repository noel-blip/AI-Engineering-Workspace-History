# Echo Music Knowledge Base

## Verified Build Contract

- Variant: `arm64FossDebug`
- Command: `gradlew.bat assembleArm64FossDebug`
- APK: `app\build\outputs\apk\arm64Foss\debug\app-arm64-foss-debug.apk`
- Package: `iad1tya.echo.music.debug`
- Version: `5.2.22` (`516`)

## Embedded Local Artwork

Verified on 2026-07-13:

- Coil received complete MediaStore audio-item URIs and attempted to decode the audio stream as an image.
- `EmbeddedArtworkFetcher.kt` now extracts `MediaMetadataRetriever.embeddedPicture` only for numeric MediaStore audio-item URIs.
- `App.kt` registers the fetcher before default Coil content fetchers.
- Embedded artwork, restart persistence, local FLAC playback, synchronized lyrics, Collector Mode, and online behavior passed device verification.

## Dolby EAC3/EAC3-JOC Playback

Verified on 2026-07-13:

- The device decoder produced multichannel PCM16 for EAC3-JOC.
- The custom equalizer rejected channel counts above two even though the processor passes multichannel PCM through unchanged.
- Removing only the `channelCount > 2` rejection restored playback without adding a downmix, reorder, or offload bypass.

## Collector Mode Navigation

Evidence collected on 2026-07-19:

- A live disable crash passed a null `screen` to `ToolbarItemsContainer` at `FloatingNavigationToolbar.kt:251`.
- The persistent null originated from an eager `Screens.MainScreens` companion list reading nested singleton instances during JVM class initialization.
- The current source uses a typed computed `MainScreens` getter with the exact Home, Search, Listen Together, and Library order.
- Desktop build/integrity verification and grouped device behavior/regression checks passed; final lifecycle documentation and Git closure are handled by the Phase 7 recovery cycle.

<!-- AI_WORKSPACE_MANAGED_START:CYCLE_20260720_134241_UTC_KNOWLEDGE_BASE -->
# Verified MainScreens Initialization Contract

Do not eagerly construct a companion/static list from nested singleton objects whose superclass initialization can re-enter that companion. On the JVM, the in-progress nested object may not have assigned its `INSTANCE` field, allowing an eager snapshot to permanently capture `null` despite Kotlin non-null types.

For Echo Music, `Screens.MainScreens` must remain a computed `List<Screens>` getter returning `Home`, `Search`, `ListenTogether`, and `Library` in that exact order. A route-only `mapNotNull` guard does not sanitize the list consumed by the toolbar and therefore is not a substitute for removing the eager initialization cycle.

Evaluation verdict: `GOAL_ACHIEVED`. All approved desktop and grouped runtime engineering tasks completed. The final source state passed semantic review, the explicit build succeeded, deterministic source/artifact/scope verification passed, and the approved device behavior and regression checks passed.

Verified lifecycle evidence:
- T001 / READ_SOURCE: Read and confirm the current source state of app/src/main/kotlin/com/music/echo/ui/screens/Screens.kt. Evidence: app/src/main/kotlin/com/music/echo/ui/screens/Screens.kt | SHA-256 E4DCF8C25F21E77987EC66F29FFDBC6888D2B15056F3DFAC046494D066F8E561 | 49 line(s)
- T002 / GIT_CHECKPOINT: Create a verified Git checkpoint before source changes. Evidence: Checkpoint ai-workspace/checkpoint/20260720-191155-before-execution; Commit b893ef0212829a03320b38a7a6dd9f67939c6531; Repository C:\Users\91939\Downloads\Echo-Music-main\Echo-Music-main
- T003 / CODE_REVIEW: Review the current source state against every approved behavior, API, privacy, and scope constraint. Evidence: Semantic code review: APPROVED; Review model: deterministic-main-screens-init-current-state-review; Review summary: The current Screens.kt source contains exactly one typed computed MainScreens getter, no eager snapshot, and preserves the approved Home, Search, ListenTogether, Library order.
- T004 / BUILD: Run approved Gradle task(s): assembleArm64FossDebug Evidence: Gradle tasks: assembleArm64FossDebug; Exit code: 0; Build log: C:\Users\91939\Documents\Evidence Collection on Agent\Agent\workspace_logs\builds\20260720-191156-assembleArm64FossDebug.log; Transient retry used: False; Artifact: app/build/outputs/apk/arm64Foss/debug/app-arm64-foss-debug.apk | SHA-256 29F6228C8805B4124C11FD87F83C2D6E37CD1BAFB525679D8AC4086561500F09 | expected=True | updated=False
- T005 / VERIFY: Verify all approved desktop success criteria in one evidence pass. Evidence: Source exists: app/src/main/kotlin/com/music/echo/ui/screens/Screens.kt: 1312 bytes; Source hash: app/src/main/kotlin/com/music/echo/ui/screens/Screens.kt: E4DCF8C25F21E77987EC66F29FFDBC6888D2B15056F3DFAC046494D066F8E561; Semantic post-implementation code review: The current Screens.kt source contains exactly one typed computed MainScreens getter, no eager snapshot, and preserves the approved Home, Search, ListenTogether, Library order.; Build log exists: C:\Users\91939\Documents\Evidence Collection on Agent\Agent\workspace_logs\builds\20260720-191156-assembleArm64FossDebug.log; Gradle build result: BUILD SUCCESSFUL; Artifact exists: C:\Users\91939\Downloads\Echo-Music-main\Echo-Music-main\app\build\outputs\apk\arm64Foss\debug\app-arm64-foss-debug.apk | 77486709 bytes; Artifact SHA-256: 29F6228C8805B4124C11FD87F83C2D6E37CD1BAFB525679D8AC4086561500F09; Artifact archive integrity: 1565 entries; APK structure: manifest=True, dex=True; Recorded generated artifacts allowed: app/build/outputs/apk/arm64Foss/debug/app-arm64-foss-debug.apk; Approved target files changed: No source change was required by the approved verification-only lifecycle.; No unintended repository files changed: Only approved source changes and recorded generated artifacts differ from the checkpoint.; Approved verification requirements recorded: 1 requirement(s): Desktop: review the one-property Screens.kt diff, run gradlew.bat assembleArm64FossDebug, verify the expected APK, SHA-256, archive integrity, manifest/dex, and repository scope.
- T006 / DEVICE_VERIFY: Run all approved device/runtime checks in one grouped phone block. Evidence: Revalidated device report: C:\Users\91939\Documents\Evidence Collection on Agent\Agent\workspace_logs\device\20260720-134241-254439-UTC-revalidated-device-report.json; Preserved Logcat: C:\Users\91939\Documents\Evidence Collection on Agent\Agent\workspace_logs\device\20260719-114316-212174-UTC-logcat.txt; Source device report: C:\Users\91939\Documents\Evidence Collection on Agent\Agent\workspace_logs\device\20260719-114316-212174-UTC-device-report.json; Current verified APK SHA-256: 29F6228C8805B4124C11FD87F83C2D6E37CD1BAFB525679D8AC4086561500F09; Preserved Logcat fatal scan: PASS (C:\Users\91939\Documents\Evidence Collection on Agent\Agent\workspace_logs\device\20260719-114316-212174-UTC-logcat.txt); Preserved package evidence: C:\Users\91939\Documents\Evidence Collection on Agent\Agent\workspace_logs\device\20260719-114316-212174-UTC-package.txt; Preserved window evidence: C:\Users\91939\Documents\Evidence Collection on Agent\Agent\workspace_logs\device\20260719-114316-212174-UTC-window.txt; Temporary phone settings restoration: VERIFIED; ADB and phone state were not touched during evidence reuse.
<!-- AI_WORKSPACE_MANAGED_END:CYCLE_20260720_134241_UTC_KNOWLEDGE_BASE -->
