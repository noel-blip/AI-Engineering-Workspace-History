# Gate 4 structured-thinking disable correction

## Proven owner-runtime failure

The fact-record-density candidate passed 234/234 owner-Windows offline tests. Owner local-model acceptance then failed before installation on the `qwen3.5:9b-q4_K_M` implementation probe.

The preserved evidence proves:

- the exact request was only 1,040 bytes and returned HTTP 200;
- the request did not include Ollama's top-level `think` control;
- Ollama streamed 1,843 events and 275,660 response bytes;
- every streamed token was in `message.thinking`;
- the accumulated reasoning trace was 8,271 characters;
- no `message.content` token and no terminal `done=true` event arrived before the 1,200-second transport deadline;
- the partial reasoning text exactly matches the reasoning text from the earlier successful Gate 3 replay of the same request;
- in the earlier replay, final JSON content began only after the complete 1,843-event reasoning trace.

No transactional installation, Echo preflight, baseline run, repository mutation, build, APK action, or device action occurred.

## Exact defect

Every Workspace model call is a strict JSON-schema transaction, but the Ollama `/api/chat` request allowed thinking-capable models to use their default reasoning mode.

For the implementation model, the deterministic acceptance request therefore spent nearly the entire transport budget producing a long `message.thinking` trace before attempting the tiny contracted JSON object. Generation speed varied enough that one run completed and the next run reached the wall deadline without producing any content.

This is not a response-parser defect: the failed stream contained no content or terminal event to parse. It is not a request-size defect: the request was 1,040 bytes. It is not an Echo Music defect.

## Smallest safe correction

All strict structured Workspace calls now send:

```json
"think": false
```

as a top-level Ollama `/api/chat` request field.

The field is deliberately not placed inside `options`. No timeout, response-size, model, route, context, evidence, build, Git, installer, or device boundary is changed.

Owner acceptance receipts now expose:

```json
"schema": "workspace-v7-local-model-acceptance-5",
"structured_thinking": "disabled"
```

and each probe record includes `"think": false`.

## Verification boundary

Construction verification proves exact request formation, top-level placement, omission from `options`, unchanged structured schema validation, unchanged retry behavior, and all prior regressions.

Construction cannot prove the owner's local Ollama build and installed Qwen model honor `think: false`. Full owner acceptance remains mandatory before installation, followed by the real baseline reconciliation.
