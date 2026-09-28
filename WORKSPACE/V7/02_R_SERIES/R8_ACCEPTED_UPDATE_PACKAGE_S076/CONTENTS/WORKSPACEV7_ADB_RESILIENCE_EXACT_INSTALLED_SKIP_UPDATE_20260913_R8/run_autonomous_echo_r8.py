from __future__ import annotations

import argparse
import hashlib
import inspect
import json
import os
import re
import subprocess
import sys
import time
import traceback
from pathlib import Path
from typing import Any, Mapping, Sequence

EXPECTED_R7_RELEASE = "AI-ENGINEERING-WORKSPACE-V7-ADB-RESILIENCE-EXACT-INSTALLED-SKIP-SMALL-UPDATE-20260913-R8"
EXPECTED_R7_MANIFEST_SHA256 = "4f2f4fbecfa100ac759dbce3b74ec717de4d438b3058a2103bac57213644dc34"
EXPECTED_SERIAL = "IRK7QGBEMB4D4XAE"
EXPECTED_PACKAGE = "iad1tya.echo.music.debug"
EXPECTED_COMPONENT = "iad1tya.echo.music.debug/iad1tya.echo.music.MainActivityAlias"
EXPECTED_ECHO_HEAD = "6f2113af37cfda332050fd48299fa1aa6ea15a0a"
EXPECTED_APK_SHA256 = "1c8840006ebe629d001f54cea6ba0891ba793b9d8932f714c5c4f941cafccf87"
EXPECTED_APK_SIZE = 75959247
EXPECTED_VERSION_NAME = "5.2.22"
EXPECTED_VERSION_CODE = "516"
DEFAULT_NAV_MODEL_CALL_LIMIT = 12


class _Tee:
    def __init__(self, *streams):
        self.streams = streams

    def write(self, data: str):
        for stream in self.streams:
            stream.write(data)
        return len(data)

    def flush(self):
        for stream in self.streams:
            stream.flush()


def utc_now() -> str:
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).isoformat()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    staged = path.with_name(path.name + ".tmp")
    staged.write_text(
        json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True, default=str) + "\n",
        encoding="utf-8",
    )
    os.replace(staged, path)


def git_output(root: Path, *args: str, binary: bool = False):
    result = subprocess.run(
        ["git", "-C", str(root), *args],
        capture_output=True,
        check=False,
        timeout=90,
    )
    if result.returncode != 0:
        stderr = result.stderr.decode("utf-8", "replace") if isinstance(result.stderr, bytes) else result.stderr
        raise RuntimeError(f"Git command failed: {args} | {stderr}")
    if binary:
        return result.stdout
    if isinstance(result.stdout, bytes):
        return result.stdout.decode("utf-8", "replace").strip()
    return result.stdout.strip()


def configure_imports(workspace_root: Path) -> None:
    text = str(workspace_root)
    if text not in sys.path:
        sys.path.insert(0, text)



def verify_visual_runtime_dependencies(output_root: Path) -> Mapping[str, Any]:
    """Fail before ADB/device control if the launch interpreter lacks R8 visual dependencies."""
    record: dict[str, Any] = {
        "schema": "echo-r7-visual-runtime-preflight-1",
        "created_utc": utc_now(),
        "python_executable": sys.executable,
        "python_version": sys.version,
        "status": "CHECKING",
    }
    try:
        import cv2  # type: ignore
        import numpy as np  # type: ignore
        from PIL import Image  # type: ignore
        import PIL  # type: ignore
        record.update({
            "status": "PASS",
            "opencv_version": getattr(cv2, "__version__", "unknown"),
            "numpy_version": getattr(np, "__version__", "unknown"),
            "pillow_version": getattr(PIL, "__version__", "unknown"),
            "pil_image_module": getattr(Image, "__name__", "PIL.Image"),
        })
        write_json(output_root / "VISUAL_RUNTIME_PRECHECK.json", record)
        return record
    except Exception as exc:
        record.update({
            "status": "FAIL",
            "error_type": type(exc).__name__,
            "error": str(exc),
        })
        write_json(output_root / "VISUAL_RUNTIME_PRECHECK.json", record)
        raise RuntimeError(
            "The Python interpreter launching the autonomous verifier lacks the visual dependencies that R7 requires. "
            f"interpreter={sys.executable!r}; original={type(exc).__name__}: {exc}"
        ) from exc

