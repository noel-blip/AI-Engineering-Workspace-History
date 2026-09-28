# CMD Operator Output — R1.3

CMD remains the operator console until the Factory UI is built after equipment qualification.

Long operations emit compact events such as:

- `LOAD` / `UNLOAD` — model residency transitions;
- `PREFILL` / `HEART` — prompt evaluation and live health;
- `TOOL` — bounded tool activity;
- `ESCALATE` — completed weak fast result is retried using preserved deep capability;
- `RECOVER` — targeted recovery before the hard breaker;
- `PASS` / `PARTIAL` / `FAIL` / `STOP` — outcome dimension;
- `CLEANUP` — final verified model unload;
- final `ROUND 1 PRODUCTION GRADE: PASS` or `NOT YET PASSED`.

The launcher pauses before closing whether the run succeeds or fails, so a double-clicked CMD window does not disappear before the operator can read the final state.
