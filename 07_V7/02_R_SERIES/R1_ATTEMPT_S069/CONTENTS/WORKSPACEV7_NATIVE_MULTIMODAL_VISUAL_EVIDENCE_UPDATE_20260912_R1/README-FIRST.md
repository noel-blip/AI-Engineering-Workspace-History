# WorkspaceV7 Native Multimodal Visual Evidence — Small Transactional Update

## Before running

- Keep **exactly one** Android device connected through authorized ADB and unlocked.
- Ollama must be running with the already-installed local models.
- Do not edit WorkspaceV7 while the updater is running.
- Echo Music source is not modified by this package.

## Run one file only

Double-click:

`RUN_UPDATE.cmd`

or run it from Command Prompt.

The updater is deliberately fail-closed. It verifies the exact installed WorkspaceV7 release, rehearses the update in an isolated staged copy, runs the full offline suite, all existing local-model checks, a randomized image-only Qwen3.5 vision challenge, and a real-device screenshot vision probe **before** touching production files.

Only if all pre-install gates pass does it back up the files being replaced and install the candidate. It then repeats the installed gates. Any post-install failure triggers automatic rollback.

The console prints every major gate. Evidence and logs are kept under this extracted package in `run-evidence\<timestamp>\`.

Success is only:

`GOAL_ACHIEVED=YES`

Anything else means the update was not certified.
