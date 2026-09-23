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
