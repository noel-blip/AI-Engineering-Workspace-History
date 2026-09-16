# Acceptance matrix

## Gate 2 construction-environment acceptance

The packaged `OFFLINE_ACCEPTANCE_REPORT.json` records the exact executed count, duration, platform, and result. The five Gate 2 work packages contain 204 unique core tests. Three additional release-harness tests certify isolated module execution, aggregate failure reporting, and bounded per-module timeout. The packaged suite therefore contains **207 unique tests**.

Coverage includes:

- release-manifest file-set, size, hash, and seal enforcement;
- strict supported-text decoding, binary rejection, exact hashing, symlink/junction/case-collision/drift boundaries, transactional evidence snapshots, and hardened evidence ZIP verification;
- direct local-only Ollama routing, model separation, schema-constrained output, exact identity, bounded payloads, independent connect/idle/wall deadlines, transport receipts, and bounded same-model protocol repair;
- exact Git branch/HEAD/status/canonical-index guards and complete task/input/fact/decision/candidate/contract/approval/evidence integrity chain;
- interruption and resume after each lifecycle phase, exact closure rollback at injected write/index/commit/ref/receipt boundaries, idempotent completed resume, and no duplicate reachable commit;
- owner-authorized ADOPT plus ordinary CREATE/MODIFY/DELETE target isolation;
- stale-artifact removal, current-build production proof, exact Gradle task handling, APK archive safety, package/version metadata, race detection, and complete desktop receipts;
- exact ADB inventory/serial/state selection, setting write/readback/restoration, installed-APK byte identity, package/version identity, launch/process health, crash/ANR/native override, UI XML/PNG/media/window/manual evidence, disconnect handling, and device receipts;
- Windows CMD ASCII/CRLF and PowerShell installer text compatibility;
- dynamic Phase 8 clean-tree gating.

## Required owner-laptop acceptance for this release

1. Fresh extraction release verification and complete Windows offline suite.
2. Real schema-constrained structured acceptance for both configured Ollama models.
3. Transactional replacement installation and installed-tree verification.
4. Installed Echo Music read-only preflight.
5. Confirm `OWNER_ACCEPTANCE: PASS`.

## Required real Echo certification after owner acceptance

1. Start the guarded baseline reconciliation and inspect the sealed contract before approval.
2. Execute the approved baseline task in the disposable repository.
3. Run the real Echo Gradle build and exact APK identity verification.
4. Perform grouped real-phone verification when the sealed contract requires it.
5. Verify target-only baseline commit, clean state, rollback/resume behavior, and evidence archive.
6. Only then begin the Phase 8 lifecycle.

No missing gate may be replaced by a screenshot-only or model-authored PASS.

## Gate 3 streaming-transport row

| Requirement | Offline proof | Owner-runtime proof required |
|---|---|---|
| Healthy generation may exceed 400 seconds while streamed progress continues | `test_stream_progress_longer_than_idle_timeout_completes` | Both configured Ollama model checks pass in `RUN_OWNER_ACCEPTANCE_AND_INSTALL.cmd` |
| Raw NDJSON, exact per-event model, content concatenation, terminal `done=true` | provider/evidence tests | Local-model acceptance evidence bundle |

## Gate 4 evidence-selection correction

- Exact observed `content:*` / `path:*` false-missing payload is rejected: required.
- Unsupported evidence roles block before model calls: required.
- Shipped baseline request contains only supported roles: required.
- Real baseline run reaches owner-approval gate without Echo mutation: owner gate.
## Gate 4 exact selection-key contract correction

- Exact candidate enum in the Ollama JSON schema: required.
- Independent runtime rejection of shortened, invented, duplicate, empty, and wrong-type keys: required.
- Bounded 24-record shortlist with owner-required paths pinned: required.
- Compact selector payload and explicit 8,192-token selection context: required.
- Exact observed `09f40cc4e` suffix regression: required.
- Real baseline run reaches sealed owner approval without Echo mutation: owner gate.

## Gate 4 guarded evidence-expansion correction

- Exact 317-file owner-runtime failure preserved: required.
- Guarded/ADOPT paths are the only graph roots for guarded tasks: required.
- Historical guarded one-hop replay remains preserved; the production correction now requires zero automatic symbol hops for guarded/ADOPT tasks.
- Twenty-four unrelated model seeds cannot expand their own graphs: required.
- General tasks retain two-hop expansion: required.
- Real-evidence replay remains within 80 files and 16 MiB: required.
- Real baseline run reaches sealed owner approval without Echo mutation: owner gate.

## Gate 4 fact-response protocol correction

