from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace


EXPECTED_APK_SHA = (
    "29F6228C8805B4124C11FD87F83C2D6E37CD1BAFB525679D8AC4086561500F09"
)
SCREEN_RELATIVE = (
    "app/src/main/kotlin/com/music/echo/ui/screens/Screens.kt"
)
REQUIREMENTS = [
    (
        "Grouped device block: launch with Collector Mode enabled, disable it "
        "live and prove Echo Music remains alive and reaches anonymous Online "
        "Home; enable it again and prove local-first behavior returns."
    ),
    (
        "Grouped device block: verify embedded local artwork, ordinary local "
        "playback, and Dolby EAC3-JOC remain functional."
    ),
    (
        "On any desktop or runtime failure, restore the pre-execution "
        "Screens.kt and the pre-build APK before stopping."
    ),
]


def digest(path: Path) -> str:
    value = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            value.update(chunk)
    return value.hexdigest().upper()


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def create_record(EvidenceRecord, evidence_id, path, *, kind="source",
                  coverage=None, frames=None):
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    return EvidenceRecord(
        evidence_id=evidence_id,
        name=path.name,
        path=str(path),
        lines=lines,
        total_lines=len(lines),
        required_for_decision=True,
        selection_reason="focused acceptance",
        source_line_start=1,
        artifact_kind=kind,
        relevance_score=500,
        runtime_source_frame_lines=frames or [],
        coverage_tags=coverage or [],
    )


def test_fixed_state_decision(agent: Path, repo: Path, goal: str) -> None:
    from integrations.ai_collaboration import (
        AICollaborationLayer,
        EvidenceRecord,
    )

    main_activity = repo / (
        "app/src/main/kotlin/com/music/echo/MainActivity.kt"
    )
    screens = repo / SCREEN_RELATIVE
    toolbar = repo / (
        "app/src/main/kotlin/com/music/echo/ui/component/"
        "FloatingNavigationToolbar.kt"
    )
    crash_log = agent / (
        "workspace_logs/device/"
        "20260718-191731-925321-UTC-logcat.txt"
    )

    for path in (main_activity, screens, toolbar, crash_log):
        require(path.is_file(), f"Required fixed-state evidence missing: {path}")

    screens_text = screens.read_text(encoding="utf-8")
    require(
        "val MainScreens: List<Screens>" in screens_text
        and "get() = listOf(Home, Search, ListenTogether, Library)"
        in screens_text,
        "Current Screens.kt does not contain the exact verified getter.",
    )
    require(
        "val MainScreens = listOf(Home, Search, ListenTogether, Library)"
        not in screens_text,
        "The unsafe eager MainScreens property is still present.",
    )

    log_lines = crash_log.read_text(
        encoding="utf-8", errors="replace"
    ).splitlines()
    selected_runtime = [
        line for line in log_lines
        if (
            "Parameter specified as non-null is null" in line
            or "FloatingNavigationToolbar.kt:251" in line
            or "CrashHandler: App crashed" in line
        )
    ]
    require(
        any("parameter screen" in line for line in selected_runtime),
        "Preserved crash Logcat lacks the exact non-null screen failure.",
    )
    require(
        any(
            "FloatingNavigationToolbar.kt:251" in line
            for line in selected_runtime
        ),
        "Preserved crash Logcat lacks the exact toolbar frame.",
    )

    with tempfile.TemporaryDirectory() as directory:
        runtime = Path(directory) / "selected-runtime.txt"
        runtime.write_text(
            "\n".join(selected_runtime) + "\n",
            encoding="utf-8",
        )
        records = [
            create_record(
                EvidenceRecord,
                "E1",
                main_activity,
                coverage=[
                    "preference_observation_path",
                    "preference_write_path",
                    "navigation_graph",
                    "live_destination_transition",
                    "online_home_reachability",
                ],
            ),
            create_record(
                EvidenceRecord,
                "E2",
                screens,
                coverage=["navigation_graph", "online_home_reachability"],
            ),
            create_record(
                EvidenceRecord,
                "E3",
                toolbar,
                coverage=["navigation_graph", "runtime_source_frame"],
                frames=[251],
            ),
            create_record(
                EvidenceRecord,
                "E4",
                runtime,
                kind="runtime_evidence",
                coverage=["runtime_fatal_exception", "runtime_stack_trace"],
            ),
        ]

        layer = AICollaborationLayer(None, None)
        package = layer._compile_runtime_crash_decision(
            goal, records, []
        )
        require(package is not None, "Fixed-state compiler returned no package.")
        guard = package.get("decision_guard", {})
        plan = package.get("plan", {})
        require(
            guard.get("action")
            == "DETERMINISTIC_MAIN_SCREENS_INIT_COMPILER",
            "Wrong deterministic decision compiler.",
        )
        require(
            guard.get("source_state") == "ALREADY_FIXED",
            "Fixed MainScreens source was not classified as ALREADY_FIXED.",
        )
        require(
            plan.get("change_required") is False,
            "Already-fixed source incorrectly requested another edit.",
        )
        require(
            plan.get("verification_only") is True,
            "Already-fixed source did not request verification-only closure.",
        )
        require(
            plan.get("implementation_tasks") == [],
            "Already-fixed source produced implementation tasks.",
        )
        errors = layer.validate_decision_package(package, records, goal)
        require(errors == [], "Fixed-state decision validation failed: " + repr(errors))


