# Evidence basis

## Frozen source release

- `AI_ENGINEERING_WORKSPACE_V7_LOCAL_ONLY_SCHEMA_GUARDED_BASELINE_CANDIDATE.zip`
- SHA-256: `B676AF3A7ABC2B906330D2272BF3D9B91428A79E313F7D1DC3D13C833538BCB7`

## Owner baseline acceptance evidence

The owner output evidence has SHA-256:

`3AB5F43CED1C9061BA5F3202D35DEABF9B7BD4BC202C20BB50E582DC2235F586`

It proves the frozen baseline completed 100/100 Windows offline tests, both real local-model schema probes, transactional installation, installed release verification, Echo Music read-only preflight, and `OWNER_ACCEPTANCE: PASS`.

## Gate 2 planning evidence

- Requirements traceability freeze SHA-256: `C0F00F67ABC3AEA7008ED0E32D994D46150E3F65F17059D5F1175FA0992FB559`
- Gate 2 gap register SHA-256: `52ED6C1DE1445CE6A8E30FC541A3F883B1844878AB6F4319597D6010EE4DB557`

## Work-package reports

- WP-1 report SHA-256: `F44B7126CDFA695DD0F5CEC57A845A158CB108A88837F083BE0B12A991CC7653`
- WP-2 report SHA-256: `93844AC2927B3CFBA3ED48A9BC284DAFDD1084420AFEE9E6FEABEB16886C5683`
- WP-3 report SHA-256: `BE82F1071F780C74126EA7E1108DFCC5A6C976705C8584637495E99D3F4B2B6E`
- WP-4 report SHA-256: `859D8D9AD487E473178E23B8613E3580035D1282A9180BF06441B89DA4AD1A0E`
- WP-5 report SHA-256: `C4DF0781B83EF317503664AAD6D9F7EA5F89193D9213BC5210915913AEA7151E`

The reports record defects found, bounded changes, focused fault matrices, cumulative test evidence, and remaining owner/real-device boundaries.

## Echo baseline evidence retained

- Git HEAD: `3ff05fc21552aec3d044fc2ef84c75a1588fb70d`
- Exact dirty diff/content capture SHA-256: `EF1AA39522275794748746598828B87203EA094DFB742AA6DF4AC8C8FC6E0FF1`
- Exact Git/status/four-file hash checkpoint SHA-256: `20219EBF04B9972FA4308704A1503AB44C71C0675F4E11C138C0E52F9DB796D2`

The construction campaign did not access or modify the live Echo Music checkout.

## Construction boundary

This environment did not execute the owner's Windows process tree, live Ollama models, live Echo checkout, Android SDK, ADB server, or phone. Those remain explicit owner-machine and real Echo gates.

## Gate 3 streaming evidence

The owner Windows run proved 208/208 offline tests before a non-streaming qwen3.5 request timed out at 400.063 seconds. The exact request was replayed with streaming and completed with HTTP 200 after 690.643 seconds, producing 1,894 NDJSON events and a terminal `done=true` schema-valid payload. The correction is therefore grounded in direct owner-runtime evidence rather than an inferred timeout increase.

## Gate 4 owner evidence

The owner console showed exact Git/status guards passing, `current_phase=UNDERSTAND`, no contract or approval path, and a false missing-evidence list derived from candidate relevance signals. This is sufficient to classify the defect at the selector/controller boundary; no Echo root-cause inference is involved.
## Gate 4 exact-key evidence

The preserved real task bundle proves the failed value `09f40cc4e`, the exact `EnumDialog.kt` candidate key `1bc71be09f40cc4e`, a 300-record verbose candidate index, and `prompt_eval_count: 2050`. This evidence supports the closed enum, compact shortlist, explicit selection context, and deterministic required-path correction.

## Gate 4 guarded-expansion evidence

