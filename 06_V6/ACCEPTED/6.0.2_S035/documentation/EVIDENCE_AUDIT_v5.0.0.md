# Evidence Audit — Active Workspace Collected 2026-07-29

## Evidence reviewed

The consolidated archive `WORKSPACE-V5-PHASE8-EVIDENCE-20260729-233214.zip` contained **146 entries** and included:

- the active Workspace source and documentation;
- recent implementation, decision, review, build, and state evidence available to the collector;
- the Echo Music files relevant to the Phase 8 investigation boundary;
- Echo Music Git branch, HEAD, working-tree diff, staged diff, and recent commits;
- Java, Python, and Git environment evidence.

No conclusion below relies only on a remembered prior chat.

## Confirmed Workspace defects

### 1. The active directory was a mixed release

`main.py` identified itself as v5.0.0, while `release_manifest.json` identified the release as `v4.0.0-STRICT-DAISY34`.

Against that manifest:

- 53 files were declared;
- 15 declared files had different SHA-256 values;
- 4 declared files were missing from the collected active source;
- 3 active source modules (`support/owner_contract.py`, `support/project_boundary.py`, and `support/task_intent.py`) were not declared by the old manifest.

A mixed release means the active program is assembled from files belonging to different design states. Passing isolated tests cannot prove such an installation coherent.

### 2. The old production route still contained task-specific machinery

The source included Phase-7-specific requests, deterministic matchers, legacy implementation generation, code-repair paths, repeated engineering cycles, and automatic learning/evaluation components. The architecture allowed a failure in one stage to trigger another model-generated mutation rather than fail closed.

### 3. Phase 8 failed inside Workspace implementation generation

The available evidence shows the Phase 8 run selected a bounded local-media technical-information scope and reached a task intended to create `LocalAudioTechnicalInfo.kt`. It failed during implementation generation before an approved code review, successful build, desktop verification, or phone verification.

Therefore the observed stop was a **Workspace execution/protocol failure**, not evidence that the proposed Echo Music source change itself was correct or incorrect.

### 4. The implementation model received an incomplete generation contract

The old implementation engine:

- limited generated output to approximately 1,800 tokens;
- embedded complete new source inside a JSON response;
- supplied only a small sibling-source window rather than every owner-relevant source file;
- permitted automatic repair and repeated cycles after review/build failures.

That combination is structurally unsuitable for reliable creation of a non-trivial new Kotlin integration file.

### 5. The old acceptance strategy did not replay the real production path

The old suite had a large test count, but most tests targeted previously seen Phase 7 symptoms or synthetic helper behavior. Only a very small Phase 8 surface was represented, and the exact create-file generation protocol that failed in production was not rehearsed with the real request, source package, Windows entry route, and model protocol.

## Echo Music repository state that must be preserved

At collection time:

- branch: `master`;
- HEAD: `3ff05fc21552aec3d044fc2ef84c75a1588fb70d`;
- the working tree already contained unrelated verified/in-progress files, including artwork and audio-processing changes;
- Phase 8 had not completed a verified source transaction.

v6 therefore permits unrelated dirty state but hashes every contract target, creates a checkpoint that includes the dirty snapshot, verifies scope relative to that snapshot, and commits only explicitly approved target paths.

## Important evidence limitation

The collector did not contain a complete recent raw Phase 8 implementation-attempt transcript for every internal model call. This prevents an honest claim about the exact final token or parser exception. It does **not** prevent the architectural conclusion: the active release was incoherent, and its production route authorized incomplete-context source generation plus repair chains.

## Resolution selected

No v5.0.1 overlay was created. The old implementation, repair, evaluation, and orchestration path was removed from the v6 production release. v6 uses a read-only evidence lane plus one immutable all-or-nothing execution contract.
