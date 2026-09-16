# Gate 4 guarded evidence-expansion correction

## Owner-runtime failure evidence

The exact-key correction release passed owner acceptance and installation, then the real Echo baseline reconciliation failed closed in `UNDERSTAND` before contract creation or any side effect.

The preserved task bundle records:

- 24 exact model-selected candidate keys;
- 11 controller-required paths already present in that selection;
- two-hop symbol-neighbor expansion from every selected file;
- 138 additions at hop 1 and 155 additions at hop 2;
- 317 final files and 3,348,007 bytes;
- configured boundary of 80 files and 16,777,216 bytes;
- no contract, approval, completed phase, build, commit, device action, or Echo mutation.

The file-count boundary, not the byte boundary, blocked the task.

## Root cause

`complete_selection` treated every model-selected document, resource, UI surface, and integration file as a graph-expansion root and recursively expanded two symbol hops. A uniquely named symbol is an exact lookup, but uniqueness does not prove task relevance. Rich files such as `MusicService.kt`, `MainActivity.kt`, Spotify surfaces, project documents, and XML resources therefore pulled unrelated application subsystems into the evidence graph.

The baseline request already supplies a stronger deterministic scope: the four exact owner-guarded paths in `required_file_sha256` and `adopt_existing_paths`. The controller failed to use that scope when choosing graph roots.

## Bounded correction

For tasks with explicit owner-guarded or ADOPT paths:

1. Model-selected files remain complete evidence inputs.
2. Controller-required paths remain mandatory.
3. Exact symbol-neighbor expansion starts only from the explicit guarded/ADOPT owner paths.
4. Expansion is limited to one direct hop and is not recursive.
5. Every selected file remains complete; no file content is truncated.
6. Existing file-count and byte-count limits remain fail-closed.

Tasks without explicit guarded/ADOPT paths retain the prior two-hop general-investigation behavior.

## Real-evidence replay

Replaying the corrected rule against the preserved 1,125-record Echo inventory and the exact 24-key model response produces:

- guarded roots: 4;
- direct symbol additions: 39;
- final selected files: 63;
- final selected bytes: 1,591,411;
- file boundary: PASS (`63 <= 80`);
- byte boundary: PASS (`1,591,411 <= 16,777,216`).

This replay does not claim the full lifecycle passed. It proves only that the observed 317-file expansion is removed without raising limits or truncating source files.

## Regression coverage

New tests prove:

- guarded tasks expand one hop only from exact owner paths;
- 24 unrelated model-selected seeds cannot expand their own dependency graphs in a guarded task;
- non-guarded tasks retain two-hop symbol expansion.

## Unchanged boundaries

This correction does not change:

- Echo Music source or Git state;
- local Ollama routing, streaming, timeouts, or schemas;
- implementation or independent-review contracts;
- build, APK, ADB, device, rollback, closure, or installer behavior;
- the 80-file or 16 MiB task boundary.

> Superseded production behavior: the later production fact-workload correction disables automatic symbol-neighbor expansion entirely for guarded/ADOPT tasks after owner evidence proved that even the one-hop manifest remained too broad for the local facts workload. This document remains the historical correction record for the earlier 317-file failure.
