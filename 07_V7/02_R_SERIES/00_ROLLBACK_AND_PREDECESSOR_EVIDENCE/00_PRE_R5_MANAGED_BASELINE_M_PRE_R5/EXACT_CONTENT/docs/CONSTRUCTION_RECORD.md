# Construction record

## Scope

This release consolidates the complete Gate 2 reliability campaign on top of the owner-accepted local-only schema-guarded baseline. It is one candidate, not a chain of owner-installed WP patches.

## Baseline evidence

The baseline release passed on the owner Windows laptop with:

- 100/100 offline tests;
- real structured-protocol probes for `qwen2.5-coder:14b` and `qwen3.5:9b-q4_K_M`;
- transactional installation;
- installed Echo Music read-only preflight;
- `OWNER_ACCEPTANCE: PASS`.

The installed baseline and Echo Music were frozen while WP-1 through WP-5 were implemented in an isolated construction tree.

## Work-package sequence

- WP-1: file and evidence boundaries.
- WP-2: provider and subprocess failures.
- WP-3: Git integrity, contract tampering, exact rollback, interruption, and resume.
- WP-4: build and APK production/identity verification.
- WP-5: ADB discovery, phone state, exact installed APK, runtime health, evidence, and restoration.

Each work package first documented the baseline defect, added deterministic regression/fault tests, and then modified the smallest relevant controller modules. No work-package candidate was installed on the owner machine.

## Cumulative result

- Python compilation: PASS.
- 204/204 core reliability tests: PASS.
- 3/3 isolated acceptance-runner regression tests: PASS.
- Corrected packaged suite: 208/208 PASS in construction.
- Failures: 0.
- Errors: 0.
- Existing regressions: 0.
- Installed owner Workspace modified during construction: No.
- Echo Music modified during construction: No.

## Consolidation defect found before packaging

The original one-process `unittest discover` command could stall during a complete cumulative run even though the same 204 tests passed in non-overlapping batches. This made the owner acceptance command itself insufficiently reliable. The release runner was changed to execute each test module in a fresh bounded subprocess, aggregate counts and failures, terminate a timed-out module tree, and emit one final result. Three direct regression tests cover the runner.

## Gate 3 owner failure and correction

The first owner-Windows run rejected the release during offline self-test before Ollama validation or installation. The failure set was consolidated into one correction:

- exact-LF rollback fixtures no longer pass through Windows newline translation;
- literal argv verification no longer depends on the child console code page;
- connect timeouts and idle timeouts are typed by transport phase;
- Windows isolated test modules use kill-on-close Job Object containment.

The detailed evidence and proof boundary are in `GATE3_OWNER_WINDOWS_FAILURE_CORRECTION.md`.

## Release boundary

This package claims construction-environment certification only. Windows owner acceptance, real Ollama probes, transactional replacement installation, installed Echo preflight, and the real Echo lifecycle remain explicit gates.

## Gate 3 streaming correction construction

The correction was bounded to `workspace/providers.py`, provider tests, release evidence/status, and directly affected documentation. It does not change Echo Music, model routing, contracts, build/APK verification, device verification, Git closure, or installer semantics. Final compile/test hashes are recorded in `OFFLINE_ACCEPTANCE_REPORT.json`, `WORKSPACE_STATUS.json`, and `RELEASE_MANIFEST.json`.

## Gate 4 selection-boundary correction

The first real baseline reconciliation exposed a false `MISSING_EVIDENCE` verdict composed of candidate score reasons. The correction removes model authority over missing-evidence verdicts, validates the closed role taxonomy before provider calls, corrects the shipped baseline request, and adds exact regression coverage. Echo Music was not accessed during construction.
## Gate 4 exact-key and prompt-boundary correction

The second real Gate 4 run exposed a shortened evidence key after a 526,897-byte selector request was evaluated in only about 2,050 prompt tokens. The correction closes selected keys over the exact candidate enum, bounds and compacts the shortlist, pins controller-required paths, and adds the exact observed suffix regression. Construction compilation passed and 218/218 unique tests passed in seven non-overlapping groups (39.769s aggregate). Echo Music was not accessed during construction.

