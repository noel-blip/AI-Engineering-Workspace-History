# Gate 4 Required-Target Completeness and Construction-View Refinement

Date: 2026-08-02  
Release: `AI-ENGINEERING-WORKSPACE-V7-GATE4-REQUIRED-TARGET-COMPLETENESS-AND-CONSTRUCTION-VIEW-REFINEMENT-CANDIDATE-20260802`

## Exact owner result

The construction-site owner run successfully made the Workspace observable in plain language and passed the safety rehearsal, both local-worker practice jobs, transactional staging/install, runtime preservation, and Echo read-only inspection. It preserved the same task, UNDERSTAND attempt 1, 49 checkpoints, 207 facts, Git state, and app bytes.

The real DECIDE call then returned an incomplete three-piece plan:

- `App.kt` — ADOPT
- `CustomEqualizerAudioProcessor.kt` — ADOPT
- `EmbeddedArtworkFetcher.kt` — ADOPT

It omitted the owner-required `MainActivity.kt` MODIFY that must remove exactly one temporary high-refresh-rate diagnostic line. The candidate therefore performed no repair at all. The second inspector compared the prepared copy against the incomplete plan and approved that narrower copy; the contract was sealed but not owner-approved. Echo Music remained untouched.

## Root cause

1. The decision schema enumerated allowed paths but did not require every exact baseline target.
2. The controller required every ADOPT path, but did not derive `MainActivity.kt` as mandatory from the exact `required_file_sha256` baseline guard.
3. Review proved candidate-to-plan consistency, not owner-request-to-plan completeness.
4. Goal-criteria validation rejected invented criteria but did not reject a missing exact owner criterion.

## Deterministic correction

For guarded baseline reconciliation, the controller now derives the source target set from all exact `required_file_sha256` paths plus owner ADOPT paths, preserving request order. The required set is exactly:

1. `App.kt` — ADOPT exact owner bytes.
2. `MainActivity.kt` — MODIFY only the exact diagnostic line.
3. `CustomEqualizerAudioProcessor.kt` — ADOPT exact owner bytes.
4. `EmbeddedArtworkFetcher.kt` — ADOPT exact owner bytes.

One deterministic target-local fact ID is required for every mandatory path. Both the closed provider contract and the independent controller validator require all four targets, all four target facts, and the complete exact owner success-criteria set. A three-of-four response fails within the single bounded protocol-repair boundary and cannot be sealed.

The active unapproved incomplete contract is discovered from durable state. It can be quarantined only when identity, Git baseline, target bytes, no-approval state, and no-side-effect state all match. No contract hash must be copied manually. A complete contract is explicitly refused by the recovery command.

## Capacity replay

The added target and fact completeness rules remain inside the unchanged 14,336-byte DECIDE boundary:

- request bytes: 13295
- request SHA-256: `d8bbf21a3b1a10a81af9d30e405230ea774c36b742cf0e5141c3a79381db1b48`
- margin: 1041 bytes
- boundary increase: none
- exact owner criteria: present once in the closed schema, absent from user payload

## Construction-site refinement

The primary owner view now:

- shows a four-piece checklist before sealing;
- reports the preserved 49 checkpoints rather than zero;
- identifies `MainActivity.kt` as the one `[REPAIR]` piece;
- identifies the other three as `[KEEP]` pieces;
- rotates meaningful plain-language worker messages at approximately 30-second intervals instead of printing five-second spam;
- suppresses the misleading preapproval “applying” heading;
- keeps every raw technical event in the separate session and JSONL logs.

## Safety verdict

- Existing incomplete contract: **DO NOT APPROVE**.
- Echo Music mutation: none.
- Owner approval: none.
- Same durable task: preserved.
- Next authorized action: install this release transactionally, quarantine only the incomplete unapproved plan, redraw the same task at DECIDE, and stop at a new owner-approval boundary for independent contract review.
