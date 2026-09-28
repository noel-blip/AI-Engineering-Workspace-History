# Factory donor research — evidence classification

Status: **STEP 9 IN PROGRESS**

This ledger separates three different things:

1. exact artifacts that still exist,
2. observed runtime/benchmark results,
3. historical classification.

A later filename is not automatically an accepted milestone.

## Artifact discovery

The Step-9 discovery run passed:

- pre-R1 Factory packages: **13/13 found**
- pre-harvest benchmark trees: **3/3 found**
- related donor/result candidates: **52**
- Round 1: explicitly excluded

The package ZIPs and extracted trees remain outside the organized-history content until their historical role is proven.

## Pre-harvest qualification

### TOOL_SMOKE_01

**Classification: FAILED_COMPATIBILITY_PROBE**

Observed:

- intentional arithmetic baseline failed;
- Pi + qwen2.5-coder emitted tool-call JSON as ordinary text instead of invoking the tool;
- production code remained unchanged;
- independent final test remained failing;
- direct Ollama comparison showed qwen2.5-coder did not produce native tool_calls while qwen3.5 did produce a native read_file call.

Historical meaning:

This was not a Factory capability pass. It exposed a model/protocol compatibility problem and motivated the move toward qwen3.5 for real tool-use experiments.

### SUPERPOWERS_GATE_01

**Classification: FAILED_BEHAVIORAL_GATE**

Observed:

- target production/test files remained unchanged;
- qwen3.5 read the Superpowers skill material;
- the run then lost task grounding and drifted into a different job;
- therefore the approval/skill workflow was not proven.

Historical meaning:

Reading a skill file was not sufficient evidence that the model could obey the complete workflow.

### REAL_BENCH_01 — A_NAKED

**Classification: RUNTIME_BENCHMARK_PASS**

Observed:

- pristine baseline: 1/3 tests passed and 2/3 failed;
- naked Pi + qwen3.5 investigated repository/rules/tests;
- one production line changed from tax-on-subtotal to tax-on-taxable amount;
- independent final suite: **3/3 PASS**;
- protected test and business-rule files remained unchanged;
- stderr was empty.

This proved a real local inspect → diagnose → edit → test loop without an injected debugging skill.

### REAL_BENCH_01 — B_SYSTEMATIC_DEBUGGING

**Classification: RUNTIME_BENCHMARK_PASS**

Observed:

- same pristine failing baseline;
- Pi + qwen3.5 with the explicit Superpowers systematic-debugging skill found the same root cause;
- the same bounded production correction was applied;
- independent final suite: **3/3 PASS**;
- protected files remained unchanged;
- stderr was empty.

### REAL_BENCH_01 — later variants

**Classification: UNRESOLVED_FROM_CURRENT_EVIDENCE**

The preserved REAL_BENCH_01 tree is exact, but no later variant is promoted from memory alone.

## F001 — Donor Harvest V1

Artifact:
`ECHO_FACTORY_DONOR_HARVEST_V1_WINDOWS.zip`

**Classification: EXACT_DONOR_HARVEST_EVIDENCE**

Directly recovered historical facts:

- 268 donor files were harvested;
- Echo Music and Workspace V7 remained unchanged;
- pinned donor sources included:
  - Pi: `e4ce7b449f4d91589c8760d6fbfa6eaaf82b05fe`
  - Superpowers: `b36e0829c6d0140e93cfef2ca599b1b07d4a7797`
  - ECC: `dd6ee538aee0f548d4a6b520118f875431fd749e`
  - Clawd-Code: `9cde4754bacbc071dae6895a9503adc6fa3a7251`
  - Claude Code: `611aee9d37e4d068bf798aaef46e2f80301ac592`
- stale Claude-path assumptions were corrected to the actual FileReadTool/FileEditTool locations.

This is donor-source evidence, not an accepted Factory release.

## F002 — Hybrid Runtime V2

Artifact:
`ECHO_FACTORY_HYBRID_RUNTIME_V2_WINDOWS.zip`

**Classification: RUNTIME_MECHANISM_PASS_WITH_VERIFIER_DEFECT**

Observed:

- 10 real Pi tools were available;
- a real local Qwen engineering loop repaired one production line in `src/refund.js`;
- functional/semantic verification reached **4/4 PASS**;
- the surrounding verifier then falsely failed because Windows CRLF/LF normalization changed the protected-file hash representation.

Meaning:

The engineering mechanism worked; the verification harness still had a Windows evidence-integrity defect.

## F003 — V2.1 Verifier Resume

Artifact:
`ECHO_FACTORY_HYBRID_RUNTIME_V2_1_VERIFIER_RESUME_WINDOWS.zip`

**Classification: VERIFIER_HARDENING_EVIDENCE**

Recovered role:

