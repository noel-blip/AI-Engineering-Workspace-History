ECHO FACTORY V4.1.7 - TARGETED TWO-BUG CLOSURE
================================================

Purpose
-------
Close only the two V4.1 harness defects without rerunning already-proven expensive work:

1. Cline evaluator bug
   - V4.1 used result.text after standalone Agent.run().
   - Exact pinned Cline source defines AgentRunResult.outputText.
   - V4.1.7 certifies the preserved real read_probe tool execution from the sealed V4.1 return.
   - It does NOT rerun the basic Cline canary.
   - It then runs the actual Cline agents-squad child session + handoff mechanism.

2. Hermes sparse-checkout bug
   - V4.1 reused an exact-SHA checkout that was too sparse for Hermes' own probe.
   - V4.1.7 never modifies that old checkout.
   - It creates a fresh capability-shaped sparse checkout at the exact Hermes pin and verifies all required paths before execution.
   - It runs Hermes' own evals/delegation_group_schema/probe.py with the required arguments.

Regression strategy copied from the accepted AI Engineering Workspace
---------------------------------------------------------------------
Before live donor work, V4.1.7:
- verifies this package's sealed file manifest;
- runs every V4.1.7 unit-test module in a fresh Python process;
- runs the CURRENT installed Workspace release verifier;
- runs the CURRENT installed Workspace COMPLETE isolated self-test suite (whatever its current test count is);
- requires the Workspace fingerprint to remain unchanged during that suite;
- uses Windows Job Objects/process-tree termination for long subprocesses;
- keeps Echo Music and Workspace read-only and compares exact before/after fingerprints;
- fails closed on any gate failure.

Already-proven work intentionally NOT rerun
-------------------------------------------
- Pi subagent runtime
- Claude Code source audit
- Clawd runtime/source audit
- basic Cline structured-tool canary

Run
---
Double-click:
  RUN_FACTORY_V4_1_7.cmd

Success behavior:
- live CMD progress/heartbeat is visible;
- return ZIP + sidecar are created;
- Windows Explorer opens with the return ZIP selected;
- CMD closes after a short visible success delay.

Failure behavior:
- Explorer opens the Factory output folder / available return ZIP;
- CMD remains open with PAUSE so the failure cannot silently disappear.

Expected return:
  %USERPROFILE%\Documents\PI_FACTORY_TEST\RETURN_TO_CHATGPT_FACTORY_V4_1_7.zip
  %USERPROFILE%\Documents\PI_FACTORY_TEST\RETURN_TO_CHATGPT_FACTORY_V4_1_7.zip.sha256

3. Workspace executable-root resolution defect
   - V4.1.1 correctly protected the historical Agent container but incorrectly assumed that container itself was the executable release root.
   - V4.1.7 discovers release-shaped candidates only under the two historically used Workspace containers.
   - Each candidate must contain main.py, tests, WORKSPACE_STATUS.json, RELEASE_MANIFEST.json, workspace/self_test.py, and workspace/release_verify.py.
   - Every candidate must pass its own exact verify-release gate with bytecode generation disabled.
   - If multiple exact releases exist, generated runtime/activity evidence selects the active installation; an exact tie blocks rather than guesses.
   - The selected root is sealed in WORKSPACE_ROOT_RESOLUTION.json before its complete current test suite runs.


V4.1.7 exact resume addition
----------------------------
V4.1.2 correctly resolved the actual R8 Workspace and ran its complete discovery,
but one whole test module could not import because the host Python lacked PIL.
The return evidence proves 378 reported tests with exactly one synthetic failed
import test; the sealed test module contains 62 real tests, so the exact full
suite for this release is 439.

V4.1.7 does NOT weaken or skip that module. It:
1. seals/certifies the V4.1.2 failure and sidecar/member hashes;
2. resolves and release-verifies the same Workspace;
3. derives the exact complete count from the preserved failure + sealed source;
4. probes PIL/numpy/cv2 in the owner's current Python;
5. installs only missing names from a closed exact-pinned allowlist into the
   current run's WORKSPACE_TEST_DEPS directory using pip --target, --no-deps,
   and --only-binary (no global or Workspace install);
6. proves the owner Python import state is unchanged;
7. reruns the COMPLETE Workspace suite under that isolated overlay and requires
   exact full count + zero failing modules + unchanged Workspace bytes;
8. only then resumes Hermes and Cline agent-runtime closure.

