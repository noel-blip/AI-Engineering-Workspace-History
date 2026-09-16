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
- Guarded expansion is one hop and non-recursive: required.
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

