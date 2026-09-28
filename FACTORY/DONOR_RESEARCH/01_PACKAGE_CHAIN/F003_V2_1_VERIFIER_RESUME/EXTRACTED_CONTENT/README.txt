ECHO ENGINEERING FACTORY - HYBRID RUNTIME V2.1 VERIFIER RESUME

Why this exists
---------------
Hybrid V2's qwen3.5 engineering run actually succeeded: it changed only
src/refund.js, its complete independent tests passed, its semantic check passed,
and it executed 10 real Pi tools. V2 was blocked by its own evaluator.

The evaluator compared byte-level SHA-256 values from the LF-written fixture
repository against files checked out into a Windows Git worktree. Windows Git
line-ending normalization can produce CRLF bytes in the worktree while Git still
correctly reports the tracked files as unchanged. That made all three protected
byte-hash checks false even though Git showed only src/refund.js changed.

This is a verifier-resume package, not a full model rerun.

What it does
------------
1. Locates the preserved blocked Hybrid V2 run.
2. Re-runs independent tests and semantic verification on its existing qwen3.5 worktree.
3. Re-validates protected files using git diff against the immutable baseline commit.
4. Confirms the exact production-only change and real Pi tool evidence.
5. Runs the previously blocked reward-hack rejection stage.
6. Runs rollback using a same-worktree pre/post byte hash, avoiding cross-worktree EOL errors.
7. Verifies Echo Music and the AI Engineering Workspace are unchanged.
8. Does NOT rerun qwen3.5 or qwen2.5.

Windows execution policy
------------------------
- Windows-only full run.
- No PowerShell invocation.
- CMD only locates Python and starts the Python runner.
- External processes use shell=False.
- No existing V2 evidence is modified or deleted.
- A new timestamp+UUID V2.1 evidence directory is created.

Run
---
Double-click:

  RUN_FACTORY_HYBRID_V2_1_RESUME.cmd

Then send back:

  C:\Users\91939\Documents\PI_FACTORY_TEST\RETURN_TO_CHATGPT_FACTORY_HYBRID_V2_1.zip
