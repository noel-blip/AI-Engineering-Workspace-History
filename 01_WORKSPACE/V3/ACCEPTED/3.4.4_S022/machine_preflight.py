"""Machine-specific transactional validation for the DAISY34 Workspace release."""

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
EXPECTED_UNSAFE = "navigationItems.map { it.route }.toSet()"
EXPECTED_SAFE = "navigationItems.mapNotNull { it?.route }.toSet()"
TARGET_RELATIVE = Path("app/src/main/kotlin/com/music/echo/MainActivity.kt")


class _NoModelClient:
    def __init__(self) -> None:
        self.calls = 0
        self.last_structured_response_metadata = {"done_reason": "not-called"}

    def structured_chat(self, *args, **kwargs):
        self.calls += 1
        raise AssertionError("A local model call was attempted during the deterministic machine gate.")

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
    except Exception as exc:  # noqa: BLE001 - aggregate exact release failures
        detail = str(exc).strip() or type(exc).__name__
        failures.append(f"{name}: {type(exc).__name__}: {detail}")
        print(f"[FAIL] {name}: {type(exc).__name__}: {detail}")




def _release_integrity_check() -> None:
    manifest_path = ROOT / "release_manifest.json"
    _require(manifest_path.is_file(), "release manifest is missing")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    files = manifest.get("files", {})
    _require(isinstance(files, dict) and files, "release manifest contains no files")
    for relative, expected in sorted(files.items()):
        target = ROOT / relative
        _require(target.is_file(), f"release file missing: {relative}")
        actual = _sha256(target)
        _require(actual == expected, f"release file hash mismatch: {relative}: {actual}")

def _resolve_paths(profile: dict, simulation_root: Path | None) -> tuple[Path, Path, Path]:
    if simulation_root is None:
        repository = Path(profile["echo_repository"])
        main_activity = Path(profile["main_activity"])
        logcat = ROOT / "workspace_logs" / "device" / PureWindowsPath(
            profile["runtime_logcat"]
        ).name
    else:
        repository = simulation_root / "ECHO_REPOSITORY"
        main_activity = repository / TARGET_RELATIVE
        logcat = (
            simulation_root
            / "CURRENT_AGENT"
            / "workspace_logs"
            / "device"
            / PureWindowsPath(profile["runtime_logcat"]).name
        )
    return repository, main_activity, logcat


def _machine_identity_check(profile: dict, simulation_root: Path | None) -> None:
    repository, main_activity, logcat = _resolve_paths(profile, simulation_root)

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
        _require(
            platform.python_version() == profile["python_version"],
            f"Python version mismatch: {platform.python_version()}",
        )
        _require(
            _norm(sys.executable) == _norm(profile["python_executable"]),
            f"Python executable mismatch: {sys.executable}",
        )
        _require(
            _norm(os.environ.get("JAVA_HOME", "")) == _norm(profile["java_home"]),
            f"JAVA_HOME mismatch: {os.environ.get('JAVA_HOME')}",
        )
        _require(shutil.which("java") is not None, "java is not available")
        _require(shutil.which("tar") is not None, "tar is not available")
        stdout_encoding = (getattr(sys.stdout, "encoding", "") or "").lower().replace("-", "")
        _require(stdout_encoding == "utf8", f"stdout is not UTF-8: {getattr(sys.stdout, 'encoding', None)}")

    _require(repository.is_dir(), f"Echo repository missing: {repository}")
    _require(main_activity.is_file(), f"MainActivity missing: {main_activity}")
    _require(
        _sha256(main_activity) == profile["main_activity_sha256"],
        f"MainActivity hash mismatch: {_sha256(main_activity)}",
    )
    source = main_activity.read_text(encoding="utf-8")
    _require(source.count(EXPECTED_UNSAFE) == 1, "exact MainActivity.kt:627 unsafe expression was not found once")
    _require(EXPECTED_SAFE not in source, "MainActivity already contains the planned safe expression; evidence state drifted")

    _require(logcat.is_file(), f"preserved runtime Logcat missing: {logcat}")
    _require(
        logcat.stat().st_size == int(profile["runtime_logcat_size"]),
        f"Logcat size mismatch: {logcat.stat().st_size}",
    )
    _require(
        _sha256(logcat) == profile["runtime_logcat_sha256"],
        f"Logcat hash mismatch: {_sha256(logcat)}",
    )


