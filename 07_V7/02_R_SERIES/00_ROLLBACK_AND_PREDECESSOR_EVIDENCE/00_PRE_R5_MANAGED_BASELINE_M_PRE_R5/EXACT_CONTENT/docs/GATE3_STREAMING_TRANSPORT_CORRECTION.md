# Gate 3 local-model streaming transport correction

## Owner evidence

The corrected owner-Windows candidate passed the complete 208-test offline suite on Windows. The first real Ollama model check (`qwen2.5-coder:14b`) passed. The second check (`qwen3.5:9b-q4_K_M`, implementation role) stopped after 400.063 seconds with an idle timeout while waiting for non-streaming response headers. Installation and Echo Music access were not reached.

A targeted replay used the exact failed request with `stream=true` and a 1,200-second wall limit. It produced 1,894 NDJSON events, returned HTTP 200, began streaming after 22.098 seconds, and completed successfully after 690.643 seconds. The final event contained `done=true`; the concatenated `message.content` was the exact schema-valid implementation payload. Ollama reported the model at 100% CPU after completion.

## Proven root cause

The local model was healthy but slower than the 400-second no-progress threshold. With `stream=false`, Ollama sent no response headers while the model reasoned, so the Workspace falsely classified a healthy generation as provider-unavailable. This is a Workspace transport architecture defect, not an Echo Music defect, missing model, Ollama outage, schema failure, or model crash.

## Corrective scope

This release makes one bounded provider correction:

- all schema-constrained Ollama chat calls use `stream=true`;
- every received NDJSON event resets the existing transport inactivity timer;
- the 30-second connect timeout, 400-second inactivity timeout, and 1,200-second wall timeout remain unchanged;
- the complete raw NDJSON stream is preserved byte-for-byte;
- only `message.content` fragments are concatenated for schema validation;
- every event must identify the exact requested model;
- the final event must be `done=true`, and no later event may follow it;
- provider ID, requested model, purpose, event count, duration, hashes, and evidence paths are recorded;
- one regression test proves a valid streamed response may run longer than the inactivity timeout while continuing to make progress.

No model routing, contract semantics, Git closure, build/APK verification, device verification, installer behavior, or Echo Music source is changed.

## Certification boundary

Construction acceptance proves the streamed transport parser, byte preservation, exact model checking, inactivity/wall-time separation, retry evidence, and full offline suite. The real qwen3.5 replay proves this hardware and model can complete the exact failed request within the existing 1,200-second wall limit when streaming is enabled.

The final owner gate still requires one fresh extraction to pass:

- release verification;
- the complete Windows offline suite;
- both real local-model schema checks using the corrected streaming transport;
- transactional installation;
- installed Echo Music read-only preflight;
- `OWNER_ACCEPTANCE: PASS`.

Baseline reconciliation and Phase 8 remain blocked until that owner outcome is reviewed and Gate 3 is formally closed.
