# Gate 4 Contract Semantic and Device Completeness Correction

## Evidence boundary

This correction is based on the owner-collected master-history archive:

- `MASTER_HISTORY_AND_GATE4_REVIEW_20260802-174414.zip`
- SHA-256 `b8725320611750a4b41c8af16af0ea173b0003cf6380194162ce16e97fa7cfed`
- 1,392 archive members
- 154,564,800 uncompressed bytes
- archive integrity: PASS

The exact durable task remains:

`echo-baseline-reconciliation-20260801-production-facts`

No approval was issued and Echo Music was not modified.

## Rejected contract

Contract SHA-256:

`a529ebf33e5315e882517beccc0616f6be7325401332d1fd862f379c4f70d662`

The target-002 implementation checkpoint proposed:

```json
{"start_line":462,"end_line":463,"replacement_text":""}
```

Current `MainActivity.kt` evidence:

```text
460  window.attributes = params
461  }
462  Log.d("EchoMusic", "Applied high refresh rate setting: $enableHighRefreshRate")
463  }
464
465  val darkTheme ...
```

Line 462 is the temporary diagnostic. Line 463 is the closing brace of
`LaunchedEffect(enableHighRefreshRate)`. The sealed after hash
`1670e70ae717ccba5a9dc7abf6fe4fd7d16e45df8b3e09c1848f155e531adc17`
matches deleting both lines. Deleting only line 462 yields
`3fa562336c8bc0fb6a6a0952fdb9b9a67fc13e131f759283083b8efb91d76818`.

The same contract also duplicated a truncated owner success criterion ending in
`blocks rather than g`, and reduced grouped device proof to one `launch_activity`
step.

## Smallest safe correction

1. The controller derives an exact diagnostic line only when the owner goal explicitly
   requests diagnostic removal, names the logging API and requires preservation of
   unrelated bytes.
2. The implementation JSON schema closes both `start_line` and `end_line` to the exact
   controller-selected line and closes `replacement_text` to the empty string.
3. The semantic sealer independently rejects widened ranges, structural-line deletion,
   nonempty replacement, overlap and out-of-range edits.
4. Owner success criteria are exact enum values in DECIDE; truncation, paraphrase and
   invented conditions fail inside the provider protocol boundary.
5. Final contract success criteria are copied from the exact task request rather than
   model-authored additions.
6. Required grouped device criteria become controller-owned manual-observation steps in
   addition to deterministic launch/health checks. Contract validation blocks if those
   exact criteria are not represented.
7. A new `reject-contract` command rejects only one exact unapproved contract at the
   READY_FOR_OWNER_APPROVAL/pre-EXECUTE boundary. It verifies Git and target hashes,
   archives the rejected contract/candidate/review/non-ADOPT provider evidence, preserves
   UNDERSTAND facts and the saved decision, removes only active unsafe DECIDE artifacts,
   and reopens the same task at DECIDE.
8. The one-session owner launcher installs transactionally, rejects the exact known bad
   contract, and resumes the same task. It stops if any rejection invariant fails.

## Documentation continuity

The release now includes:

- a full Gate 1–8 ledger;
- Workspace file responsibility map;
- Workspace release/failure history;
- detailed Echo Phase 1–10 mirror;
- current handoff, source register, conflict register and governance;
- machine-readable gate/source/file/phase maps;
- a complete Echo documentation draft, including all 1,271 collected repository files.

The Echo draft is not written into the protected repository. It is reserved for a separate
documentation-only task after Gate 5 baseline closure.

## Required owner result

The corrected release is acceptable only if:

- the complete offline suite passes on Windows;
- both real Ollama model probes pass, including exact-line implementation schema;
- installation and runtime preservation pass;
- the exact rejected contract is archived;
- the same task resumes at DECIDE without repeating UNDERSTAND;
- the new contract modifies MainActivity line 462 only;
- line 463 remains;
- the new after hash is `3fa562336c8bc0fb6a6a0952fdb9b9a67fc13e131f759283083b8efb91d76818`;
- the full owner success criteria are exact;
- grouped device obligations are present;
- the task stops at `BASELINE_RECONCILIATION: READY_FOR_OWNER_APPROVAL`.
