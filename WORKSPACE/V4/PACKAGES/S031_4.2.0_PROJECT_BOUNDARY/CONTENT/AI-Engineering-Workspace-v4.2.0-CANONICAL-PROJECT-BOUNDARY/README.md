# AI Engineering Workspace v4.2.0

## Confirmed defect

`support/source_finder.py` recursively scanned the user-selected directory
without first establishing an authoritative repository boundary.

When the selected directory was:

`C:\Users\91939\Downloads\Echo-Music-main`

the active Git repository was nested at:

`C:\Users\91939\Downloads\Echo-Music-main\Echo-Music-main`

Sibling files under `artwork_debug_backup` therefore entered the same active
evidence pool as current Git-tracked source.

## Correction

This release adds deterministic canonical project-boundary resolution:

- parent-directory selection remains supported;
- one nested Git/Gradle root becomes authoritative;
- all phases receive that canonical root;
- source discovery stays inside it;
- Git-tracked, Git-untracked and plain-project source roles are recorded;
- backup, archive, generated and tooling directories are excluded;
- multiple equally authoritative repositories block safely;
- plain non-repository projects remain supported.

## Scope

Changed Workspace files only:

- `main.py`
- `support/project_boundary.py`
- `support/source_finder.py`
- `workspace_acceptance_test.py`

No model, decision, execution, build, verification, evaluation, learning,
Echo Music, APK, Git, ADB or phone behavior is modified.

The installer is transactional. It validates the collected current state,
runs the entire existing Workspace acceptance suite, runs focused boundary
tests, revalidates Echo Music and the Phase 7 APK, and restores every replaced
file if any check fails.
