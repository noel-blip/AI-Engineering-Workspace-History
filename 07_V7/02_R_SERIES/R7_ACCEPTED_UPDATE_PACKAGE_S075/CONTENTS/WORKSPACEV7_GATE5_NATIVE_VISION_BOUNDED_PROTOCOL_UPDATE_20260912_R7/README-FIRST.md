# WorkspaceV7 Gate-5 Native Vision R7

This package corrects the real R6 post-install failure and reduces avoidable repeated model time.

Root cause proven by the R6 Windows evidence:
- pre-install 434/434 passed;
- R6 installed successfully;
- post-install 434/434 passed;
- post-install local models and randomized vision passed;
- the second generic full-phone visual observation exhausted exactly 768 output tokens after ~789 seconds and blocked before JSON completion;
- rollback restored the exact R5 release.

R7 changes only the Workspace/update path. Echo Music is not modified.

Key corrections:
1. Generic device visual observations are much smaller and use a dedicated 384-token visual output budget.
2. The complete pre-install acceptance still runs, including real local models and one real Poco screenshot vision probe.
3. Post-install still runs the complete 436-test suite against the live Workspace, but does not repeat the expensive generic phone+LLM observation. Instead it re-proves the installed visual route with the randomized visual probe, proves actual phone access with a fast read-only ADB capture, and re-runs the installed Gate-5 visual-navigation probe.
4. The read-only phone proof performs no taps, swipes, app launches, installs, force-stops, or setting mutations. A visible change on the phone is NOT expected.

Before running:
- Keep Ollama running.
- Connect and authorize exactly one Poco through ADB.
- The installer may silently capture the current phone screen. You can see proof in the evidence receipt; no visible phone movement is expected during this capability update.
- Do not edit WorkspaceV7 during the run.

Run:

    .\RUN_UPDATE.cmd

Success requires GOAL_ACHIEVED=YES. On failure, do not rerun or manually edit WorkspaceV7; return the complete output/evidence.