def verify_r7_release_and_capability(workspace_root: Path) -> Mapping[str, Any]:
    configure_imports(workspace_root)
    from workspace.release_verify import verify_release
    from workspace.echo_device_verify import LocalModelEchoNavigationPlanner, EchoAutonomousVerifier
    from workspace.device_verify import DeviceVerifier
    from workspace.constants import (
        ECHO_AUTONOMOUS_BASELINE_DEVICE_CRITERION,
        SUPPORTED_ECHO_AUTONOMOUS_DEVICE_CRITERIA,
    )

    release = verify_release(workspace_root)
    if release.get("release_id") != EXPECTED_R7_RELEASE:
        raise RuntimeError(
            f"Live Workspace release mismatch: expected {EXPECTED_R7_RELEASE}, got {release.get('release_id')}."
        )
    if str(release.get("manifest_sha256", "")).casefold() != EXPECTED_R7_MANIFEST_SHA256:
        raise RuntimeError(
            "Live Workspace R7 manifest seal mismatch; refusing real-device control."
        )
    if ECHO_AUTONOMOUS_BASELINE_DEVICE_CRITERION not in SUPPORTED_ECHO_AUTONOMOUS_DEVICE_CRITERIA:
        raise RuntimeError("R8 no longer supports the sealed Echo autonomous baseline criterion.")

    planner_source = inspect.getsource(LocalModelEchoNavigationPlanner.plan)
    if 'purpose="visual"' not in planner_source or 'images=[screenshot_bytes]' not in planner_source:
        raise RuntimeError("R8 planner is not the native screenshot-visual route expected by this harness.")
    nav_source = inspect.getsource(EchoAutonomousVerifier._model_guided_navigation)
    if 'screenshot_evidence' not in nav_source or 'screenshot_sha256' not in nav_source:
        raise RuntimeError("R7 autonomous navigation does not persist screenshot provenance as expected.")
    device_source = inspect.getsource(DeviceVerifier._run_step)
    if 'echo_autonomous_verification' not in device_source:
        raise RuntimeError("R7 DeviceVerifier does not expose the autonomous Echo verification action.")
    return release


def verify_echo_preimage(echo_root: Path, apk: Path) -> Mapping[str, Any]:
    if not echo_root.is_dir():
        raise RuntimeError(f"Echo repository is missing: {echo_root}")
    head = git_output(echo_root, "rev-parse", "HEAD").casefold()
    if head != EXPECTED_ECHO_HEAD:
        raise RuntimeError(f"Echo HEAD mismatch: expected {EXPECTED_ECHO_HEAD}, got {head}.")
    status = git_output(echo_root, "status", "--porcelain=v2", "-z", binary=True)
    if status:
        raise RuntimeError("Echo Git worktree is not clean. This verification-only replay will not guess around local changes.")
    if not apk.is_file():
        raise RuntimeError(f"Exact completed-task APK is missing: {apk}")
    actual_size = apk.stat().st_size
    actual_sha = sha256_file(apk)
    if actual_size != EXPECTED_APK_SIZE or actual_sha.casefold() != EXPECTED_APK_SHA256:
        raise RuntimeError(
            "Exact completed-task APK identity mismatch: "
            f"size={actual_size} sha256={actual_sha}."
        )
    return {
        "echo_root": str(echo_root),
        "echo_head": head,
        "echo_clean": True,
        "apk_path": str(apk),
        "apk_size_bytes": actual_size,
        "apk_sha256": actual_sha,
    }


