# Echo Music project contract

## Repository and build

```text
Repository: C:\Users\91939\Downloads\Echo-Music-main\Echo-Music-main
Build:      gradlew.bat assembleArm64FossDebug
APK:        app\build\outputs\apk\arm64Foss\debug\app-arm64-foss-debug.apk
Package:    iad1tya.echo.music.debug
Activity:   iad1tya.echo.music.MainActivityAlias
Version:    5.2.22 (516)
Device:     IRK7QGBEMB4D4XAE
```

## Closed milestones that Phase 8 must not revisit

- Collector Mode implementation.
- Embedded local artwork extraction/Coil registration.
- Dolby EAC3/EAC3-JOC multichannel PCM equalizer correction.
- Collector/Online Home navigation crash correction as represented by current source/device evidence.

The example Phase 8 request lists the exact closed implementation files as forbidden scope.

## Current unresolved Phase 8

Technical audio metadata for local media is incomplete across:

- MediaStore/scanner extraction;
- database/entity/schema and migration;
- mappings/playback metadata;
- player badge/media-info UI and strings;
- local-versus-online behavior;
- verification across supported local formats.

The Workspace must prove the current fields and integration surfaces from current source. This document does not prescribe a root cause or implementation.

## Runtime gate

The Phase 8 request requires device verification. The provider must derive explicit machine-observable steps from source/evidence. Missing exact test media, navigation, expected UI values, or runtime logs must produce a blocker rather than a guessed script.