- Facts array items are closed objects with exact required fields: required.
- Per-chunk record minimum/maximum are present in the Ollama schema: required.
- Exact observed prose-string facts item is rejected before evidence validation: required.
- Empty claims, extra fields, and out-of-range records fail closed: required.
- Facts calls use explicit 8,192-token context: required.
- Bounded same-model repair retry remains functional: required.
- Real baseline run reaches sealed owner approval without Echo mutation: owner gate.



## Gate 4 production fact-workload correction

- Header/first-byte wait and post-progress stream idle are independently timed and typed: required.
- Exact observed 400.031-second header timeout with zero response bytes is preserved: required.
- Production fact source chunks are at most 4 KiB and reconstruct the complete selected source without truncation: required.
- Guarded optional selection is closed to zero through two exact keys: required.
- Guarded/ADOPT tasks perform zero automatic symbol-neighbor hops; general tasks retain two hops: required.
- Android Activity and Gradle-wrapper paths satisfy UI and build roles without unrelated fillers: required.
- Owner local-model acceptance executes a production-sized call through the real facts route and exact fact schema before installation: required.
- Baseline launcher starts or resumes the fresh corrected task automatically: required.
- Real owner acceptance and real baseline run reaching sealed owner approval remain owner-runtime gates.

## Gate 4 Windows CRLF chunk-accounting test correction

- LF production-chunk fixture is written as exact bytes, not platform-translated text: required.
- Explicit CRLF fixture stays within 4 KiB per chunk: required.
- Aggregate CRLF chunk byte counts equal exact source bytes: required.
- Reconstructed CRLF records equal exact source bytes: required.
- Owner offline acceptance must pass before local-model probes or installation: owner gate.


## Gate 4 fact-record-density correction

- Production facts chunks must satisfy both `byte_count <= 4096` and `record_count <= 80`: required.
- Dense short-line evidence cannot exceed the owner-accepted 80-record production workload: required.
- All bytes and records reconstruct exactly across sequential chunks: required.
- The exact preserved 283-record first chunk replays as `[80, 80, 80, 43]`: required.
- Owner local-model acceptance and the real orchestrator must derive the record cap from the same constant: required.
- No timeout increase, evidence truncation, or limit relaxation is permitted: required.
- Real owner acceptance and baseline resume reaching sealed owner approval remain owner-runtime gates.

## Gate 4 structured-thinking disable correction

- Every strict Ollama `/api/chat` request carries top-level `think: false`: required.
- `think` must not be nested inside `options`: required.
- Selection, facts, decision, implementation, and review all use the same structured-thinking boundary: required.
- Local-model acceptance schema 5 reports `structured_thinking: disabled` and per-probe `think: false`: required.
- Exact 1,843-event reasoning-only timeout evidence is preserved: required.
- Timeouts, models, routes, evidence limits, and response limits remain unchanged: required.
- Real owner acceptance and baseline resume reaching sealed owner approval remain owner-runtime gates.


## Gate 4 fact semantic-repair correction

- Exact observed `1089-1070` reversed range is rejected inside provider-contract validation: required.
- One same-model repair retry receives the exact deterministic error: required.
- A corrected second response passes and preserves both raw attempts: required.
- A second invalid response fails closed and preserves both raw attempts: required.
- Whitespace-only claims and duplicate fact identities are rejected before checkpoint creation: required.
- Existing valid checkpoints remain reusable because task/chunk/checkpoint identities are unchanged: required.
- Real resumed baseline reaches sealed owner approval without Echo mutation: owner gate.

## Gate 4 decision-context and runtime-preservation additions

| Boundary | Required evidence |
|---|---|
| Production DECIDE context | `num_ctx=8192`, `num_predict=1024`, `think=false`, bounded 48-fact payload |
| Decision identity closure | Exact fact-ID and target-path enums; unknown identities rejected and repaired once |
| Missing-evidence semantics | BLOCKED requires concrete nonblank blockers; READY requires none |
| Nested decision shape | Checks/risks/goals are strings; device steps use the supported typed object shape |
| Cross-install resume | Runtime tree path/size/SHA-256 fingerprint identical before and after installation |
| Real task resume | Existing task enters DECIDE directly; no new UNDERSTAND provider calls |
| Operator workflow | One launcher gates acceptance → install → resume and remains open for final output |

## Gate 4 local-acceptance model-switch ordering correction

