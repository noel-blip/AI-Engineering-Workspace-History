# Echo Music Audio Engineering Vision

## Verified today

- Local FLAC playback reached PLAYING in preserved runtime evidence.
- The custom equalizer accepts PCM16 multichannel input after removal of the stereo-only gate.
- The correction does not intentionally downmix or reorder channels.
- EAC3/EAC3-JOC regression was exercised on the owner Poco device in the closed Phase-7 lifecycle.
- Embedded artwork extraction is separate from audio decode and does not decode the full audio stream as an image.

## Phase-8 transparency

Display only values extracted from real local metadata or explicit unknown/unavailable states: MIME/container, codec when actually reported, sample rate, bitrate, channel count, bit depth when reported, duration and file size. Never infer codec/quality from extension or filename. Never display zero/blank as a measurement. Never reuse a previous song's values.

## Planned—not implemented claims

- Hi-Res identification and honest device/output capability.
- Gapless playback.
- ReplayGain.
- Crossfade and fade in/out.
- Playback speed with quality safeguards.
- Audio statistics and signal-path visibility.
- Equalizer/preamp improvements.

Each requires its own evidence-backed contract, audio regression media, build proof and device verification.

## Forbidden shortcuts

No silent downmix, channel reordering, fake Atmos/Hi-Res badges, filename inference, online metadata substituted for local facts, or cosmetic quality labels unsupported by extracted data.
