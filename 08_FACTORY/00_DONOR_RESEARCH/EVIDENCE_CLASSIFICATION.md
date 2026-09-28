# Factory donor research — evidence classification

Status: **OUTCOMES RESOLVED / ARTIFACT IMPORT PENDING**

Step 9 reconstructs the pre-Round-1 Factory donor-research journey. This ledger separates exact artifacts, observed runtime evidence, and historical classification.

## Discovery

Verified locally:

- pre-R1 Factory packages: **13/13**
- extracted package trees: **13/13**
- pre-harvest benchmark trees: **3/3**
- V4.1-series return bundles: **8/8**
- Round 1: explicitly excluded

## Pre-harvest qualification

### TOOL_SMOKE_01
**FAILED_COMPATIBILITY_PROBE**

Pi + qwen2.5-coder did not establish reliable native tool invocation. The probe remained failing and motivated the move to qwen3.5 for real tool-use experiments.

### SUPERPOWERS_GATE_01
**FAILED_BEHAVIORAL_GATE**

The model read Superpowers material but did not prove the complete required workflow; task grounding drifted. Reading a skill file was not accepted as capability proof.

### REAL_BENCH_01 / A_NAKED
**RUNTIME_BENCHMARK_PASS**

A pristine 1/3-pass, 2/3-fail checkout benchmark was repaired by naked Pi + qwen3.5 with one production-line correction. Independent final suite: **3/3 PASS**. Protected test/business-rule files were unchanged.

### REAL_BENCH_01 / B_SYSTEMATIC_DEBUGGING
**RUNTIME_BENCHMARK_PASS**

The same pristine benchmark was repaired with the explicit Superpowers systematic-debugging skill. Independent final suite: **3/3 PASS**. Protected files were unchanged.

## Donor / hybrid sequence

### F001 — Donor Harvest V1
**EXACT_DONOR_HARVEST_EVIDENCE**

268 donor files were harvested from pinned Pi, Superpowers, ECC, Clawd-Code and Claude Code sources. This is donor-source evidence, not an accepted Factory release.

### F002 — Hybrid Runtime V2
**RUNTIME_MECHANISM_PASS_WITH_VERIFIER_DEFECT**

The real local Qwen/Pi repair loop passed its functional work, including the production repair and **4/4 tests**, but the surrounding verifier produced a Windows CRLF/LF evidence-integrity false failure.

### F003 — V2.1 Verifier Resume
**VERIFIER_HARDENING_EVIDENCE**

Corrective verifier/rollback/tamper-detection work following F002. It remains a corrective evidence package rather than a separately promoted Factory release.

### F004 — Hybrid Runtime V3
**RUNTIME_MULTI_AGENT_MECHANISM_PASS**

Isolated Investigator → Implementer → Reviewer roles operated through disk handoffs. The reviewer correctly rejected an unrelated modification despite green tests.

### F005 — V4 Agent Runtime Harvest/Bakeoff
**FAILED_BAKEOFF_WITH_POSITIVE_SUBRESULTS**

The Pi child chain itself reached PASS, but the parent runtime did not terminate correctly after terminal child success. Additional donor probes exposed scanner, invocation and RAM-lifecycle defects. V4 was not accepted.

## V4.1 closure chain — exact terminal outcomes

The eight uploaded return bundles were inspected directly. Their internal `RESULT.json`, `SUMMARY.txt`, certification records, regression records and evidence manifests establish the following sequence.

### F006 — V4.1 Targeted Closure
**INCOMPLETE / GOAL_ACHIEVED=false**

- Pi preserved child chain: runtime pass from sealed evidence.
- Claude corrected audit: source-mechanism pass.
- Clawd corrected audit: source-mechanism pass.
- Hermes official repository probe: **OFFLINE_PROBE_FAIL**.
- Cline structured-tool canary: **RUNTIME_FAIL**.
- Cline agents-squad child/handoff: skipped because the prerequisite canary failed.
- Protected Echo/Workspace state remained unchanged.

### F007 — V4.1.1 Two-Bug Closure
**BLOCKED_WORKSPACE_REGRESSION / GOAL_ACHIEVED=false**

- Package self-test: **58 tests PASS**.
- Installed Workspace regression: blocked because the expected Workspace test/runtime root was not resolved correctly (`main.py/tests missing`).