- Production decision and facts probes execute before switching from the analysis model to the implementation model: required.
- Acceptance cannot execute an analysis → implementation → analysis return-switch sequence: required.
- Production decision request size, schema, context, generation bound, and deadlines remain unchanged: required.
- Local-model progress is streamed and logged while the exact Python exit code is preserved: required.
- Installation remains blocked on any local-model failure: required.
- Existing 49 checkpoints and 207 facts remain in the prior installed runtime until a successful guarded installation: owner gate.


## Gate 4 local-acceptance Windows redirection correction

- `RUN_LOCAL_MODEL_ACCEPTANCE.cmd` must contain `2>&1 | Tee-Object`: required.
- The proven invalid fragment `2^>^&1` must be absent: required.
- Streaming output, complete log capture, and exact Python exit-code propagation remain required.
- No installation or baseline resume occurs before local-model acceptance passes: required.
- Existing 49 checkpoints and 207 facts remain preserved until successful guarded installation: owner gate.


## Gate 4 decision prompt-capacity correction

- The exact direct 20-minute timeout evidence and 7,143-token server progress are preserved: required.
- DECIDE model-visible facts are limited to 24 and projected only as `fact_id`, exact path, and validated claim: required.
- Full fact records, record ranges, hashes, manifest, and baseline guards remain durable controller evidence: required.
- The exact response schema remains top-level `format` input and deterministic controller validation; it is not duplicated in decision prompt text: required.
- Every owner-authorized path and the build wrapper retain direct fact coverage: required.
- The preserved real Gate 4 DECIDE request is at most 14 KiB: required.
- Oversized DECIDE requests fail before transport: required.
- Runtime fingerprint preservation and direct DECIDE resume remain unchanged: required.
- Real owner acceptance must prove the corrected request returns and the task reaches sealed owner approval without repeated Echo UNDERSTAND work: owner gate.

## Gate-4 controller-owned finish checklist

| Invariant | Positive proof | Negative/fault proof |
|---|---|---|
| Owner completion criteria are immutable controller input | A one-item model response is normalized to the exact ordered owner list and passes final validation with one transport call | Direct contract validation still rejects truncated criteria; model output remains preserved in raw evidence |
| Protocol repair cannot overflow by repeating schema-owned arrays | Retry prompt identifies field/count without embedding required values | Long controller-owned target strings do not appear in the retry system message |
| Current failed DECIDE work is preserved before redraw | Exact first protocol error and retry boundary record are archived with receipt | Approval, side effects, wrong phase, missing evidence, Git drift or target-byte drift block recovery |
| Owner view is truthful | Retry capacity stop says the first draft was preserved and the correction packet was not sent | It no longer claims that no planner package was received after a completed first response |

## Gate 4 legacy attempt-omission recovery additions

| Check | Required result |
|---|---|
| Exact current state signature with `attempt: 2` | PASS |
| Exact historical state signature with missing `attempt` | PASS |
| Wrong legacy request hash | BLOCK with no state change |
| Explicit wrong attempt | BLOCK with no state change |
| Canonical `state.failure` / `failure.json` mismatch | BLOCK |
| Approval, side effect, Git drift, or guarded-target drift | BLOCK |
| Legacy recovery receipt | records `exact-legacy-state-boundary-signature` and `legacy_attempt_field_missing: true` |
| Construction View recovery blocker | prints attempt-field presence and required immutable seal |
| Exact Windows owner acceptance for this release | PENDING |

## Gate 4 concrete independent-review checks

| Check | Required result |
|---|---|
| Exact 2026-08-03 speculative `UNSAFE_STATE_CHANGE` finding | REJECT as `speculative_review_finding` |
| One bounded correction after speculative finding | ALLOWED |
| Second speculative response | BLOCK with preserved evidence |
| Concrete unsafe-state finding without uncertainty language | VALID and BLOCKING |
| Exact speculative transaction recovery | PASS only with all task/Git/target/candidate/authorization guards |
| Wrong candidate hash or authorization record | BLOCK with no state change |
| Construction View on review block | prints exact code, path, and description |
| Exact Windows owner acceptance for this release | PENDING |

## Gate 4 ADOPT-context review-boundary checks

| Check | Required result |
|---|---|
| Candidate-authored review paths | only non-ADOPT targets |
| ADOPT context | hash-only; no unified diff |
| ADOPT path in reviewer finding | schema/protocol BLOCK |
| Review facts | only candidate-target rationale facts |
| Concrete candidate defect | valid and blocking |
| Speculative candidate defect | one bounded correction, then BLOCK if repeated |
| Exact current repeated-speculative recovery | PASS only under canonical task/failure/provider/candidate/Git/source guards |
| Wrong response, candidate, authorization, Git, approval or source hash | BLOCK without state change |
| Owner Windows acceptance for this release | PENDING |
