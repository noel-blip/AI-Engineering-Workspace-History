# AI Engineering Workspace v4.0.5 — Decision Checkpoint Hotfix

Confirmed defect:

- A completed deterministic Stage-B checkpoint was resumed without current validation.
- The outer gate rejected it.
- The Workspace then called Qwen decision repair.
- That violated the Phase-7 deterministic contract.

Correction:

1. Revalidate a resumed Stage-B package before returning it.
2. Discard invalid Stage B while preserving Stage A.
3. Recompile with the deterministic runtime-crash compiler.
4. Never call model repair for the deterministic MainScreens contract.
5. Preserve bounded model repair for unrelated general tasks.

The installer also invalidates the existing MainScreens Stage-B checkpoint so the
next run reuses Stage A and rebuilds Stage B deterministically.

It backs up all changed files, compiles the source, runs focused checks, and runs
the existing Workspace acceptance suite. Any failure restores everything.


## Exact source discovery

This version does not assume `ai_collaboration.py` is in the Agent root.
It recursively searches the active Agent source tree and requires exactly one
Python file containing both confirmed decision blocks. Zero or multiple matches
stop safely without changing anything.


## v4.0.5 correction

The existing acceptance suite proved that v4.0.4 validated and mutated the same
checkpoint package it returned. This changed normalized plan fields and broke
the exact checkpoint-resume contract.

v4.0.5 validates a deep copy called `validation_candidate`. The original
resumed package remains unchanged. Invalid packages are still discarded and
deterministically rebuilt without model repair.