This acceptance overlay diagnoses code regression separately from a pre-existing
host dependency gap. It does not claim the installed Workspace's default Python
environment has been permanently repaired.

V4.1.7 correction: Windows CRLF evidence parser
-------------------------------------------------
V4.1.3 stopped before dependency repair because its preserved V4.1.2 module-result
parser was newline-fragile. Workspace self-test evidence was emitted with Windows
CRLF, but the parser anchored `timed_out=...$` against the raw blob and therefore
parsed zero MODULE RESULT rows. V4.1.7 uses splitlines()+fullmatch so CRLF and LF
produce identical records. No prior agent/runtime capability is removed or weakened.

Construction acceptance replays the patched parser against the exact preserved
V4.1.2 return and requires 26 module receipts with exactly one failure:
test_echo_autonomous_device.py, returncode=1, timed_out=false.


V4.1.7 targeted closure
-----------------------
This run preserves the successful V4.1.4 evidence, including the complete 439/439 Workspace regression result, then reruns the current complete Workspace gate before any donor runtime work.

Hermes:
- V4.1.4 proved delegate_tool imports after isolated dependencies, but the official offline probe failed on Windows because the probe clears the process environment before importing asyncio/_overlapped.
- V4.1.7 copies the exact pinned official probe into the run directory and applies one Windows-only compatibility adapter that preserves only Windows OS bootstrap variables (SystemRoot/windir/ComSpec/TEMP/TMP/PATH/PATHEXT) while keeping HOME and HERMES_HOME redirected to the fresh temporary profile.
- Original donor bytes are hash-checked unchanged.
- The adapted probe still forbids network access and performs zero model calls.
- Passing this stage proves the official delegate_task schema/assembly probe on Windows. It is NOT a live Hermes child-model runtime claim.

Cline:
- The V4.1.4 agents-squad background plugin result is preserved exactly as PARTIAL runtime: handoff roundtrip PASS, traversal rejection PASS, child session start PASS, but the background child did not reach completion within the bounded window.
- V4.1.7 does not waste another long agents-squad background run.
- It tests Cline's built-in createSpawnAgentTool/delegated-agent mechanism instead, with a qwen3.5 child restricted to one custom read_probe tool.
- Success requires real child creation, real child tool execution, exact hidden secret recovery, and completed child result.
- The example agents-squad background plugin is not promoted to PASS unless separately proven later.

No Pi, Claude Code, Clawd, or basic Cline canary model rerun occurs.

V4.1.7 exact scope
------------------
- Runs the package regression suite.
- Resolves and release-verifies the exact installed Workspace.
- Executes the complete Workspace suite and requires exactly 439/439 PASS under the same isolated visual-dependency overlay; no global dependency install.
- Certifies the sealed V4.1.5 ZIP/sidecar/member hashes and promotes Cline createSpawnAgentTool only from preserved runtime evidence. Cline is NOT rerun.
- Fetches Hermes at exact pin 1e4952ddba1bc585416ad43438d60183380035cd.
- Generates the Windows-only probe adapter using real newlines.
- Requires: exact one anchor replacement, donor unchanged, no literal backslash-n in the inserted block, AST parse PASS, and a separate python -m py_compile PASS BEFORE adapter execution.
- Requires Windows asyncio/_overlapped minimized-environment preflight PASS.
- Runs Hermes' official delegation_group_schema offline probe with zero model calls.
- Protects Echo Music and the complete Workspace container byte-for-byte.

GOAL_ACHIEVED is true only when every gate above passes.

V4.1.7 targeted closure:
- Preserves V4.1.6 Cline createSpawnAgentTool runtime PASS without rerun.
- Certifies the exact V4.1.6 Hermes blocker: tiktoken o200k_base attempted network after the official probe had already disabled network.
- Fetches the exact public o200k_base asset before the offline boundary and requires SHA-256 446a9538cb6c348e3516120d7c08b09f57c36495e2acfffe59a5bf8b0cfb1a2d.
- Seeds tiktoken's default run-local TEMP/data-gym-cache cache using the exact SHA-1 URL key.
- Proves tiktoken loads o200k_base with socket.connect denied before launching the official Hermes probe.
- Redirects USERPROFILE/APPDATA/LOCALAPPDATA to the same fresh temporary Hermes home on Windows; no real user profile is exposed.
- Keeps the official pinned Hermes probe source untouched and still requires model_calls=0 plus repeated schema assembly byte stability.