def _runtime_goal(repository: Path, logcat: Path) -> str:
    return f"""PHASE 7 RUNTIME CRASH INVESTIGATION — COLLECTOR MODE LIVE DISABLE
PROJECT
Echo Music repository: {repository}
Use the already captured Workspace evidence:
{logcat}
Collector Mode was enabled when Echo Music launched. Disabling Collector Mode live crashed Echo Music and returned Android to the launcher. Reopening Echo Music showed anonymous Online Home. Re-enabling Collector Mode returned to local-first Library behavior. Determine the exact runtime exception and smallest safe correction. Complete UNDERSTAND and DECIDE only. Do not modify source. Do not build. Do not request or connect the phone."""


def _exact_runtime_decide_check(profile: dict, simulation_root: Path | None) -> None:
    from engines.investigation_engine import investigate_request
    from integrations.ai_collaboration import AICollaborationLayer

    repository, main_activity, logcat = _resolve_paths(profile, simulation_root)
    goal = _runtime_goal(repository, logcat)
    investigation = investigate_request(str(repository), goal)
    _require(investigation.get("adequate") is True, "real investigation evidence gate did not become READY")

    statuses = investigation.get("external_evidence_statuses", [])
    matching = [item for item in statuses if Path(str(item.get("path", ""))).name == logcat.name]
    _require(len(matching) == 1, "real Logcat status record was not unique")
    _require(matching[0].get("status") == "selected_crash_block", f"real Logcat status was {matching[0].get('status')}")
    _require(int(matching[0].get("file_size", 0)) == int(profile["runtime_logcat_size"]), "real Logcat size was not preserved by ingestion")

    client = _NoModelClient()
    layer = AICollaborationLayer(client, _NoModelRouter())
    records = layer.prepare_evidence(str(repository), investigation, goal)
    contract = layer._runtime_crash_contract(records)
    _require(contract.get("exception_simple") == "NullPointerException", f"unexpected exception: {contract}")
    _require(str(contract.get("failed_symbol", "")).endswith("Screens.getRoute"), f"unexpected failed symbol: {contract}")
    _require(contract.get("source_name") == "MainActivity.kt", f"unexpected source name: {contract}")
    _require(int(contract.get("source_line", 0)) == 627, f"unexpected source line: {contract}")

    source_records = [
        record
        for record in records
        if Path(record.path).name.lower() == "mainactivity.kt"
        and 627 in record.runtime_source_frame_lines
    ]
    _require(source_records, "DECIDE evidence did not contain the exact MainActivity.kt:627 record")
    source_contract = layer._runtime_crash_source_contract(source_records[0], 627)
    _require(source_contract is not None, "exact MainActivity.kt:627 source contract was not resolved")
    _require(source_contract.get("contract_kind") == "nullable_navigation_item_map", f"wrong source contract: {source_contract}")
    _require(source_contract.get("unsafe_expression") == EXPECTED_UNSAFE, f"wrong unsafe expression: {source_contract}")
    _require(source_contract.get("safe_expression") == EXPECTED_SAFE, f"wrong safe expression: {source_contract}")

    package = layer.request_decision_package("", investigation, goal, records)
    _require(client.calls == 0, f"DECIDE attempted {client.calls} model call(s)")
    guard = package.get("decision_guard", {})
    _require(guard.get("action") == "DETERMINISTIC_RUNTIME_CRASH_COMPILER", f"wrong DECIDE action: {guard}")
    _require(guard.get("compiler_version") == "3.4.2", f"wrong compiler version: {guard}")
    _require(guard.get("contract_kind") == "nullable_navigation_item_map", f"wrong compiled contract: {guard}")
    _require(package.get("plan", {}).get("change_required") is True, "real fatal crash was incorrectly normalized to no-change")
    _require(package.get("plan", {}).get("verification_only") is False, "real fatal crash was incorrectly normalized to VERIFY_ONLY")
    errors = layer.validate_decision_package(package, records, goal)
    _require(not errors, "compiled DECIDE package failed validation: " + " | ".join(errors))

    root_cause = " ".join(package["analysis"]["root_cause"])
    tasks = " ".join(package["plan"]["implementation_tasks"])
    _require("NullPointerException" in root_cause, "root cause omitted NullPointerException")
    _require("Screens.getRoute" in root_cause, "root cause omitted Screens.getRoute")
    _require("MainActivity.kt:627" in root_cause, "root cause omitted MainActivity.kt:627")
    _require(EXPECTED_UNSAFE in root_cause, "root cause omitted the exact unsafe expression")
    _require(EXPECTED_UNSAFE in tasks and EXPECTED_SAFE in tasks, "implementation task omitted the exact old/new expressions")


