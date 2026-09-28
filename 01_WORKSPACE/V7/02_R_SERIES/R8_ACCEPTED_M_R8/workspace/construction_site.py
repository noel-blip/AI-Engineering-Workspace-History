"""Plain-language owner worksite for the complete guarded Workspace session.

The worksite runs the same immutable release verification, offline tests, real local-model
acceptance, transactional installation, Echo read-only preflight, exact recovery, and real
baseline resume. Full technical output is preserved in a log; the main console shows only
concrete project actions and safe-stop explanations.
"""

from __future__ import annotations

import json
import locale
import os
import queue
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Iterable, Optional, Sequence

TASK_ID = "echo-baseline-reconciliation-20260801-production-facts"
INSTALLED_ROOT = Path(r"C:\Users\91939\Documents\Evidence Collection on Agent\WorkspaceV7")

_TEST_WORK = {
    "test_adopt_existing.py": "Checking that verified artwork and audio work can be kept without rewriting it.",
    "test_build_apk_faults.py": "Trying stale, broken, fake, and wrongly named APKs so none can pretend to be a fresh build.",
    "test_build_device.py": "Checking that build and phone failures stop the job before damage.",
    "test_configuration_release_init.py": "Checking that this toolbox contains only the approved local parts and launchers.",
    "test_device_faults.py": "Practicing phone disconnects, lock states, crashes, and exact setting restoration.",
    "test_evaluator_bundle.py": "Checking that the job cannot be called finished while proof is missing.",
    "test_file_evidence_boundaries.py": "Trying damaged, moved, binary, and escaped files to protect the evidence pile.",
    "test_gate4_contract_semantics.py": "Checking that unsafe plans and wrong line boundaries are rejected before work begins.",
    "test_gate4_implementation_capacity.py": "Checking that a huge source file is reduced to one safe repair window.",
    "test_gate4_implementation_protocol.py": "Checking that the repair worker can touch only the exact authorized file and line.",
    "test_gate4_required_target_completeness.py": "Checking that the four owner-required app pieces can never be reduced to a three-piece plan.",
    "test_git_contract_resume_faults.py": "Practicing power loss, interruption, rollback, and exact resume without losing work.",
    "test_io_contracts.py": "Checking that every planned file write matches its before-and-after seal.",
    "test_live_progress.py": "Checking that this construction view reports only real work and never invents progress.",
    "test_local_acceptance.py": "Rehearsing the local planner and repair worker with controlled practice jobs.",
    "test_orchestrator_integration.py": "Checking that inspection, planning, repair, build, evaluation, and closure connect safely.",
    "test_process_repository.py": "Checking isolated work copies, exact scope, and target-only commits.",
    "test_provider_process_faults.py": "Practicing local-worker stalls, timeouts, broken connections, and clean shutdown.",
    "test_providers_evidence.py": "Checking that workers receive only bounded, verified evidence and exact file identities.",
    "test_self_test_runner.py": "Checking that the safety crew cannot hide a failed or frozen check.",
}


def _rule() -> str:
    return "=" * 68


def _show(title: str, *lines: str) -> None:
    print()
    print(_rule())
    print(title)
    print(_rule())
    for line in lines:
        if line:
            print(line)
    print(flush=True)


