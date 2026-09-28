# Gate 2 core-reliability certification

## Verdict

WP-1 through WP-5 remain **offline-certified as one cumulative construction tree**. The first owner-laptop run rejected the initial consolidated candidate before installation and produced the Gate 3 Windows correction recorded in `GATE3_OWNER_WINDOWS_FAILURE_CORRECTION.md`.

## Baseline

- Source release: `AI_ENGINEERING_WORKSPACE_V7_LOCAL_ONLY_SCHEMA_GUARDED_BASELINE_CANDIDATE.zip`
- Source SHA-256: `B676AF3A7ABC2B906330D2272BF3D9B91428A79E313F7D1DC3D13C833538BCB7`
- Baseline owner acceptance: 100/100 offline tests, both real local-model probes, transactional Windows installation, and Echo read-only preflight passed.

## Work packages

| Work package | Core boundary | Added fault cases | Construction verdict |
|---|---|---:|---|
| WP-1 | File and evidence boundaries | 19 | PASS |
| WP-2 | Provider and process failures | 13 | PASS |
| WP-3 | Git, integrity, rollback, interruption, resume | 13 | PASS |
| WP-4 | Build and APK verification | 21 | PASS |
| WP-5 | ADB and device verification | 38 | PASS |

The five work packages contain **204 unique core tests**. Consolidation then exposed a one-process acceptance-runner hang caused by interpreter-global/resource interaction across modules. The release now runs each test module in a fresh bounded subprocess and adds 3 regression tests. The first packaged suite contained **207 unique tests**. Gate 3 owner evidence exposed three Windows-only defects before installation. The corrected suite contains **208 unique tests** and passes in construction; Windows owner acceptance remains required.

## WP-1 — file and evidence boundaries

The controller now blocks unsafe decoding, binary disguise, unreadable source files, symlinks, junctions, case collisions, drift after inventory, unsafe archive members, duplicate/case-colliding evidence members, manifest tampering, and incomplete snapshot replacement. Huge single lines are segmented without truncation. Supported UTF-8/UTF-8-BOM/BOM-declared UTF-16 text is hashed exactly; binary evidence remains byte-exact.

## WP-2 — provider and process failures

The local Ollama transport now has separate connection, idle, and total wall deadlines; bounded request/response sizes; incremental response reads; `Content-Length` verification; loopback-only URLs; durable raw request/partial response/transport receipts; exact model identity; and one bounded same-model protocol repair. Process timeout evidence includes drained stdout/stderr and verified process-tree termination.

## WP-3 — Git, contract, rollback, interruption, and resume

The controller seals branch, HEAD, canonical index state, status, inputs, facts, decision, candidates, contract, approval, receipts, and evidence. A durable rollback journal restores exact target bytes, modes, branch/ref/index/staged state, and unrelated owner work after injected failures at owner writes, temporary-index operations, commit creation, ref updates, index alignment, and final-receipt boundaries. Interrupted phases resume without duplicate provider work or duplicate reachable commits.

## WP-4 — build and APK verification

Expected artifacts are fingerprinted and removed before Gradle. The current sealed build must recreate them. The verifier checks exact output path, `.apk` extension, ZIP structure, traversal/duplicate/symlink members, `AndroidManifest.xml`, exact package/version identity, wrapper/tool safety, artifact/source overlap, build timeouts, metadata-tool failures, and artifact replacement during verification. Every result creates a complete desktop verification receipt.

## WP-5 — ADB and device verification

The device gate preserves full discovery state, rejects absent/offline/unauthorized/wrong/ambiguous devices, revalidates serial/state, writes and reads back temporary settings, restores every setting and verifies restoration, requires exact install success, byte-matches installed `base.apk` to the desktop artifact, enforces exact package/version identity, validates launch and process health, detects managed/native crashes and ANRs, validates UI XML and PNG structure, preserves media/window/manual evidence, and detects device disconnect or APK mutation during verification.

## Consolidation hardening

A single-process `unittest discover` run could stall after many modules even though the same 204 tests passed in non-overlapping batches. Shipping that runner would make owner acceptance unreliable. The CLI self-test now isolates every test module in a fresh Python process, enforces a per-module timeout, terminates the module process tree on timeout, aggregates all module results, and prints one final total. Three regression tests prove global-state isolation, failure aggregation, and bounded timeout behavior.

## Invariant

```text
SUPPORTED INPUT / AVAILABLE DEPENDENCY
→ processed completely, deterministically, and with evidence

UNSUPPORTED / UNSAFE / MISSING / DRIFTED INPUT
→ explicit fail-closed verdict before unsafe continuation
```

## Gate 3 correction

The owner run exposed exact-LF fixture translation, redirected Python stdout encoding dependence, closed-port refusal/timeout variability, and missing normal-exit Windows descendant containment. The correction uses exact byte writes, UTF-8 buffer output, phase-aware provider transport typing, and kill-on-close Windows Job Objects.

## What remains unclaimed

- this consolidated tree on the owner's Windows laptop;
- real schema-constrained calls to both installed Ollama models for this release;
- transactional replacement installation of this release;
- real Windows junction and process behavior beyond the owner acceptance suite;
- actual Poco/Android 16 ADB, settings, installation, installed-APK hash, crash, UI, and grouped manual verification;
- real Echo baseline contract, Gradle build, APK, target-only commit, rollback/resume, and evidence archive.

## Next gate

Run `RUN_OWNER_ACCEPTANCE_AND_INSTALL.cmd` once from a fresh extraction. A failure rejects the candidate and preserves the installed Workspace. A pass authorizes only the guarded baseline contract run; it does not authorize Phase 8 directly.
