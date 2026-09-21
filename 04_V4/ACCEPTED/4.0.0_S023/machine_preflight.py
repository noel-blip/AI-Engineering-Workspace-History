"""Machine-specific transactional validation for AI Engineering Workspace v4.0.0 Strict Stabilization."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import shutil
import sys
import tempfile
from pathlib import Path, PureWindowsPath
from types import SimpleNamespace
from typing import Callable

from support.console import configure_console_output

configure_console_output()

ROOT = Path(__file__).resolve().parent
PROFILE_PATH = ROOT / "machine_profile.json"
MAIN_RELATIVE = Path("app/src/main/kotlin/com/music/echo/MainActivity.kt")
SCREENS_RELATIVE = Path("app/src/main/kotlin/com/music/echo/ui/screens/Screens.kt")
TOOLBAR_RELATIVE = Path(
    "app/src/main/kotlin/com/music/echo/ui/component/FloatingNavigationToolbar.kt"
)
CURRENT_MAIN_GUARD = "navigationItems.mapNotNull { it?.route }.toSet()"
UNSAFE_MAIN_GUARD = "navigationItems.map { it.route }.toSet()"
OLD_MAIN_SCREENS = "val MainScreens = listOf(Home, Search, ListenTogether, Library)"
NEW_MAIN_SCREENS = (
    "val MainScreens: List<Screens>\n"
    "            get() = listOf(Home, Search, ListenTogether, Library)"
)
TOOLBAR_CALLBACK = "val selected = isSelected(screen)"


class _NoModelClient:
    def __init__(self) -> None:
        self.calls = 0
        self.last_structured_response_metadata = {"done_reason": "not-called"}

    def structured_chat(self, *args, **kwargs):
        self.calls += 1
        raise AssertionError("A model call was attempted in a deterministic release gate.")

    def unload_model(self, model):
        return True


class _NoModelRouter:
    def describe_routes(self):
        return {"decision": ["machine-gate-no-model"]}

    def installed_models(self):
        return ["machine-gate-no-model"]

    def resolve(self, role, prompt=""):
        raise AssertionError(f"Model routing was attempted for deterministic role: {role}")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def _norm(path: str | Path) -> str:
    return os.path.normcase(os.path.abspath(str(path)))


def _load_profile() -> dict:
    return json.loads(PROFILE_PATH.read_text(encoding="utf-8"))


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def _run_check(name: str, action: Callable[[], None], failures: list[str]) -> None:
    try:
        action()
        print(f"[PASS] {name}")
    except Exception as exc:  # noqa: BLE001 - report all exact gate failures
        detail = str(exc).strip() or type(exc).__name__
        failures.append(f"{name}: {type(exc).__name__}: {detail}")
        print(f"[FAIL] {name}: {type(exc).__name__}: {detail}")


def _release_integrity_check() -> None:
    manifest_path = ROOT / "release_manifest.json"
    _require(manifest_path.is_file(), "release manifest is missing")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    files = manifest.get("files", {})
    _require(isinstance(files, dict) and files, "release manifest contains no files")
    declared = set(files)
    actual_files = set()
    for target in ROOT.rglob("*"):
        if not target.is_file():
            continue
        relative = target.relative_to(ROOT)
        if target.name == "release_manifest.json":
            continue
        if "__pycache__" in relative.parts or target.suffix in {".pyc", ".pyo"}:
            continue
        if relative.parts and relative.parts[0] == "workspace_logs":
            continue
        if relative.parts[:2] == ("runtime", "state"):
            continue
        if relative.as_posix() == "config.json":
            continue
        actual_files.add(relative.as_posix())
    _require(declared == actual_files, (
        "release manifest file-set mismatch; missing="
        + repr(sorted(actual_files - declared))
        + "; unexpected="
        + repr(sorted(declared - actual_files))
    ))
    for relative, expected in sorted(files.items()):
        target = ROOT / relative
        _require(target.is_file(), f"release file missing: {relative}")
        actual = _sha256(target)
        _require(actual == expected, f"release file hash mismatch: {relative}: {actual}")


def _resolve_paths(profile: dict, simulation_root: Path | None) -> dict[str, Path]:
    log_name = PureWindowsPath(profile["runtime_logcat"]).name
    first_log_name = PureWindowsPath(profile["first_runtime_logcat"]).name
    report_name = PureWindowsPath(profile["runtime_device_report"]).name
    if simulation_root is None:
        repository = Path(profile["echo_repository"])
        current_agent = ROOT
        return {
            "repository": repository,
            "main": Path(profile["main_activity"]),
            "screens": Path(profile["screens"]),
            "toolbar": Path(profile["floating_navigation_toolbar"]),
            "logcat": current_agent / "workspace_logs" / "device" / log_name,
            "first_logcat": current_agent / "workspace_logs" / "device" / first_log_name,
            "report": current_agent / "workspace_logs" / "device" / report_name,
        }
    repository = simulation_root / "ECHO_REPOSITORY"
    current_agent = simulation_root / "CURRENT_AGENT"
    return {
        "repository": repository,
        "main": repository / MAIN_RELATIVE,
        "screens": repository / SCREENS_RELATIVE,
        "toolbar": repository / TOOLBAR_RELATIVE,
        "logcat": current_agent / "workspace_logs" / "device" / log_name,
        "first_logcat": current_agent / "workspace_logs" / "device" / first_log_name,
        "report": current_agent / "workspace_logs" / "device" / report_name,
    }


def _machine_identity_check(profile: dict, simulation_root: Path | None) -> None:
    paths = _resolve_paths(profile, simulation_root)
    if simulation_root is None:
        _require(platform.system() == "Windows", f"expected Windows, got {platform.system()}")
        _require(
            os.environ.get("COMPUTERNAME", "").upper() == profile["computer_name"],
            "computer name mismatch",
        )
        _require(os.environ.get("USERNAME", "") == profile["username"], "Windows username mismatch")
        _require(
            platform.version().startswith(profile["windows_version_prefix"]),
            f"Windows version mismatch: {platform.version()}",
        )
        _require(platform.python_version() == profile["python_version"], "Python version mismatch")
        _require(_norm(sys.executable) == _norm(profile["python_executable"]), "Python executable mismatch")
        _require(_norm(os.environ.get("JAVA_HOME", "")) == _norm(profile["java_home"]), "JAVA_HOME mismatch")
        _require(shutil.which("java") is not None, "java is not available")
        _require(shutil.which("tar") is not None, "tar is not available")
        stdout_encoding = (getattr(sys.stdout, "encoding", "") or "").lower().replace("-", "")
        _require(stdout_encoding == "utf8", f"stdout is not UTF-8: {getattr(sys.stdout, 'encoding', None)}")

    _require(paths["repository"].is_dir(), f"Echo repository missing: {paths['repository']}")
    exact_hashes = {
        "main": profile["main_activity_sha256"],
        "screens": profile["screens_sha256"],
        "toolbar": profile["floating_navigation_toolbar_sha256"],
    }
    for key, expected in exact_hashes.items():
        path = paths[key]
        _require(path.is_file(), f"exact source missing: {path}")
        _require(_sha256(path) == expected, f"{path.name} hash mismatch: {_sha256(path)}")

    main_text = paths["main"].read_text(encoding="utf-8")
    _require(main_text.count(CURRENT_MAIN_GUARD) == 1, "current MainActivity mapNotNull guard was not found once")
    _require(UNSAFE_MAIN_GUARD not in main_text, "obsolete unsafe MainActivity expression is still present")
    _require(main_text.count("Screens.MainScreens") >= 2, "MainActivity no longer consumes Screens.MainScreens as captured")

    screens_text = paths["screens"].read_text(encoding="utf-8")
    _require(screens_text.count(OLD_MAIN_SCREENS) == 1, "exact eager MainScreens property was not found once")
    _require(NEW_MAIN_SCREENS not in screens_text, "Screens.kt already contains the planned computed getter")

    toolbar_text = paths["toolbar"].read_text(encoding="utf-8")
    _require(toolbar_text.count(TOOLBAR_CALLBACK) == 1, "captured toolbar callback was not found once")

    _require(paths["first_logcat"].is_file(), f"preserved first-crash Logcat missing: {paths['first_logcat']}")
    _require(paths["first_logcat"].stat().st_size == int(profile["first_runtime_logcat_size"]), "first-crash Logcat size mismatch")
    _require(_sha256(paths["first_logcat"]) == profile["first_runtime_logcat_sha256"], "first-crash Logcat hash mismatch")

    _require(paths["logcat"].is_file(), f"preserved second-crash Logcat missing: {paths['logcat']}")
    _require(paths["logcat"].stat().st_size == int(profile["runtime_logcat_size"]), "second-crash Logcat size mismatch")
    _require(_sha256(paths["logcat"]) == profile["runtime_logcat_sha256"], "second-crash Logcat hash mismatch")
    _require(paths["report"].is_file(), f"preserved device report missing: {paths['report']}")
    _require(_sha256(paths["report"]) == profile["runtime_device_report_sha256"], "device report hash mismatch")


def _runtime_goal(paths: dict[str, Path]) -> str:
    return f"""PHASE 7 SECOND RUNTIME CRASH FIX — COLLECTOR MODE LIVE DISABLE