def make_runtime_queue(agent: Path, repo: Path, goal: str):
    from core.execution_engine import (
        ExecutionQueue,
        ExecutionTask,
        ExecutionTaskStatus,
        ExecutionTaskType,
    )

    apk = repo / (
        "app/build/outputs/apk/arm64Foss/debug/"
        "app-arm64-foss-debug.apk"
    )
    modified = datetime.fromtimestamp(
        apk.stat().st_mtime, timezone.utc
    ).isoformat()

    read = ExecutionTask(
        task_id="T001",
        task_type=ExecutionTaskType.READ_SOURCE,
        description="Review fixed Screens.kt.",
        targets=[SCREEN_RELATIVE],
        status=ExecutionTaskStatus.COMPLETED,
        evidence=["Exact MainScreens getter source reviewed."],
    )
    checkpoint = ExecutionTask(
        task_id="T002",
        task_type=ExecutionTaskType.GIT_CHECKPOINT,
        description="Record verified Git state.",
        targets=[SCREEN_RELATIVE],
        status=ExecutionTaskStatus.COMPLETED,
        evidence=["Verified checkpoint state."],
    )
    review = ExecutionTask(
        task_id="T003",
        task_type=ExecutionTaskType.CODE_REVIEW,
        description="Review already-fixed source state.",
        targets=[SCREEN_RELATIVE],
        status=ExecutionTaskStatus.COMPLETED,
        evidence=["Deterministic current-state review approved."],
        payload={
            "review_result": {"approved": True},
            "reviewed_sources": [{
                "relative_path": SCREEN_RELATIVE,
                "sha256": digest(repo / SCREEN_RELATIVE),
            }],
        },
    )
    build = ExecutionTask(
        task_id="T004",
        task_type=ExecutionTaskType.BUILD,
        description="Build assembleArm64FossDebug.",
        targets=[SCREEN_RELATIVE],
        status=ExecutionTaskStatus.COMPLETED,
        evidence=["Gradle BUILD SUCCESSFUL."],
        payload={
            "build_result": {
                "artifacts": [{
                    "path": str(apk),
                    "relative_path": (
                        "app/build/outputs/apk/arm64Foss/debug/"
                        "app-arm64-foss-debug.apk"
                    ),
                    "size_bytes": apk.stat().st_size,
                    "sha256": digest(apk),
                    "modified_utc": modified,
                    "created_or_updated": False,
                    "expected": True,
                    "verified": True,
                }]
            }
        },
    )
    verify = ExecutionTask(
        task_id="T005",
        task_type=ExecutionTaskType.VERIFY,
        description="Verify source, APK, integrity, and repository scope.",
        targets=[SCREEN_RELATIVE],
        status=ExecutionTaskStatus.COMPLETED,
        evidence=["APK archive integrity PASS.", "Repository scope PASS."],
        payload={"verification_result": {"success": True}},
    )
    device = ExecutionTask(
        task_id="T006",
        task_type=ExecutionTaskType.DEVICE_VERIFY,
        description="Revalidate preserved grouped phone evidence.",
        targets=[SCREEN_RELATIVE],
        requires_phone=True,
        payload={"requirements": REQUIREMENTS},
    )
    return ExecutionQueue(
        goal=goal,
        tasks=[read, checkpoint, review, build, verify, device],
        status="WAITING_FOR_DEVICE_VERIFICATION",
    )


