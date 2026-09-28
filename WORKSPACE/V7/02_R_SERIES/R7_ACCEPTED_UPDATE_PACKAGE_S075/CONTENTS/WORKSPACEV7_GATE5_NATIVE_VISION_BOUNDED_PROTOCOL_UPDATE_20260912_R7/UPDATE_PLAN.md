# R7 bounded visual-protocol correction

## Confirmed R6 failure
The R6 real Windows run proved the candidate and installation path through the installed 434/434 suite. The sole blocker occurred in the second generic `native-vision-device-probe`: Qwen3.5 reached `done_reason=length`, `eval_count=768`, `num_predict=768`, after roughly 789 seconds, before it completed the required JSON object. The updater then rolled back and verified exact R5 restoration.

## Root cause
The generic screenshot-observation contract allowed up to 64 visible-text entries, 64 visible-element entries, and 32 uncertainties with long strings, while the visual route inherited the implementation model's 768-token budget. This made an acceptance probe unnecessarily verbose, slow, and stochastic. Repeating that expensive probe after exact installation duplicated little safety value.

## R7 correction
- Keep R5 as the sealed live preimage.
- Reapply the already-tested R6 Gate-5 integration.
- Add a dedicated `DEFAULT_VISUAL_NUM_PREDICT = 384` limit.
- Add compact top-level string-length constraints to the provider contract machinery.
- Bound generic device observations to a 120-character summary, <=4 visible-text items, <=4 visible-element items, <=2 uncertainties, with short item lengths.
- Preserve exact PNG bytes and screenshot SHA binding.
- Pre-install: full 436-test suite + all local-model acceptance + randomized vision + one real Poco visual observation + Gate-5 visual-navigation probe.
- Post-install: exact release + compile + full 436-test live suite + randomized installed vision + read-only real Poco ADB capture + installed Gate-5 visual-navigation probe.
- Preserve atomic install, backup, rollback, manifest sealing, and Echo read-only scope.

## Phone semantics
The capability-update phone checks are intentionally read-only. `adb exec-out screencap`, `dumpsys window`, and `uiautomator dump/cat` do not visibly navigate the phone. The final Echo autonomous certification task is separate; that later run will perform visible taps/swipes and the user must leave the phone untouched during it.

## Success
Only `GOAL_ACHIEVED=YES` with the sealed R7 target release is success.
