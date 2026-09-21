# Echo Music Product Master Vision

**Status:** draft for post-baseline documentation-only commit. It must not be copied into the protected repository before Gate 5 closes.

Echo Music is a premium, offline-first Android player whose differentiator is trustworthy local playback and audio transparency rather than online-service imitation.

## Priority order

1. **Audio quality:** preserve source/channel information and device-supported processing; never silently downmix or invent quality labels.
2. **Stability:** no crash/ANR, reliable scan/playback/artwork/lyrics/navigation/restart.
3. **Performance:** fast startup, smooth large-library UI, bounded metadata/artwork work, low avoidable memory/IO.
4. **Polish:** deliberate Material/Compose interaction, artwork hierarchy, responsive layouts, accessibility, dark/AMOLED quality and coherent states.

## Product modes

- Collector Mode: local-first destination set and Library/Albums emphasis.
- Normal mode: anonymous online Home/search remains reachable without breaking local features.
- Both modes must preserve playback, artwork, lyrics and restart behavior.

## Audio vision

Verified foundations: FLAC playback, device-tested EAC3/EAC3-JOC multichannel path, PCM16 equalizer compatibility and no intentional downmix in the verified correction.

Planned capabilities are not implementation claims: accurate technical metadata, Hi-Res visibility, gapless, ReplayGain, crossfade, fade in/out, speed, statistics, equalizer/preamp evolution and honest device-capability reporting.

## Engineering doctrine

Every change follows UNDERSTAND → DECIDE → EXECUTE → BUILD & VERIFY → EVALUATE → LEARN. Closed artwork, Dolby and navigation root causes are not reopened without new contradictory evidence.