def _friendly_line(kind: str, line: str, seen: set[str]) -> Optional[str]:
    stripped = line.strip()
    if not stripped:
        return None

    if stripped.startswith("[WORKSITE]"):
        return stripped

    if stripped.startswith("===== ") and stripped.endswith(" ====="):
        module = stripped[len("===== ") : -len(" =====")]
        message = _TEST_WORK.get(module)
        if message and module not in seen:
            seen.add(module)
            return f"    -> {message}"

    if "OFFLINE ACCEPTANCE: PASS" in stripped:
        return "    [DONE] Every safety rehearsal passed."

    if "basic probe started: model=qwen2.5-coder:14b" in stripped:
        return "    -> The local planner is waking up and checking a small repair map."
    if "production decision probe started" in stripped:
        return "    -> The planner is handling a real-sized evidence packet like the upcoming job."
    if "production facts probe started" in stripped:
        return "    -> The evidence reader is processing a dense real-sized page without dropping records."
    if "basic probe started: model=qwen3.5:9b-q4_K_M" in stripped:
        return "    -> The repair worker is practicing one tightly bounded line edit."
    if "LOCAL_MODEL_ACCEPTANCE: PASS" in stripped:
        return "    [DONE] Both local workers completed their practice jobs correctly."

    if "RUNTIME_PRESERVATION: PASS" in stripped:
        return "    [DONE] The job notebook, checkpoints, and evidence survived the toolbox swap exactly."
    if "INSTALLATION_ACCEPTANCE: PASS" in stripped:
        return "    [DONE] The new Workspace toolbox is installed and verified."
    if "Previous V7 backup preserved:" in stripped:
        return "    [SAFE] The previous toolbox is stored as a rollback copy."
    if "ECHO_READONLY_PREFLIGHT: PASS" in stripped:
        return "    [DONE] Echo Music was inspected without changing a single app file."
    if "OWNER_ACCEPTANCE: PASS" in stripped:
        return "    [DONE] The toolbox, local workers, installation, and read-only app inspection all passed."

    if stripped == "BASELINE_RECONCILIATION: READY_FOR_OWNER_APPROVAL":
        return "    [STOP] A new sealed repair plan is ready for independent owner inspection."
    if stripped == "BASELINE_RECONCILIATION: BLOCKED_OR_RESUMABLE":
        return "    [SAFE STOP] The real job paused safely and can resume after the exact blocker is corrected."
    if stripped == "BASELINE_RECONCILIATION: WAITING_FOR_DEVICE_VERIFICATION":
        return "    [PAUSED] The built app is waiting for the required phone checks."
    if stripped == "BASELINE_RECONCILIATION: FAILED":
        return "    [ROLLED BACK] The job failed and the safety system prevented an unverified closure."

    return None


def _last_failure_payload(text: str) -> Optional[dict]:
    """Return the last machine-readable failure object from one stage output."""

    decoder = json.JSONDecoder()
    candidates: list[dict] = []
    for index, character in enumerate(text):
        if character != "{":
            continue
        try:
            value, _ = decoder.raw_decode(text[index:])
        except (json.JSONDecodeError, TypeError):
            continue
        if isinstance(value, dict) and (
            value.get("success") is False
            or value.get("code")
            or str(value.get("verdict", "")).startswith("BLOCKED")
        ):
            candidates.append(value)
    return candidates[-1] if candidates else None


def _plain_failure_lines(kind: str, payload: Optional[dict]) -> list[str]:
    if not payload:
        return [
            "    [SAFE STOP] This stage returned a failure without a readable summary.",
            "    The exact raw output is preserved in the technical session log.",
            "    No later stage was allowed to start.",
        ]

    code = str(payload.get("code", "UNKNOWN_BLOCKER"))
    message = str(payload.get("message", "The stage did not pass.")).strip()
    details = payload.get("details", {}) if isinstance(payload.get("details"), dict) else {}
    lines = ["    [SAFE STOP] " + message]
    if kind == "recovery" and message == "Failed-DECIDE recovery evidence is incomplete.":
        lines = [
            "    [SAFE STOP] The cleanup gate looked for two old planning receipts at fixed paths,",
            "    but those per-attempt files were not present in the preserved task folder.",
            "    Nothing was archived or cleared; the app and completed inspection stayed untouched.",
        ]
    elif kind == "recovery" and "owner-checklist retry failure" in message:
        lines = [
            "    [SAFE STOP] The cleanup gate could not prove that this is the exact failed owner-checklist retry.",
            "    Nothing was archived or cleared; the app and completed inspection stayed untouched.",
        ]
    if details:
        readable = []
        for key in (
            "first_protocol_error_exists",
            "retry_boundary_error_exists",
            "state_attempt_present",
            "state_attempt",
            "request_bytes",
            "max_request_bytes",
            "request_sha256",
            "required_request_bytes",
            "required_max_request_bytes",
            "required_request_sha256",
            "required_request_sha256_any",
        ):
            if key in details:
                readable.append(f"{key}={details[key]}")
        if readable:
            lines.append("    Evidence: " + "; ".join(readable))
    lines.append(f"    Technical blocker: {code}")
    lines.append("    No later stage was allowed to start.")
    return lines