def test_preserved_runtime_and_evaluation(
    agent: Path,
    repo: Path,
    goal: str,
):
    from engines.device_engine import DeviceEngine
    from engines.evaluation_engine import EvaluationEngine

    queue = make_runtime_queue(agent, repo, goal)
    spec = DeviceEngine.preserved_evidence_spec(goal)
    required = {
        "report_path",
        "logcat_path",
        "package_evidence_path",
        "window_evidence_path",
        "expected_apk_sha256",
        "expected_package",
        "expected_version_code",
        "expected_version_name",
    }
    require(
        required.issubset(spec),
        "Request does not contain the complete preserved-evidence contract.",
    )

    # Deliberately fail if this read-only path tries to execute ADB or any command.
    def forbidden_runner(*args, **kwargs):
        raise AssertionError(
            "Preserved-evidence revalidation attempted a command/ADB call."
        )

    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        logs = root / "device-logs"
        logs.mkdir()
        engine = DeviceEngine(
            logs_dir=str(logs),
            runner=forbidden_runner,
        )
        result = engine.reuse_preserved_grouped_block(
            queue,
            spec=spec,
        )
        require(result.success is True, "Preserved device evidence did not pass.")
        require(queue.status == "COMPLETED", "Device queue did not complete.")
        device_task = queue.tasks[-1]
        require(
            getattr(device_task.status, "value", device_task.status)
            == "COMPLETED",
            "DEVICE_VERIFY was not completed.",
        )
        require(
            Path(result.report_path).is_file(),
            "Revalidated device report was not written to the temporary log root.",
        )

        eval_logs = root / "evaluation"
        eval_logs.mkdir()
        plan = SimpleNamespace(
            verification_only=True,
            summary="Verify and close the already-correct MainScreens state.",
            expected_outcome="Complete verified Phase 7 closure.",
        )
        evaluation = EvaluationEngine(
            None,
            None,
            logs_dir=str(eval_logs),
        ).evaluate(
            goal=goal,
            queue=queue,
            plan=plan,
        )
        require(
            evaluation.verdict == "GOAL_ACHIEVED",
            "Runtime-aware deterministic Evaluation did not achieve the goal.",
        )
        require(
            any(
                "device/runtime" in item.criterion.casefold()
                for item in evaluation.goal_coverage
            ),
            "Evaluation omitted grouped device/runtime evidence.",
        )
        return queue, plan, evaluation


def test_learning(
    agent: Path,
    repo: Path,
    goal: str,
    queue,
    plan,
    evaluation,
) -> None:
    from engines.learning_engine import CORE_DOCUMENTS, LearningEngine

    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        docs = root / "docs"
        logs = root / "learning"
        docs.mkdir()
        logs.mkdir()
        for name in CORE_DOCUMENTS:
            source = repo / name
            require(source.is_file(), f"Permanent document missing: {source}")
            shutil.copy2(source, docs / name)

        result = LearningEngine(
            None,
            None,
            documentation_root=str(docs),
            logs_dir=str(logs),
        ).learn(
            goal=goal,
            queue=queue,
            evaluation=evaluation,
            plan=plan,
            milestone_completed=True,
            architecture_changed=False,
            milestone_label="Phase 7 verified engineering milestone",
        )
        require(result.success is True, "Deterministic Learning failed.")
        require(
            result.model == "deterministic-phase7-main-screens-learning",
            "Phase 7 Learning called the wrong path/model.",
        )
        require(
            set(result.updated_documents) == {
                "PROJECT_STATE.md",
                "CHANGELOG.md",
                "KNOWLEDGE_BASE.md",
                "INVESTIGATION_LOG.md",
            },
            "Learning updated the wrong permanent documents.",
        )
        require(
            "Verified MainScreens Initialization Contract"
            in (docs / "KNOWLEDGE_BASE.md").read_text(encoding="utf-8"),
            "Learning did not preserve the verified JVM initialization rule.",
        )


