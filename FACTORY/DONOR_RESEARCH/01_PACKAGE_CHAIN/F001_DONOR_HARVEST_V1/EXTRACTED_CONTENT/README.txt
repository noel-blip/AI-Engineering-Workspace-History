ECHO ENGINEERING FACTORY - DONOR CAPABILITY HARVEST V1

PURPOSE
This package performs the first controlled donor harvest for the local Engineering Factory.
It does not modify Echo Music or the accepted AI Engineering Workspace.

WINDOWS EXECUTION DESIGN
- Windows-only runner.
- No PowerShell is used.
- The launcher is minimal CMD only.
- All substantive orchestration is Python 3.
- External programs are invoked with argument arrays and shell=False.
- Donor directories use a new timestamp + UUID run root. Nothing is recursively deleted.
- Exact donor commits are pinned and verified after checkout.

PINNED DONORS
- earendil-works/pi
- obra/superpowers
- affaan-m/ECC
- GPT-AGI/Clawd-Code
- 777genius/claude-code-source-code-full

WHAT THE RUN DOES
1. Verifies Windows, Python, Git, Node, Ollama, installed local models, and installed Pi metadata.
2. Fingerprints Echo Music and the AI Engineering Workspace before the run.
3. Checks out exact pinned donor commits into an isolated run directory.
4. Scans donor source for capability evidence: tool loop, permissions, skills, context,
   compaction, hooks, plugins, MCP, subagents, worktrees, session resume, memory,
   tool discovery, verification/evals, rollback/recovery, security, Android/ADB, and vision.
5. Performs targeted quality checks, including known placeholder and worktree signals.
6. Extracts a targeted reusable candidate set into HARVEST/ with SHA-256 manifest records.
7. Runs ECC's actual local eval-harness example with Node.
8. Runs raw Ollama structured tool-call probes for qwen3.5:9b-q4_K_M and qwen2.5-coder:14b.
9. Runs Clawd-Code's actual OpenAI-compatible provider + actual agent loop + actual tool registry
   against both local models using a deterministic ReadProbe tool.
10. Fingerprints Echo Music and Workspace again and proves whether they remained unchanged.
11. Produces RETURN_TO_CHATGPT_DONOR_HARVEST.zip.

RUN
Double-click:
RUN_FACTORY_DONOR_HARVEST_V1.cmd

RETURN FILE
C:\Users\91939\Documents\PI_FACTORY_TEST\RETURN_TO_CHATGPT_DONOR_HARVEST.zip

Do not manually move files into Echo Music or the Workspace during this run.