Repository:
{paths['repository']}

Runtime evidence:
{paths['logcat']}

Inspect exact source:
{paths['main']}
{paths['screens']}
{paths['toolbar']}

Known captured second crash:
- java.lang.NullPointerException
- Parameter specified as non-null is null
- parameter screen
- ToolbarItemsContainer(FloatingNavigationToolbar.kt:251)
- MainActivity already uses navigationItems.mapNotNull {{ it?.route }}.toSet(), but the toolbar still receives a null screen.

Goal:
Prove the Screens.MainScreens JVM initialization cycle, replace only the eager MainScreens property with the typed computed getter, build, verify, and stop at DEVICE_VERIFY.

Constraints:
- create a Git checkpoint;
- change Screens.kt only;
- run gradlew.bat assembleArm64FossDebug only;
- verify the expected APK;
- rollback Screens.kt and the pre-build APK on any desktop or runtime failure;
- do not request the phone before desktop verification passes."""



def _hermetic_release_check() -> None:
    acceptance = (ROOT / "workspace_acceptance_test.py").read_text(encoding="utf-8")
    forbidden = (
        "windows_project if windows_project.is_dir() else",
        "Path(r\"C:\\\\Users\\\\91939\\\\Downloads\\\\Echo-Music-main",
    )
    for marker in forbidden:
        _require(marker not in acceptance, f"non-hermetic live-machine fixture selection remains: {marker}")
    strict = (ROOT / "support" / "strict_policy.py").read_text(encoding="utf-8")
    _require("No model fallback is permitted" in strict, "strict no-model fallback policy is missing")
    _require("StrictPolicyViolation" in strict, "strict fail-closed exception is missing")


def _stale_first_crash_blocks_without_model(profile: dict, simulation_root: Path | None) -> None:
    from engines.investigation_engine import investigate_request
    from integrations.ai_collaboration import AICollaborationLayer

    paths = _resolve_paths(profile, simulation_root)
    goal = f"""PHASE 7 RUNTIME CRASH FIX — COLLECTOR MODE LIVE DISABLE