def test_git_closure_path_selection(agent: Path) -> None:
    import main as workspace_main

    with tempfile.TemporaryDirectory() as directory:
        repo = Path(directory) / "repo"
        screens = repo / SCREEN_RELATIVE
        screens.parent.mkdir(parents=True)
        screens.write_text(
            "val MainScreens: List<Screens>\n"
            "    get() = listOf(Home, Search, ListenTogether, Library)\n",
            encoding="utf-8",
        )
        subprocess.run(
            ["git", "init"],
            cwd=repo,
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        subprocess.run(
            ["git", "config", "user.name", "Acceptance"],
            cwd=repo,
            check=True,
        )
        subprocess.run(
            ["git", "config", "user.email", "acceptance@example.com"],
            cwd=repo,
            check=True,
        )
        subprocess.run(["git", "add", SCREEN_RELATIVE], cwd=repo, check=True)
        subprocess.run(
            ["git", "commit", "-m", "baseline"],
            cwd=repo,
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )

        all_docs = [
            "PROJECT_STATE.md",
            "CHANGELOG.md",
            "KNOWLEDGE_BASE.md",
            "INVESTIGATION_LOG.md",
            "VISION.md",
            "WORKSPACE_SPECIFICATION.md",
        ]
        for name in all_docs:
            (repo / name).write_text("# " + name + "\n", encoding="utf-8")

        review_task = SimpleNamespace(
            payload={
                "reviewed_sources": [{
                    "relative_path": SCREEN_RELATIVE,
                    "sha256": digest(screens),
                }]
            }
        )
        queue = SimpleNamespace(tasks=[review_task])
        learning = SimpleNamespace(
            updated_documents=[
                "PROJECT_STATE.md",
                "CHANGELOG.md",
                "KNOWLEDGE_BASE.md",
                "INVESTIGATION_LOG.md",
            ],
            loaded_documents=all_docs,
        )
        paths = workspace_main._approved_commit_paths(
            queue,
            learning,
            str(repo),
        )
        normalized = {
            str(Path(path).resolve()) if Path(path).is_absolute()
            else path.replace("\\", "/")
            for path in paths
        }
        require(
            SCREEN_RELATIVE in normalized,
            "Reviewed Screens.kt was omitted from Git closure.",
        )
        for name in all_docs:
            require(
                str((repo / name).resolve()) in normalized,
                f"Untracked permanent document omitted from Git closure: {name}",
            )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--agent", required=True)
    parser.add_argument("--repo", required=True)
    args = parser.parse_args()

    agent = Path(args.agent).resolve()
    repo = Path(args.repo).resolve()
    sys.path.insert(0, str(agent))
    os.chdir(agent)

    request = agent / "requests" / "PHASE7_SECOND_RUNTIME_CRASH.txt"
    require(request.is_file(), f"Phase 7 request missing: {request}")
    goal = request.read_text(encoding="utf-8")
    require(goal.rstrip().endswith("END"), "Phase 7 request lacks END marker.")
    require(
        "Expected APK:" in goal
        and EXPECTED_APK_SHA in goal
        and "Preserved verified device report:" in goal
        and "MILESTONE: true" in goal,
        "Phase 7 request lacks the final recovery evidence contract.",
    )

    apk = repo / (
        "app/build/outputs/apk/arm64Foss/debug/"
        "app-arm64-foss-debug.apk"
    )
    require(apk.is_file(), f"Expected APK missing: {apk}")
    require(digest(apk) == EXPECTED_APK_SHA, "Current APK hash changed.")
    with zipfile.ZipFile(apk, "r") as archive:
        names = archive.namelist()
        require(archive.testzip() is None, "APK archive integrity failed.")
        require("AndroidManifest.xml" in names, "APK manifest missing.")
        require(
            any(
                name == "classes.dex"
                or (
                    name.startswith("classes")
                    and name.endswith(".dex")
                )
                for name in names
            ),
            "APK contains no dex entry.",
        )

    test_fixed_state_decision(agent, repo, goal)
    queue, plan, evaluation = test_preserved_runtime_and_evaluation(
        agent, repo, goal
    )
    test_learning(agent, repo, goal, queue, plan, evaluation)
    test_git_closure_path_selection(agent)

    print("=" * 72)
    print("PHASE 7 FINAL RECOVERY FOCUSED ACCEPTANCE: PASS")
    print("=" * 72)
    print("- exact already-fixed MainScreens decision: PASS")
    print("- exact APK path/hash/archive/manifest/dex: PASS")
    print("- preserved grouped runtime evidence, no ADB: PASS")
    print("- runtime-aware deterministic Evaluation: PASS")
    print("- deterministic milestone Learning: PASS")
    print("- reviewed source and six-document Git closure scope: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