## Gate 4 guarded evidence-expansion correction

The third real Gate 4 attempt proved that exact-key selection succeeded but deterministic two-hop expansion from all 24 selected files pulled 317 files into the evidence set. The correction uses the four explicit owner-guarded/ADOPT paths as one-hop graph roots for guarded tasks while preserving general-task behavior. Three new regressions raise the complete suite to 221 tests. The preserved real inventory replay falls from 317 files to 63 without changing limits or truncating files. Echo Music was not accessed or modified during construction.

## Gate 4 fact-response protocol correction

The fourth real Gate 4 attempt proved that guarded evidence selection now succeeds at 63 files, but the first facts response was accepted as an array of prose strings because `FACT_CONTRACT` constrained only the root array. The same request used the default ~2K context. The correction closes each fact item over exact fields and per-chunk ranges, applies the same nested checks locally, and requests 8,192 context tokens for facts. Four new regressions raise the complete suite to 225 tests. Echo Music was not accessed or modified during construction.

Construction acceptance for the fact-response correction: compileall PASS and 225/225 discovered tests PASS across three isolated non-overlapping batches. No Echo Music repository or device access occurred.


## Gate 4 production fact-workload correction

The fifth real Gate 4 attempt proved that the closed fact schema and 8,192-token context were active, but the exact 38,126-byte `CHANGELOG.md` request produced no response headers or body bytes before the 400.031-second deadline. The owner evidence also shows the 10 GB qwen2.5 model loaded at 100% CPU and context 8,192. A prior 2,050-token truncated request had required 386.550 seconds to return, proving that the generic 400-second stream-idle deadline and tiny acceptance probes did not represent production first-byte latency.

The consolidated correction separates a 900-second first-byte deadline from the unchanged 400-second post-progress idle deadline and 1,200-second wall deadline; bounds complete-source fact chunks to 4 KiB; caps guarded optional selection at two keys; disables automatic symbol expansion for guarded tasks; classifies Android activities and the Gradle wrapper into the correct UI/build roles; adds a production-sized facts-route owner probe; assigns a fresh baseline task ID; and makes the launcher automatically start or resume durable state.

The preserved owner inventory replay reduces the prior 63-file manifest to 11 controller-required files / 138,966 bytes when the prior model's first two selections are capped, and reduces the first serialized facts request from 38,126 bytes to 21,542 bytes while preserving all source records across sequential chunks. Echo Music was not accessed or modified during construction.

## Gate 4 Windows CRLF chunk-accounting test correction

Owner Windows acceptance exposed a test-fixture defect before installation: `Path.write_text` translated 416 LF endings to CRLF, adding exactly 416 bytes. The production collector correctly counted the actual 25,792-byte file, while the test incorrectly expected the 25,376-byte pre-write string. The fixture now writes deterministic LF bytes, and a separate explicit CRLF regression proves bounded chunking, exact byte accounting, and exact reconstruction. Production code was not changed. Construction compilation and 232 isolated tests pass; owner Windows acceptance remains pending.


## Gate 4 fact-record-density correction

The next real Gate 4 run passed full owner acceptance and reached the corrected 11-file evidence set, but the first 4,094-byte `CHANGELOG.md` source chunk contained 283 short records. Numbered JSON wrappers expanded the request to 21,552 bytes, and the loaded 8,192-context qwen2.5 model produced no headers in 900.031 seconds. The defect was a missing record-count bound, not another evidence-file expansion or timeout-classification issue.

The correction adds an 80-record facts-chunk cap alongside the unchanged 4 KiB source-byte cap, ties owner production acceptance to the same constant, and preserves exact sequential source coverage. The exact first chunk replays into four requests of 7,624–7,941 bytes for the first three chunks and 5,373 bytes for the final chunk. Echo Music was not accessed or modified during construction.

## Gate 4 structured-thinking disable correction