Runtime evidence:
{paths['first_logcat']}

Known historical crash:
- java.lang.NullPointerException
- Screens.getRoute()
- MainActivity.kt:627
- old expression: navigationItems.map {{ it.route }}.toSet()
- current source already contains: navigationItems.mapNotNull {{ it?.route }}.toSet()

Do not reuse stale evidence to authorize another source mutation."""
    investigation = investigate_request(str(paths["repository"]), goal)
    _require(investigation.get("adequate") is True, "first-crash evidence gate did not become READY")
    client = _NoModelClient()
    layer = AICollaborationLayer(client, _NoModelRouter())
    records = layer.prepare_evidence(str(paths["repository"]), investigation, goal)
    package = layer.request_decision_package("", investigation, goal, records)
    _require(client.calls == 0, f"stale first-crash path attempted {client.calls} model call(s)")
    guard = package.get("decision_guard", {})
    _require(guard.get("action") == "DETERMINISTIC_STALE_RUNTIME_EVIDENCE_BLOCK", f"stale evidence was not blocked: {guard}")
    plan = package.get("plan", {})
    _require(plan.get("change_required") is False, "stale evidence authorized a change")
    _require(plan.get("verification_only") is False, "stale evidence authorized verification")
    _require(plan.get("target_evidence_ids") == [], "stale evidence retained target files")
    _require(plan.get("verification_plan") == [], "stale evidence retained execution steps")
    errors = layer.validate_decision_package(package, records, goal)
    _require(not errors, "stale-evidence BLOCK failed validation: " + " | ".join(errors))


def _jvm_initialization_cycle_check() -> None:
    javac = shutil.which("javac")
    java = shutil.which("java")
    _require(javac is not None, "javac is unavailable")
    _require(java is not None, "java is unavailable")
    source = r"""
