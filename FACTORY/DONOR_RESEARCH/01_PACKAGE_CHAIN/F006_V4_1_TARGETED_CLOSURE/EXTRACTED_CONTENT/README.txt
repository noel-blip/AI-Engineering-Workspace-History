ECHO FACTORY V4.1 - TARGETED CLOSURE
====================================

Purpose
-------
Close only the defects discovered in V4. This package does NOT rerun the long Pi
subagent benchmark.

Stages
------
1. Re-evaluate the preserved V4 Pi JSONL and certify the terminal scout -> verifier
   child chain deterministically.
2. Re-run corrected exact-source audits for Claude Code and Clawd-Code.
3. Run Hermes' repository-provided delegation schema probe with its required
   <tree> <receipt> arguments. tiktoken, if absent, is installed only into the
   unique V4.1 run directory.
4. Stop qwen3.5 and poll Ollama + Windows memory until the model is absent and at
   least 3 GiB physical RAM is available.
5. Run Cline @cline/sdk 0.0.83 against local Ollama. If the structured tool canary
   passes, execute the actual Cline agents-squad plugin lifecycle directly:
   handoff round-trip + traversal rejection + a real qwen3.5 child Cline session.
   A minimal recorded adapter only forwards apiKey/baseUrl into the plugin-created
   child session; delegation/lifecycle logic remains the pinned donor code.
6. Unload the model again, verify RAM recovery, and verify Echo Music + Workspace
   are byte-for-byte/logically unchanged.

Windows hardening
-----------------
- No PowerShell.
- Python subprocesses use shell=False.
- npm is executed through npm-cli.js under node, not npm.cmd shell parsing.
- Unique timestamp+UUID run directory; no recursive deletion of stale Git trees.
- Heavy model stages are sequential.
- Live heartbeat includes RAM usage.
- Return ZIP uses member hashes plus an EXTERNAL .sha256 sidecar, avoiding V4's
  self-referential ZIP-hash defect.

Run
---
Extract this ZIP and double-click:
  RUN_FACTORY_V4_1.cmd

Return to ChatGPT
-----------------
C:\Users\91939\Documents\PI_FACTORY_TEST\RETURN_TO_CHATGPT_FACTORY_V4_1.zip
and preferably its sidecar:
C:\Users\91939\Documents\PI_FACTORY_TEST\RETURN_TO_CHATGPT_FACTORY_V4_1.zip.sha256

Exact GOAL_ACHIEVED
-------------------
PASS only when:
- preserved V4 Pi child chain certifies PASS,
- corrected Claude and Clawd source audits PASS,
- Hermes repository probe PASS,
- pre/post Cline Ollama+RAM lifecycle PASS,
- Cline local structured-tool canary PASS,
- Cline agents-squad child/handoff runtime PASS with the recorded local-provider adapter,
- Echo Music and the AI Engineering Workspace remain unchanged.
