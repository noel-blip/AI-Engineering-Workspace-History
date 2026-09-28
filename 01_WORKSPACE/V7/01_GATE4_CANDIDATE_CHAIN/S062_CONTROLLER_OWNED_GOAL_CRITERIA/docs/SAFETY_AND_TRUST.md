# Safety and trust contract

## Owner repository

- Task baseline guards run before any model call.
- Owner repository remains read-only through UNDERSTAND, DECIDE, approval, sandbox execution, build, and device verification.
- Closure is blocked if branch, HEAD, complete status, canonical index, sealed inputs, facts, decision, candidates, contract, or approval drift.
- Contract targets already staged by the owner are blocked.
- ADOPT is allowed only for exact owner-authorized existing dirty or untracked files; clean, missing, rewritten, or unapproved ADOPT targets are rejected.
- Before the first owner write, a durable rollback journal seals original bytes, existence, modes, branch, ref, index, staged state, and unrelated owner work.
- Any injected closure failure restores the exact original owner state and leaves the task safely resumable.

## Files, evidence, and paths

- Supported source text is strict UTF-8, UTF-8 BOM, or BOM-declared UTF-16; binary, corrupt, ambiguous, unreadable, unsafe-link, junction, traversal, and case-collision inputs block explicitly.
- Complete evidence limits are enforced without silent truncation; huge lines are segmented within byte limits.
- Evidence snapshots are replaced transactionally.
- Evidence archives reject unsafe names, duplicates, case collisions, traversal, reordering, timestamp/metadata mutation, count/total mismatches, and tampering.
- Contract and baseline-guard paths are normalized relatives inside the configured project root.
- Commands are explicit argv arrays; provider text is never interpolated into commands.

## Local model boundary

- All model calls go directly to the owner's loopback Ollama endpoint.
- Connect, idle, wall, request-size, and response-size boundaries are enforced independently.
- Exact model identity and schema validation are mandatory.
- One same-model protocol-repair retry is allowed; a second violation blocks.
- Raw requests, envelopes, partial responses, transport/protocol errors, hashes, and attempt summaries are preserved.
- Models never receive Git, shell, Gradle, APK, ADB, approval, evaluation, or repository-mutation authority.

## Build and APK boundary

- Pre-existing expected artifacts are recorded and removed before build.
- Only an artifact recreated by the current successful sealed build can pass.
- Exact output path, extension, archive structure, package, version name, version code, hashes, metadata tools, and artifact stability are verified.
- Stale, corrupt, wrong, traversing, duplicate-member, symlink-member, overlapping, or replaced APKs block.

## Device boundary

- V7 does not bypass a phone lock and requires the exact authorized serial.
- Missing, offline, unauthorized, wrong, or ambiguous devices block with full inventory evidence.
- Temporary settings are written, read back, restored, and read back again; every restoration is attempted even after another restoration failure.
- Installation must return exact success and the installed `base.apk` must hash-match the desktop-verified APK.
- Exact package/version identity and process health are verified.
- Managed crashes, ANRs, native signals/tombstones, force-finishes, process death, failed restoration, missing evidence, or APK drift override apparent PASS.
- UI XML, PNG, foreground-window, media-session, and manual observations are structurally validated and hashed.

## Configuration and release integrity

- Unknown providers, routes, task keys, baseline hashes, and unsupported actions are rejected.
- The release manifest seals the complete shipped file set, sizes, and SHA-256 values. Runtime and acceptance-log directories are excluded generated outputs.
- Installation is refused at or inside frozen V6.3, Echo Music, or the release source itself.

## Stream integrity

A streamed Ollama response cannot pass from partial output. The complete raw NDJSON is hashed and preserved; every event must identify the requested model; only content fragments enter schema validation; and the response must terminate exactly with `done=true`. Inactivity and total-wall failures preserve partial bytes and fail closed.

## Model-authored blocker prohibition

Free-form selector strings cannot directly create a missing-evidence verdict. Unsupported requested roles are rejected during task loading, before any provider call or project mutation.
## Selection-key trust boundary

Evidence selectors cannot invent or shorten identifiers. Every selected key must be one exact value from the current per-call enum, must be unique, and must pass independent controller validation. Owner-required paths are deterministic and do not depend on model recall.

## Guarded graph-expansion boundary

Exact owner-hash and ADOPT paths define the graph roots for guarded tasks. The controller may add direct uniquely resolved symbol neighbors from those roots, but model-selected documents and unrelated integration files cannot become recursive expansion roots. Existing count/byte limits still fail closed, and selected files are always preserved completely.
