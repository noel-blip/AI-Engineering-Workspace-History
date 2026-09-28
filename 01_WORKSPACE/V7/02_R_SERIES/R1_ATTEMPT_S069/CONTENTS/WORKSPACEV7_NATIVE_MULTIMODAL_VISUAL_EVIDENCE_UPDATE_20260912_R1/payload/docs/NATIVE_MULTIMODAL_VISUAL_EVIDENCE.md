# Native Multimodal Visual Evidence

Status: candidate capability introduced by the 2026-09-09 small transactional update.

## Boundary

The Workspace already captured and integrity-checked Android screenshots. This update adds the missing semantic path that sends the **actual PNG bytes** to the configured local Qwen3.5 Ollama model and stores a strict structured observation.

The model observation is **semantic evidence, not deterministic ground truth**. It may describe visible text/elements and uncertainty, but it must not be treated as proof of audio state, hidden application state, database state, source correctness, or user intent.

Deterministic evidence remains separate and authoritative for facts it can prove: screenshot SHA-256 and dimensions, ADB identity/state, UIAutomator hierarchy, foreground-window evidence, MediaSession evidence, logs, source facts, and release hashes.

## Provider protocol

The existing Ollama `/api/chat` structured-output transport now accepts an optional list of raw image byte strings. When present, each image is base64-encoded only at the Ollama request boundary and attached to the user message using its `images` field. An `image-input-manifest.json` records the exact input byte count and SHA-256 for provenance.

The normal text-only provider path is unchanged and emits no `images` field.

## Visual observation schema

A visual observation contains exactly:

- `summary`
- `visible_text[]`
- `visible_elements[]`
- `uncertainties[]`
- `confidence` (0-100)

The persisted evidence envelope binds the observation to the screenshot SHA-256, dimensions, deterministic context, requested/actual model, and provider response SHA-256.

## Acceptance gates

`RUN_NATIVE_VISION_ACCEPTANCE.cmd` creates a new randomized six-digit challenge image in pure Python. The digits exist only in the PNG pixels; the textual prompt does not contain the answer. The configured visual model must return exactly that code from the attached image.

`RUN_NATIVE_VISION_DEVICE_PROBE.cmd` requires exactly one authorized Android device. It captures a real PNG screenshot, validates its PNG structure/CRC, records foreground-window and UIAutomator evidence, submits the exact PNG bytes to Qwen3.5, and persists the structured observation with the same screenshot SHA-256.

A failed model response, malformed schema, screenshot mutation, missing/ambiguous ADB device, invalid PNG, or deterministic evidence failure blocks the gate. No manual PASS is assumed.