The owner fact-record-density candidate passed 234/234 offline tests but stopped before installation when the Qwen 3.5 implementation probe returned HTTP 200 and streamed only reasoning tokens. The preserved partial envelope contains 1,843 thinking events, 8,271 reasoning characters, zero content characters, and no terminal event. Its reasoning text is identical to the earlier successful Gate 3 replay of the same 1,040-byte request, proving that default reasoning latency—not schema size, Echo evidence, or parsing—made the probe nondeterministic.

The smallest production change adds top-level `think: false` to every strict structured Ollama request. Regression coverage verifies exact placement, omission from `options`, implementation-route behavior, fact-route behavior, and owner acceptance receipt visibility. No timeout, model, route, evidence, build, Git, installer, or device boundary was widened.


## Gate 4 fact semantic-repair correction

The real owner task completed 30 checkpoints and 144 facts before `MainActivity.kt` chunk 15 returned a schema-valid reversed interval (`1089-1070`). The individual record bounds were correct, but the cross-field order rule lived outside the provider's single protocol-repair loop. The correction moves all remaining deterministic fact semantics—ascending range, non-blank claim, and unique fact identity—into provider-contract validation and includes the exact validation error in the existing one-time retry prompt. No invalid range is automatically swapped. Existing task, chunk, and checkpoint identities remain unchanged.

## Gate 4 decision-context and durable-runtime correction — 2026-08-02

Real evidence: UNDERSTAND completed 49/49 chunks and 207 facts. The DECIDE provider request was 79,228 bytes, but Ollama reported `prompt_eval_count=2050`; the returned object used empty blockers, an invented fact ID, and untyped checks. The installed runtime was also proven to be replaced across correction installs.

Correction scope: explicit DECIDE context/output bounds, deterministic 48-fact decision projection, exact closed DECIDE schema and semantic validation, production-sized decision owner-acceptance probe, runtime fingerprint preservation across transactional installation, and one-session acceptance/install/resume launcher.

Construction verification: 247 tests passed in the construction environment. Echo Music was not mutated.

## Gate 4 local-acceptance model-switch ordering correction — 2026-08-02

The decision-context candidate passed 247 offline tests but owner local-model acceptance timed out before response headers on the 20,583-byte production decision probe. Installation and baseline resume did not start. Code inspection proved an avoidable qwen2.5 → qwen3.5 → qwen2.5 acceptance sequence immediately before the largest qwen2.5 probe; the exact OS-level cause of the timeout was not assumed.

The correction groups all qwen2.5 basic/production decision/facts probes before loading qwen3.5, keeps all production limits and real runtime routes unchanged, and streams local-acceptance progress while preserving the command exit code and log. Construction compileall passed and 249/249 isolated tests passed. Echo Music was not accessed or modified during construction.


## Gate 4 local-acceptance Windows redirection correction — 2026-08-02

The model-switch-order candidate passed 249 offline tests but PowerShell rejected the literal caret-escaped fragment `2^>^&1` before any local-model process started. Installation and baseline resume did not start. The correction changes only the already quoted PowerShell redirection to `2>&1` and adds an exact regression test rejecting the proven bad fragment. No provider, model, timeout, runtime, Echo Music, Git, build, or device behavior changed. Construction compileall and 250/250 isolated tests are required.


## Gate 4 decision prompt-capacity correction

The direct owner diagnostic replayed the exact 20,583-byte production DECIDE request outside Workspace. Ollama loaded `qwen2.5-coder:14b` successfully and passed a basic structured request, then evaluated a 7,143-token production prompt on CPU for 1,200 seconds. The server reached sampler initialization only as the client deadline expired. This proves a prompt-evaluation capacity boundary rather than a Workspace transport, model-switch, service-availability, or schema-capability defect.

The correction keeps all 49 checkpoints and 207 durable facts, selects at most 24 decision facts with direct coverage for every owner-authorized path and the build wrapper, projects each model-visible fact to `fact_id` / exact path / claim, keeps controller-only hashes and record metadata outside the prompt, avoids duplicating the exact `format` schema in decision prompt text, and fails before transport if a DECIDE request exceeds 14 KiB. The preserved real workload serializes to 12,446 bytes.

Construction compilation passed. All 251 tests passed across the complete 15-module suite when each module was executed in a fresh interpreter process. No Echo Music repository, device, installed Workspace, or owner runtime path was accessed during construction.


