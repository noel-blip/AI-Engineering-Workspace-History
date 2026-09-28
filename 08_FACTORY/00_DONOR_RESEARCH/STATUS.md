# Factory donor-research reconstruction — Step 9

Status: **DISCOVERY IN PROGRESS**

Step 8 closed the pre-Factory Workspace reconstruction. Step 9 begins at the post-R8 Factory boundary and reconstructs the donor-research / harness-evaluation journey that occurred before equipment qualification Round 1.

## Hard boundary

Step 9 ends immediately before:

`ECHO_FACTORY_EQUIPMENT_R1_LOCAL_BRAIN_QUALIFIER_WINDOWS.zip`

Round 1 and later equipment qualification are not part of this step.

## Evidence-backed chronology currently recovered

### Pre-harvest harness qualification

- `TOOL_SMOKE_01` — Pi + local Qwen 3.5 used real tools to correct the arithmetic defect and independent tests passed.
- `SUPERPOWERS_GATE_01` — behavioral probe showed the model read `using-superpowers/SKILL.md` but did not complete the required brainstorming/approval workflow before editing. This is preserved as donor-behavior evidence, not a clean capability pass.
- `REAL_BENCH_01/A_NAKED` — naked Pi + Qwen 3.5 repaired the checkout tax defect and the independent suite passed 3/3.
- `REAL_BENCH_01/B_SYSTEMATIC_DEBUGGING` — Pi + explicit Superpowers systematic-debugging repaired the same benchmark and the independent suite passed 3/3.
- Later C/D runs are not promoted from memory; they remain unresolved unless local evidence is recovered.

### Donor/hybrid package chain

1. `ECHO_FACTORY_DONOR_HARVEST_V1_WINDOWS.zip`
2. `ECHO_FACTORY_HYBRID_RUNTIME_V2_WINDOWS.zip`
3. `ECHO_FACTORY_HYBRID_RUNTIME_V2_1_VERIFIER_RESUME_WINDOWS.zip`
4. `ECHO_FACTORY_HYBRID_RUNTIME_V3_WINDOWS.zip`
5. `ECHO_FACTORY_V4_AGENT_RUNTIME_HARVEST_BAKEOFF_WINDOWS.zip`
6. `ECHO_FACTORY_V4_1_TARGETED_CLOSURE_WINDOWS.zip`
7. `ECHO_FACTORY_V4_1_1_TWO_BUG_CLOSURE_WINDOWS.zip`
8. `ECHO_FACTORY_V4_1_2_WORKSPACE_ROOT_RESUME_WINDOWS.zip`
9. `ECHO_FACTORY_V4_1_3_WORKSPACE_DEPENDENCY_CLOSURE_WINDOWS.zip`
10. `ECHO_FACTORY_V4_1_4_CRLF_EVIDENCE_PARSER_RESUME_WINDOWS.zip`
11. `ECHO_FACTORY_V4_1_5_HERMES_WINDOWS_CLINE_SPAWN_CLOSURE_WINDOWS.zip`
12. `ECHO_FACTORY_V4_1_6_HERMES_ADAPTER_SYNTAX_CLOSURE_WINDOWS.zip`
13. `ECHO_FACTORY_V4_1_7_HERMES_OFFLINE_TOKENIZER_CACHE_CLOSURE_WINDOWS.zip`

## Recovered technical milestones

- Donor Harvest V1 pinned Pi, Superpowers, ECC, Clawd and Claude-related donor material; preserved evidence reported 268 harvested files. Clawd and direct Qwen structured-tool probes passed, and ECC evaluation passed.
- Hybrid V2 proved a real local Qwen tool/edit/test loop with 10 Pi tools, a production-only source repair and 4/4 tests. Its verifier then exposed a Windows CRLF/LF hash-normalization false failure.
- V2.1 hardened Git-aware protection, tamper detection and rollback behavior.
- V3 exercised isolated Investigator → Implementer → Reviewer roles through disk handoffs; preserved evidence records 9 / 7 / 8 available tools and the reviewer rejecting an unrelated `src/banner.js` modification.
- V4 exposed a parent-runtime non-termination defect after a child agent had already reported PASS.
- V4.1.x was the closure series. Recovered evidence identifies V4.1.5 as the key runtime-proven integration point for Pi subprocess/scout→verifier behavior, Cline structured tools/spawn/restrictions/persistent handoff/traversal rejection and the Clawd multi-turn loop. Hermes `delegate_task` was offline-proven at that point; Claude AgentTool/team, Qwen TeamManager and Goose Summon were source-proven; Superpowers had source + behavioral evidence. Agents Squad remained unresolved/non-blocking.
- V4.1.6 and V4.1.7 are follow-on Hermes closure packages. Their exact acceptance/disposition must be established from local artifacts before classification.

## Step-9 rule

No package in this area is an accepted release merely because its name is later in the sequence.

First recover exact local artifacts, hashes, extracted trees and run evidence. Then classify each as donor evidence, failed/superseded package, runtime-proven mechanism set, or unresolved evidence.

## Current action

`tools/step9/RUN_FACTORY_DONOR_DISCOVERY.cmd` performs a bounded read-only search of the user's Downloads/Documents/Desktop roots for the exact donor package chain and pre-harvest benchmark directories.

It writes absolute paths only to a local report outside the public Git repository. The committed discovery receipt contains hashes, sizes and sanitized source-root labels only.

No donor artifact bytes are imported by the discovery step.