The preserved `GATE4_317_FILE_EXPANSION_EVIDENCE.zip` bundle has SHA-256 `288C651CDBE3939C25DFF5821D33918B0F74ECDE12C6A97D69FA9343B93CE713`. It proves 24 valid model-selected keys expanded to 317 files through two symbol hops, exceeding the 80-file boundary while remaining below the byte boundary. A deterministic replay of the corrected guarded-root rule produces 63 files and 1,591,411 bytes from the same inventory and response.

## Gate 4 fact-response evidence

The preserved `GATE4_FACT_RESPONSE_PROTOCOL_EVIDENCE.zip` bundle has SHA-256 `255250F471E8FC7FCA85A7BB3AD08724DDBDC2025182B5299CAC906E1F965A48`. It proves the corrected 63-file evidence boundary was reached, then the first `CHANGELOG.md` facts request used no explicit `num_ctx`, evaluated 2,050 prompt tokens, and returned one prose string inside `facts`. The provider marked the response PASS because the array items were unconstrained; the evidence validator rejected it before any checkpoint or side effect.



## Gate 4 repeated first-byte timeout evidence

The preserved `GATE4_REPEATED_HEADERS_TIMEOUT_EVIDENCE.zip` bundle has SHA-256 `2C46BBF918DAE70EFE43CB01DE3F24B7A8E1AC893D28C0D4611C1428B3CA1441`. It proves two real UNDERSTAND attempts reached the first facts request with 63 selected files and explicit `num_ctx: 8192`, then waited 400.031 seconds for response headers with zero partial bytes. `ollama ps` records `qwen2.5-coder:14b` at 10 GB, 100% CPU, and context 8,192. The task created no contract, approval, completed phase, or side effect.

The earlier fact-response bundle proves a truncated 2,050-token version of the same request returned only after 386.550 seconds. Together, the two bundles distinguish complete-prompt first-byte latency from cold-model speculation and justify separate first-byte versus post-progress idle deadlines, smaller complete-source chunks, narrower guarded evidence, and a production-sized owner facts probe.


## Gate 4 real 11-file fact-timeout evidence

The preserved `GATE4_REAL_11_FILE_FACT_TIMEOUT_EVIDENCE.zip` bundle has SHA-256 `552DA09ECE9AE6E79747B45881BE8F83F56C6307F6E8128D6CEF43DB5164B5B5`. It proves the corrected evidence set was 11 files / 138,966 bytes and the selector completed successfully. The first `CHANGELOG.md` fact chunk contained 283 records in 4,094 source bytes, serialized to a 21,552-byte request, and timed out after 900.031 seconds with zero response bytes while qwen2.5 was loaded at 8,192 context and 100% CPU.

The exact replay distinguishes source-byte size from record-density overhead. Capping each facts chunk at 80 records produces four complete sequential requests of 7,624, 7,810, 7,941, and 5,373 bytes without truncating the selected source.

## Gate 4 Qwen 3.5 reasoning-only timeout evidence

`GATE4_QWEN35_STRUCTURED_THINKING_REAL_EVIDENCE_REPLAY.json` records the exact 1,040-byte implementation request, the 275,660-byte partial NDJSON stream, 1,843 thinking events, 8,271 reasoning characters, zero content characters, and no terminal event. It also compares the reasoning trace with the earlier successful Gate 3 replay of the same request. The replay proves the missing top-level thinking control and the reasoning-only stream; it does not claim owner-runtime success after correction.


## Gate 4 reversed fact-range evidence

The preserved `GATE4_REVERSED_FACT_RANGE_EVIDENCE.zip` bundle has SHA-256 `4BAFE19605C7113D8B66BFF593B3FADD97F989DDCCD90F40F30FDF7840ADC0F`. It proves the real task retained 30 checkpoints and 144 facts, then `MainActivity.kt` chunk 15 (records 1050–1119) returned a second fact with `start_record=1089` and `end_record=1070`. The 45,578-byte raw NDJSON response completed normally and passed the old JSON shape/bounds contract; the later evidence validator rejected the reversed interval before checkpoint creation. No Echo side effect, contract, approval, build, commit, APK, or device action occurred.