def wait_for_exact_device(adb_path: Path, timeout_seconds: int = 1800) -> None:
    subprocess.run([str(adb_path), "start-server"], check=False, timeout=30)
    started = time.monotonic()
    deadline = started + timeout_seconds
    last_state = None
    last_notice = -10.0
    while time.monotonic() < deadline:
        result = subprocess.run(
            [str(adb_path), "devices", "-l"],
            capture_output=True,
            text=True,
            check=False,
            timeout=30,
        )
        state = "missing"
        for raw in result.stdout.splitlines():
            parts = raw.split()
            if parts and parts[0] == EXPECTED_SERIAL:
                state = parts[1] if len(parts) > 1 else "unknown"
                break
        if state == "device":
            policy = subprocess.run(
                [str(adb_path), "-s", EXPECTED_SERIAL, "shell", "dumpsys", "window", "policy"],
                capture_output=True,
                text=True,
                check=False,
                timeout=30,
            ).stdout
            locked = bool(re.search(
                r"(?:isStatusBarKeyguard|mShowingLockscreen|showing|mDreamingLockscreen)=?\s*(?:true|1)",
                policy,
                re.I,
            ))
            state = "device-locked" if locked else "device-ready"
        elapsed = time.monotonic() - started
        if state != last_state or elapsed - last_notice >= 10.0:
            instruction = {
                "missing": "connect the exact Poco with the data cable",
                "unauthorized": "accept USB-debugging authorization on the Poco",
                "offline": "reconnect the cable and restore ADB",
                "device-locked": "manually unlock the Poco, then PUT IT DOWN",
                "device-ready": "READY — do not touch the phone; autonomous control is starting",
            }.get(state, "resolve the displayed ADB state")
            print(f"[PHONE WAIT] elapsed={elapsed:.0f}s state={state}; {instruction}.", flush=True)
            last_state = state
            last_notice = elapsed
        if state == "device-ready":
            return
        time.sleep(5)
    raise RuntimeError(
        f"Exact Poco {EXPECTED_SERIAL} did not become connected, authorized, and unlocked within {timeout_seconds} seconds."
    )


def build_visual_navigation_planner(workspace_root: Path, output_root: Path, max_calls: int):
    from workspace.configuration import build_provider_router, load_workspace_config
    from workspace.echo_device_verify import LocalModelEchoNavigationPlanner

    config_path = workspace_root / "examples" / "config" / "workspace.local-ollama.json"
    if not config_path.is_file():
        raise RuntimeError(f"Local-model config missing: {config_path}")
    config = load_workspace_config(config_path)
    router = build_provider_router(config)
    delegate = LocalModelEchoNavigationPlanner(router)

    class ResourceBoundedVisualPlanner:
        def __init__(self, inner, limit: int):
            self.inner = inner
            self.limit = limit
            self.calls = 0

        def plan(self, *, goal, state, history, call_dir):
            if self.calls >= self.limit:
                write_json(
                    output_root / "NAVIGATION_RESOURCE_LIMIT.json",
                    {
                        "schema": "echo-r7-navigation-resource-limit-1",
                        "created_utc": utc_now(),
                        "max_visual_model_calls": self.limit,
                        "completed_visual_model_calls": self.calls,
                        "goal": dict(goal),
                        "status": "BLOCKED",
                    },
                )
                return {
                    "status": "BLOCKED",
                    "screen_domain": "resource-limit",
                    "action": "NONE",
                    "node_id": -1,
                    "reason": f"Harness resource ceiling reached after {self.limit} visual navigation decisions.",
                    "confidence": "HIGH",
                    "strategy_status": "BLOCKED",
                    "target_match": "UNCERTAIN",
                    "observed_target_name": "",
                    "observed_target_kind": "",
                    "observed_target_state": "",
                }
            self.calls += 1
            print(
                f"[VISION NAV] model decision {self.calls}/{self.limit}: exact persisted screenshot bytes -> R7 visual route.",
                flush=True,
            )
            return self.inner.plan(goal=goal, state=state, history=history, call_dir=call_dir)

    planner = ResourceBoundedVisualPlanner(delegate, max_calls)
    write_json(
        output_root / "R7_VISUAL_NAVIGATION_PLANNER.json",
        {
            "schema": "echo-r7-live-visual-navigation-planner-1",
            "created_utc": utc_now(),
            "config": str(config_path),
            "route": "visual",
            "purpose": "visual",
            "brain": "qwen3.5 native screenshot vision through installed R8 router",
            "executor": "deterministic validated ADB actions only",
            "max_visual_model_calls": max_calls,
            "status": "READY",
        },
    )
    return planner