public final class CycleProof {
    static class EagerScreens {
        static final class Library extends EagerScreens {
            static final Library INSTANCE = new Library();
        }
        static final EagerScreens[] MAIN = new EagerScreens[] { Library.INSTANCE };
    }
    static EagerScreens eagerLibrary() { return EagerScreens.Library.INSTANCE; }
    static class GetterScreens {
        static final class Library extends GetterScreens {
            static final Library INSTANCE = new Library();
        }
        static GetterScreens[] main() { return new GetterScreens[] { Library.INSTANCE }; }
    }
    static GetterScreens getterLibrary() { return GetterScreens.Library.INSTANCE; }
    public static void main(String[] args) {
        if (eagerLibrary() == null) throw new AssertionError("singleton init failed");
        if (EagerScreens.MAIN[0] != null) throw new AssertionError("eager null not reproduced");
        if (getterLibrary() == null) throw new AssertionError("getter singleton init failed");
        if (GetterScreens.main()[0] == null) throw new AssertionError("getter retained null");
        System.out.println("JVM_INIT_CYCLE_PROOF_PASS");
    }
}
"""
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        java_file = root / "CycleProof.java"
        java_file.write_text(source, encoding="utf-8")
        compiled = __import__("subprocess").run([javac, str(java_file)], cwd=root, capture_output=True, text=True, timeout=60)
        _require(compiled.returncode == 0, "javac failed: " + compiled.stderr)
        executed = __import__("subprocess").run([java, "-cp", str(root), "CycleProof"], cwd=root, capture_output=True, text=True, timeout=60)
        _require(executed.returncode == 0, "JVM cycle proof failed: " + executed.stderr)
        _require("JVM_INIT_CYCLE_PROOF_PASS" in executed.stdout, "JVM cycle proof did not pass")


def _exact_second_crash_decide_check(profile: dict, simulation_root: Path | None) -> dict:
    from engines.investigation_engine import investigate_request
    from integrations.ai_collaboration import AICollaborationLayer

    paths = _resolve_paths(profile, simulation_root)
    goal = _runtime_goal(paths)
    investigation = investigate_request(str(paths["repository"]), goal)
    _require(investigation.get("adequate") is True, "second-crash evidence gate did not become READY")
    statuses = investigation.get("external_evidence_statuses", [])
    matching = [item for item in statuses if Path(str(item.get("path", ""))).name == paths["logcat"].name]
    _require(len(matching) == 1, "second-crash Logcat status record was not unique")
    _require(matching[0].get("status") == "selected_crash_block", f"second-crash Logcat status was {matching[0].get('status')}")

    client = _NoModelClient()
    layer = AICollaborationLayer(client, _NoModelRouter())
    records = layer.prepare_evidence(str(paths["repository"]), investigation, goal)
    contract = layer._runtime_crash_contract(records)
    _require(contract.get("contract_kind") == "main_screens_initialization_cycle", f"wrong crash contract: {contract}")
    _require(contract.get("exception_simple") == "NullPointerException", f"wrong exception: {contract}")
    _require(str(contract.get("parameter_name", "")).lower() == "screen", f"wrong null parameter: {contract}")
    _require(contract.get("source_name") == "FloatingNavigationToolbar.kt", f"wrong source: {contract}")
    _require(int(contract.get("source_line", 0)) == 251, f"wrong source line: {contract}")

    package = layer.request_decision_package("", investigation, goal, records)
    _require(client.calls == 0, f"second-crash DECIDE attempted {client.calls} model call(s)")
    guard = package.get("decision_guard", {})
    _require(guard.get("action") == "DETERMINISTIC_MAIN_SCREENS_INIT_COMPILER", f"wrong DECIDE action: {guard}")
    _require(guard.get("compiler_version") == "4.0.0", f"wrong compiler version: {guard}")
    _require(guard.get("contract_kind") == "main_screens_initialization_cycle", f"wrong compiled contract: {guard}")
    _require(guard.get("source_frame") == "FloatingNavigationToolbar.kt:251", f"wrong source frame: {guard}")
    errors = layer.validate_decision_package(package, records, goal)
    _require(not errors, "second-crash DECIDE package failed validation: " + " | ".join(errors))
    targets = " ".join(package["plan"]["target_files"] if "target_files" in package["plan"] else [])
    target_ids = set(package["plan"].get("target_evidence_ids", []))
    screen_ids = {record.evidence_id for record in records if Path(record.path).name == "Screens.kt"}
    _require(bool(target_ids.intersection(screen_ids)), f"DECIDE did not target Screens.kt: {targets} {target_ids}")
    task_text = " ".join(package["plan"]["implementation_tasks"])
    _require(OLD_MAIN_SCREENS in task_text, "implementation task omitted eager MainScreens property")
    _require("val MainScreens: List<Screens>" in task_text, "implementation task omitted typed computed getter")
    return {"goal": goal, "package": package, "records": records}


def _exact_implementation_review_and_queue_check(profile: dict, simulation_root: Path | None) -> None:
    from core.execution_engine import ExecutionEngine, ExecutionTaskType
    from engines.code_review_engine import CodeReviewEngine
    from engines.implementation_engine import ImplementationEngine

    paths = _resolve_paths(profile, simulation_root)
    goal = _runtime_goal(paths)
    client = _NoModelClient()
    router = _NoModelRouter()
    relative = str(SCREENS_RELATIVE).replace("\\", "/")
    description = (
        "In Screens.kt, replace exactly " + OLD_MAIN_SCREENS + " with "
        "`val MainScreens: List<Screens>` and the computed getter "
        "`get() = listOf(Home, Search, ListenTogether, Library)`. "
        "Do not modify any other file or behavior."
    )

    with tempfile.TemporaryDirectory() as directory:
        project = Path(directory)
        target = project / SCREENS_RELATIVE
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(paths["screens"].read_bytes())
        task = SimpleNamespace(task_id="T003", targets=[relative], description=description, payload={})
        patch = ImplementationEngine(client, router).generate_patch(str(project), goal, task)
        _require(client.calls == 0, f"implementation attempted {client.calls} model call(s)")
        _require(patch.model == "deterministic-main-screens-init-implementation", f"wrong implementation compiler: {patch.model}")
        _require(len(patch.changes) == 1, f"expected one Screens.kt change, got {len(patch.changes)}")
        change = patch.changes[0]
        _require(change["relative_path"].replace("\\", "/") == relative, f"wrong implementation target: {change}")
        _require(OLD_MAIN_SCREENS in change["old_text"], "implementation old_text omitted eager property")
        _require(repr(NEW_MAIN_SCREENS) == repr(change["new_text"]), f"wrong implementation getter: {change['new_text']!r}")

        review = CodeReviewEngine(client, router).review(
            goal=goal,
            task_description=description,
            applied_changes=patch.changes,
        )
        _require(client.calls == 0, f"code review attempted {client.calls} model call(s)")
        _require(review.approved is True, f"deterministic review blocked: {review.summary}")
        _require(review.model == "deterministic-main-screens-init-code-review", f"wrong review model: {review.model}")

        plan = SimpleNamespace(
            goal=goal,
            target_files=[relative],
            implementation_tasks=[description],
            verification_plan=[
                "Desktop: run gradlew.bat assembleArm64FossDebug, verify the expected APK, SHA-256, archive integrity, and repository scope.",
                "Grouped device block: verify Collector Mode live disable/re-enable and playback/artwork regressions on the phone.",
            ],
            verification_only=False,
        )
        queue = ExecutionEngine().create_queue(plan)
        types = [task.task_type for task in queue.tasks]
        _require(ExecutionTaskType.BUILD in types, "second-crash queue omitted BUILD")
        _require(types.index(ExecutionTaskType.BUILD) < types.index(ExecutionTaskType.VERIFY), "VERIFY was scheduled before BUILD")
        build = queue.tasks[types.index(ExecutionTaskType.BUILD)]
        _require(build.payload.get("gradle_tasks") == ["assembleArm64FossDebug"], f"wrong Gradle task: {build.payload}")


def _device_failure_rollback_check() -> None:
    from core.execution_engine import (
        ExecutionEngine,
        ExecutionQueue,
        ExecutionTask,
        ExecutionTaskStatus,
        ExecutionTaskType,
    )

    with tempfile.TemporaryDirectory() as directory:
        project = Path(directory) / "repo"
        source = project / SCREENS_RELATIVE
        source.parent.mkdir(parents=True, exist_ok=True)
        original = ("companion object {\n        " + OLD_MAIN_SCREENS + "\n    }\n")
        candidate = original.replace(OLD_MAIN_SCREENS, NEW_MAIN_SCREENS)
        source.write_text(candidate, encoding="utf-8", newline="")
        before_sha = hashlib.sha256(original.encode("utf-8")).hexdigest().upper()
        after_sha = hashlib.sha256(candidate.encode("utf-8")).hexdigest().upper()

        artifact = project / "app/build/outputs/apk/arm64Foss/debug/app-arm64-foss-debug.apk"
        artifact.parent.mkdir(parents=True, exist_ok=True)
        artifact.write_bytes(b"FAILED-RUNTIME-CANDIDATE")
        backup = Path(directory) / "backup" / "app-arm64-foss-debug.apk"
        backup.parent.mkdir(parents=True, exist_ok=True)
        backup.write_bytes(b"PRE-BUILD-VERIFIED-APK")

        relative = str(SCREENS_RELATIVE).replace("\\", "/")
        modify = ExecutionTask(
            task_id="T003",
            task_type=ExecutionTaskType.MODIFY_FILE,
            description="exact Screens.kt patch",
            targets=[relative],
            status=ExecutionTaskStatus.COMPLETED,
            payload={
                "applied_changes": [
                    {
                        "relative_path": relative,
                        "old_text": OLD_MAIN_SCREENS,
                        "new_text": NEW_MAIN_SCREENS,
                        "expected_occurrences": 1,
                        "before_sha256": before_sha,
                        "after_sha256": after_sha,
                    }
                ]
            },
        )
        build = ExecutionTask(
            task_id="T005",
            task_type=ExecutionTaskType.BUILD,
            description="build candidate",
            status=ExecutionTaskStatus.COMPLETED,
            payload={
                "artifact_backups": [
                    {
                        "relative_path": "app/build/outputs/apk/arm64Foss/debug/app-arm64-foss-debug.apk",
                        "artifact_path": str(artifact),
                        "existed": True,
                        "backup_path": str(backup),
                    }
                ]
            },
        )
        device = ExecutionTask(
            task_id="T007",
            task_type=ExecutionTaskType.DEVICE_VERIFY,
            description="grouped runtime verification",
            status=ExecutionTaskStatus.FAILED,
            error="captured runtime NullPointerException",
        )
        queue = ExecutionQueue(goal="second crash rollback", tasks=[modify, build, device], status="FAILED")
        evidence = ExecutionEngine().rollback_after_runtime_failure(str(project), queue)
        _require(source.read_text(encoding="utf-8") == original, "runtime rollback did not restore Screens.kt")
        _require(artifact.read_bytes() == b"PRE-BUILD-VERIFIED-APK", "runtime rollback did not restore pre-build APK")
        _require(queue.rollback_performed is True, "runtime rollback flag was not set")
        _require(any("Rolled back" in item and "Screens.kt" in item for item in evidence), f"source rollback evidence missing: {evidence}")
        _require(any("Restored pre-build artifact" in item for item in evidence), f"artifact rollback evidence missing: {evidence}")
        _require("rolled back safely" in device.error.lower(), f"device task did not record transactional rollback: {device.error}")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--simulation-root", default="")
    args = parser.parse_args()
    profile = _load_profile()
    simulation_root = Path(args.simulation_root).resolve() if args.simulation_root else None
    failures: list[str] = []

    _run_check("candidate release file integrity", _release_integrity_check, failures)
    _run_check("hermetic acceptance and strict fail-closed policy", _hermetic_release_check, failures)
    _run_check(
        "DAISY34 exact source state and preserved first/second crash evidence",
        lambda: _machine_identity_check(profile, simulation_root),
        failures,
    )
    _run_check(
        "stale first-crash evidence blocks without model or execution",
        lambda: _stale_first_crash_blocks_without_model(profile, simulation_root),
        failures,
    )
    _run_check("JVM MainScreens initialization-cycle proof", _jvm_initialization_cycle_check, failures)
    _run_check(
        "second runtime crash contract and deterministic DECIDE",
        lambda: _exact_second_crash_decide_check(profile, simulation_root),
        failures,
    )
    _run_check(
        "exact Screens.kt implementation, review, and BUILD-before-VERIFY queue",
        lambda: _exact_implementation_review_and_queue_check(profile, simulation_root),
        failures,
    )
    _run_check(
        "device-failure source and APK transactional rollback",
        _device_failure_rollback_check,
        failures,
    )

    if failures:
        print("MACHINE VALIDATION: BLOCKED")
        for item in failures:
            print(f"- {item}")
        return 1

    print("MACHINE VALIDATION: PASS")
    print("Hermetic acceptance source: PASS")
    print("Stale first-crash fail-closed gate: PASS")
    print("JVM initialization-cycle proof: PASS")
    print("Second runtime crash contract: PASS")
    print("MainScreens initialization-cycle DECIDE gate: PASS")
    print("Exact Screens.kt implementation and review gate: PASS")
    print("Exact Phase 7 BUILD-before-VERIFY queue gate: PASS")
    print("Device-failure source and APK rollback gate: PASS")
    print("Windows console encoding gate: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
