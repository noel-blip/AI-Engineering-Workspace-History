# Echo Music project contract

## Repository and build

```text
Repository: C:/Users/91939/Downloads/Echo-Music-main/Echo-Music-main
Build:      gradlew.bat assembleArm64FossDebug
APK:        app/build/outputs/apk/arm64Foss/debug/app-arm64-foss-debug.apk
Package:    iad1tya.echo.music.debug
Activity:   iad1tya.echo.music.MainActivityAlias
Version:    5.2.22 (516)
Device:     IRK7QGBEMB4D4XAE
```

## Baseline reconciliation before Phase 8

The current checkout is guarded at Git HEAD `3ff05fc21552aec3d044fc2ef84c75a1588fb70d`, exact status SHA-256, and four exact source hashes in `examples/requests/echo-baseline-reconciliation.json`.

The task may:

- ADOPT the exact current `App.kt` artwork registration bytes;
- ADOPT the exact current `EmbeddedArtworkFetcher.kt` bytes;
- ADOPT the exact current `CustomEqualizerAudioProcessor.kt` multichannel correction bytes;
- MODIFY `MainActivity.kt` only to remove the temporary high-refresh diagnostic while preserving the current Collector/Online navigation correction;
- update an explicitly approved project Markdown file only when current evidence proves a stale baseline statement.

It must not begin Phase 8 technical metadata work. It requires exact build/APK verification, grouped device evidence, target-only closure, and a verified evidence archive.

## Closed milestones that Phase 8 must not revisit after baseline closure

- Collector Mode implementation.
- Embedded local artwork extraction and Coil registration.
- Dolby EAC3/EAC3-JOC multichannel PCM equalizer correction.
- Collector/Online Home navigation crash correction.

## Current unresolved Phase 8

Technical audio metadata for local media remains the next planned milestone across scanner extraction, persistence/migration, mappings, UI/strings, local-versus-online behavior, and supported-format verification. Current source evidence must determine the actual gap; this document does not prescribe a root cause.

## Runtime gate

Missing exact test media, navigation, expected UI values, or runtime evidence must block rather than generate guessed device steps.