## Gate 4 implementation-context exhaustion correction — 2026-08-02

The real path-protocol candidate passed 266/266 owner Windows tests, local-model acceptance, transactional installation, runtime preservation, and Echo preflight, then resumed the preserved task directly at DECIDE. The first implementation target returned valid JSON prefixes twice, but Ollama reported `done_reason=length`; prompt and output counts were 8067+125 and 8127+65, exactly exhausting the configured 8192-token context.

The correction deterministically materializes owner-authorized ADOPT targets, projects existing MODIFY targets into bounded numbered excerpts, accepts line edits only, seals exact region hashes from owner bytes, caps implementation requests at 24 KiB, avoids prompt-schema duplication, and treats terminal length exhaustion as non-retryable. The preserved MainActivity projection is 8,938 bytes and includes the exact diagnostic line 462. Echo Music was not modified during construction.

## 2026-08-02 — Post-rejection DECIDE recovery + Live Workbench

- Python compileall: PASS.
- Offline construction inventory: 298/298 PASS across 19 isolated modules.
- Focused new coverage:
  - exact prior-rejection recovery of the real stale-decision failure shape;
  - complete DECIDE artifact quarantine and fresh provider regeneration;
  - owner Git/target-byte/rejection-receipt guards;
  - Live Workbench disabled-by-default behavior;
  - truthful console and JSONL events;
  - launcher activation and provider stream instrumentation.
- Echo Music source: not modified.
- Owner Windows acceptance and both real Ollama probes remain required before installation.

## Gate 4 decision-packet compaction and construction-site view

The real owner run of the post-rejection recovery candidate passed 298/298 Windows tests, both real local-model probes, transactional installation, runtime preservation, and Echo read-only preflight. It quarantined the stale rejected DECIDE transaction and preserved UNDERSTAND attempt 1, 49 checkpoints, and 207 facts. Fresh DECIDE then blocked before transport because the exact owner success criteria were serialized in both the user payload and the closed response schema: 14,851 bytes against a 14,336-byte boundary, SHA-256 `6f770b96fd2801d795dcb770ab9f875b30f9ab1ce5f0b1d5d01e386b41759cf6`.

The correction removes only the duplicate user-payload strings. The exact criteria remain once in the schema, independently validated after response. Exact replay produces 12,981 bytes, SHA-256 `0cba423ce958ba074038d56fdf78403ffc1623b89eb57aef27f8738bea2c9287`, leaving 1,355 bytes without widening the boundary.

The owner launcher is also replaced by one construction-site session that filters raw technical output into concrete project actions while preserving complete logs. Echo Music was not accessed or modified during construction.


## 2026-08-02 — Construction view exposed an incomplete three-piece contract

- The owner-facing construction view worked: it made safety drills, local-worker activity, staging, read-only inspection, planning, candidate assembly, review and sealing understandable without raw code.
- The same view exposed a critical truth before approval: the planner accepted only three ADOPT pieces and omitted `MainActivity.kt`, so the requested diagnostic removal was absent.
- The independent reviewer checked the candidate against the incomplete plan and therefore could not detect the owner-scope omission.
- No approval existed, no side effect completed and Echo Music remained untouched.
- Correction: deterministic four-target derivation, required-item schema validation, exact complete owner-criterion validation, one required fact per target, safe active-contract discovery/quarantine, real 49-checkpoint display, throttled work messages and corrected preapproval stage presentation.
- Corrected DECIDE packet: 13,295 bytes / SHA-256 `d8bbf21a3b1a10a81af9d30e405230ea774c36b742cf0e5141c3a79381db1b48`; 1,041-byte margin; boundary unchanged.

## Gate-4 controller-owned goal-criteria correction — 2026-08-02

