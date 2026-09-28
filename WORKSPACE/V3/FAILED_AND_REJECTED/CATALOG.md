# V3 Failed / Rejected Candidate History

Source basis: preserved project record `AI-Engineering-Workspace-Error-History-v1.5.3-to-v3.4.6.md`.

These are engineering attempts and failures. They are **not accepted snapshots** and must not be inserted into the accepted V3 chain.

The accepted V3 snapshots remain v3.4.1, v3.4.2, v3.4.3 and v3.4.4.

| Candidate / attempt | Historical result |
|---|---|
| v3.0.0 | Real installation failed the production source-frame assertion despite offline/synthetic acceptance; previous Agent restored. |
| v3.0.1 | Real installation failed the `online_home_reachability` production gate. |
| v3.1.0 | Windows CP1252 console output failed on Unicode status symbols. |
| v3.2.0 | Acceptance itself had the wrong expectation under forced CP1252 / `PYTHONUTF8=0`. |
| v3.2.1 | Real pre-install again failed `online_home_reachability`. |
| v3.3.0 | Stage B still fell through to `fake-model`; deterministic compiler contracts were too brittle. |
| v3.3.1 | Offline/simulated checks passed, but real DAISY34 pre-install still reached `fake-model`. |
| v3.4.0 | Optional supporting-only Stage-A evidence produced no fact and was incorrectly treated as fatal. |
| v3.4.1 first prompt | Paste/path parsing collapsed the prompt into a fake runtime-evidence filename. |
| v3.4.1 first execution | Ollama was not running; implementation request failed with WinError 10061. |
| v3.4.1 second execution | Implementation again fell through to Qwen and hit the 300-second idle timeout. |
| v3.4.2 | Exact patch/build path reached VERIFY without BUILD; source was rolled back. |
| v3.4.3 | Deterministic matcher missed the real prompt wording; Qwen fallback timed out. |
| v3.4.4 desktop | First Kotlin guard patch applied and the exact arm64 FOSS debug build succeeded. |
| v3.4.4 device | Collector Mode disable still crashed; null `screen` reached `FloatingNavigationToolbar.kt:251`. Runtime rollback also failed to execute. |
| v3.4.5 | Windows CRLF handling broke the deterministic second-crash acceptance window; installation was blocked. |
| v3.4.6 | Reported failed. The exact terminal failure output is not present in this preserved error-history record, so the exact failing sub-gate remains unresolved here. |

## Preservation rule

Failure history is part of the engineering journey, but failure evidence and accepted-state identity are separate.

Do not:
- promote a failed candidate because its package exists;
- infer acceptance from version order;
- replace unresolved failure details with later guesses;
- synthesize a complete snapshot when only failure evidence exists.
