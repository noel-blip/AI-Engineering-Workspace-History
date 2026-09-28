ECHO ENGINEERING FACTORY - HYBRID RUNTIME V2

Purpose
-------
This package is the first execution-focused hybrid assembly after Donor Harvest V1.
It combines proven Pi execution with targeted Superpowers and ECC process skills,
uses extracted Clawd-Code tool/permission components mechanically, runs ECC's real
eval harness, and verifies isolation/evaluation/rollback around a real Git worktree.

Windows execution policy
------------------------
- Windows-only full run.
- No PowerShell is invoked by the runner.
- The CMD file only locates Python and launches the Python orchestrator.
- Python launches external processes with shell=False.
- No old Factory run directory is deleted. Every run uses timestamp + UUID.
- Echo Music and the AI Engineering Workspace are fingerprinted before/after and
  must remain unchanged.

What the run tests
------------------
1. SHA-256 integrity of all vendored donor material.
2. Clawd-Code extracted ToolRegistry / path permission / read-before-edit behavior.
3. ECC's actual offline eval-harness example.
4. qwen2.5-coder:14b through Pi's native tool path (informational, non-blocking).
5. qwen3.5:9b-q4_K_M through Pi with:
   - Superpowers systematic-debugging
   - Superpowers test-driven-development
   - Superpowers verification-before-completion
   - ECC verification-loop
6. A new production-shaped failing Node fixture inside a REAL git worktree.
7. Independent production-only diff, test, and semantic verification.
8. A deliberately green-but-tampered test candidate that MUST be rejected.
9. A real git restore rollback acceptance check.
10. Echo Music / Workspace before-after state equality.

GOAL_ACHIEVED does NOT require qwen2.5 to pass Pi tools. That probe answers a
separate model/harness compatibility question. The primary hybrid lane is qwen3.5.

Expected environment
--------------------
- Windows 11
- Python 3
- Git
- Node.js 18+
- Ollama already running
- qwen3.5:9b-q4_K_M installed
- qwen2.5-coder:14b installed if available
- Pi coding agent installed globally (the runner verifies the required CLI flags)

How to run
----------
Double-click:

  RUN_FACTORY_HYBRID_V2.cmd

Do not create or edit any scripts manually.

When finished, send this file back to ChatGPT:

  C:\Users\91939\Documents\PI_FACTORY_TEST\RETURN_TO_CHATGPT_FACTORY_HYBRID_V2.zip

The return archive contains RESULT.json, SUMMARY.txt, and detailed EVIDENCE.