- Source package: `G4_FOUR_PIECE_FIX`
- Owner evidence: first DECIDE response completed; 1/11 owner criteria returned; old retry 15,550 bytes; boundary 14,336; excess 1,214; retry SHA-256 `3ff87d1bb2d687f5a8100db96a10dad4f1d153088ddde1fed0065b68c345737b`.
- Echo Music mutation: none.
- Construction compileall: PASS.
- Construction tests: 314/314 PASS across all 22 modules.
- New protection: controller-owned exact criteria, normalization receipt, bounded repair hints, exact failed-DECIDE archival, truthful retry worksite language, 30-second generic heartbeat.
- Owner Windows acceptance and real local-model rerun: required before installation/resume authority.

## Gate 4 — Legacy retry attempt omission recovery

- Observed: Stage 5 still blocked after the prior signature fallback.
- Preserved: same task, UNDERSTAND evidence, Git state, guarded Echo bytes; no later stage.
- Proven cause: exact historical provider writer did not persist the `attempt` key in boundary details.
- Smallest change: allow an absent attempt only for the exact immutable legacy retry seal; explicit wrong attempts and every different identity remain blocked.
- Added evidence: real replay JSON, focused acceptance tests, durable receipt field `legacy_attempt_field_missing`.
- Owner Windows acceptance: pending for this exact release.

## Gate 4 — False ADOPT-authorization review correction candidate

Input evidence: `G4_REVIEW_BLOCK_EVIDENCE_20260803-210215.zip`, SHA-256 `db8f9c32adaa634164de90988b6977802263d0b2f12bb71120bfddab25e5f868`. All 553 listed evidence files matched `SHA256SUMS.txt`.

Implemented layers:

- exact false-review recovery under all existing task/approval/side-effect/Git/four-target guards;
- closed independent-review response schema and deterministic semantic validation;
- explicit controller authorization matrix for ADOPT and MODIFY targets;
- one bounded semantic retry restricted to the exact owner-ADOPT authorization contradiction;
- controller-owned desktop build proof that removes stale artifacts and requires a fresh APK;
- actual final grouped device verification plan included in the review payload;
- plain-language Construction View translation for exact false-review archival.

Construction verification: 332/332 tests passed across 23 isolated modules; compileall passed. Exact Windows acceptance and real Ollama acceptance remain required for this release.

## 2026-08-03 concrete independent-review correction

Implemented layers:

- deterministic rejection of hypothetical blocking descriptions using the exact uncertainty markers proven by the owner session;
- typed `speculative_review_finding` protocol evidence;
- one bounded semantic retry for either authorization contradiction or speculative finding;
- preservation of concrete compile, integration, state, behavior, fact, placeholder, and verification findings as blockers;
- exact current speculative-review transaction recovery under all existing task, phase, approval, side-effect, Git, target-byte, candidate, review-request authorization, durable-failure, and review-response guards;
- exact reviewer finding display in the Construction-Site View.

Construction verification: 337/337 tests passed across 23 isolated modules; compileall passed. Exact Windows acceptance and real Ollama acceptance remain required for this release.

## AI-ENGINEERING-WORKSPACE-V7-GATE4-ADOPT-CONTEXT-REVIEW-BOUNDARY-AND-REPEATED-PROTOCOL-RECOVERY-CANDIDATE-20260804

- Evidence reviewed: `Pasted text(92).txt` SHA-256 `b0bd198e71273c115224919c96314b3fef649ca6793b77882b4a7497c5ca67f9` and `construction-site-20260803-231700.log` SHA-256 `c71446c1ba69a5cccce372d3b9c64f8c5e7482973332c74db0e4f96bddf19fc2`.
- Proven layer: Workspace independent-review surface construction and retry protocol.
- Source changes: `workspace/protocol.py`, `workspace/orchestrator.py`, `workspace/live_progress.py`, `workspace/construction_site.py`.
- Tests extended: candidate-only finding-path closure, ADOPT hash-only context, no ADOPT diff leakage, semantic-fact restriction, concrete candidate blocker preservation, exact repeated speculative transaction recovery, tamper rejection, and truthful worksite events.
- Construction verification: 342/342 tests represented across 23 modules; process/timing-sensitive tests class-isolated where required; compileall PASS.
- Owner Windows acceptance and real Ollama probes: PENDING for this exact release.
- Echo Music accessed during construction: NO.