def _run_command(
    *,
    title: str,
    explanation: Sequence[str],
    command: Sequence[str],
    cwd: Path,
    raw_log,
    kind: str,
    heartbeat: str,
    allowed_returncodes: Iterable[int] = (0,),
    env: Optional[dict[str, str]] = None,
) -> int:
    _show(title, *explanation)
    raw_log.write(f"\n\n### {title}\n")
    raw_log.write("COMMAND: " + repr(list(command)) + "\n")
    raw_log.flush()

    child_env = os.environ.copy()
    if env:
        child_env.update(env)
    encoding = locale.getpreferredencoding(False) or "utf-8"
    process = subprocess.Popen(
        list(command),
        cwd=str(cwd),
        env=child_env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding=encoding,
        errors="replace",
        bufsize=1,
    )
    output_queue: queue.Queue[Optional[str]] = queue.Queue()

    def reader() -> None:
        assert process.stdout is not None
        try:
            for item in process.stdout:
                output_queue.put(item)
        finally:
            output_queue.put(None)

    threading.Thread(target=reader, name=f"worksite-{kind}", daemon=True).start()
    started = time.monotonic()
    last_visible = started
    seen: set[str] = set()
    captured: list[str] = []
    reader_done = False

    while not reader_done or process.poll() is None or not output_queue.empty():
        try:
            item = output_queue.get(timeout=1.0)
        except queue.Empty:
            item = ""
        if item is None:
            reader_done = True
        elif item:
            captured.append(item)
            raw_log.write(item)
            raw_log.flush()
            friendly = _friendly_line(kind, item, seen)
            if friendly:
                print(friendly, flush=True)
                last_visible = time.monotonic()
        now = time.monotonic()
        if process.poll() is None and now - last_visible >= 30.0:
            elapsed = int(now - started)
            print(f"    ... {heartbeat} ({elapsed}s elapsed)", flush=True)
            last_visible = now

    returncode = int(process.wait())
    raw_log.write(f"RETURN_CODE: {returncode}\n")
    raw_log.flush()
    if returncode not in set(int(item) for item in allowed_returncodes):
        print()
        payload = _last_failure_payload("".join(captured))
        for line in _plain_failure_lines(kind, payload):
            print(line)
    return returncode


