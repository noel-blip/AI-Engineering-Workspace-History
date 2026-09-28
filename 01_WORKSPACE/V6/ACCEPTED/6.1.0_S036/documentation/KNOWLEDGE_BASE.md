# Knowledge Base — v6 Invariants

## Roles

- **Owner/architect:** defines the goal, reviews evidence, approves exact scope, and approves the immutable contract.
- **Investigation model:** selects complete evidence files only.
- **Decision model:** produces a grounded bounded decision only.
- **Code-review model:** reviews complete final targets plus complete supporting evidence; it may block but cannot repair.
- **Workspace:** enforces hashes, scope, one transaction, exact build, verification, rollback, logs, device gating, and Git closure.

## Failure classification

- Failure before project mutation: analysis/protocol/evidence failure; no source rollback is needed.
- Failure while applying, reviewing, building, verifying, evaluating, closing Git, or verifying on device: Workspace transaction failure; rollback is required.
- Build succeeds but runtime fails: classify as an Echo Music runtime defect only when fresh exact device evidence proves it.
- Invalid model response: model/protocol failure; never a reason to mutate Echo Music.
- Manifest mismatch: Workspace installation defect; do not run a real task.
- Non-interactive phone request: unsupported observation mode; roll back before ADB is touched.

## Safe interpretation rules

- A passed test proves only the mechanism exercised by that test.
- A successful Gradle build is not runtime verification.
- A model statement is not evidence unless grounded by an exact supplied source excerpt.
- A selected target is not an approved implementation.
- `READY_FOR_CONTRACT` is not permission to edit source.
- `WAITING_FOR_DEVICE_VERIFICATION` is not runtime success.
- Manual visual PASS cannot override a captured package fatal marker.
- Historical device evidence cannot satisfy a fresh immutable contract.
- Only deterministic evaluation plus successful target-only Git closure can emit `GOAL_ACHIEVED`.

## Source-selection interpretation rules

- A healthy tiny structured request does not prove a repository-scale prompt is healthy.
- A model timeout is not an Echo Music defect unless the source-selection and protocol paths have already been proved healthy.
- The complete inventory is evidence; it is not automatically a safe model prompt.
- Duplicate locale resources must not crowd a non-localization investigation.
- Candidate reduction must retain complete implementation-flow coverage and fail closed when its hard limits are exceeded.
- Exact prompt bytes and candidate counts are required failure evidence for every source-selection attempt.