### F008 — V4.1.2 Workspace-Root Resume
**BLOCKED_WORKSPACE_REGRESSION / GOAL_ACHIEVED=false**

- Package self-test: **70 tests PASS**.
- Workspace root resolution: PASS.
- Installed Workspace suite executed **378 tests** but the regression gate still failed.

### F009 — V4.1.3 Workspace-Dependency Closure
**BLOCKED_V412_EVIDENCE / GOAL_ACHIEVED=false**

- Package self-test: **94 tests PASS**.
- Workspace root resolution: PASS.
- Preserved V4.1.2 failure certification failed because the evidence shape did not satisfy the expected one-failed-module contract.

### F010 — V4.1.4 CRLF/Evidence-Parser Resume
**INCOMPLETE / GOAL_ACHIEVED=false**

- Package self-test: **100 tests PASS**.
- V4.1.2 dependency-gap evidence: certified.
- Isolated dependency overlay: PASS.
- Installed Workspace complete regression: **439/439 PASS**.
- Cline result-shape source contract: PASS.
- Cline agents-squad child/handoff: **RUNTIME_FAIL**.
- Hermes official delegation-schema probe: **OFFLINE_PROBE_FAIL**.
- Protected Echo/Workspace state remained unchanged.

### F011 — V4.1.5 Hermes Windows / Cline Built-In Spawn Closure
**INCOMPLETE / GOAL_ACHIEVED=false**

This was previously over-promoted in the reconstruction. The return evidence proves it was not the final donor closure.

- Package self-test: **116 tests PASS**.
- Installed Workspace complete regression: **439/439 PASS**.
- Cline built-in `createSpawnAgentTool`: **RUNTIME_PASS_BUILTIN_SPAWN**.
- Earlier agents-squad background result remained only partial and was not promoted.
- Hermes official offline delegation probe: **OFFLINE_PROBE_FAIL**.
- Protected Echo/Workspace state remained unchanged.

### F012 — V4.1.6 Hermes Adapter Syntax Closure
**INCOMPLETE / GOAL_ACHIEVED=false**

This package was actually executed.

- Package self-test: **133 tests PASS**.
- Installed Workspace complete regression: **439/439 PASS**.
- Cline built-in spawn: preserved runtime-pass evidence.
- Hermes generated Windows adapter: **PY_COMPILE_PASS**.
- Hermes Windows asyncio preflight: PASS.
- Hermes official offline delegation-schema probe: **OFFLINE_PROBE_FAIL**.
- Certified remaining blocker: tokenizer cache/network dependency.
- Protected Echo/Workspace state remained unchanged.

### F013 — V4.1.7 Hermes Offline Tokenizer-Cache Closure
**COMPLETE / GOAL_ACHIEVED=true**

This is the evidence-proven final donor-closure state before Round 1.

- Package self-test: **163 tests PASS**.
- Installed Workspace complete regression: **439/439 PASS**.
- V4.1.6 remaining blocker: certified.
- Cline built-in spawn: preserved runtime-pass evidence.
- Hermes tokenizer offline cache: **TOKENIZER_OFFLINE_CACHE_PASS**.
- Hermes generated adapter: **PY_COMPILE_PASS**.
- Hermes Windows asyncio preflight: PASS.
- Hermes official offline delegation-schema probe: **OFFLINE_PROBE_PASS_WINDOWS_ADAPTER**.
- Protected Echo/Workspace state remained unchanged.
- Important limitation: Hermes proof remained an **offline schema/tool-assembly probe**; this run did not claim live Hermes child inference.

## Corrected donor-closure boundary

The evidence-proven sequence is:

`pre-harvest probes → F001 → F002 → F003 → F004 → F005 failed → F006 incomplete → F007 blocked → F008 blocked → F009 blocked → F010 incomplete → F011 incomplete → F012 incomplete → F013 COMPLETE`

Therefore:

**F013 / V4.1.7 is the final completed donor-research closure immediately before Round 1.**

## Remaining Step-9 work

The semantic classification is now resolved.

Still required before Step 9 can close:

1. import the exact pre-harvest evidence trees and F001–F013 donor/package evidence into the organized history without changing their internal structure;
2. preserve failed/incomplete/complete distinctions in placement;
3. verify imported hashes against the Step-9 discovery fingerprints;
4. rerun a donor-boundary completeness audit;
5. stop before Round 1.