def _exact_execution_queue_build_order_check() -> None:
    from core.execution_engine import ExecutionEngine, ExecutionTaskType

    plan = SimpleNamespace(
        goal=(
            "PHASE 7 RUNTIME CRASH INVESTIGATION — COLLECTOR MODE LIVE DISABLE\n"
            "Complete UNDERSTAND and DECIDE only.\n"
            "Do not modify files. Do not build. Stop at the approval gate."
        ),
        target_files=[str(TARGET_RELATIVE).replace("\\", "/")],
        implementation_tasks=[
            "In MainActivity.kt, replace exactly "
            + EXPECTED_UNSAFE
            + " with "
            + EXPECTED_SAFE
            + ". Do not modify any other expression, file, route, or behavior."
        ],
        verification_plan=[
            "Desktop: review the one-expression MainActivity diff, run "
            "gradlew.bat assembleArm64FossDebug, verify the expected APK, "
            "SHA-256, archive integrity, manifest/dex, and repository scope.",
            "Grouped device block: verify Collector Mode live disable and "
            "re-enable behavior on the phone with Logcat.",
        ],
        verification_only=False,
    )
    queue = ExecutionEngine().create_queue(plan)
    types = [task.task_type for task in queue.tasks]
    _require(ExecutionTaskType.BUILD in types, "exact Phase 7 queue omitted the BUILD task")
    build_index = types.index(ExecutionTaskType.BUILD)
    verify_index = types.index(ExecutionTaskType.VERIFY)
    _require(build_index < verify_index, "exact Phase 7 queue placed VERIFY before BUILD")
    build = queue.tasks[build_index]
    _require(
        build.payload.get("gradle_tasks") == ["assembleArm64FossDebug"],
        f"exact Phase 7 build task was not preserved: {build.payload}",
    )


