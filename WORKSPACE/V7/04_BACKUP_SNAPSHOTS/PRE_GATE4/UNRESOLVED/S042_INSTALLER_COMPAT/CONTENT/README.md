# AI Engineering Workspace V7

Evidence-first engineering controller for Echo Music and other Git-backed Android projects.

## Current acceptance status

This package is a **release candidate**, not a claimed production installation.

| Gate | Status |
|---|---|
| Source compiles in the construction environment | PASS |
| Construction-environment offline acceptance suite | PASS — 76 tests; see `OFFLINE_ACCEPTANCE_REPORT.json` |
| Full deterministic fixture transaction | PASS |
| Original candidate Windows offline acceptance | FAILED — 2 failures and 9 errors exposed test-fixture/launcher portability defects |
| Prior replacement Windows offline acceptance | PASS — 75/75 tests |
| Prior replacement Windows installer parse | FAILED before installation — malformed decoding of a non-ASCII em dash in Windows PowerShell 5.1 |
| This installer-compatibility candidate Windows offline acceptance | NOT RUN |
| This candidate Windows installer/rollback acceptance | NOT RUN |
| Real OmniRoute/provider protocol acceptance | NOT RUN |
| Real Echo Music Gradle build and APK metadata verification | NOT RUN |
| Real ADB/Android 16 device verification | NOT RUN |

`GOAL_ACHIEVED` is a runtime task verdict. It is not used to describe this release until all required owner-laptop and device gates return evidence.

## Why this replacement candidate exists

The prior replacement passed all 75 Windows offline tests, then its PowerShell installer failed during parsing before any installation action. The exact installer contained a UTF-8 em dash without a BOM. Windows PowerShell 5.1 can decode UTF-8-without-BOM bytes through the active ANSI code page; the em-dash byte sequence can introduce a smart-quote character and corrupt string parsing. This candidate replaces the non-ASCII banner character with ASCII, encodes the installer as ASCII-compatible text, and adds a regression test requiring the installer bytes to remain ASCII-only.

The change is bounded to the installer, its regression test, acceptance records, documentation, and release manifest. It does not change `workspace/` production logic or Echo Music.

## What V7 does

V7 separates model judgment from mechanical authority:

```text
UNDERSTAND → DECIDE → owner approval → EXECUTE → BUILD & VERIFY → EVALUATE → LEARN
```

Providers may select evidence, extract fact ranges, make a bounded decision, propose candidate bytes, and review a diff. Providers never receive direct mutation authority. Python code enforces paths, hashes, Git state, process timeouts, build artifacts, APK metadata, ADB results, rollback, closure, and evidence packaging.

## Start here

1. Read `docs/OPERATIONS.md`.
2. Run `RUN_OFFLINE_ACCEPTANCE.cmd` on Windows.
3. Run the read-only Echo preflight.
4. Configure tested provider/model IDs in a copy of `examples/config/workspace.omniroute-and-ollama.json`.
5. Start one task. The first run stops at `READY_FOR_OWNER_APPROVAL` and prints the exact approval phrase.

## Non-negotiable behavior

- No source mutation before a sealed contract and exact owner approval.
- No whole-repository or reference-tree evidence dump.
- No silent evidence truncation.
- No fabricated APK, package, version, ADB, UI, crash, or PASS evidence.
- No shell execution for model-provided strings.
- No owner-repository closure until sandbox build and required device gates pass.
- No model-authored `GOAL_ACHIEVED`.
- No patch-chain release naming.

## Important owner paths

- Echo Music: `C:\Users\91939\Downloads\Echo-Music-main\Echo-Music-main`
- Frozen V6.3: `C:\Users\91939\Documents\Evidence Collection on Agent\Agent`
- Recommended V7 install: `C:\Users\91939\Documents\Evidence Collection on Agent\WorkspaceV7`

V7's installer never targets the frozen V6.3 folder or Echo Music.
