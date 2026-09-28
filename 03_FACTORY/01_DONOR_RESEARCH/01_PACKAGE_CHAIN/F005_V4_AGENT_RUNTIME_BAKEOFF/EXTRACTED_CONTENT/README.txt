ECHO / AI ENGINEERING FACTORY V4 - AGENT RUNTIME HARVEST + BAKEOFF
=================================================================

Run:
  RUN_FACTORY_V4_AGENT_BAKEOFF.cmd

This V4 is intentionally split into independent evidence tracks rather than pretending every donor can be fully executed in one giant run.

Tracks:
1. Exact sparse pinned donor checkouts.
2. Deep source-contract audits for:
   - Claude Code recovered TypeScript (MAIN / deepest audit)
   - Pi subagent runtime
   - Superpowers subagent orchestration
   - Cline Agent Squad / SDK
   - Hermes delegate_task
   - Goose Summon
   - current Qwen Code Agent Teams
   - Clawd-Code tool loop
3. Hermes repository-provided offline delegation probe when its local Python dependency surface permits it.
4. REAL Pi subagent chain using qwen3.5 + Ollama. Sequential children only; no parallel local-model fan-out.
5. REAL Cline SDK structured-tool canary using qwen3.5 + Ollama, installed in the isolated V4 run directory.
6. Protected Echo Music / Workspace before-after verification.
7. Ollama qwen3.5 unload request at end to release RAM.

Important classification rule:
  SOURCE_MECHANISM_PASS = exact pinned source satisfies explicit mechanism contracts. It is NOT called a live runtime pass.
  RUNTIME_PASS          = code actually executed locally against qwen3.5/Ollama and independent checks passed.
  ENV_BLOCKED           = environment prevented the stage; no capability verdict.
  RESOURCE_GUARD_SKIP   = RAM guard intentionally skipped a heavy live stage; no capability verdict.

Claude Code is not omitted. It is the first and deepest V4 candidate. The V4 audit checks agent lifecycle, scoped tools, async cleanup, worktree persistence, resume, partial-result recovery, team state, file-locked mailboxes, agent wake/resume messaging, and usage accounting from the exact pinned snapshot.

The full recovered Claude runtime is not falsely labeled as executed through Ollama because its production dependency graph is not a drop-in local provider harness. V4 extracts and verifies its mechanisms first; later integration can adapt only the mechanisms that survive our Factory acceptance tests.

Windows design:
- no PowerShell launcher
- no shell=True subprocesses
- direct Node/npm-cli.js invocation where npm is needed
- unique timestamp+UUID run directory
- sparse donor checkouts to avoid downloading giant repositories in full
- live stage / tool / heartbeat / RAM telemetry in CMD
- sequential heavy inference by default

Expected return artifact:
  C:\Users\91939\Documents\PI_FACTORY_TEST\RETURN_TO_CHATGPT_FACTORY_V4.zip

Send that ZIP back to ChatGPT after the run.
