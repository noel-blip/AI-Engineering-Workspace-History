# Verified Baseline — Pending Gate-5 Closure

This document intentionally does not claim a clean baseline yet.

## Required pre-execution identity

- Repository: `C:\Users\91939\Downloads\Echo-Music-main\Echo-Music-main`
- Branch: `master`
- HEAD: `3ff05fc21552aec3d044fc2ef84c75a1588fb70d`
- Status SHA-256: `1f652a48b3c2bb31887c5d3af1d26a13e381df8e441ee66115f621aff334e4b9`
- Index SHA-256: `66d044dbb0b4dc8db59fad6709bff55c6cd8df836e21c7c90f2a3c1d1db4ed3c`
- Build: `gradlew.bat assembleArm64FossDebug`
- APK: `app/build/outputs/apk/arm64Foss/debug/app-arm64-foss-debug.apk`
- Package/version: `iad1tya.echo.music.debug` / `5.2.22 (516)`
- Device: `IRK7QGBEMB4D4XAE`

## Guarded current bytes
- `app/src/main/kotlin/com/music/echo/App.kt` — `7f2e71abc1ca67beceda6510d7330aca268fd424c130e0044784797c89ee3b6f`
- `app/src/main/kotlin/com/music/echo/MainActivity.kt` — `caf88f43a9f3f3af407c8239094d803d21ce2853b7afd13cda92e169b21c8542`
- `app/src/main/kotlin/com/music/echo/eq/audio/CustomEqualizerAudioProcessor.kt` — `929dda0385a2f2786d655efc08439dce24ee906a2f0a0107f98e2cd461134bc6`
- `app/src/main/kotlin/com/music/echo/utils/EmbeddedArtworkFetcher.kt` — `60ed1871aa89c84f4bfbdea8b72bb3d775b8b85b0ea455863ed1f870a5d3fbec`

## Closure requirements

The post-Gate-5 update must record the new target-only commit, fresh APK size/hash/metadata, grouped device report, evidence-bundle receipt, clean target status and rollback point. Until then this file remains PENDING.
