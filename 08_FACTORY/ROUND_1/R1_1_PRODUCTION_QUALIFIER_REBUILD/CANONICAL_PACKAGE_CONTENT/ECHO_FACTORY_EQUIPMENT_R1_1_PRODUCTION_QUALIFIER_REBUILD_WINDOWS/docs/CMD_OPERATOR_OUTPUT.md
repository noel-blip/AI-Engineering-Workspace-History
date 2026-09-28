# CMD operator output contract

Until a permanent Factory UI exists, CMD is the operator console.

R1.1 intentionally prints compact operational events:

```text
12:01:10  START    A_COMPAT_SPEED qwen3.5:4b :: latency_smoke profile=FAST_TINY
12:01:20  HEART    qwen3.5:4b     latency_smoke RUNNING elapsed=00:10 idle=4s content=0ch think=0ch RAM ...
12:01:24  PASS     A_COMPAT_SPEED qwen3.5:4b :: latency_smoke score=100 elapsed=00:14
12:02:08  TOOL     qwen3.5:4b     read_file {'path': 'src/service.py'}
12:03:20  RECOVER  qwen3.5:4b     bounded_repair reason=STALL action=cancel stalled stream and recover
```

The important labels are:

- `START` — a model/task/stage has started;
- `HEART` — the process is alive; shows elapsed/progress/resources;
- `TOOL` — a validated tool call is being executed;
- `RECOVER` — the supervisor detected pathological execution and is correcting it before the hard breaker;
- `PASS` / `PARTIAL` / `FAIL` — completed model-quality result;
- `INFRA` — infrastructure failure, not model-quality zero;
- `CEILING` — a resource ceiling stopped a more expensive tier;
- `N/A` — capability is not supported by that model;
- `PACKAGE` — final evidence bundle is being created.

Model pulls are streamed directly, so downloads should no longer look frozen. The launcher also pauses at the end and prints the exact ZIP path.