def _exact_implementation_and_review_check(profile: dict, simulation_root: Path | None) -> None:
    from engines.code_review_engine import CodeReviewEngine
    from engines.implementation_engine import ImplementationEngine

    _, main_activity, logcat = _resolve_paths(profile, simulation_root)
    goal = _runtime_goal(main_activity.parents[7] if len(main_activity.parents) > 7 else main_activity.parent, logcat)
    client = _NoModelClient()
    router = _NoModelRouter()

    with tempfile.TemporaryDirectory() as directory:
        project = Path(directory)
        target = project / TARGET_RELATIVE
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(main_activity.read_bytes())
        task = SimpleNamespace(
            task_id="DAISY34-RUNTIME-CRASH",
            targets=[str(TARGET_RELATIVE).replace("\\", "/")],
            description=(
                "In MainActivity.kt, replace exactly "
                + EXPECTED_UNSAFE
                + " with "
                + EXPECTED_SAFE
                + ". Do not modify any other expression, file, route, or behavior."
            ),
            payload={},
        )
        goals = [
            goal,
            (
                "PHASE 7 RUNTIME CRASH FIX — COLLECTOR MODE LIVE DISABLE\n"
                "Known proven crash: java.lang.NullPointerException; "
                "Screens.getRoute() called on a null object; MainActivity.kt:627. "
                "Apply the already proven smallest safe correction, build the app, "
                "verify the APK, and stop before phone verification."
            ),
        ]
        for current_goal in goals:
            patch = ImplementationEngine(client, router).generate_patch(
                str(project), current_goal, task
            )
            _require(client.calls == 0, f"implementation attempted {client.calls} model call(s)")
            _require(patch.model == "deterministic-runtime-crash-implementation", f"wrong implementation compiler: {patch.model}")
            _require(len(patch.changes) == 1, f"expected one source change, got {len(patch.changes)}")
            change = patch.changes[0]
            _require(change.get("old_text") == EXPECTED_UNSAFE, f"wrong implementation old_text: {change.get('old_text')}")
            _require(change.get("new_text") == EXPECTED_SAFE, f"wrong implementation new_text: {change.get('new_text')}")
            _require(change.get("expected_occurrences") == 1, "implementation did not require exactly one occurrence")

            review = CodeReviewEngine(client, router).review(
                goal=current_goal,
                task_description=task.description,
                applied_changes=patch.changes,
            )
            _require(client.calls == 0, f"code review attempted {client.calls} model call(s)")
            _require(review.approved is True, f"deterministic review blocked: {review.summary}")
            _require(review.model == "deterministic-runtime-crash-code-review", f"wrong review model: {review.model}")

        before = target.read_text(encoding="utf-8")
        _require(before.count(EXPECTED_UNSAFE) == 1, "temporary source lost the exact unsafe expression")
        after = before.replace(EXPECTED_UNSAFE, EXPECTED_SAFE, 1)
        _require(after.count(EXPECTED_UNSAFE) == 0, "unsafe expression remained after exact replacement")
        _require(after.count(EXPECTED_SAFE) == 1, "safe expression was not inserted exactly once")
        _require(
            hashlib.sha256(before.encode("utf-8")).hexdigest().upper()
            == profile["main_activity_sha256"],
            "temporary source bytes drifted from the machine profile",
        )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--simulation-root", default="")
    args = parser.parse_args()

    profile = _load_profile()
    simulation_root = Path(args.simulation_root).resolve() if args.simulation_root else None
    failures: list[str] = []

    _run_check(
        "candidate release file integrity",
        _release_integrity_check,
        failures,
    )
    _run_check(
        "DAISY34 identity, exact source, and preserved Logcat",
        lambda: _machine_identity_check(profile, simulation_root),
        failures,
    )
    _run_check(
        "real Phase 7 UNDERSTAND and deterministic DECIDE",
        lambda: _exact_runtime_decide_check(profile, simulation_root),
        failures,
    )
    _run_check(
        "exact one-expression implementation and deterministic review",
        lambda: _exact_implementation_and_review_check(profile, simulation_root),
        failures,
    )
    _run_check(
        "exact Phase 7 BUILD-before-VERIFY execution queue",
        _exact_execution_queue_build_order_check,
        failures,
    )

    if failures:
        print("MACHINE VALIDATION: BLOCKED")
        for item in failures:
            print(f"- {item}")
        return 1

    print("MACHINE VALIDATION: PASS")
    print("Exact MainActivity.kt:627 contract: PASS")
    print("Real Phase 7 Logcat production gate: PASS")
    print("Real Phase 7 DECIDE no-model gate: PASS")
    print("Exact implementation and review gate: PASS")
    print("Exact Phase 7 BUILD-before-VERIFY queue gate: PASS")
    print("Windows console encoding gate: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