def make_contract(echo_root: Path):
    from workspace.constants import ECHO_AUTONOMOUS_BASELINE_DEVICE_CRITERION
    from workspace.contracts import seal_contract, validate_contract
    from workspace.io_utils import sha256_file as workspace_sha256_file
    from workspace.models import ArtifactSpec, ContractTarget, DeviceStep, SealedContract
    from workspace.repository import GitRepository

    git_state = GitRepository(echo_root).inspect()
    if git_state.head.casefold() != EXPECTED_ECHO_HEAD:
        raise RuntimeError("Echo HEAD changed between preflight and contract sealing.")
    if git_state.status_porcelain:
        raise RuntimeError("Echo worktree changed between preflight and contract sealing.")
    target_rel = "app/src/main/kotlin/com/music/echo/MainActivity.kt"
    target_hash = workspace_sha256_file(echo_root / target_rel)
    contract = SealedContract(
        protocol_version="7",
        contract_id="autonomous-echo-r7-verification-only-20260913",
        task_id="autonomous-echo-r7-verification-only-20260913",
        project_id="echo-music",
        project_root=str(echo_root),
        baseline_head=git_state.head,
        baseline_branch=git_state.branch,
        baseline_status_sha256=git_state.status_sha256,
        baseline_index_sha256=git_state.index_sha256,
        evidence_manifest_sha256="1" * 64,
        facts_sha256="2" * 64,
        decision_sha256="3" * 64,
        targets=[ContractTarget(
            path=target_rel,
            action="ADOPT",
            before_sha256=target_hash,
            candidate_relpath=None,
            after_sha256=target_hash,
            rationale_fact_ids=["verification-only-existing-commit"],
        )],
        approved_paths=[target_rel],
        build_wrapper=None,
        build_tasks=[],
        artifacts=[ArtifactSpec(
            relative_path="app/build/outputs/apk/arm64Foss/debug/app-arm64-foss-debug.apk",
            package_name=EXPECTED_PACKAGE,
            version_name=EXPECTED_VERSION_NAME,
            version_code=EXPECTED_VERSION_CODE,
            require_apk_metadata=True,
        )],
        desktop_checks=[
            "Exact completed-task APK identity is preflight-verified; this run performs no Echo build or source modification."
        ],
        device_steps=[
            DeviceStep("launch_activity", {"component": EXPECTED_COMPONENT}, True),
            DeviceStep(
                "echo_autonomous_verification",
                {
                    "project_id": "echo-music",
                    "component": EXPECTED_COMPONENT,
                    "criteria": [ECHO_AUTONOMOUS_BASELINE_DEVICE_CRITERION],
                    "verification_mode": "r7-native-vision-model-led-evidence-grounded-safe-executor",
                },
                True,
            ),
        ],
        require_device=True,
        documentation_targets=[],
        rollback_policy=(
            "Restore verifier-owned playback, Collector Mode, temporary source probe, and captured device display/power settings; "
            "do not modify Echo source or Git."
        ),
        goal_achieved_condition=[ECHO_AUTONOMOUS_BASELINE_DEVICE_CRITERION],
    )
    contract = seal_contract(contract)
    validate_contract(contract)
    return contract


def structured_failure_details(result: Any) -> dict[str, Any]:
    for check in getattr(result, "checks", []):
        if check.get("action") != "echo_autonomous_verification":
            continue
        product = check.get("result", {})
        return {
            "outcome_classification": product.get("outcome_classification"),
            "app_defect_candidates": product.get("app_defect_candidates", []),
            "source_or_applicability_blockers": product.get("source_or_applicability_blockers", []),
            "verifier_or_evidence_blockers": product.get("verifier_or_evidence_blockers", []),
            "verifier_owned_state_restored": product.get("verifier_owned_state_restored"),
        }
    return {}