def run() -> int:
    if os.name != "nt":
        print("This owner worksite launcher is intended for Windows.")
        return 2

    release_root = Path(__file__).resolve().parents[1]
    logs = release_root / "acceptance-logs"
    logs.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    session_log = logs / f"construction-site-{stamp}.log"

    _show(
        "ECHO MUSIC ENGINEERING WORKSITE",
        "TODAY'S JOB",
        "  1. Preserve the verified artwork registration, artwork extractor, and multichannel-audio fix.",
        "  2. Remove exactly one temporary high-refresh-rate diagnostic line.",
        "  3. Build nothing and touch no app file until a complete repair plan is independently reviewed.",
        "",
        "MAIN SAFETY RULE",
        "  The original Echo Music folder remains locked before owner approval.",
        "  Full technical evidence is saved separately while this window shows the physical work.",
        f"  Technical session log: {session_log}",
    )

    with session_log.open("w", encoding="utf-8", newline="\n") as raw_log:
        raw_log.write("Echo Music engineering construction-site raw session log\n")
        raw_log.write(f"Created: {datetime.now().astimezone().isoformat()}\n")
        raw_log.write(f"Release root: {release_root}\n")

        rc = _run_command(
            title="1/6 - CHECKING THE TOOLBOX AND REHEARSING EVERY SAFETY RAIL",
            explanation=(
                "The safety crew is trying bad files, bad plans, broken builds, phone failures,",
                "power loss, rollback, and resume. These are rehearsals; Echo Music is not being edited.",
            ),
            command=("cmd.exe", "/d", "/s", "/c", "RUN_OFFLINE_ACCEPTANCE.cmd"),
            cwd=release_root,
            raw_log=raw_log,
            kind="offline",
            heartbeat="the safety crew is still running failure and rollback drills",
        )
        if rc != 0:
            return rc

        rc = _run_command(
            title="2/6 - WAKING THE TWO LOCAL WORKERS",
            explanation=(
                "The planner and repair worker are completing real-sized practice jobs.",
                "This proves they can follow the sealed rules before the real app job is resumed.",
            ),
            command=("cmd.exe", "/d", "/s", "/c", "RUN_LOCAL_MODEL_ACCEPTANCE.cmd"),
            cwd=release_root,
            raw_log=raw_log,
            kind="models",
            heartbeat="the local workers are still completing their practice job",
        )
        if rc != 0:
            return rc

        rc = _run_command(
            title="3/6 - BUILDING A FRESH WORKSPACE TOOLBOX IN A TEMPORARY STAGING AREA",
            explanation=(
                "The new tools are copied into a temporary area, tested again, and only then installed.",
                "The durable task notebook and all completed evidence must survive byte-for-byte.",
            ),
            command=(
                "powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass",
                "-File", str(release_root / "installer" / "INSTALL_WORKSPACE_V7.ps1"),
            ),
            cwd=release_root,
            raw_log=raw_log,
            kind="install",
            heartbeat="the staged toolbox is still being tested before installation",
        )
        if rc != 0:
            return rc

        rc = _run_command(
            title="4/6 - LOOKING AT THE REAL ECHO MUSIC WORKSITE WITHOUT TOUCHING IT",
            explanation=(
                "The Workspace confirms the exact repository, four pending source pieces, Git state,",
                "build wrapper, and old APK. This is inspection only.",
            ),
            command=("cmd.exe", "/d", "/s", "/c", "RUN_ECHO_PREFLIGHT.cmd"),
            cwd=INSTALLED_ROOT,
            raw_log=raw_log,
            kind="preflight",
            heartbeat="the app folder is still being inspected without modification",
        )
        if rc != 0:
            return rc

        baseline_env = {
            "WORKSPACE_LIVE_VIEW": "1",
            "WORKSPACE_LIVE_STYLE": "construction",
        }
        rc = _run_command(
            title="5/6 - CLEARING ANY FAILED OR INCOMPLETE PLANNING DRAFT",
            explanation=(
                "The controller checks whether the previous attempt left an incomplete plan, failed planning transaction, false authorization claim, one hypothetical block, or the exact repeated hypothetical-review protocol stop.",
                "Only that unapproved DECIDE work is archived; the 49 checkpoints, 207 facts, Git state, and app bytes remain preserved.",
            ),
            command=(
                sys.executable,
                "main.py",
                "prepare-required-target-plan",
                "--config", r"examples\config\workspace.local-ollama.json",
                "--task", TASK_ID,
                "--reason",
                "The owner worksite proved either an incomplete four-piece seal, the exact failed owner-checklist retry, the exact false ADOPT-authorization claim, the exact hypothetical EmbeddedArtworkFetcher finding, or the exact repeated speculative-review protocol stop. Archive only that unapproved DECIDE work and redraw the same task with controller-owned exact criteria, deterministic four-target completeness, ADOPT files as hash-only context, and independent semantic review limited to candidate-authored changes.",
            ),
            cwd=INSTALLED_ROOT,
            raw_log=raw_log,
            kind="recovery",
            heartbeat="the previous planning attempt is still being verified before safe archival",
            env=baseline_env,
        )
        if rc != 0:
            return rc
        print("    [DONE] Any failed or incomplete planning draft was archived; the completed inspection remains intact.", flush=True)
        rc = _run_command(
            title="6/6 - RESUMING THE REAL JOB AT THE PLANNING TABLE",
            explanation=(
                "Now you will watch the planner choose the exact pieces, the repair worker prepare a safe copy,",
                "a second inspector compare it, and the Workspace stop before owner approval.",
            ),
            command=("cmd.exe", "/d", "/s", "/c", "RUN_ECHO_BASELINE_RECONCILIATION.cmd"),
            cwd=INSTALLED_ROOT,
            raw_log=raw_log,
            kind="baseline",
            heartbeat="the real repair plan is still being prepared; the original app remains locked",
            allowed_returncodes=(0, 10, 11, 20, 30),
            env=baseline_env,
        )

    _show(
        "WORKSITE SESSION FINISHED",
        f"Technical session log: {session_log}",
        "The original Echo Music folder was not eligible for modification without owner approval.",
        "Send the visible output and, only when requested, the technical log for exact diagnosis.",
    )
    return rc


if __name__ == "__main__":
    raise SystemExit(run())