- hardened Git-aware protected-file verification;
- added tamper detection;
- strengthened rollback/fingerprint behavior around the V2 failure.

It is a corrective evidence package, not automatically an accepted Factory release.

## F004 — Hybrid Runtime V3

Artifact:
`ECHO_FACTORY_HYBRID_RUNTIME_V3_WINDOWS.zip`

**Classification: RUNTIME_MULTI_AGENT_MECHANISM_PASS**

Observed:

- fresh disk-handoff roles: Investigator → Implementer → Reviewer;
- available tool counts: **9 / 7 / 8**;
- production defect in `src/order.js` was repaired;
- independent Reviewer rejected an unrelated `src/banner.js` modification even though tests were green.

Meaning:

The important result was not merely “tests pass”; the isolated reviewer demonstrated scope/independence behavior.

## F005 — V4 Agent Runtime Harvest/Bakeoff

Artifact:
`ECHO_FACTORY_V4_AGENT_RUNTIME_HARVEST_BAKEOFF_WINDOWS.zip`

**Classification: FAILED_BAKEOFF_WITH_PRESERVED_POSITIVE_SUBRESULTS**

Observed:

- Pi scout→verifier child chain itself reached PASS;
- parent runtime failed to terminate deterministically after the child terminal success;
- Claude and Clawd source-audit failures were scanner false negatives;
- Hermes probe was invoked with missing required arguments;
- Cline was skipped by the RAM guard because Ollama had not been unloaded and memory recovery had not been awaited;
- protected Echo Music / Workspace fingerprints remained intact.

Historical verdict:

**V4 was not accepted.**

It established the exact closure work required for V4.1.

## F006–F010 — V4.1 through V4.1.4 closure sequence

Artifacts:

- F006 `ECHO_FACTORY_V4_1_TARGETED_CLOSURE_WINDOWS.zip`
- F007 `ECHO_FACTORY_V4_1_1_TWO_BUG_CLOSURE_WINDOWS.zip`
- F008 `ECHO_FACTORY_V4_1_2_WORKSPACE_ROOT_RESUME_WINDOWS.zip`
- F009 `ECHO_FACTORY_V4_1_3_WORKSPACE_DEPENDENCY_CLOSURE_WINDOWS.zip`
- F010 `ECHO_FACTORY_V4_1_4_CRLF_EVIDENCE_PARSER_RESUME_WINDOWS.zip`

**Classification: EXACT_PACKAGES_OUTCOME_PENDING**

Their exact ZIPs and extracted trees are verified locally, and their chronology is proven by the preserved package chain.

Their individual terminal outcomes are **not yet promoted** because the exact result evidence for each package has not yet been independently recovered in this reconstruction.

The filenames may describe intended fixes; they are not acceptance evidence.

## F011 — V4.1.5 Hermes Windows / Cline Spawn Closure

Artifact:
`ECHO_FACTORY_V4_1_5_HERMES_WINDOWS_CLINE_SPAWN_CLOSURE_WINDOWS.zip`

**Classification: RUNTIME_PROVEN_DONOR_CLOSURE**

Recovered canonical completed state:

Runtime-proven mechanisms included:

- Pi child/scout→verifier behavior;
- Cline structured tool/runtime behavior, spawning/restriction and handoff/traversal controls;
- Clawd multi-turn runtime behavior;
- Hermes `delegate_task` offline behavior.

Additional donor mechanisms at this point had source-level evidence, including Claude team/AgentTool, Qwen task/team concepts, Goose delegation and Superpowers behavior.

Cline Agents Squad remained deferred/non-blocking.

Important boundary:

V4.1.5 closed the donor-mechanism proving work. It did **not** mean a finished integrated production Factory/controller existed.

## F012 — V4.1.6 Hermes Adapter Syntax Closure

**Classification: PACKAGED_ATTEMPT_RUNTIME_RESULT_UNPROVEN**

The package exists exactly, but current reconstruction evidence does not establish a completed runtime result.

Do not promote it above V4.1.5.

## F013 — V4.1.7 Hermes Offline Tokenizer Cache Closure

**Classification: PACKAGED_ATTEMPT_RUNTIME_RESULT_UNPROVEN**

The package exists exactly, but current reconstruction evidence does not establish a completed runtime result.

Do not promote it above V4.1.5.

## Current Step-9 frontier

Proven chronology now reaches:

`pre-harvest failures/passes → F001 → F002 → F003 → F004 → F005 failure → F006…F010 unresolved closure attempts → F011 runtime-proven donor closure → F012/F013 unproven packaged attempts`

The next evidence task is narrowly defined:

**recover the exact terminal result evidence for F006–F010 and confirm whether any F012/F013 run actually occurred.**

Only after that classification is closed should the exact donor artifacts be placed in the organized Git history.

Round 1 remains untouched.