def run_self_test(workspace_root: Path) -> int:
    release = verify_r7_release_and_capability(workspace_root)
    print("R8 AUTONOMOUS HARNESS SELF-TEST: PASS")
    print(json.dumps({"release": release, "purpose": "visual"}, indent=2, sort_keys=True, default=str))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--workspace-root", default=r"C:\Users\91939\Documents\Evidence Collection on Agent\WorkspaceV7")
    parser.add_argument("--echo-root", default=r"C:\Users\91939\Downloads\Echo-Music-main\Echo-Music-main")
    parser.add_argument("--apk")
    parser.add_argument("--output-root")
    parser.add_argument("--max-navigation-model-calls", type=int, default=DEFAULT_NAV_MODEL_CALL_LIMIT)
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()

    workspace_root = Path(args.workspace_root).resolve()
    if args.self_test:
        return run_self_test(workspace_root)
    echo_root = Path(args.echo_root).resolve()
    apk = Path(args.apk).resolve() if args.apk else (
        workspace_root
        / "runtime" / "tasks" / "echo-baseline-reconciliation-20260801-production-facts"
        / "execution" / "project" / "app" / "build" / "outputs" / "apk"
        / "arm64Foss" / "debug" / "app-arm64-foss-debug.apk"
    )
    if args.max_navigation_model_calls < 1 or args.max_navigation_model_calls > 30:
        raise RuntimeError("--max-navigation-model-calls must be between 1 and 30.")
    if args.output_root:
        output_root = Path(args.output_root).resolve()
    else:
        stamp = time.strftime("%Y%m%d-%H%M%S")
        output_root = Path.home() / "Desktop" / "AUTONOMOUS_ECHO_R8_FULL_GATE_EVIDENCE" / stamp
    output_root.mkdir(parents=True, exist_ok=False)
    console_log_path = output_root / "AUTONOMOUS_ECHO_R8_CONSOLE.log"
    console_log = console_log_path.open("a", encoding="utf-8", buffering=1)
    sys.stdout = _Tee(sys.__stdout__, console_log)
    sys.stderr = _Tee(sys.__stderr__, console_log)

    started = time.monotonic()
    summary: dict[str, Any] = {
        "schema": "autonomous-echo-r8-full-gate-1",
        "created_utc": utc_now(),
        "output_root": str(output_root),
        "console_log": str(console_log_path),
        "status": "RUNNING",
        "goal_achieved": False,
    }
    write_json(output_root / "RUN_START.json", summary)

    try:
        print("=" * 78)
        print("REAL AUTONOMOUS ECHO MUSIC R8 VERIFICATION")
        print("=" * 78)
        print("PHONE RULE: unlock the Poco, keep USB connected, then PUT THE PHONE DOWN.")
        print("The Workspace WILL visibly launch/tap/scroll Echo Music during this run.")
        print("Only touch the phone if Android itself shows a confirmation for the temporary source-probe install.")
        print("Do not play chess, scroll, press Back/Home, or interact with Echo until the terminal finishes.")
        print("This is verification-only: no Echo source or Workspace source will be modified.")
        print("=" * 78, flush=True)

        release = verify_r7_release_and_capability(workspace_root)
        preimage = verify_echo_preimage(echo_root, apk)
        runtime_dependencies = verify_visual_runtime_dependencies(output_root)
        summary["workspace_release"] = release
        summary["echo_preimage"] = preimage
        summary["visual_runtime_dependencies"] = runtime_dependencies
        summary["navigation_model_call_limit"] = args.max_navigation_model_calls
        write_json(output_root / "PRECHECK.json", summary)
        print("[PRECHECK] Exact installed R8 release: PASS")
        print("[PRECHECK] Exact Echo owner commit + clean worktree: PASS")
        print("[PRECHECK] Exact certified APK identity: PASS")
        print(f"[PRECHECK] Python visual runtime: PASS ({runtime_dependencies['python_executable']})")
        print("[PRECHECK] Pillow + NumPy + OpenCV imports: PASS")

        configure_imports(workspace_root)
        from workspace.device_verify import DeviceVerifier, RealADBTransport, find_adb

        sdk = Path(os.environ.get("LOCALAPPDATA", "")) / "Android" / "Sdk"
        adb_path = find_adb(str(sdk) if sdk.is_dir() else None)
        wait_for_exact_device(adb_path)

        planner = build_visual_navigation_planner(
            workspace_root,
            output_root,
            args.max_navigation_model_calls,
        )
        contract = make_contract(echo_root)
        write_json(output_root / "SEALED_VERIFICATION_CONTRACT.json", contract.__dict__)

        print("\n[PHONE CONTROL] STARTING NOW — DO NOT TOUCH THE PHONE.", flush=True)
        print("[PHONE CONTROL] Echo may be reinstalled over itself, launched, tapped, scrolled, played, stopped, and inspected.", flush=True)
        transport = RealADBTransport(adb_path, EXPECTED_SERIAL, log_dir=output_root / "adb")
        verifier = DeviceVerifier(
            transport,
            EXPECTED_SERIAL,
            output_root / "device",
            interactive=False,
            reconnect_timeout_seconds=600,
            echo_navigation_planner=planner,
        )
        result = verifier.verify(apk, contract)

        post_head = git_output(echo_root, "rev-parse", "HEAD").casefold()
        post_status = git_output(echo_root, "status", "--porcelain=v2", "-z", binary=True)
        post_release = verify_r7_release_and_capability(workspace_root)
        echo_unchanged = post_head == EXPECTED_ECHO_HEAD and not post_status
        workspace_unchanged = (
            post_release.get("release_id") == EXPECTED_R7_RELEASE
            and str(post_release.get("manifest_sha256", "")).casefold() == EXPECTED_R7_MANIFEST_SHA256
        )

        summary.update({
            "finished_utc": utc_now(),
            "elapsed_seconds": round(time.monotonic() - started, 3),
            "device_result": result.__dict__,
            "structured_failure_details": structured_failure_details(result),
            "echo_source_unchanged": echo_unchanged,
            "workspace_release_unchanged": workspace_unchanged,
            "post_workspace_release": post_release,
        })
        goal_achieved = bool(
            result.success
            and result.autonomous_verification
            and result.product_evidence_path
            and Path(result.product_evidence_path).is_file()
            and echo_unchanged
            and workspace_unchanged
            and result.autonomous_criteria == contract.goal_achieved_condition
        )
        summary["goal_achieved"] = goal_achieved
        summary["status"] = "PASS" if goal_achieved else "BLOCKED"
        write_json(output_root / "AUTONOMOUS_ECHO_R8_RESULT.json", summary)

        print("\n[PHONE CONTROL] FINISHED — you may use the phone again.", flush=True)
        print(f"EVIDENCE={output_root}")
        if goal_achieved:
            print("AUTONOMOUS_ECHO_R8: PASS")
            print("GOAL_ACHIEVED=YES")
            return 0
        print("AUTONOMOUS_ECHO_R8: BLOCKED")
        print("GOAL_ACHIEVED=NO")
        details = summary.get("structured_failure_details") or {}
        print("OUTCOME_CLASSIFICATION=" + str(details.get("outcome_classification") or "VERIFICATION_BLOCKED"))
        return 2
    except Exception as exc:
        summary.update({
            "finished_utc": utc_now(),
            "elapsed_seconds": round(time.monotonic() - started, 3),
            "status": "ERROR",
            "goal_achieved": False,
            "error_type": type(exc).__name__,
            "error": str(exc),
            "traceback": traceback.format_exc(),
        })
        try:
            write_json(output_root / "AUTONOMOUS_ECHO_R8_RESULT.json", summary)
        except Exception:
            pass
        print("\nAUTONOMOUS_ECHO_R8: ERROR", file=sys.stderr)
        print(f"EVIDENCE={output_root}", file=sys.stderr)
        print(f"ERROR={exc}", file=sys.stderr)
        raise


if __name__ == "__main__":
    raise SystemExit(main())
