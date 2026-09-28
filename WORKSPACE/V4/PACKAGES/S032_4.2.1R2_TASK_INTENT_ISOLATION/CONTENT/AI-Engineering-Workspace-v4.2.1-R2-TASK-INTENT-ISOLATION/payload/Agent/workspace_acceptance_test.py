"""Offline acceptance suite for AI Engineering Workspace v4.0.0 strict stabilization release.

Run from the Agent root:
    python workspace_acceptance_test.py

The suite uses only temporary repositories and fake local-model responses.
It does not touch Echo Music, Ollama, Open WebUI, ADB, or a phone.
"""

from __future__ import annotations

from support.console import configure_console_output
configure_console_output()

from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile

from core.orchestrator import Orchestrator
from core.execution_engine import (
    ExecutionEngine,
    ExecutionTask,
    ExecutionTaskStatus,
    ExecutionTaskType,
    ExecutionQueue,
)
from engines.code_review_engine import CodeReviewEngine
from engines.build_engine import BuildEngine
from engines.investigation_engine import investigate_request
from engines.evaluation_engine import EvaluationEngine
from engines.implementation_engine import (
    ImplementationEngine,
    ImplementationPatch,
)
from engines.change_engine import ChangeEngine
from engines.learning_engine import LearningEngine
from engines.verification_engine import VerificationEngine
from engines.device_engine import DeviceEngine
from engines.planning_engine import PlanningEngine
from engines.review_engine import ReviewEngine
from integrations.ai_collaboration import (
    AICollaborationLayer,
    EvidenceRecord,
)
from integrations.openwebui_client import (
    OpenWebUIClient,
    StructuredRequestTimeout,
)
from support.build_task_resolver import BuildTaskResolver
from support.git_engine import GitEngine
from support.project_docs import find_project_documentation_root
from support.project_boundary import (
    ProjectBoundaryError,
    resolve_project_root,
)
from support.source_finder import scan_project
from support.task_intent import (
    active_investigation_text,
    is_runtime_crash_goal,
    required_architecture_coverage,
    requires_collector_navigation_coverage,
)
from support.strict_policy import StrictPolicyViolation


class FakeRouter:
    def resolve(self, capability: str, prompt: str = "") -> str:
        return "fake-model"


class NeverCallClient:
    def structured_chat(self, *args, **kwargs):
        raise AssertionError("This deterministic path must not call a model.")


class ApprovingReviewClient:
    def structured_chat(self, *args, **kwargs):
        return json.dumps(
            {
                "status": "APPROVED",
                "summary": "The actual applied patch satisfies the goal.",
                "findings": [],
            }
        )


class FixedImplementationEngine:
    def __init__(self, old_text: str, new_text: str):
        self.old_text = old_text
        self.new_text = new_text

    def generate_patch(self, project_root, goal, task):
        return ImplementationPatch(
            model="fake-implementation-model",
            attempts=1,
            changes=[
                {
                    "relative_path": task.targets[0],
                    "operation": "replace_exact",
                    "old_text": self.old_text,
                    "new_text": self.new_text,
                    "expected_occurrences": 1,
                }
            ],
        )


class SequencedImplementationEngine:
    def __init__(self, patches: list[tuple[str, str]]):
        self.patches = list(patches)
        self.calls = 0

    def generate_patch(self, project_root, goal, task):
        if self.calls >= len(self.patches):
            raise AssertionError("Unexpected extra implementation request.")
        old_text, new_text = self.patches[self.calls]
        self.calls += 1
        return ImplementationPatch(
            model="fake-repair-model",
            attempts=1,
            changes=[
                {
                    "relative_path": task.targets[0],
                    "operation": "replace_exact",
                    "old_text": old_text,
                    "new_text": new_text,
                    "expected_occurrences": 1,
                }
            ],
        )


class FailingBuildEngine:
    def __init__(self, project_root: str):
        self.project_root = project_root

    def run_gradle(self, tasks, *, extra_args=None, print_output=False):
        return SimpleNamespace(
            success=False,
            exit_code=1,
            duration_seconds=0.01,
            log_path=str(Path(self.project_root) / "failed-build.log"),
            timed_out=False,
            artifacts=[],
            error_lines=["Compilation error"],
            output_tail=["BUILD FAILED"],
        )


@dataclass
class TestPlan:
    goal: str
    target_files: list[str]
    implementation_tasks: list[str]
    verification_plan: list[str]
    expected_outcome: str = "Desktop build and verification pass."
    summary: str = "Add one safe diagnostic log."
    change_required: bool = True
    verification_only: bool = False
    rollback_plan: list[str] = None

    def __post_init__(self):
        if self.rollback_plan is None:
            self.rollback_plan = ["Restore the verified checkpoint on failure."]


def run(command: list[str], cwd: Path) -> str:
    result = subprocess.run(
        command,
        cwd=cwd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if result.returncode != 0:
        raise AssertionError(
            f"Command failed: {command}\n{result.stdout}\n{result.stderr}"
        )
    return result.stdout


def create_git_project(root: Path) -> tuple[str, str, str]:
    source = root / "src" / "Fetcher.kt"
    source.parent.mkdir(parents=True)
    old_text = (
        "class Fetcher {\n"
        "    fun bytes(artwork: ByteArray): Int {\n"
        "        return artwork.size\n"
        "    }\n"
        "}\n"
    )
    new_text = (
        "class Fetcher {\n"
        "    fun bytes(artwork: ByteArray): Int {\n"
        "        Timber.tag(\"EchoMusic\").d(\"%d\", artwork.size)\n"
        "        return artwork.size\n"
        "    }\n"
        "}\n"
    )
    # Write deterministic LF bytes. Path.write_text() translates "\n" to
    # CRLF on Windows, which made the fake patch fixture disagree with the
    # actual temporary file even though the production implementation engine
    # already normalizes source line endings.
    source.write_bytes(old_text.encode("utf-8"))

    (root / "settings.gradle.kts").write_bytes(
        b'rootProject.name = "acceptance"\n'
    )

    fake_gradle = root / "fake_gradle.py"
    fake_gradle.write_bytes(
        b"""from pathlib import Path
import zipfile

artifact = Path(
    'app/build/outputs/apk/arm64Foss/debug/'
    'app-arm64-foss-debug.apk'
)
artifact.parent.mkdir(parents=True, exist_ok=True)
with zipfile.ZipFile(
    artifact,
    'w',
    zipfile.ZIP_DEFLATED,
) as archive:
    archive.writestr('AndroidManifest.xml', b'manifest')
    archive.writestr('classes.dex', b'dex')
print('BUILD SUCCESSFUL')
"""
    )

    python_executable = sys.executable

    wrapper = root / "gradlew"
    wrapper.write_bytes(
        (
            "#!/bin/sh\n"
            f'"{python_executable}" '
            '"$(dirname "$0")/fake_gradle.py" "$@"\n'
        ).encode("utf-8")
    )
    wrapper.chmod(0o755)

    # BuildEngine selects gradlew.bat on Windows. The original acceptance
    # fixture created only a POSIX wrapper, so its next failure would have
    # been platform-specific even after fixing the source newline mismatch.
    windows_wrapper = root / "gradlew.bat"
    windows_wrapper.write_bytes(
        (
            "@echo off\r\n"
            f'"{python_executable}" '
            '"%~dp0fake_gradle.py" %*\r\n'
            "exit /b %errorlevel%\r\n"
        ).encode("utf-8")
    )

    run(["git", "init"], root)
    run(["git", "config", "user.name", "Acceptance Test"], root)
    run(["git", "config", "user.email", "acceptance@example.invalid"], root)
    run(["git", "add", "-A"], root)
    run(["git", "commit", "-m", "baseline"], root)
    return source.relative_to(root).as_posix(), old_text, new_text


def create_documentation(root: Path) -> dict[str, str]:
    source_docs = Path(__file__).resolve().parent / "documentation"
    root.mkdir(parents=True, exist_ok=True)
    hashes = {}
    for name in (
        "PROJECT_STATE.md",
        "CHANGELOG.md",
        "KNOWLEDGE_BASE.md",
        "INVESTIGATION_LOG.md",
        "VISION.md",
        "WORKSPACE_SPECIFICATION.md",
    ):
        destination = root / name
        shutil.copy2(source_docs / name, destination)
        hashes[name] = sha256(destination.read_bytes()).hexdigest().upper()
    return hashes


def exact_goal() -> str:
    return """Goal:
Add one diagnostic debug log when a non-empty artwork byte array is extracted.

Required log:
- Tag: EchoMusic
- Message must include only the extracted artwork byte count.
- Do not log the song name, URI, file path, metadata, or artwork contents.

Build:
Run gradlew.bat assembleArm64FossDebug.

Verification:
- Check that the build completes without errors or warnings.
- Confirm app-arm64-foss-debug.apk exists.
- Record file hash and size.
- Ensure no unintended files were modified.
- Do not use a phone, ADB, emulator, or runtime testing.
"""


def test_build_resolution() -> None:
    resolver = BuildTaskResolver()
    assert resolver.extract_explicit_tasks(
        "Check that the build completes without errors or warnings."
    ) == []
    assert resolver.extract_explicit_tasks("testing") == []
    assert resolver.extract_explicit_tasks(
        "testing, assembleArm64FossDebug"
    ) == ["assembleArm64FossDebug"]
    assert resolver.extract_explicit_tasks(
        "Run gradlew.bat assembleArm64FossDebug."
    ) == ["assembleArm64FossDebug"]
    assert resolver.extract_explicit_tasks(
        "Run testDebugUnitTest"
    ) == ["testDebugUnitTest"]


def test_specific_task_supersedes_accidental_generic_build() -> None:
    resolver = BuildTaskResolver()
    flattened = (
        "Build command: gradlew.bat assembleArm64FossDebug "
        "MANDATORY SIX-PHASE LIFECYCLE UNDERSTAND DECIDE EXECUTE "
        "BUILD VERIFY EVALUATE LEARN"
    )
    assert resolver.extract_approved_tasks(flattened) == [
        "assembleArm64FossDebug"
    ]
    assert resolver.canonicalize_task_set(
        ["assembleArm64FossDebug", "BUILD"]
    ) == ["assembleArm64FossDebug"]


def test_phase7_long_goal_schedules_only_approved_variant() -> None:
    plan = TestPlan(
        goal=phase7_execution_goal(),
        target_files=["Echo-Music-main/app/src/main/kotlin/com/music/echo/MainActivity.kt"],
        implementation_tasks=[
            "Modify MainActivity.kt with the bounded Collector Mode transition."
        ],
        verification_plan=[
            "Run grouped device verification after desktop completion."
        ],
    )
    queue = ExecutionEngine().create_queue(plan)
    build = next(
        task for task in queue.tasks
        if task.task_type == ExecutionTaskType.BUILD
    )
    assert build.payload["gradle_tasks"] == ["assembleArm64FossDebug"]
    assert build.description == (
        "Run approved Gradle task(s): assembleArm64FossDebug"
    )


def test_build_artifact_evidence_excludes_intermediates() -> None:
    with tempfile.TemporaryDirectory() as directory:
        outer = Path(directory) / "outer"
        outer.mkdir()
        _, _ = create_phase7_execution_project(outer)
        result = BuildEngine(str(outer)).run_gradle(
            ["assembleArm64FossDebug"],
            print_output=False,
        )
        assert result.success
        paths = [artifact.relative_path for artifact in result.artifacts]
        assert paths == [
            "app/build/outputs/apk/arm64Foss/debug/app-arm64-foss-debug.apk"
        ], paths
        assert not any("intermediates" in path for path in paths)


def test_queue_normalization() -> None:
    plan = TestPlan(
        goal=exact_goal(),
        target_files=["src/Fetcher.kt"],
        implementation_tasks=[
            "Modify Fetcher.kt with the smallest safe diagnostic.",
            "Rebuild project using gradlew.bat assembleArm64FossDebug.",
            "Verify APK generation, size, SHA-256, ZIP integrity.",
        ],
        verification_plan=[
            "Check that the build completes without errors or warnings.",
            "Confirm app-arm64-foss-debug.apk exists in output directory.",
            "Record file hash and size.",
            "Ensure no unintended files were modified.",
        ],
    )
    queue = ExecutionEngine().create_queue(plan)
    types = [task.task_type for task in queue.tasks]
    assert types == [
        ExecutionTaskType.READ_SOURCE,
        ExecutionTaskType.GIT_CHECKPOINT,
        ExecutionTaskType.MODIFY_FILE,
        ExecutionTaskType.CODE_REVIEW,
        ExecutionTaskType.BUILD,
        ExecutionTaskType.VERIFY,
    ], types
    build = next(
        task for task in queue.tasks
        if task.task_type == ExecutionTaskType.BUILD
    )
    assert build.payload["gradle_tasks"] == ["assembleArm64FossDebug"]
    assert "testing" not in build.payload["gradle_tasks"]
    verify_tasks = [
        task for task in queue.tasks
        if task.task_type == ExecutionTaskType.VERIFY
    ]
    assert len(verify_tasks) == 1
    assert len(verify_tasks[0].payload["requirements"]) == 5


def test_build_command_inside_verification_plan_creates_build_task() -> None:
    plan = TestPlan(
        goal=(
            "PHASE 7 RUNTIME CRASH INVESTIGATION — COLLECTOR MODE LIVE DISABLE\n"
            "Complete UNDERSTAND and DECIDE only.\n"
            "Do not modify files. Do not build. Stop at the approval gate."
        ),
        target_files=[
            "Echo-Music-main/app/src/main/kotlin/com/music/echo/MainActivity.kt"
        ],
        implementation_tasks=[
            "In MainActivity.kt, replace exactly "
            "navigationItems.map { it.route }.toSet() with "
            "navigationItems.mapNotNull { it?.route }.toSet(). "
            "Do not modify any other expression, file, route, or behavior."
        ],
        verification_plan=[
            "Desktop: review the one-expression MainActivity diff, run "
            "gradlew.bat assembleArm64FossDebug, verify the expected APK, "
            "SHA-256, archive integrity, manifest/dex, and repository scope.",
            "Grouped device block: verify Collector Mode live disable and "
            "re-enable behavior on the phone with Logcat.",
        ],
    )
    queue = ExecutionEngine().create_queue(plan)
    types = [task.task_type for task in queue.tasks]
    assert types == [
        ExecutionTaskType.READ_SOURCE,
        ExecutionTaskType.GIT_CHECKPOINT,
        ExecutionTaskType.MODIFY_FILE,
        ExecutionTaskType.CODE_REVIEW,
        ExecutionTaskType.BUILD,
        ExecutionTaskType.VERIFY,
        ExecutionTaskType.DEVICE_VERIFY,
    ], types
    build = next(
        task for task in queue.tasks
        if task.task_type == ExecutionTaskType.BUILD
    )
    assert build.payload["gradle_tasks"] == ["assembleArm64FossDebug"]
    verify = next(
        task for task in queue.tasks
        if task.task_type == ExecutionTaskType.VERIFY
    )
    assert queue.tasks.index(build) < queue.tasks.index(verify)
    assert any(
        "gradlew.bat assembleArm64FossDebug" in requirement
        for requirement in verify.payload["requirements"]
    )


def test_timber_contract_guard() -> None:
    wrong = [
        {
            "relative_path": "src/Fetcher.kt",
            "old_text": "return artwork.size",
            "new_text": (
                'Timber.d("EchoMusic", '
                '"Extracted ${artwork.size} bytes")\n'
                "return artwork.size"
            ),
        }
    ]
    review = CodeReviewEngine(NeverCallClient(), FakeRouter()).review(
        goal=exact_goal(),
        task_description="Add the diagnostic log.",
        applied_changes=wrong,
    )
    assert not review.approved
    assert any(
        "requested logging tag" in finding.requirement.lower()
        for finding in review.findings
    )
    assert any(
        "only the extracted byte count" in finding.requirement.lower()
        for finding in review.findings
    )




def _decision_package(change_required: bool = False) -> dict:
    return {
        "analysis": {
            "evidence_summary": "Current source was inspected.",
            "evidence_references": [
                {
                    "evidence_id": "E1",
                    "line_start": 1,
                    "line_end": 1,
                    "claim": "Current diagnostic source line.",
                }
            ],
            "root_cause": [],
            "risks": [],
            "tradeoffs": [],
            "implementation_strategy": [],
            "assumptions": [],
            "unknowns": [],
            "confidence": "LOW",
        },
        "plan": {
            "change_required": change_required,
            "verification_only": False,
            "decision_reason": "Existing source appears sufficient.",
            "summary": "No source edit appears necessary.",
            "target_evidence_ids": [],
            "implementation_tasks": [],
            "verification_plan": [],
            "rollback_plan": [],
            "risks": [],
            "expected_outcome": "",
            "estimated_impact": "LOW",
        },
    }


def test_false_no_change_is_overridden() -> None:
    bad_line = 'Timber.d("EchoMusic", "Extracted ${artwork.size} bytes")'
    record = EvidenceRecord(
        evidence_id="E1",
        name="EmbeddedArtworkFetcher.kt",
        path="src/EmbeddedArtworkFetcher.kt",
        lines=[bad_line],
        total_lines=1,
        required_for_decision=True,
        selection_reason="explicit_decision_source",
    )
    package = _decision_package(False)
    errors = AICollaborationLayer(
        NeverCallClient(),
        FakeRouter(),
    ).validate_decision_package(
        package,
        [record],
        exact_goal(),
    )

    assert errors == [], errors
    assert package["plan"]["change_required"] is True
    assert package["plan"]["verification_only"] is False
    assert package["plan"]["target_evidence_ids"] == ["E1"]
    assert package["plan"]["implementation_tasks"]
    assert package["analysis"]["implementation_strategy"]
    assert (
        package["decision_guard"]["action"]
        == "FALSE_NO_CHANGE_OVERRIDDEN"
    )


def test_verification_only_no_change_cycle() -> None:
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory) / "project"
        root.mkdir()
        source_path, old_text, correct_text = create_git_project(root)
        (root / source_path).write_bytes(correct_text.encode("utf-8"))
        run(["git", "add", "-A"], root)
        run(["git", "commit", "-m", "correct-state"], root)

        record = EvidenceRecord(
            evidence_id="E1",
            name="Fetcher.kt",
            path=source_path,
            lines=correct_text.splitlines(),
            total_lines=len(correct_text.splitlines()),
            required_for_decision=True,
            selection_reason="explicit_decision_source",
        )
        package = _decision_package(False)
        package["analysis"]["evidence_references"][0][
            "line_end"
        ] = len(record.lines)

        errors = AICollaborationLayer(
            NeverCallClient(),
            FakeRouter(),
        ).validate_decision_package(
            package,
            [record],
            (
                "Perform one complete six-phase engineering cycle.\n\n"
                + exact_goal()
                + "\nEvaluation:\nEvaluate all verified desktop evidence."
                + "\nLearning:\nRun Phase 6 after GOAL_ACHIEVED."
                + "\nSuccess condition:\nFinish only with GOAL_ACHIEVED."
            ),
        )
        assert errors == [], errors
        assert package["plan"]["change_required"] is False
        assert package["plan"]["verification_only"] is True
        assert package["plan"]["target_files"] == [source_path]

        plan = PlanningEngine().build_from_dict(
            exact_goal(),
            package["plan"],
        )
        assert plan.ready_for_review
        review_engine = ReviewEngine()
        review_engine.calculate_risk(plan)
        review = review_engine.validate(plan)
        assert review.status == "APPROVED"

        engine = ExecutionEngine(
            implementation_engine=None,
            code_review_engine=CodeReviewEngine(
                ApprovingReviewClient(),
                FakeRouter(),
            ),
            verification_engine=VerificationEngine(),
        )
        queue = engine.create_queue(plan)
        assert [
            task.task_type
            for task in queue.tasks
        ] == [
            ExecutionTaskType.READ_SOURCE,
            ExecutionTaskType.GIT_CHECKPOINT,
            ExecutionTaskType.CODE_REVIEW,
            ExecutionTaskType.BUILD,
            ExecutionTaskType.VERIFY,
        ]

        status = engine.run_desktop_tasks(str(root), queue)
        assert status == "COMPLETED", engine.generate_report(queue)
        assert (root / source_path).read_text(encoding="utf-8") == correct_text

        evaluation = EvaluationEngine(
            NeverCallClient(),
            FakeRouter(),
        ).evaluate(
            goal=plan.goal,
            queue=queue,
            plan=plan,
        )
        assert evaluation.verdict == "GOAL_ACHIEVED"
        assert evaluation.model == "deterministic-evidence-evaluator"


def test_production_crlf_patch_normalization() -> None:
    """Prove the real implementation engine accepts LF model text for CRLF files."""

    class StaticPatchClient:
        def structured_chat(self, *args, **kwargs):
            return json.dumps(
                {
                    "changes": [
                        {
                            "relative_path": "src/Fetcher.kt",
                            "operation": "replace_exact",
                            "old_text": (
                                "class Fetcher {\n"
                                "    fun bytes(artwork: ByteArray): Int {\n"
                                "        return artwork.size\n"
                                "    }\n"
                                "}\n"
                            ),
                            "new_text": (
                                "class Fetcher {\n"
                                "    fun bytes(artwork: ByteArray): Int {\n"
                                "        Timber.tag(\"EchoMusic\")"
                                ".d(\"%d\", artwork.size)\n"
                                "        return artwork.size\n"
                                "    }\n"
                                "}\n"
                            ),
                            "expected_occurrences": 1,
                        }
                    ]
                }
            )

    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        source = root / "src" / "Fetcher.kt"
        source.parent.mkdir(parents=True)

        old_lf = (
            "class Fetcher {\n"
            "    fun bytes(artwork: ByteArray): Int {\n"
            "        return artwork.size\n"
            "    }\n"
            "}\n"
        )
        new_lf = (
            "class Fetcher {\n"
            "    fun bytes(artwork: ByteArray): Int {\n"
            "        Timber.tag(\"EchoMusic\").d(\"%d\", artwork.size)\n"
            "        return artwork.size\n"
            "    }\n"
            "}\n"
        )
        source.write_bytes(
            old_lf.replace("\n", "\r\n").encode("utf-8")
        )

        task = SimpleNamespace(
            task_id="T-CRLF",
            description="Add the count-only Timber diagnostic.",
            targets=["src/Fetcher.kt"],
            payload={},
        )
        patch = ImplementationEngine(
            StaticPatchClient(),
            FakeRouter(),
            max_attempts=1,
            logs_dir=str(root / "implementation_logs"),
        ).generate_patch(
            str(root),
            exact_goal(),
            task,
        )

        assert len(patch.changes) == 1
        change = patch.changes[0]
        assert "\r\n" in change["old_text"]
        assert "\r\n" in change["new_text"]

        ChangeEngine(str(root)).replace_exact(
            change["relative_path"],
            change["old_text"],
            change["new_text"],
            expected_sha256=change["expected_sha256"],
            expected_occurrences=change["expected_occurrences"],
        )

        expected_bytes = new_lf.replace(
            "\n",
            "\r\n",
        ).encode("utf-8")
        assert source.read_bytes() == expected_bytes


def test_full_desktop_cycle() -> None:
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory) / "project"
        root.mkdir()
        source_path, old_text, new_text = create_git_project(root)

        plan = TestPlan(
            goal=exact_goal(),
            target_files=[source_path],
            implementation_tasks=[
                "Add the smallest safe count-only Timber diagnostic.",
                "Run gradlew assembleArm64FossDebug.",
            ],
            verification_plan=[
                "Check that the build completes successfully.",
                "Verify APK hash, archive integrity, manifest, and dex.",
                "Ensure no unintended files were modified.",
            ],
        )

        code_review = CodeReviewEngine(
            ApprovingReviewClient(),
            FakeRouter(),
        )
        engine = ExecutionEngine(
            implementation_engine=FixedImplementationEngine(
                old_text,
                new_text,
            ),
            code_review_engine=code_review,
            verification_engine=VerificationEngine(),
        )
        queue = engine.create_queue(plan)
        status = engine.run_desktop_tasks(str(root), queue)
        assert status == "COMPLETED", engine.generate_report(queue)
        assert not queue.rollback_performed
        assert (root / source_path).read_text(encoding="utf-8") == new_text

        evaluation = EvaluationEngine(
            NeverCallClient(),
            FakeRouter(),
        ).evaluate(
            goal=plan.goal,
            queue=queue,
            plan=plan,
        )
        assert evaluation.verdict == "GOAL_ACHIEVED"
        assert evaluation.model == "deterministic-evidence-evaluator"

        documentation = Path(directory) / "documentation"
        before_hashes = create_documentation(documentation)
        learning = LearningEngine(
            NeverCallClient(),
            FakeRouter(),
            documentation_root=str(documentation),
            logs_dir=str(Path(directory) / "learning_logs"),
        ).learn(
            goal=plan.goal,
            queue=queue,
            evaluation=evaluation,
            plan=plan,
            milestone_completed=False,
            architecture_changed=False,
        )
        assert learning.success
        assert learning.model == "deterministic-evidence-normal-session"
        assert learning.updated_documents == ["INVESTIGATION_LOG.md"]
        for name, digest in before_hashes.items():
            current = sha256((documentation / name).read_bytes()).hexdigest().upper()
            if name == "INVESTIGATION_LOG.md":
                assert current != digest
            else:
                assert current == digest


def test_code_review_auto_repair() -> None:
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory) / "project"
        root.mkdir()
        source_path, old_text, correct_text = create_git_project(root)
        wrong_text = old_text.replace(
            "        return artwork.size\n",
            (
                '        Timber.d("EchoMusic", '
                '"Extracted ${artwork.size} bytes")\n'
                "        return artwork.size\n"
            ),
        )

        plan = TestPlan(
            goal=exact_goal(),
            target_files=[source_path],
            implementation_tasks=[
                "Add the smallest safe count-only Timber diagnostic.",
                "Run gradlew assembleArm64FossDebug.",
            ],
            verification_plan=[
                "Verify semantic correctness and build evidence.",
                "Ensure no unintended files were modified.",
            ],
        )

        implementation = SequencedImplementationEngine(
            [
                (old_text, wrong_text),
                (wrong_text, correct_text),
            ]
        )
        engine = ExecutionEngine(
            implementation_engine=implementation,
            code_review_engine=CodeReviewEngine(
                ApprovingReviewClient(),
                FakeRouter(),
            ),
            verification_engine=VerificationEngine(),
            max_code_review_repairs=1,
        )
        queue = engine.create_queue(plan)
        status = engine.run_desktop_tasks(str(root), queue)

        assert status == "COMPLETED", engine.generate_report(queue)
        assert implementation.calls == 2
        assert (root / source_path).read_text(encoding="utf-8") == correct_text
        review_task = next(
            task
            for task in queue.tasks
            if task.task_type == ExecutionTaskType.CODE_REVIEW
        )
        assert review_task.payload.get("repair_changes")
        assert review_task.payload["review_result"]["approved"] is True
        assert not queue.rollback_performed


def test_failed_build_rolls_back() -> None:
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory) / "project"
        root.mkdir()
        source_path, old_text, new_text = create_git_project(root)
        plan = TestPlan(
            goal=exact_goal(),
            target_files=[source_path],
            implementation_tasks=[
                "Add the smallest safe count-only Timber diagnostic.",
                "Run gradlew assembleArm64FossDebug.",
            ],
            verification_plan=["Verify the build and source scope."],
        )
        engine = ExecutionEngine(
            implementation_engine=FixedImplementationEngine(old_text, new_text),
            code_review_engine=CodeReviewEngine(
                ApprovingReviewClient(),
                FakeRouter(),
            ),
            verification_engine=VerificationEngine(),
            build_engine_factory=FailingBuildEngine,
        )
        queue = engine.create_queue(plan)
        status = engine.run_desktop_tasks(str(root), queue)
        assert status == "FAILED"
        assert queue.rollback_performed
        assert (root / source_path).read_text(encoding="utf-8") == old_text
        assert any(
            "Rolled back" in item for item in queue.rollback_evidence
        )


def test_repair_cycle_shape() -> None:
    plan = TestPlan(
        goal=exact_goal(),
        target_files=["src/Fetcher.kt"],
        implementation_tasks=[
            "Modify Fetcher.kt.",
            "Run gradlew assembleArm64FossDebug.",
        ],
        verification_plan=["Verify everything."],
    )
    engine = ExecutionEngine()
    queue = engine.create_queue(plan)
    for task in queue.tasks:
        task.status = task.status.COMPLETED
    queue.status = "COMPLETED"
    original_count = len(queue.tasks)
    engine.append_repair_cycle(
        queue,
        ["Correct the message format without changing unrelated code."],
    )
    assert len(queue.tasks) == original_count + 4
    assert [task.task_type for task in queue.tasks[-4:]] == [
        ExecutionTaskType.MODIFY_FILE,
        ExecutionTaskType.CODE_REVIEW,
        ExecutionTaskType.BUILD,
        ExecutionTaskType.VERIFY,
    ]
    assert queue.cycle_count == 2
    assert queue.status == "READY"



def phase7_regression_goal() -> str:
    return (
        "Investigate and fix the Collector Mode live-disable navigation "
        "crash. When Collector Mode is disabled while Library is active, "
        "expose anonymous Online Home without an invalid destination. "
        "Do not assume root cause. After GOAL_ACHIEVED update "
        "PROJECT_STATE.md and CHANGELOG.md, complete Learning and Git "
        "closure. Build with gradlew.bat assembleArm64FossDebug and verify "
        "the APK."
    )


def test_phase7_evidence_selection_prefers_navigation_sources() -> None:
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory) / "echo"
        docs = root / "documentation"
        source = root / "app" / "src" / "main" / "java" / "echo"
        docs.mkdir(parents=True)
        source.mkdir(parents=True)

        (docs / "PROJECT_STATE.md").write_text(
            ("Collector Mode navigation crash Online Home history\n" * 300),
            encoding="utf-8",
        )
        (docs / "CHANGELOG.md").write_text(
            ("Collector Mode live-disable navigation crash Online Home\n" * 300),
            encoding="utf-8",
        )
        (source / "MainActivity.kt").write_text(
            "class MainActivity {\n"
            "  val collectorMode = preferences[CollectorModeKey]\n"
            "  NavHost(navController, startDestination = "
            "if (collectorMode) LIBRARY else HOME) {\n"
            "    composable(HOME) { OnlineHome(anonymous = true) }\n"
            "    composable(LIBRARY) { LibraryScreen() }\n"
            "  }\n"
            "}\n",
            encoding="utf-8",
        )
        (source / "ContentSettings.kt").write_text(
            "fun ContentSettings() { Switch(checked = collectorMode, "
            "onCheckedChange = { preferences[CollectorModeKey] = it }) }\n",
            encoding="utf-8",
        )
        (source / "PreferenceKeys.kt").write_text(
            'val CollectorModeKey = booleanPreferencesKey("collectorMode")\n',
            encoding="utf-8",
        )
        (source / "Unrelated.kt").write_text(
            "class Unrelated { fun value() = 1 }\n",
            encoding="utf-8",
        )

        investigation = investigate_request(
            str(root),
            phase7_regression_goal(),
        )
        selected_names = [
            str(item["name"])
            for item in investigation["files"]
        ]
        assert selected_names[:3] == [
            "MainActivity.kt",
            "ContentSettings.kt",
            "PreferenceKeys.kt",
        ], selected_names
        assert investigation["adequate"] is True

        collaboration = AICollaborationLayer(
            NeverCallClient(),
            FakeRouter(),
        )
        records = collaboration.prepare_evidence(
            str(root),
            investigation,
            phase7_regression_goal(),
        )
        assert [record.name for record in records] == [
            "MainActivity.kt",
            "ContentSettings.kt",
            "PreferenceKeys.kt",
        ]
        assert all(
            record.artifact_kind != "documentation"
            for record in records
        )
        assert records[0].required_for_decision is True
        assert collaboration.validate_evidence_adequacy(
            records,
            phase7_regression_goal(),
        ) == []



def test_phase7_supporting_runtime_cannot_crowd_out_exact_decision_sources() -> None:
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        project = root / "Echo-Music-main"
        source_root = (
            project / "app" / "src" / "main" / "kotlin"
            / "com" / "music" / "echo"
        )
        source_root.mkdir(parents=True)

        main_lines = [f"// main filler {number}" for number in range(1, 1419)]
        main_lines[1] = "package iad1tya.echo.music"
        main_lines[549] = (
            "                val (collectorMode) = "
            "rememberPreference(CollectorModeKey, defaultValue = false)"
        )
        main_lines[552] = (
            "                val navigationItems = "
            "remember(listenTogetherInTopBar, collectorMode) { "
        )
        main_lines[553] = (
            "                    if (collectorMode) "
            "listOf(Screens.Library, Screens.Search)"
        )
        main_lines[554] = (
            "                    else Screens.MainScreens"
        )
        main_lines[555] = (
            "                    Screens.MainScreens"
        )
        main_lines[609] = (
            "                    navController.navigate(Screens.Home.route)"
        )
        main_lines[626] = (
            "                    navigationItems.mapNotNull "
            "{ it?.route }.toSet()"
        )
        main_lines[789] = (
            "                NavHost(navController, "
            "startDestination = Screens.Home.route) {"
        )
        main_lines[790] = (
            "                    composable(Screens.Home.route) "
            "{ HomeScreen(navController) }"
        )
        main = source_root / "MainActivity.kt"
        main.write_text("\n".join(main_lines) + "\n", encoding="utf-8")

        constants = source_root / "constants"
        constants.mkdir()
        preference_lines = [
            f"// preference filler {number}" for number in range(1, 781)
        ]
        preference_lines[153] = (
            'val CollectorModeKey = '
            'booleanPreferencesKey("collectorMode")'
        )
        preference = constants / "PreferenceKeys.kt"
        preference.write_text(
            "\n".join(preference_lines) + "\n",
            encoding="utf-8",
        )

        settings_root = source_root / "ui" / "screens" / "settings"
        settings_root.mkdir(parents=True)
        settings_lines = [
            f"// settings filler {number}" for number in range(1, 1260)
        ]
        settings_lines[135] = (
            "    val (collectorMode, onCollectorModeChange) = "
            "rememberPreference(key = CollectorModeKey, "
            "defaultValue = false)"
        )
        # Deliberately earlier unrelated Switch: this must NOT satisfy the
        # Collector Mode write-path surface.
        settings_lines[249] = (
            "    Switch(checked = authEnabled, "
            "onCheckedChange = { authEnabled = it })"
        )
        settings_lines[657] = (
            "    onCheckedChange = onCollectorModeChange,"
        )
        settings_lines[669] = (
            "    onClick = { onCollectorModeChange(!collectorMode) }"
        )
        for line_number in (
            678, 699, 721, 750, 771, 792, 814, 836, 864,
            944, 984, 1005, 1027, 1049, 1071, 1093, 1163, 1206,
        ):
            settings_lines[line_number] = (
                "    onCheckedChange = onUnrelatedPreferenceChange,"
            )
        content_settings = settings_root / "ContentSettings.kt"
        content_settings.write_text(
            "\n".join(settings_lines) + "\n",
            encoding="utf-8",
        )

        screens_root = source_root / "ui" / "screens"
        component_root = source_root / "ui" / "component"
        component_root.mkdir(parents=True)
        screens_lines = [
            "sealed class Screens(val route: String) {",
            "    object Home : Screens(\"home\")",
            "    object Search : Screens(\"search\")",
            "    object ListenTogether : Screens(\"listen\")",
            "    object Library : Screens(\"library\")",
        ]
        screens_lines.extend(
            f"    // screens filler {number}" for number in range(6, 45)
        )
        screens_lines.extend([
            "    companion object {",
            "        val MainScreens: List<Screens>",
            "            get() = listOf(Home, Search, "
            "ListenTogether, Library)",
            "    }",
            "}",
        ])
        screens = screens_root / "Screens.kt"
        screens.write_text(
            "\n".join(screens_lines) + "\n",
            encoding="utf-8",
        )

        toolbar_lines = [
            f"// toolbar filler {number}" for number in range(1, 597)
        ]
        toolbar_lines[250] = (
            "                val selected = isSelected(screen)"
        )
        toolbar = component_root / "FloatingNavigationToolbar.kt"
        toolbar.write_text(
            "\n".join(toolbar_lines) + "\n",
            encoding="utf-8",
        )

        library_root = screens_root / "library"
        library_root.mkdir()
        library = library_root / "LibraryScreen.kt"
        library.write_text(
            "fun LibraryScreen() { "
            "val collectorMode = rememberPreference("
            "CollectorModeKey, false) }\n",
            encoding="utf-8",
        )
        home = screens_root / "HomeScreen.kt"
        home.write_text(
            "fun HomeScreen(navController: Any) { "
            "val onlineHome = Screens.Home.route }\n",
            encoding="utf-8",
        )

        crash = root / "captured-crash-logcat.txt"
        crash.write_text(
            "07-19 E CrashHandler: App crashed\n"
            "07-19 E CrashHandler: java.lang.NullPointerException: "
            "Parameter specified as non-null is null: "
            "method iad1tya.echo.music.MainActivity.lambda, "
            "parameter screen\n"
            "07-19 E CrashHandler: at iad1tya.echo.music."
            "MainActivity.lambda(MainActivity.kt:2)\n"
            "07-19 E CrashHandler: at iad1tya.echo.music.ui.component."
            "FloatingNavigationToolbarKt.ToolbarItemsContainer"
            "(FloatingNavigationToolbar.kt:251)\n",
            encoding="utf-8",
        )

        clean = root / "successful-logcat.txt"
        report = root / "device-report.json"
        package_dump = root / "package.txt"
        window_dump = root / "window.txt"
        clean.write_text("clean successful runtime\n", encoding="utf-8")
        report.write_text('{"success": true}\n', encoding="utf-8")
        package_dump.write_text(
            "versionCode=516 versionName=5.2.22\n",
            encoding="utf-8",
        )
        window_dump.write_text(
            "iad1tya.echo.music.debug/MainActivityAlias\n",
            encoding="utf-8",
        )

        required = [
            "preference_declaration",
            "preference_write_path",
            "preference_observation_path",
            "navigation_graph",
            "live_destination_transition",
            "online_home_reachability",
            "runtime_fatal_exception",
            "runtime_stack_trace",
            "runtime_source_frame",
        ]

        def item(
            path,
            score,
            coverage,
            coverage_lines,
            *,
            kind="source",
            explicit=False,
            runtime_frames=None,
        ):
            return {
                "name": path.name,
                "path": str(path),
                "artifact_kind": kind,
                "relevance_score": score,
                "coverage_tags": list(coverage),
                "coverage_lines": dict(coverage_lines),
                "explicit_reference": explicit,
                "runtime_source_frame_lines": list(runtime_frames or []),
                "focus_lines": sorted({
                    line
                    for values in coverage_lines.values()
                    for line in values
                }),
                "match_reasons": ["production-shaped-regression"],
            }

        investigation = {
            "adequate": True,
            "required_coverage": required,
            "files": [
                item(
                    main,
                    514,
                    [
                        "preference_write_path",
                        "preference_observation_path",
                        "navigation_graph",
                        "live_destination_transition",
                        "online_home_reachability",
                        "runtime_source_frame",
                    ],
                    {
                        # This intentionally reproduces the false file-level
                        # preference-write claim from the failed production run.
                        "preference_write_path": [553],
                        "preference_observation_path": [550],
                        "navigation_graph": [553, 790],
                        "live_destination_transition": [610],
                        "online_home_reachability": [790],
                        "runtime_source_frame": [2],
                    },
                    explicit=True,
                    runtime_frames=[2],
                ),
                item(
                    crash,
                    414,
                    ["runtime_fatal_exception", "runtime_stack_trace"],
                    {
                        "runtime_fatal_exception": [1, 2],
                        "runtime_stack_trace": [3, 4],
                    },
                    kind="runtime_evidence",
                    explicit=True,
                ),
                item(
                    preference,
                    258,
                    ["preference_declaration", "preference_write_path"],
                    {
                        "preference_declaration": [154],
                        # Also intentionally false: declaration is not a write.
                        "preference_write_path": [154],
                    },
                ),
                item(
                    report,
                    404,
                    ["supporting"],
                    {},
                    kind="runtime_evidence",
                    explicit=True,
                ),
                item(
                    package_dump,
                    386,
                    ["supporting"],
                    {},
                    kind="runtime_evidence",
                    explicit=True,
                ),
                item(
                    window_dump,
                    358,
                    ["supporting"],
                    {},
                    kind="runtime_evidence",
                    explicit=True,
                ),
                item(
                    clean,
                    390,
                    ["supporting"],
                    {},
                    kind="runtime_evidence",
                    explicit=True,
                ),
                item(
                    toolbar,
                    424,
                    ["navigation_graph", "runtime_source_frame"],
                    {
                        "navigation_graph": [251],
                        "runtime_source_frame": [251],
                    },
                    explicit=True,
                    runtime_frames=[251],
                ),
                item(
                    content_settings,
                    352,
                    [
                        "preference_write_path",
                        "preference_observation_path",
                    ],
                    {
                        "preference_observation_path": [136],
                        "preference_write_path": [
                            136, 250, 658, 670, 679, 700, 722, 751,
                            772, 793, 815, 837, 865, 945, 985, 1006,
                            1028, 1050, 1072, 1094, 1164, 1207,
                        ],
                    },
                ),
                item(
                    screens,
                    336,
                    ["navigation_graph", "online_home_reachability"],
                    {
                        "navigation_graph": [46],
                        "online_home_reachability": [46],
                    },
                    explicit=True,
                ),
                item(
                    library,
                    312,
                    [
                        "preference_observation_path",
                        "navigation_graph",
                    ],
                    {
                        "preference_observation_path": [1],
                        "navigation_graph": [1],
                    },
                ),
                item(
                    home,
                    278,
                    ["navigation_graph", "online_home_reachability"],
                    {
                        "navigation_graph": [1],
                        "online_home_reachability": [1],
                    },
                ),
            ],
        }

        goal = (
            "PHASE 7 SECOND RUNTIME CRASH FIX — COLLECTOR MODE "
            "LIVE DISABLE\n"
            "Captured Logcat fatal exception and app crash while "
            "Collector Mode was disabled live. Reach anonymous Online Home.\n"
            "Inspect exact source:\n"
            f"{main}\n"
            f"{screens}\n"
            f"{toolbar}\n"
            f"{crash}\n"
        )

        previous = Path.cwd()
        os.chdir(root)
        try:
            layer = AICollaborationLayer(
                NeverCallClient(),
                RuntimeCrashRouter(),
            )
            records = layer.prepare_evidence(
                str(project),
                investigation,
                goal,
            )
            names = [record.name for record in records]

            assert "ContentSettings.kt" in names, names
            assert "Screens.kt" in names, names
            assert "device-report.json" not in names, names
            assert "package.txt" not in names, names
            assert "window.txt" not in names, names
            assert "successful-logcat.txt" not in names, names

            content_records = [
                record for record in records
                if record.name == "ContentSettings.kt"
            ]
            assert any(
                "preference_write_path" in record.coverage_tags
                and any(
                    (
                        "onCheckedChange = onCollectorModeChange" in line
                        or "onCollectorModeChange(!collectorMode)" in line
                    )
                    for line in record.lines
                )
                for record in content_records
            )
            assert not any(
                "preference_write_path" in record.coverage_tags
                and any("authEnabled" in line for line in record.lines)
                and not any(
                    "onCollectorModeChange" in line
                    for line in record.lines
                )
                for record in content_records
            )
            write_records = [
                record
                for record in content_records
                if "preference_write_path" in record.coverage_tags
            ]
            assert any(
                record.source_line_start <= 658 <= record.source_line_end
                or record.source_line_start <= 670 <= record.source_line_end
                for record in write_records
            ), [
                (
                    record.source_line_start,
                    record.source_line_end,
                    record.coverage_tags,
                )
                for record in content_records
            ]

            payload = layer._deterministic_stage_a_payload(
                goal,
                records,
            )
            fact_surfaces = {
                fact["surface"] for fact in payload["facts"]
            }
            assert set(required).issubset(fact_surfaces), (
                sorted(set(required) - fact_surfaces),
                names,
            )

            package = layer.request_decision_package(
                "",
                investigation,
                goal,
                records,
            )
            assert (
                package["decision_guard"]["action"]
                == "DETERMINISTIC_MAIN_SCREENS_INIT_COMPILER"
            )
            assert (
                package["decision_guard"]["source_state"]
                == "ALREADY_FIXED"
            )
            assert package["plan"]["change_required"] is False
            assert package["plan"]["verification_only"] is True
        finally:
            os.chdir(previous)


def test_source_line_windows_and_strict_citations() -> None:
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory) / "project"
        source = root / "src"
        source.mkdir(parents=True)

        lines = [f"// filler source line {index}" for index in range(1, 701)]
        lines[603] = (
            'val CollectorModeKey = booleanPreferencesKey("collectorMode")'
        )
        (source / "Navigation.kt").write_text(
            "\n".join(lines) + "\n",
            encoding="utf-8",
        )
        goal = (
            "Investigate and fix the CollectorModeKey navigation crash in "
            "Navigation.kt."
        )
        collaboration = AICollaborationLayer(
            NeverCallClient(),
            FakeRouter(),
        )
        investigation = investigate_request(str(root), goal)
        records = collaboration.prepare_evidence(
            str(root),
            investigation,
            goal,
        )
        record = records[0]
        assert record.source_line_start <= 604 <= record.source_line_end
        numbered = collaboration._numbered_evidence(records)
        assert "L0604 | val CollectorModeKey" in numbered

        valid = _decision_package(False)
        valid["analysis"]["evidence_references"][0].update(
            {
                "line_start": 604,
                "line_end": 604,
                "claim": "CollectorModeKey is defined on source line 604.",
            }
        )
        assert collaboration.validate_decision_package(
            valid,
            records,
            goal,
        ) == []
        assert (
            valid["analysis"]["evidence_references"][0][
                "verified_source_line_start"
            ]
            == 604
        )

        invalid = _decision_package(False)
        invalid["analysis"]["evidence_references"][0].update(
            {
                "line_start": 300,
                "line_end": 300,
                "claim": "This range was not supplied to the model.",
            }
        )
        errors = collaboration.validate_decision_package(
            invalid,
            records,
            goal,
        )
        assert any(
            "outside the supplied source-line window" in error
            for error in errors
        ), errors

        collaboration._last_validated_facts = [{
            "evidence_id": "E1",
            "line_start": 604,
            "line_end": 604,
            "surface": "supporting",
            "fact": "CollectorModeKey is defined on source line 604.",
        }]
        repair_prompt = collaboration.build_repair_prompt(
            goal,
            records,
            invalid,
            "Citation is outside the supplied source-line window.",
        )
        assert '"evidence_id":"E1"' in repair_prompt
        assert '"line_start":604' in repair_prompt
        assert "L0604 |" not in repair_prompt


def test_evidence_adequacy_blocks_documentation_only_code_decision() -> None:
    record = EvidenceRecord(
        evidence_id="E1",
        name="PROJECT_STATE.md",
        path="documentation/PROJECT_STATE.md",
        lines=["Historical Collector Mode notes."],
        total_lines=1,
        required_for_decision=True,
        selection_reason="explicit_reference",
        artifact_kind="documentation",
        relevance_score=100,
    )
    errors = AICollaborationLayer(
        NeverCallClient(),
        FakeRouter(),
    ).validate_evidence_adequacy(
        [record],
        phase7_regression_goal(),
    )
    assert any("only project documentation" in error for error in errors)

    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory) / "project"
        root.mkdir()
        doc = root / "PROJECT_STATE.md"
        doc.write_text("Historical project record.\n", encoding="utf-8")
        investigation = {
            "goal": phase7_regression_goal(),
            "files": [
                {
                    "name": doc.name,
                    "path": str(doc),
                    "extension": ".md",
                    "artifact_kind": "documentation",
                    "relevance_score": 100,
                    "matched_terms": ["collector", "navigation"],
                    "match_lines": [1],
                    "match_reasons": ["documentation_history"],
                    "explicit_reference": True,
                }
            ],
            "summary": "Documentation-only evidence.",
            "context": "Historical project record.",
            "adequacy_errors": [],
        }
        orchestrator = Orchestrator()
        orchestrator.configure(phase7_regression_goal())
        result = orchestrator.run_foundation_cycle(
            project_path=str(root),
            project_context="",
            investigation_runner=lambda _path, _goal: investigation,
            collaboration=AICollaborationLayer(
                NeverCallClient(),
                FakeRouter(),
            ),
            analysis_engine=None,
            planning_engine=None,
            review_engine=None,
        )
        assert result.outcome == "BLOCKED"
        assert any(
            "No readable decision evidence" in error
            for error in result.validation_errors
        )


def test_repair_prompt_exposes_valid_citation_bounds() -> None:
    record = EvidenceRecord(
        evidence_id="E1",
        name="Navigation.kt",
        path="src/Navigation.kt",
        lines=["line 580", "line 581", "line 582"],
        total_lines=900,
        required_for_decision=True,
        selection_reason="semantic_ranked_source",
        source_line_start=580,
        artifact_kind="source",
        relevance_score=60,
    )
    previous = _decision_package(True)
    previous["analysis"]["evidence_references"][0].update(
        {
            "line_start": 950,
            "line_end": 960,
            "claim": "Invalid fabricated range.",
        }
    )
    previous["plan"].update(
        {
            "target_evidence_ids": ["E1"],
            "implementation_tasks": ["Repair navigation."],
            "verification_plan": ["Verify navigation source."],
            "rollback_plan": ["Restore checkpoint."],
        }
    )
    collaboration = AICollaborationLayer(
        NeverCallClient(),
        FakeRouter(),
    )
    collaboration._last_validated_facts = [{
        "evidence_id": "E1",
        "line_start": 580,
        "line_end": 580,
        "surface": "supporting",
        "fact": "Navigation uses the current destination state.",
    }]
    prompt = collaboration.build_repair_prompt(
        "Fix navigation crash.",
        [record],
        previous,
        "Citation is outside supplied evidence.",
    )
    assert "E1=580-582" in prompt
    assert "CITATION-VALIDATED STAGE-A FACT CATALOG" in prompt
    assert '"line_start":580' in prompt
    assert "L0580 | line 580" not in prompt



def test_phase7_multiregion_windows_cover_architecture() -> None:
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory) / "echo"
        source = root / "app" / "src" / "main" / "kotlin" / "echo"
        source.mkdir(parents=True)

        main_lines = [f"// main filler {index}" for index in range(1, 1001)]
        main_lines[99] = (
            "val collectorMode by dataStore.data.map { "
            "it[CollectorModeKey] ?: false }.collectAsState(false)"
        )
        main_lines[499] = (
            "NavHost(navController, startDestination = "
            "if (collectorMode) LIBRARY else HOME) {"
        )
        main_lines[519] = "composable(HOME) { HomeScreen() }"
        main_lines[899] = (
            "LaunchedEffect(collectorMode) { "
            "if (!collectorMode) navController.navigate(HOME) }"
        )
        (source / "MainActivity.kt").write_text(
            "\n".join(main_lines) + "\n",
            encoding="utf-8",
        )

        settings_lines = [
            f"// settings filler {index}" for index in range(1, 701)
        ]
        settings_lines[599] = (
            "SwitchPreference(checked = collectorMode, "
            "onCheckedChange = { enabled -> dataStore.edit { "
            "it[CollectorModeKey] = enabled } })"
        )
        (source / "ContentSettings.kt").write_text(
            "\n".join(settings_lines) + "\n",
            encoding="utf-8",
        )

        key_lines = [f"// key filler {index}" for index in range(1, 401)]
        key_lines[299] = (
            'val CollectorModeKey = booleanPreferencesKey("collectorMode")'
        )
        (source / "PreferenceKeys.kt").write_text(
            "\n".join(key_lines) + "\n",
            encoding="utf-8",
        )

        investigation = investigate_request(
            str(root),
            phase7_regression_goal(),
        )
        assert investigation["adequate"] is True, investigation[
            "adequacy_errors"
        ]

        collaboration = AICollaborationLayer(
            NeverCallClient(),
            FakeRouter(),
        )
        records = collaboration.prepare_evidence(
            str(root),
            investigation,
            phase7_regression_goal(),
        )
        covered = {
            tag for record in records for tag in record.coverage_tags
        }
        required = set(investigation["required_coverage"])
        assert required.issubset(covered), (required, covered)
        assert collaboration.validate_evidence_adequacy(
            records,
            phase7_regression_goal(),
        ) == []

        main_records = [
            record for record in records if record.name == "MainActivity.kt"
        ]
        assert len(main_records) >= 2, [
            (record.source_line_start, record.source_line_end)
            for record in main_records
        ]
        supplied_main = "\n".join(
            line for record in main_records for line in record.lines
        )
        assert "collectAsState" in supplied_main
        assert "NavHost" in supplied_main
        assert "HomeScreen" in supplied_main
        assert "LaunchedEffect" in supplied_main

        prompt = collaboration.build_decision_prompt(
            "Historical documentation context. " * 500,
            investigation,
            phase7_regression_goal(),
            records,
        )
        assert len(prompt) < 50000, len(prompt)
        assert "Investigation Goal:" not in prompt


def test_decision_timeout_retries_with_fallback_model() -> None:
    class FallbackRouter:
        def resolve(self, capability: str, prompt: str = "") -> str:
            return "model-a"

        def describe_routes(self):
            return {"decision": ["model-a", "model-b"]}

        def installed_models(self):
            return {"model-a", "model-b"}

    class TimeoutThenSuccessClient:
        def __init__(self):
            self.calls = []
            self.unloaded = []
            self.last_structured_response_metadata = {}

        def structured_chat(self, *args, **kwargs):
            self.calls.append(kwargs)
            call_number = len(self.calls)
            if call_number == 1:
                self.last_structured_response_metadata = {
                    "model": kwargs["model"],
                    "timed_out": True,
                    "timeout_kind": "hard",
                    "timeout_seconds": kwargs["read_timeout"],
                }
                raise StructuredRequestTimeout(
                    kwargs["model"],
                    kwargs["read_timeout"],
                )
            self.last_structured_response_metadata = {
                "model": kwargs["model"],
                "elapsed_seconds": 1.0,
                "prompt_tokens_per_second": 20.0,
                "output_tokens_per_second": 10.0,
                "first_token_latency_seconds": 0.1,
            }
            if call_number == 2:
                return json.dumps(
                    {
                        "facts": [
                            {
                                "evidence_id": "E1",
                                "line_start": 1,
                                "line_end": 1,
                                "surface": "supporting",
                                "fact": "The navigation function currently exists.",
                            }
                        ],
                        "unknowns": [],
                    }
                )
            return json.dumps(_decision_package(False))

        def unload_model(self, model):
            self.unloaded.append(model)
            return True

    record = EvidenceRecord(
        evidence_id="E1",
        name="Navigation.kt",
        path="src/Navigation.kt",
        lines=["fun navigation() = Unit"],
        total_lines=1,
        required_for_decision=True,
        selection_reason="coverage_ranked_window",
        source_line_start=1,
        artifact_kind="source",
        relevance_score=50,
    )
    client = TimeoutThenSuccessClient()
    collaboration = AICollaborationLayer(client, FallbackRouter())
    previous_cwd = Path.cwd()
    with tempfile.TemporaryDirectory() as directory:
        os.chdir(directory)
        try:
            package = collaboration.request_decision_package(
                "",
                {"summary": "One source file selected."},
                "Investigate Navigation.kt and determine whether a change is needed.",
                [record],
            )
        finally:
            os.chdir(previous_cwd)
    assert package["plan"]["change_required"] is False
    assert [call["model"] for call in client.calls] == [
        "model-a",
        "model-b",
        "model-a",
    ]
    assert all(call["read_timeout"] >= 600 for call in client.calls)
    assert all(call["idle_timeout"] >= 240 for call in client.calls)
    assert client.calls[0]["response_format"]["type"] == "object"
    assert client.unloaded == ["model-a"]


def test_double_decision_timeout_blocks_without_workspace_crash() -> None:
    class FallbackRouter:
        def resolve(self, capability: str, prompt: str = "") -> str:
            return "model-a"

        def describe_routes(self):
            return {"decision": ["model-a", "model-b"]}

        def installed_models(self):
            return {"model-a", "model-b"}

    class AlwaysTimeoutClient:
        def __init__(self):
            self.last_structured_response_metadata = {}

        def structured_chat(self, *args, **kwargs):
            self.last_structured_response_metadata = {
                "model": kwargs["model"],
                "timed_out": True,
                "timeout_seconds": kwargs["read_timeout"],
            }
            raise StructuredRequestTimeout(
                kwargs["model"],
                kwargs["read_timeout"],
            )

        def unload_model(self, model):
            return True

    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory) / "project"
        source = root / "src"
        source.mkdir(parents=True)
        (source / "Navigation.kt").write_text(
            "fun navigationCrashSurface() = Unit\n",
            encoding="utf-8",
        )
        goal = "Investigate the navigation crash in Navigation.kt."
        orchestrator = Orchestrator()
        orchestrator.configure(goal)
        result = orchestrator.run_foundation_cycle(
            project_path=str(root),
            project_context="",
            investigation_runner=investigate_request,
            collaboration=AICollaborationLayer(
                AlwaysTimeoutClient(),
                FallbackRouter(),
            ),
            analysis_engine=None,
            planning_engine=None,
            review_engine=None,
        )
        assert result.outcome == "BLOCKED"
        assert orchestrator.current_phase() == "STOP"
        assert any(
            "timeout" in error.lower()
            for error in result.validation_errors
        ), result.validation_errors




def test_evidence_overlap_dedup_and_minimal_required_set() -> None:
    records = [
        EvidenceRecord(
            evidence_id="E1",
            name="MainActivity.kt",
            path="src/MainActivity.kt",
            lines=[f"line {number}" for number in range(100, 172)],
            total_lines=500,
            required_for_decision=True,
            source_line_start=100,
            relevance_score=100,
            coverage_tags=[
                "preference_observation_path",
                "navigation_graph",
                "live_destination_transition",
                "online_home_reachability",
            ],
        ),
        EvidenceRecord(
            evidence_id="E2",
            name="MainActivity.kt",
            path="src/MainActivity.kt",
            lines=[f"line {number}" for number in range(150, 222)],
            total_lines=500,
            required_for_decision=True,
            source_line_start=150,
            relevance_score=90,
            coverage_tags=[
                "navigation_graph",
                "live_destination_transition",
            ],
        ),
        EvidenceRecord(
            evidence_id="E3",
            name="PreferenceKeys.kt",
            path="src/PreferenceKeys.kt",
            lines=["val CollectorModeKey = key()"],
            total_lines=1,
            required_for_decision=True,
            source_line_start=1,
            relevance_score=80,
            coverage_tags=["preference_declaration"],
        ),
        EvidenceRecord(
            evidence_id="E4",
            name="ContentSettings.kt",
            path="src/ContentSettings.kt",
            lines=["set CollectorModeKey"],
            total_lines=1,
            required_for_decision=True,
            source_line_start=1,
            relevance_score=70,
            coverage_tags=["preference_write_path"],
        ),
    ]
    collaboration = AICollaborationLayer(NeverCallClient(), FakeRouter())
    merged = collaboration._merge_overlapping_evidence_records(records)
    assert len([r for r in merged if r.path == "src/MainActivity.kt"]) == 2
    # Union is 122 lines, beyond the 120-line merge cap, so no unsafe giant
    # window is created. A smaller overlap is covered by the dedicated budget
    # batching test below.
    collaboration._mark_minimal_required_records(
        merged,
        phase7_regression_goal(),
    )
    required = [record for record in merged if record.required_for_decision]
    covered = {tag for record in required for tag in record.coverage_tags}
    assert set(collaboration._required_architecture_coverage(
        phase7_regression_goal()
    )).issubset(covered)
    assert len(required) == 3


def test_prompt_budget_splits_large_evidence() -> None:
    collaboration = AICollaborationLayer(NeverCallClient(), FakeRouter())
    records = []
    for index in range(6):
        lines = [
            (f"fun block{index}_{line}() = \"" + "x" * 120 + "\"")
            for line in range(72)
        ]
        records.append(
            EvidenceRecord(
                evidence_id=f"E{index + 1}",
                name=f"Source{index}.kt",
                path=f"src/Source{index}.kt",
                lines=lines,
                total_lines=72,
                required_for_decision=index < 3,
                source_line_start=1,
                relevance_score=100 - index,
                coverage_tags=["navigation_graph"] if index == 0 else [],
            )
        )
    batches = collaboration._pack_stage_a_batches(
        "Investigate a navigation defect.",
        records,
    )
    assert len(batches) > 1
    for number, batch in enumerate(batches, start=1):
        prompt = collaboration._stage_a_prompt(
            "Investigate a navigation defect.",
            batch,
            number,
            len(batches),
        )
        output_tokens = collaboration._stage_a_output_tokens(batch)
        assert collaboration._choose_context_window(
            prompt,
            output_tokens,
        ) is not None
        if len(batch) > 1:
            assert collaboration._estimate_tokens(prompt) <= (
                collaboration.MAX_STAGE_A_ESTIMATED_INPUT_TOKENS
            )


def test_stage_a_checkpoint_resume() -> None:
    class Router:
        def resolve(self, capability: str, prompt: str = "") -> str:
            return "model-a"

        def describe_routes(self):
            return {"decision": ["model-a", "model-b"]}

        def installed_models(self):
            return {"model-a", "model-b"}

    class SuccessfulClient:
        def __init__(self):
            self.calls = []
            self.last_structured_response_metadata = {}

        def structured_chat(self, *args, **kwargs):
            call = dict(kwargs)
            call["messages"] = args[0]
            self.calls.append(call)
            self.last_structured_response_metadata = {
                "model": kwargs["model"],
                "elapsed_seconds": 1.0,
                "prompt_tokens_per_second": 20.0,
                "output_tokens_per_second": 10.0,
                "first_token_latency_seconds": 0.1,
            }
            prompt = args[0][0]["content"]
            if "STAGE A" in prompt:
                match = re.search(
                    r"(E\d+) \| .*?\n.*?source-line window: (\d+)-(\d+)",
                    prompt,
                    re.DOTALL,
                )
                assert match, prompt
                return json.dumps(
                    {
                        "facts": [
                            {
                                "evidence_id": match.group(1),
                                "line_start": int(match.group(2)),
                                "line_end": int(match.group(2)),
                                "surface": "supporting",
                                "fact": "The current source contains the navigation function.",
                            }
                        ],
                        "unknowns": [],
                    }
                )
            return json.dumps(_decision_package(False))

        def unload_model(self, model):
            return True

    record = EvidenceRecord(
        evidence_id="E1",
        name="Navigation.kt",
        path="src/Navigation.kt",
        lines=["fun navigation() = Unit"],
        total_lines=1,
        required_for_decision=True,
        source_line_start=1,
        relevance_score=50,
    )
    previous_cwd = Path.cwd()
    with tempfile.TemporaryDirectory() as directory:
        os.chdir(directory)
        try:
            first_client = SuccessfulClient()
            first = AICollaborationLayer(first_client, Router())
            first.request_decision_package(
                "",
                {"summary": "Navigation source selected."},
                "Investigate Navigation.kt.",
                [record],
            )
            assert len(first_client.calls) == 2

            second_client = SuccessfulClient()
            second = AICollaborationLayer(second_client, Router())
            second.request_decision_package(
                "",
                {"summary": "Navigation source selected."},
                "Investigate Navigation.kt.",
                [record],
            )
            assert len(second_client.calls) == 0
        finally:
            os.chdir(previous_cwd)


def test_streaming_structured_chat_records_progress() -> None:
    class FakeResponse:
        ok = True
        status_code = 200
        text = ""

        def iter_lines(self):
            yield json.dumps(
                {
                    "model": "fake-model",
                    "message": {"content": '{"ok":'},
                    "done": False,
                }
            ).encode("utf-8")
            yield json.dumps(
                {
                    "model": "fake-model",
                    "message": {"content": "true}"},
                    "done": True,
                    "done_reason": "stop",
                    "prompt_eval_count": 10,
                    "eval_count": 3,
                    "prompt_eval_duration": 1_000_000_000,
                    "eval_duration": 1_000_000_000,
                }
            ).encode("utf-8")

        def close(self):
            return None

    import integrations.openwebui_client as client_module

    original_post = client_module.requests.post
    client_module.requests.post = lambda *args, **kwargs: FakeResponse()
    try:
        client = OpenWebUIClient(
            "http://localhost:3000",
            "a@example.invalid",
            "password",
            model="fake-model",
        )
        result = client.structured_chat(
            [{"role": "user", "content": "Return JSON."}],
            response_format={"type": "json_object"},
            context_window=8192,
            read_timeout=600,
            idle_timeout=240,
        )
    finally:
        client_module.requests.post = original_post

    assert json.loads(result) == {"ok": True}
    metadata = client.last_structured_response_metadata
    assert metadata["chunks_seen"] == 2
    assert metadata["prompt_tokens_per_second"] == 10.0
    assert metadata["output_tokens_per_second"] == 3.0
    assert metadata["hard_timeout_seconds"] == 600
    assert metadata["idle_timeout_seconds"] == 240

def test_stage_b_citations_must_reuse_validated_facts() -> None:
    record = EvidenceRecord(
        evidence_id="E1",
        name="Navigation.kt",
        path="src/Navigation.kt",
        lines=[
            "fun observedFact() = true",
            "fun unrelatedLine() = false",
        ],
        total_lines=2,
        required_for_decision=True,
        source_line_start=1,
        relevance_score=50,
    )
    collaboration = AICollaborationLayer(NeverCallClient(), FakeRouter())
    collaboration._last_validated_facts = [
        {
            "evidence_id": "E1",
            "line_start": 1,
            "line_end": 1,
            "surface": "supporting",
            "fact": "The observed fact returns true.",
        }
    ]
    package = _decision_package(False)
    package["analysis"]["evidence_references"][0].update(
        {
            "line_start": 2,
            "line_end": 2,
            "claim": "The unrelated line returns false.",
        }
    )
    errors = collaboration.validate_decision_package(
        package,
        [record],
        "Investigate Navigation.kt.",
    )
    assert any(
        "not validated by Stage A" in error
        for error in errors
    ), errors



def test_phase7_shape_uses_practical_stage_a_batches() -> None:
    collaboration = AICollaborationLayer(NeverCallClient(), FakeRouter())
    records = []
    coverage = [
        ["live_destination_transition", "navigation_graph", "online_home_reachability"],
        ["navigation_graph", "preference_observation_path"],
        ["live_destination_transition", "navigation_graph"],
        ["preference_declaration", "preference_write_path"],
        ["preference_observation_path", "preference_write_path"],
        ["online_home_reachability", "navigation_graph"],
        ["navigation_graph"],
    ]
    line_counts = [72, 72, 72, 72, 110, 72, 72]
    for index, (tags, count) in enumerate(zip(coverage, line_counts), start=1):
        records.append(
            EvidenceRecord(
                evidence_id=f"E{index}",
                name=f"Source{index}.kt",
                path=f"src/Source{index}.kt",
                lines=[
                    f"fun source_{index}_{line}() = \"" + "x" * 48 + "\""
                    for line in range(count)
                ],
                total_lines=count,
                required_for_decision=True,
                source_line_start=1,
                relevance_score=500 - index,
                coverage_tags=tags,
            )
        )
    batches = collaboration._pack_stage_a_batches(
        phase7_regression_goal(),
        records,
    )
    assert len(batches) >= 3, len(batches)
    assert sum(len(batch) for batch in batches) == len(records)
    for number, batch in enumerate(batches, start=1):
        prompt = collaboration._stage_a_prompt(
            phase7_regression_goal(),
            batch,
            number,
            len(batches),
        )
        if len(batch) > 1:
            assert collaboration._estimate_tokens(prompt) <= (
                collaboration.MAX_STAGE_A_ESTIMATED_INPUT_TOKENS
            )


def test_incomplete_outer_json_never_salvages_nested_fact() -> None:
    truncated = (
        '{"facts":[{"evidence_id":"E1","line_start":1,'
        '"line_end":1,"surface":"supporting","fact":"valid nested fact"}'
    )
    try:
        AICollaborationLayer._extract_json_object(truncated)
    except ValueError as error:
        assert "complete top-level JSON" in str(error)
    else:
        raise AssertionError("Truncated outer JSON was incorrectly accepted.")


def test_markdown_fenced_complete_json_is_accepted() -> None:
    payload = AICollaborationLayer._extract_json_object(
        '```json\n{"facts": [], "unknowns": []}\n```'
    )
    assert payload == {"facts": [], "unknowns": []}


def test_stage_a_output_budget_scales_with_required_records() -> None:
    collaboration = AICollaborationLayer(NeverCallClient(), FakeRouter())
    one = [
        EvidenceRecord(
            evidence_id="E1",
            name="One.kt",
            path="src/One.kt",
            lines=["fun one() = Unit"],
            total_lines=1,
            required_for_decision=True,
        )
    ]
    three = one + [
        EvidenceRecord(
            evidence_id=f"E{index}",
            name=f"{index}.kt",
            path=f"src/{index}.kt",
            lines=["fun x() = Unit"],
            total_lines=1,
            required_for_decision=True,
        )
        for index in (2, 3)
    ]
    assert collaboration._stage_a_output_tokens(one) >= 700
    assert collaboration._stage_a_output_tokens(three) > (
        collaboration._stage_a_output_tokens(one)
    )
    assert collaboration._stage_a_output_tokens(three) <= 1200


def test_done_reason_length_is_classified_before_nested_json() -> None:
    class Router:
        def resolve(self, capability: str, prompt: str = "") -> str:
            return "model-a"

        def describe_routes(self):
            return {"decision": ["model-a", "model-b"]}

        def installed_models(self):
            return {"model-a", "model-b"}

    class Client:
        def __init__(self):
            self.calls = []
            self.last_structured_response_metadata = {}

        def structured_chat(self, *args, **kwargs):
            self.calls.append(kwargs["model"])
            if kwargs["model"] == "model-a":
                self.last_structured_response_metadata = {
                    "done_reason": "length",
                    "eval_count": kwargs["max_tokens"],
                    "elapsed_seconds": 1.0,
                }
                return (
                    '{"facts":[{"evidence_id":"E1","line_start":1,'
                    '"line_end":1,"surface":"supporting",'
                    '"fact":"complete nested fact"}'
                )
            self.last_structured_response_metadata = {
                "done_reason": "stop",
                "elapsed_seconds": 1.0,
                "prompt_tokens_per_second": 10.0,
                "output_tokens_per_second": 5.0,
                "first_token_latency_seconds": 0.1,
            }
            return '{"facts": [], "unknowns": []}'

        def unload_model(self, model):
            return True

    previous_cwd = Path.cwd()
    with tempfile.TemporaryDirectory() as directory:
        os.chdir(directory)
        try:
            client = Client()
            collaboration = AICollaborationLayer(client, Router())
            payload = collaboration._run_bounded_structured_request(
                prompt="Return facts.",
                response_format={"type": "json_object"},
                output_tokens=700,
                goal="Investigate navigation.",
                stage="decision_fact_extraction",
            )
            assert payload == {"facts": [], "unknowns": []}
            assert client.calls == ["model-a", "model-b"]
            protocol_logs = list(
                (Path(directory) / "workspace_logs" / "decision_protocol").glob("*.json")
            )
            assert protocol_logs
            logged = json.loads(protocol_logs[0].read_text(encoding="utf-8"))
            assert "truncated" in logged["error"].lower()
            assert "facts must be a list" not in logged["error"].lower()
        finally:
            os.chdir(previous_cwd)



def test_stage_a_prompt_and_schema_constrain_surface_contract() -> None:
    collaboration = AICollaborationLayer(NeverCallClient(), FakeRouter())
    record = EvidenceRecord(
        evidence_id="E5",
        name="ContentSettings.kt",
        path="src/ContentSettings.kt",
        lines=[
            "val collectorMode by rememberPreference(CollectorModeKey, false)",
            "Switch(checked = collectorMode, onCheckedChange = { collectorMode = it })",
        ],
        total_lines=2,
        required_for_decision=True,
        source_line_start=103,
        relevance_score=422,
        coverage_tags=[
            "navigation_graph",
            "preference_observation_path",
            "preference_write_path",
        ],
    )
    prompt = collaboration._stage_a_prompt(
        phase7_regression_goal(),
        [record],
        3,
        7,
    )
    allowed_section = prompt.split(
        "ALLOWED SURFACES BY EVIDENCE ID", 1
    )[1].split("REQUIRED EVIDENCE IDS IN THIS BATCH", 1)[0]
    assert "E5:" in allowed_section
    assert "navigation_graph" in allowed_section
    assert "preference_observation_path" in allowed_section
    assert "preference_write_path" in allowed_section
    assert "supporting" in allowed_section
    assert "preference_declaration" not in allowed_section
    assert "online_home_reachability" not in allowed_section
    assert "surface MUST be exactly one label" in prompt

    schema = collaboration._fact_extraction_schema([record])
    properties = schema["properties"]["facts"]["items"]["properties"]
    assert properties["evidence_id"]["enum"] == ["E5"]
    assert set(properties["surface"]["enum"]) == {
        "navigation_graph",
        "preference_observation_path",
        "preference_write_path",
        "supporting",
    }
    assert properties["line_start"]["minimum"] == 103
    assert properties["line_end"]["maximum"] == 104


def test_stage_a_fallback_receives_exact_validation_feedback() -> None:
    class Router:
        def resolve(self, capability: str, prompt: str = "") -> str:
            return "model-a"

        def describe_routes(self):
            return {"decision": ["model-a", "model-b"]}

        def installed_models(self):
            return {"model-a", "model-b"}

    class Client:
        def __init__(self):
            self.calls = []
            self.last_structured_response_metadata = {}

        def structured_chat(self, messages, **kwargs):
            self.calls.append({
                "model": kwargs["model"],
                "prompt": messages[0]["content"],
            })
            self.last_structured_response_metadata = {
                "done_reason": "stop",
                "elapsed_seconds": 1.0,
                "prompt_tokens_per_second": 10.0,
                "output_tokens_per_second": 5.0,
                "first_token_latency_seconds": 0.1,
            }
            if kwargs["model"] == "model-a":
                return json.dumps({
                    "facts": [{
                        "evidence_id": "E5",
                        "line_start": 103,
                        "line_end": 104,
                        "surface": "online_home_reachability",
                        "fact": "The toggle observes and writes Collector Mode state.",
                    }],
                    "unknowns": [],
                })
            return json.dumps({
                "facts": [{
                    "evidence_id": "E5",
                    "line_start": 103,
                    "line_end": 104,
                    "surface": "preference_write_path",
                    "fact": "The toggle writes the Collector Mode preference.",
                }],
                "unknowns": [],
            })

        def unload_model(self, model):
            return True

    previous_cwd = Path.cwd()
    with tempfile.TemporaryDirectory() as directory:
        os.chdir(directory)
        try:
            record = EvidenceRecord(
                evidence_id="E5",
                name="ContentSettings.kt",
                path="src/ContentSettings.kt",
                lines=[
                    "Switch(checked = collectorMode,",
                    "onCheckedChange = onCollectorModeChange)",
                ],
                total_lines=2,
                required_for_decision=True,
                source_line_start=103,
                coverage_tags=["preference_write_path"],
            )
            client = Client()
            collaboration = AICollaborationLayer(client, Router())

            def validator(payload):
                return collaboration._validate_fact_payload(
                    payload,
                    [record],
                )[2]

            payload = collaboration._run_bounded_structured_request(
                prompt="Extract facts for E5. E5 allows preference_write_path or supporting.",
                response_format=collaboration._fact_extraction_schema([record]),
                output_tokens=700,
                goal="Investigate Collector Mode navigation.",
                stage="decision_fact_extraction",
                validator=validator,
            )
            assert payload["facts"][0]["surface"] == "preference_write_path"
            assert [call["model"] for call in client.calls] == [
                "model-a",
                "model-b",
            ]
            retry_prompt = client.calls[1]["prompt"]
            assert "VALIDATION FEEDBACK FROM THE DETERMINISTIC GATE" in retry_prompt
            assert (
                "unsupported surface online_home_reachability to E5"
                in retry_prompt
            )
        finally:
            os.chdir(previous_cwd)


def test_v156_stage_a_checkpoint_compatibility_is_preserved() -> None:
    assert AICollaborationLayer.CHECKPOINT_VERSION == "1.5.6"


def test_stage_b_phase7_prompt_reserves_full_output_budget() -> None:
    collaboration = AICollaborationLayer(None, None)
    prompt = "x" * 19625
    output_tokens = collaboration._stage_b_output_tokens(prompt)
    assert output_tokens == 4096
    context = collaboration._choose_context_window(prompt, output_tokens)
    assert context == 12288


def test_stage_b_truncation_fallback_expands_output_budget() -> None:
    class Router:
        def resolve(self, capability: str, prompt: str = "") -> str:
            return "model-a"

        def describe_routes(self):
            return {"decision": ["model-a", "model-b"]}

        def installed_models(self):
            return {"model-a", "model-b"}

    class Client:
        def __init__(self):
            self.calls = []
            self.last_structured_response_metadata = {}

        def structured_chat(self, messages, **kwargs):
            self.calls.append((kwargs["model"], kwargs["max_tokens"]))
            if kwargs["model"] == "model-a":
                self.last_structured_response_metadata = {
                    "done_reason": "length",
                    "elapsed_seconds": 1.0,
                }
                return '{"analysis":{'
            self.last_structured_response_metadata = {
                "done_reason": "stop",
                "elapsed_seconds": 1.0,
                "prompt_tokens_per_second": 10.0,
                "output_tokens_per_second": 5.0,
                "first_token_latency_seconds": 0.1,
            }
            return json.dumps({"analysis": {}, "plan": {}})

        def unload_model(self, model):
            return True

    previous_cwd = Path.cwd()
    with tempfile.TemporaryDirectory() as directory:
        os.chdir(directory)
        try:
            client = Client()
            collaboration = AICollaborationLayer(client, Router())
            package = collaboration._run_bounded_structured_request(
                prompt="Produce the decision JSON.",
                response_format=collaboration.DECISION_JSON_SCHEMA,
                output_tokens=3200,
                goal="Investigate Collector Mode navigation.",
                stage="decision_synthesis",
                validator=lambda payload: [],
            )
            assert package == {"analysis": {}, "plan": {}}
            assert client.calls == [("model-a", 3200), ("model-b", 4096)]
        finally:
            os.chdir(previous_cwd)


def test_stage_b_schema_has_concise_bounded_fields() -> None:
    schema = AICollaborationLayer.DECISION_JSON_SCHEMA
    analysis = schema["properties"]["analysis"]["properties"]
    plan = schema["properties"]["plan"]["properties"]
    assert analysis["evidence_references"]["maxItems"] == 12
    assert analysis["root_cause"]["maxItems"] == 4
    assert plan["implementation_tasks"]["maxItems"] == 6
    assert plan["verification_plan"]["maxItems"] == 10
    assert plan["expected_outcome"]["maxLength"] == 600




def _phase7_repair_records_and_facts():
    records = [
        EvidenceRecord(
            evidence_id="E1",
            name="PreferenceKeys.kt",
            path="src/PreferenceKeys.kt",
            lines=[
                'val CollectorModeKey = booleanPreferencesKey("collectorMode")',
                'dataStore[CollectorModeKey] = enabled',
            ],
            total_lines=2,
            required_for_decision=True,
            source_line_start=1,
            relevance_score=100,
            coverage_tags=["preference_declaration", "preference_write_path"],
        ),
        EvidenceRecord(
            evidence_id="E2",
            name="ContentSettings.kt",
            path="src/ContentSettings.kt",
            lines=[
                'val (collectorMode) = rememberPreference(CollectorModeKey, false)',
                'val navigationItems = remember(collectorMode) { Screens.MainScreens }',
            ],
            total_lines=2,
            required_for_decision=True,
            source_line_start=1,
            relevance_score=95,
            coverage_tags=["preference_observation_path", "navigation_graph"],
        ),
        EvidenceRecord(
            evidence_id="E3",
            name="MainActivity.kt",
            path="src/MainActivity.kt",
            lines=[
                'LaunchedEffect(collectorMode, currentRoute) { navController.navigate(Screens.Library.route) }',
                'val fallback = Screens.Home.route',
            ],
            total_lines=2,
            required_for_decision=True,
            source_line_start=1,
            relevance_score=90,
            coverage_tags=["live_destination_transition", "online_home_reachability"],
        ),
    ]
    facts = [
        {"evidence_id": "E1", "line_start": 1, "line_end": 1, "surface": "preference_declaration", "fact": "Collector Mode has a persisted preference key."},
        {"evidence_id": "E1", "line_start": 2, "line_end": 2, "surface": "preference_write_path", "fact": "The settings toggle writes the persisted value."},
        {"evidence_id": "E2", "line_start": 1, "line_end": 1, "surface": "preference_observation_path", "fact": "The UI observes the Collector Mode preference live."},
        {"evidence_id": "E2", "line_start": 2, "line_end": 2, "surface": "navigation_graph", "fact": "The navigation graph is built from the observed mode."},
        {"evidence_id": "E3", "line_start": 1, "line_end": 1, "surface": "live_destination_transition", "fact": "The active destination must change when the mode changes."},
        {"evidence_id": "E3", "line_start": 2, "line_end": 2, "surface": "online_home_reachability", "fact": "Online Home is the non-Collector destination."},
    ]
    return records, facts


def _valid_phase7_change_package():
    package = _decision_package(True)
    package["analysis"]["root_cause"] = [
        "MainActivity.kt keeps the active destination on the Collector-only route because currentRoute is not redirected when collectorMode changes to false."
    ]
    package["analysis"]["risks"] = [
        "Changing navController back-stack handling can regress restored top-level destinations."
    ]
    package["analysis"]["implementation_strategy"] = [
        "Update the LaunchedEffect collectorMode/currentRoute branch in MainActivity.kt to navigate from the Collector-only route to Screens.Home when the mode becomes false."
    ]
    package["analysis"]["confidence"] = "HIGH"
    package["plan"].update({
        "decision_reason": "A bounded navigation correction is required.",
        "summary": "Correct the live destination transition.",
        "target_evidence_ids": ["E3"],
        "implementation_tasks": [
            "Update MainActivity.kt LaunchedEffect(collectorMode, currentRoute) to call navController.navigate(Screens.Home.route) only when collectorMode becomes false on the Collector-only route."
        ],
        "verification_plan": ["Build the APK.", "Verify the grouped runtime transition."],
        "rollback_plan": ["Restore the pre-change Git checkpoint."],
        "risks": ["Navigation state may retain a stale route."],
        "expected_outcome": "Disabling Collector Mode reaches Online Home without a crash.",
        "estimated_impact": "LOW",
    })
    return package


def test_decision_repair_prompt_is_compact_by_construction() -> None:
    records, facts = _phase7_repair_records_and_facts()
    collaboration = AICollaborationLayer(NeverCallClient(), FakeRouter())
    collaboration._last_validated_facts = facts
    package = _valid_phase7_change_package()
    long_goal = "OWNER_GOAL_MUST_NOT_BE_REPLAYED " + ("x" * 30000)
    prompt = collaboration.build_repair_prompt(
        long_goal,
        records,
        package,
        "Stage-B citations do not cover all required architecture surfaces.",
    )
    assert "OWNER_GOAL_MUST_NOT_BE_REPLAYED" not in prompt
    assert "LINE-NUMBERED SOURCE EVIDENCE" not in prompt
    assert "CITATION-VALIDATED STAGE-A FACT CATALOG" in prompt
    output_tokens = collaboration._repair_output_tokens(prompt)
    assert collaboration._choose_context_window(prompt, output_tokens) is not None
    assert collaboration._estimate_tokens(prompt) < 6000


def test_deterministic_citation_repair_uses_only_validated_facts() -> None:
    records, facts = _phase7_repair_records_and_facts()
    collaboration = AICollaborationLayer(NeverCallClient(), FakeRouter())
    collaboration._last_validated_facts = facts
    package = _valid_phase7_change_package()
    package["analysis"]["evidence_references"] = [{
        "evidence_id": "E3",
        "line_start": 99,
        "line_end": 99,
        "claim": "Invalid range.",
    }]
    collaboration._canonicalize_decision_references(
        package,
        records,
        phase7_regression_goal(),
    )
    errors = collaboration.validate_decision_package(
        package,
        records,
        phase7_regression_goal(),
    )
    assert errors == [], errors
    ranges = {
        (item["evidence_id"], item["line_start"], item["line_end"])
        for item in package["analysis"]["evidence_references"]
    }
    expected = {
        (fact["evidence_id"], fact["line_start"], fact["line_end"])
        for fact in facts
    }
    assert ranges.issubset(expected)
    assert len(ranges) == 1
    assert {evidence_id for evidence_id, _, _ in ranges} == {"E3"}


def test_stage_b_complete_package_resumes_without_model_call() -> None:
    goal = "Investigate a navigation function."
    record = EvidenceRecord(
        evidence_id="E1",
        name="Navigation.kt",
        path="src/Navigation.kt",
        lines=["fun navigation() = Unit"],
        total_lines=1,
        required_for_decision=False,
        source_line_start=1,
        relevance_score=100,
        coverage_tags=[],
    )
    fact = {
        "evidence_id": "E1",
        "file": record.path,
        "line_start": 1,
        "line_end": 1,
        "surface": "supporting",
        "fact": "The current source defines the navigation function.",
        "verified_excerpt": record.lines[0],
    }
    package = _decision_package(False)
    previous = Path.cwd()
    with tempfile.TemporaryDirectory() as directory:
        os.chdir(directory)
        try:
            collaboration = AICollaborationLayer(NeverCallClient(), FakeRouter())
            batch_key = collaboration._batch_fingerprint([record])
            factset_sha256 = collaboration._factset_fingerprint([fact], [])
            checkpoint = {
                "completed_batches": {
                    batch_key: {"facts": [fact], "unknowns": []}
                },
                "stage_a_factset_sha256": factset_sha256,
                "stage_b_completed": True,
                "stage_b_package": package,
                "stage_b_factset_sha256": factset_sha256,
            }
            collaboration._save_decision_checkpoint(goal, [record], checkpoint)
            returned = collaboration.request_decision_package(
                "", {"summary": ""}, goal, [record]
            )
            assert returned["plan"] == package["plan"]
            assert collaboration._last_decision_package is not None
        finally:
            os.chdir(previous)


def test_deterministic_repair_is_checkpointed_without_model() -> None:
    records, facts = _phase7_repair_records_and_facts()
    package = _valid_phase7_change_package()
    package["analysis"]["evidence_references"] = []
    previous = Path.cwd()
    with tempfile.TemporaryDirectory() as directory:
        os.chdir(directory)
        try:
            collaboration = AICollaborationLayer(NeverCallClient(), FakeRouter())
            collaboration._last_validated_facts = facts
            collaboration._last_decision_package = package
            repaired = collaboration.request_decision_package(
                "",
                {"summary": ""},
                phase7_regression_goal(),
                records,
                "- At least one evidence reference is required.",
            )
            assert collaboration.validate_decision_package(
                repaired, records, phase7_regression_goal()
            ) == []
            checkpoint = collaboration._load_decision_checkpoint(
                phase7_regression_goal(), records
            )
            assert checkpoint["stage_b_completed"] is True
            assert isinstance(checkpoint["stage_b_package"], dict)
        finally:
            os.chdir(previous)


def test_repair_schema_is_bounded_to_known_evidence() -> None:
    records, _ = _phase7_repair_records_and_facts()
    schema = AICollaborationLayer(None, None)._decision_repair_schema(records)
    evidence_enum = (
        schema["properties"]["analysis"]["properties"]
        ["evidence_references"]["items"]["properties"]
        ["evidence_id"]["enum"]
    )
    target_enum = (
        schema["properties"]["plan"]["properties"]
        ["target_evidence_ids"]["items"]["enum"]
    )
    assert evidence_enum == ["E1", "E2", "E3"]
    assert target_enum == ["E1", "E2", "E3"]



def test_stage_b_claim_scoped_citations_do_not_require_every_surface() -> None:
    """Stage B cites actual claims, while Stage A owns global coverage."""
    records = []
    facts = []
    coverage = [
        "preference_declaration",
        "preference_write_path",
        "preference_observation_path",
        "navigation_graph",
        "live_destination_transition",
        "online_home_reachability",
        "supporting",
    ]
    for index, surface in enumerate(coverage, start=1):
        lines = (
            ["LaunchedEffect(collectorMode, currentRoute) { navController.navigate(Screens.Home.route) }"]
            if index == 5
            else [f"claim-scoped fact {index}"]
        )
        record = EvidenceRecord(
            evidence_id=f"E{index}",
            name=f"Source{index}.kt",
            path=f"src/Source{index}.kt",
            lines=lines,
            total_lines=len(lines),
            required_for_decision=True,
            source_line_start=1,
            relevance_score=100 - index,
            coverage_tags=[surface],
        )
        records.append(record)
        # E3/E4 deliberately expose claim-scoped supporting facts even though
        # their records provided observation/graph coverage during UNDERSTAND.
        fact_surface = "supporting" if index in {3, 4} else surface
        facts.append({
            "evidence_id": record.evidence_id,
            "line_start": 1,
            "line_end": 1,
            "surface": fact_surface,
            "fact": f"Validated implementation fact {index} supports the decision claim.",
        })

    collaboration = AICollaborationLayer(NeverCallClient(), FakeRouter())
    collaboration._last_validated_facts = facts
    package = _valid_phase7_change_package()
    package["analysis"]["evidence_references"] = [
        {
            "evidence_id": fact["evidence_id"],
            "line_start": 1,
            "line_end": 1,
            "claim": fact["fact"],
        }
        for fact in facts
    ]
    package["plan"]["target_evidence_ids"] = ["E5"]
    package["plan"]["implementation_tasks"] = [
        "Update Source5.kt LaunchedEffect(collectorMode, currentRoute) to call navController.navigate(Screens.Home.route) when collectorMode becomes false."
    ]

    referenced_surfaces = {fact["surface"] for fact in facts}
    assert "navigation_graph" not in referenced_surfaces
    assert "preference_observation_path" not in referenced_surfaces
    errors = collaboration.validate_decision_package(
        package, records, phase7_regression_goal()
    )
    assert errors == [], errors

    # UNDERSTAND remains strict: removing a coverage record still blocks.
    incomplete = [record for record in records if record.evidence_id != "E6"]
    adequacy_errors = collaboration.validate_evidence_adequacy(
        incomplete, phase7_regression_goal()
    )
    assert any(
        "online_home_reachability" in error
        for error in adequacy_errors
    ), adequacy_errors

def test_desktop_and_device_verification_are_separated() -> None:
    plan = SimpleNamespace(
        goal=(
            "Fix navigation, run gradlew.bat assembleArm64FossDebug, "
            "then verify runtime on the phone with ADB and Logcat."
        ),
        target_files=["src/Main.kt"],
        implementation_tasks=["Modify the navigation transition."],
        verification_plan=[
            "Verify the source patch and APK integrity on desktop.",
            "Use ADB on the phone to verify live navigation and playback runtime.",
        ],
        verification_only=False,
    )
    queue = ExecutionEngine().create_queue(plan)
    desktop = [task for task in queue.tasks if task.task_type == ExecutionTaskType.VERIFY]
    device = [task for task in queue.tasks if task.task_type == ExecutionTaskType.DEVICE_VERIFY]
    assert len(desktop) == 1
    assert desktop[0].requires_phone is False
    assert len(device) == 1
    assert device[0].requires_phone is True
    assert queue.tasks.index(desktop[0]) < queue.tasks.index(device[0])
    assert "APK integrity" in " ".join(desktop[0].payload["requirements"])
    assert "phone" in " ".join(device[0].payload["requirements"]).lower()


def _create_project_boundary_fixture(root: Path, name: str = "Echo-Music-main") -> tuple[Path, Path]:
    outer = root / "selected-parent"
    project = outer / name
    source = (
        project
        / "app/src/main/kotlin/com/music/echo/ui/player/Thumbnail.kt"
    )
    source.parent.mkdir(parents=True)
    source.write_text("package active\nclass Thumbnail\n", encoding="utf-8")

    (project / "settings.gradle.kts").write_text(
        'rootProject.name = "Echo"\ninclude(":app")\n',
        encoding="utf-8",
    )
    (project / "gradlew.bat").write_text("@echo off\n", encoding="utf-8")
    (project / "app/build.gradle.kts").write_text(
        'plugins { id("com.android.application") }\n',
        encoding="utf-8",
    )

    for document in (
        "VISION.md",
        "WORKSPACE_SPECIFICATION.md",
        "PROJECT_STATE.md",
        "CHANGELOG.md",
        "KNOWLEDGE_BASE.md",
        "INVESTIGATION_LOG.md",
    ):
        (project / document).write_text(
            f"# {document}\n",
            encoding="utf-8",
        )

    subprocess.run(
        ["git", "init"],
        cwd=project,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=True,
    )
    subprocess.run(
        ["git", "config", "user.email", "workspace@example.invalid"],
        cwd=project,
        check=True,
    )
    subprocess.run(
        ["git", "config", "user.name", "Workspace Test"],
        cwd=project,
        check=True,
    )
    subprocess.run(
        ["git", "add", "."],
        cwd=project,
        check=True,
    )
    subprocess.run(
        ["git", "commit", "-m", "fixture"],
        cwd=project,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=True,
    )

    backup = outer / "artwork_debug_backup" / "Thumbnail.kt"
    backup.parent.mkdir(parents=True)
    backup.write_text(
        "package historical\nclass Thumbnail\n",
        encoding="utf-8",
    )
    future = time.time() + 86400
    os.utime(backup, (future, future))

    return outer, project


def test_parent_selection_resolves_single_nested_git_gradle_project() -> None:
    with tempfile.TemporaryDirectory() as directory:
        outer, project = _create_project_boundary_fixture(Path(directory))
        assert Path(resolve_project_root(str(outer))) == project.resolve()


def test_source_scan_excludes_newer_sibling_backup_and_marks_git_authority() -> None:
    with tempfile.TemporaryDirectory() as directory:
        outer, project = _create_project_boundary_fixture(Path(directory))
        files = scan_project(str(outer))

        thumbnails = [
            item for item in files if item["name"] == "Thumbnail.kt"
        ]
        assert len(thumbnails) == 1
        assert Path(thumbnails[0]["path"]).resolve() == (
            project
            / "app/src/main/kotlin/com/music/echo/ui/player/Thumbnail.kt"
        ).resolve()
        assert thumbnails[0]["source_role"] == "active_tracked"
        assert thumbnails[0]["project_root"] == str(project.resolve())
        assert not any(
            "artwork_debug_backup" in item["path"]
            for item in files
        )


def test_explicit_parent_project_selection_returns_canonical_root() -> None:
    import main as workspace_main

    with tempfile.TemporaryDirectory() as directory:
        outer, project = _create_project_boundary_fixture(Path(directory))
        selected = workspace_main.select_project(str(outer))
        assert Path(selected) == project.resolve()


def test_plain_non_repository_project_remains_supported() -> None:
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        source = root / "src/Main.kt"
        source.parent.mkdir(parents=True)
        source.write_text("class Main\n", encoding="utf-8")

        assert Path(resolve_project_root(str(root))) == root.resolve()
        files = scan_project(str(root))
        assert [Path(item["path"]).resolve() for item in files] == [
            source.resolve()
        ]
        assert files[0]["source_role"] == "active_source"


def test_ambiguous_nested_projects_block_instead_of_mixing_sources() -> None:
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        outer_a, _ = _create_project_boundary_fixture(root, "RepoA")
        outer = outer_a
        project_b = outer / "RepoB"
        source_b = project_b / "app/src/main/kotlin/example/Main.kt"
        source_b.parent.mkdir(parents=True)
        source_b.write_text("class Main\n", encoding="utf-8")
        (project_b / "settings.gradle.kts").write_text(
            'rootProject.name = "B"\ninclude(":app")\n',
            encoding="utf-8",
        )
        (project_b / "gradlew.bat").write_text("@echo off\n", encoding="utf-8")
        (project_b / "app/build.gradle.kts").write_text(
            'plugins { id("com.android.application") }\n',
            encoding="utf-8",
        )
        for document in (
            "VISION.md",
            "WORKSPACE_SPECIFICATION.md",
            "PROJECT_STATE.md",
            "CHANGELOG.md",
            "KNOWLEDGE_BASE.md",
            "INVESTIGATION_LOG.md",
        ):
            (project_b / document).write_text(
                f"# {document}\n",
                encoding="utf-8",
            )
        subprocess.run(
            ["git", "init"],
            cwd=project_b,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=True,
        )

        try:
            resolve_project_root(str(outer))
        except ProjectBoundaryError as error:
            message = str(error)
            assert "multiple equally authoritative project roots" in message
            assert "RepoA" in message
            assert "RepoB" in message
        else:
            raise AssertionError(
                "Ambiguous sibling repositories were mixed silently."
            )


def test_project_documentation_root_is_target_project() -> None:
    with tempfile.TemporaryDirectory() as directory:
        outer = Path(directory)
        docs = outer / "nested" / "repo"
        docs.mkdir(parents=True)
        for name in (
            "VISION.md",
            "WORKSPACE_SPECIFICATION.md",
            "PROJECT_STATE.md",
            "CHANGELOG.md",
            "KNOWLEDGE_BASE.md",
            "INVESTIGATION_LOG.md",
        ):
            (docs / name).write_text(f"# {name}\n", encoding="utf-8")
        assert Path(find_project_documentation_root(str(outer))) == docs.resolve()


def test_grouped_device_block_restores_phone_state() -> None:
    class FakeProcess:
        def __init__(self):
            self.running = True
        def poll(self):
            return None if self.running else 0
        def terminate(self):
            self.running = False
        def wait(self, timeout=None):
            return 0
        def kill(self):
            self.running = False

    commands = []
    def runner(command, **kwargs):
        commands.append(list(command))
        text = ""
        if command[-1:] == ["devices"]:
            text = "List of devices attached\nSERIAL123\tdevice\n"
        elif command[-5:] == ["settings", "get", "global", "stay_on_while_plugged_in"]:
            text = "0\n"
        elif command[-5:] == ["settings", "get", "system", "screen_off_timeout"]:
            text = "60000\n"
        elif "install" in command:
            text = "Success\n"
        elif "monkey" in command:
            text = "Events injected: 1\n"
        return subprocess.CompletedProcess(command, 0, text, "")

    previous = Path.cwd()
    with tempfile.TemporaryDirectory() as directory:
        os.chdir(directory)
        try:
            apk = Path("app.apk")
            with zipfile.ZipFile(apk, "w") as archive:
                archive.writestr("AndroidManifest.xml", b"manifest")
                archive.writestr("classes.dex", b"dex")
            build = ExecutionTask(
                task_id="T001",
                task_type=ExecutionTaskType.BUILD,
                description="build",
                status=ExecutionTaskStatus.COMPLETED,
                payload={
                    "build_result": {
                        "artifacts": [{
                            "path": str(apk.resolve()),
                            "relative_path": "app.apk",
                            "size_bytes": apk.stat().st_size,
                            "created_or_updated": True,
                            "expected": True,
                            "verified": True,
                            "sha256": DeviceEngine._digest_file(apk),
                        }]
                    }
                },
            )
            verify = ExecutionTask(
                task_id="T002",
                task_type=ExecutionTaskType.VERIFY,
                description="desktop verify",
                status=ExecutionTaskStatus.COMPLETED,
                payload={"verification_result": {"success": True}},
            )
            phone = ExecutionTask(
                task_id="T003",
                task_type=ExecutionTaskType.DEVICE_VERIFY,
                description="grouped runtime",
                requires_phone=True,
                payload={"requirements": ["Verify Collector Mode runtime."]},
            )
            queue = ExecutionQueue(goal="runtime", tasks=[build, verify, phone])
            answers = iter(["PASS", "Observed correct transition."])
            output = []
            engine = DeviceEngine(
                runner=runner,
                popen_factory=lambda *a, **k: FakeProcess(),
                input_fn=lambda prompt: next(answers),
                print_fn=lambda *values: output.append(" ".join(map(str, values))),
            )
            engine.find_adb = lambda: "adb"
            engine.package_name = lambda apk_path, configured="": "iad1tya.echo.music.debug"
            result = engine.run_grouped_block(queue, interactive=True)
            assert result.success is True
            assert result.restored is True
            assert queue.status == "COMPLETED"
            assert phone.status == ExecutionTaskStatus.COMPLETED
            flattened = [" ".join(command) for command in commands]
            assert any("settings put global stay_on_while_plugged_in 0" in item for item in flattened)
            assert any("settings put system screen_off_timeout 60000" in item for item in flattened)
            assert any("You can disconnect the phone now." in line for line in output)
        finally:
            os.chdir(previous)


def test_git_closure_commits_only_approved_paths() -> None:
    with tempfile.TemporaryDirectory() as directory:
        repo = Path(directory) / "repo"
        repo.mkdir()
        subprocess.run(["git", "init"], cwd=repo, check=True, capture_output=True)
        subprocess.run(["git", "config", "user.name", "Test"], cwd=repo, check=True)
        subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=repo, check=True)
        (repo / "approved.txt").write_text("before\n", encoding="utf-8")
        (repo / "unrelated.txt").write_text("before\n", encoding="utf-8")
        subprocess.run(["git", "add", "."], cwd=repo, check=True)
        subprocess.run(["git", "commit", "-m", "initial"], cwd=repo, check=True, capture_output=True)
        (repo / "approved.txt").write_text("after\n", encoding="utf-8")
        (repo / "unrelated.txt").write_text("unrelated change\n", encoding="utf-8")
        result = GitEngine().commit_verified_state(
            str(repo),
            message="verified",
            paths=["approved.txt"],
        )
        assert result["committed"] is True
        assert result["paths"] == ["approved.txt"]
        status = subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=repo,
            check=True,
            capture_output=True,
            text=True,
        ).stdout
        assert "unrelated.txt" in status
        assert "approved.txt" not in status



def test_low_confidence_speculative_change_is_blocked_before_approval() -> None:
    records, facts = _phase7_repair_records_and_facts()
    collaboration = AICollaborationLayer(NeverCallClient(), FakeRouter())
    collaboration._last_validated_facts = facts
    package = _valid_phase7_change_package()
    package["analysis"]["root_cause"] = [
        "The failure is potentially caused by an unobserved state transition or blocking logic."
    ]
    package["analysis"]["risks"] = []
    package["analysis"]["confidence"] = "LOW"
    package["plan"]["target_evidence_ids"] = ["E2", "E3"]
    package["plan"]["implementation_tasks"] = [
        "Modify MainActivity.kt to remove any blocking logic or stale state retention."
    ]
    package["plan"]["risks"] = []
    collaboration._canonicalize_decision_references(
        package,
        records,
        phase7_regression_goal(),
    )
    errors = collaboration.validate_decision_package(
        package,
        records,
        phase7_regression_goal(),
    )
    joined = "\n".join(errors)
    assert "LOW-confidence change decisions" in joined
    assert "speculative or alternative wording" in joined
    assert "engineering analysis must identify" in joined
    assert "implementation plan must record" in joined
    assert "E2" in joined and "no corresponding implementation task" in joined
    assert "E3" in joined and "exact code symbol" in joined


def test_precise_high_confidence_change_passes_quality_gate() -> None:
    records, facts = _phase7_repair_records_and_facts()
    collaboration = AICollaborationLayer(NeverCallClient(), FakeRouter())
    collaboration._last_validated_facts = facts
    package = _valid_phase7_change_package()
    collaboration._canonicalize_decision_references(
        package,
        records,
        phase7_regression_goal(),
    )
    assert collaboration.validate_decision_package(
        package,
        records,
        phase7_regression_goal(),
    ) == []


def test_repair_schema_can_patch_analysis_quality_fields() -> None:
    records, _ = _phase7_repair_records_and_facts()
    schema = AICollaborationLayer(None, None)._decision_repair_schema(records)
    analysis = schema["properties"]["analysis"]["properties"]
    for field in (
        "evidence_summary",
        "evidence_references",
        "root_cause",
        "risks",
        "tradeoffs",
        "implementation_strategy",
        "assumptions",
        "unknowns",
        "confidence",
    ):
        assert field in analysis


def test_review_engine_defense_blocks_low_confidence_change() -> None:
    plan = PlanningEngine().build_from_dict(
        "Fix navigation.",
        {
            "change_required": True,
            "verification_only": False,
            "summary": "Bounded navigation correction.",
            "target_files": ["src/MainActivity.kt"],
            "target_evidence_ids": ["E1"],
            "implementation_tasks": [
                "Update MainActivity.kt LaunchedEffect to navigate Screens.Home."
            ],
            "verification_plan": ["Build and verify APK."],
            "rollback_plan": ["Restore checkpoint."],
            "risks": ["Back-stack restoration regression."],
            "expected_outcome": "Home becomes reachable.",
            "estimated_impact": "LOW",
        },
    )
    # PlanningEngine canonical target_files normally comes from decision
    # validation; set it explicitly for this isolated defense-in-depth test.
    plan.target_files = ["src/MainActivity.kt"]
    plan.ready_for_review = True
    analysis = SimpleNamespace(
        confidence="LOW",
        root_cause=["Potential navigation issue."],
        risks=[],
        assumptions=[],
        unknowns=[],
    )
    engine = ReviewEngine()
    engine.calculate_risk(plan)
    review = engine.validate(plan, analysis)
    assert review.status == "BLOCKED"
    joined = "\n".join(review.blocked_reasons)
    assert "LOW-confidence" in joined
    assert "no recorded regression risk" in joined


def test_semantic_surface_validation_rejects_irrelevant_preference_fact() -> None:
    record = EvidenceRecord(
        evidence_id="E4",
        name="PreferenceKeys.kt",
        path="src/PreferenceKeys.kt",
        lines=[
            'val EnableListenTogetherKey = booleanPreferencesKey("enableListenTogether")',
        ],
        total_lines=1,
        required_for_decision=True,
        source_line_start=162,
        coverage_tags=["preference_declaration"],
    )
    payload = {
        "facts": [{
            "evidence_id": "E4",
            "line_start": 162,
            "line_end": 162,
            "surface": "preference_declaration",
            "fact": "Collector Mode has a persisted preference declaration.",
        }],
        "unknowns": [],
    }
    errors = AICollaborationLayer(
        NeverCallClient(), FakeRouter()
    )._validate_fact_payload(payload, [record])[2]
    assert any(
        "does not contain the implementation markers" in error
        for error in errors
    ), errors



def test_phase7_required_supporting_fact_must_be_goal_relevant() -> None:
    record = EvidenceRecord(
        evidence_id="E1",
        name="PreferenceKeys.kt",
        path="src/PreferenceKeys.kt",
        lines=[
            'val EnableListenTogetherKey = booleanPreferencesKey("enableListenTogether")'
        ],
        total_lines=1,
        required_for_decision=True,
        source_line_start=1,
        coverage_tags=["preference_declaration"],
    )
    payload = {
        "facts": [{
            "evidence_id": "E1",
            "line_start": 1,
            "line_end": 1,
            "surface": "supporting",
            "fact": "This required source declares a preference key.",
        }],
        "unknowns": [],
    }
    errors = AICollaborationLayer(
        NeverCallClient(),
        FakeRouter(),
    )._validate_fact_payload(
        payload,
        [record],
        goal=phase7_regression_goal(),
    )[2]
    assert any("labels unrelated source as supporting" in error for error in errors)

def test_checkpoint_revalidation_regenerates_only_invalid_stage_a() -> None:
    class Router:
        def resolve(self, capability: str, prompt: str = "") -> str:
            return "model-a"
        def describe_routes(self):
            return {"decision": ["model-a"]}
        def installed_models(self):
            return {"model-a"}

    class Client:
        def __init__(self):
            self.calls = []
            self.last_structured_response_metadata = {
                "done_reason": "stop",
                "elapsed_seconds": 0.1,
            }
        def structured_chat(self, messages, **kwargs):
            prompt = messages[0]["content"]
            self.calls.append(prompt.splitlines()[0])
            if prompt.startswith("STAGE A"):
                return json.dumps({
                    "facts": [{
                        "evidence_id": "E1",
                        "line_start": 1,
                        "line_end": 1,
                        "surface": "supporting",
                        "fact": "The file declares an unrelated preference key.",
                    }],
                    "unknowns": [],
                })
            return json.dumps(_decision_package(False))
        def unload_model(self, model):
            return True

    previous = Path.cwd()
    with tempfile.TemporaryDirectory() as directory:
        os.chdir(directory)
        try:
            record = EvidenceRecord(
                evidence_id="E1",
                name="PreferenceKeys.kt",
                path="src/PreferenceKeys.kt",
                lines=[
                    'val EnableListenTogetherKey = booleanPreferencesKey("enableListenTogether")',
                ],
                total_lines=1,
                required_for_decision=True,
                source_line_start=1,
                coverage_tags=["preference_declaration"],
            )
            goal = "Investigate PreferenceKeys.kt without modifying files."
            collaboration = AICollaborationLayer(Client(), Router())
            batches = collaboration._pack_stage_a_batches(goal, [record])
            batch_key = collaboration._batch_fingerprint(batches[0])
            checkpoint = collaboration._load_decision_checkpoint(goal, [record])
            checkpoint["completed_batches"] = {
                batch_key: {
                    "batch_number": 1,
                    "record_ids": ["E1"],
                    "facts": [{
                        "evidence_id": "E1",
                        "line_start": 1,
                        "line_end": 1,
                        "surface": "preference_declaration",
                        "fact": "Collector Mode has a persisted key.",
                    }],
                    "unknowns": [],
                }
            }
            checkpoint["stage_b_completed"] = True
            checkpoint["stage_b_package"] = _decision_package(False)
            collaboration._save_decision_checkpoint(goal, [record], checkpoint)
            package = collaboration.request_decision_package(
                "",
                {"summary": "Inspect preference declarations."},
                goal,
                [record],
            )
            assert isinstance(package, dict)
            assert collaboration.client.calls == [
                "STAGE A — CITATION-VALIDATED SOURCE FACT EXTRACTION",
                "STAGE B — EVIDENCE-GROUNDED ENGINEERING DECISION",
            ]
        finally:
            os.chdir(previous)


class StageBOnlyClient:
    def __init__(self, package=None):
        self.package = package or _valid_phase7_change_package()
        self.calls = []
        self.last_structured_response_metadata = {
            "done_reason": "stop",
            "elapsed_seconds": 0.1,
            "prompt_tokens_per_second": 100.0,
            "output_tokens_per_second": 100.0,
            "first_token_latency_seconds": 0.0,
        }

    def structured_chat(self, messages, **kwargs):
        prompt = messages[0]["content"]
        first_line = prompt.splitlines()[0]
        self.calls.append(first_line)
        if not first_line.startswith("STAGE B"):
            raise AssertionError(
                "Checkpoint recovery must not start a Stage-A model call: "
                + first_line
            )
        return json.dumps(self.package)

    def unload_model(self, model):
        return True


def _phase7_checkpoint_records_with_irrelevant_saved_fact():
    records, facts = _phase7_repair_records_and_facts()
    records[0].lines.append(
        'val EnableListenTogetherKey = booleanPreferencesKey("enableListenTogether")'
    )
    records[0].total_lines = 3
    return records, facts


def _save_completed_phase7_batches(
    collaboration,
    goal,
    records,
    facts,
    *,
    invalid_evidence_id=None,
    omitted_batch_index=None,
    include_stale_stage_b=True,
):
    batches = collaboration._pack_stage_a_batches(goal, records)
    checkpoint = collaboration._load_decision_checkpoint(goal, records)
    completed = {}
    for batch_index, batch in enumerate(batches, start=1):
        if batch_index == omitted_batch_index:
            continue
        record_ids = {record.evidence_id for record in batch}
        batch_facts = [
            dict(fact)
            for fact in facts
            if fact["evidence_id"] in record_ids
        ]
        if invalid_evidence_id in record_ids:
            batch_facts = [
                fact
                for fact in batch_facts
                if fact["evidence_id"] != invalid_evidence_id
            ]
            batch_facts.append({
                "evidence_id": invalid_evidence_id,
                "line_start": 3,
                "line_end": 3,
                "surface": "preference_declaration",
                "fact": "Collector Mode has a persisted preference declaration.",
            })
        completed[collaboration._batch_fingerprint(batch)] = {
            "batch_number": batch_index,
            "record_ids": sorted(record_ids),
            "facts": batch_facts,
            "unknowns": [],
        }
    checkpoint["completed_batches"] = completed
    if include_stale_stage_b:
        checkpoint["stage_b_completed"] = True
        checkpoint["stage_b_package"] = _valid_phase7_change_package()
        checkpoint["stage_b_factset_sha256"] = "STALE"
    collaboration._save_decision_checkpoint(goal, records, checkpoint)
    return batches


def test_phase7_invalid_saved_facts_recover_without_stage_a_model() -> None:
    records, facts = _phase7_checkpoint_records_with_irrelevant_saved_fact()
    goal = phase7_regression_goal()
    previous = Path.cwd()
    with tempfile.TemporaryDirectory() as directory:
        os.chdir(directory)
        try:
            client = StageBOnlyClient()
            collaboration = AICollaborationLayer(client, FakeRouter())
            _save_completed_phase7_batches(
                collaboration,
                goal,
                records,
                facts,
                invalid_evidence_id="E1",
            )
            package = collaboration.request_decision_package(
                "",
                {"summary": "Phase 7 checkpoint recovery."},
                goal,
                records,
            )
            assert package["plan"]["change_required"] is True
            assert client.calls == [
                "STAGE B — EVIDENCE-GROUNDED ENGINEERING DECISION"
            ]
            checkpoint = collaboration._load_decision_checkpoint(goal, records)
            assert checkpoint["stage_b_completed"] is True
            assert (
                checkpoint["stage_b_factset_sha256"]
                == checkpoint["stage_a_factset_sha256"]
            )
            recovered = [
                saved
                for saved in checkpoint["completed_batches"].values()
                if saved.get("recovery_mode") == "deterministic_fact_level"
            ]
            assert recovered, checkpoint
            assert any(
                fact["evidence_id"] == "E1"
                and fact["surface"] == "preference_declaration"
                and fact["line_start"] <= 1 <= fact["line_end"]
                for saved in recovered
                for fact in saved["facts"]
            )
        finally:
            os.chdir(previous)


def test_phase7_interrupted_missing_batch_reconstructs_without_model() -> None:
    records, facts = _phase7_repair_records_and_facts()
    goal = phase7_regression_goal()
    previous = Path.cwd()
    with tempfile.TemporaryDirectory() as directory:
        os.chdir(directory)
        try:
            client = StageBOnlyClient()
            collaboration = AICollaborationLayer(client, FakeRouter())
            batches = collaboration._pack_stage_a_batches(goal, records)
            omitted = max(1, len(batches))
            _save_completed_phase7_batches(
                collaboration,
                goal,
                records,
                facts,
                omitted_batch_index=omitted,
            )
            collaboration.request_decision_package(
                "",
                {"summary": "Resume after Ctrl+C."},
                goal,
                records,
            )
            assert client.calls == [
                "STAGE B — EVIDENCE-GROUNDED ENGINEERING DECISION"
            ]
            checkpoint = collaboration._load_decision_checkpoint(goal, records)
            assert len(checkpoint["completed_batches"]) == len(batches)
            assert any(
                saved.get("recovery_mode")
                == "deterministic_interrupted_batch"
                for saved in checkpoint["completed_batches"].values()
            )
        finally:
            os.chdir(previous)



def test_real_seven_batch_resume_repairs_without_stage_a_models() -> None:
    surfaces_and_markers = [
        ("preference_declaration", 'val CollectorModeKey = booleanPreferencesKey("collectorMode")'),
        ("preference_write_path", 'onCheckedChange = { onCollectorModeChange(it) }'),
        ("preference_observation_path", 'val collectorMode = rememberPreference(CollectorModeKey, false)'),
        ("navigation_graph", 'val navigationItems = remember(collectorMode) { Screens.MainScreens }'),
        ("live_destination_transition", 'LaunchedEffect(collectorMode, currentRoute) { navController.navigate(Screens.Library.route) }'),
        ("online_home_reachability", 'val homeRoute = Screens.Home.route'),
        ("navigation_graph", 'NavHost(navController, startDestination = Screens.Home.route)'),
    ]
    records = []
    for index, (surface, marker_line) in enumerate(surfaces_and_markers, start=1):
        lines = [
            f"// filler {index}-{line_number} " + ("x" * 100)
            for line_number in range(1, 73)
        ]
        lines[35] = marker_line
        records.append(EvidenceRecord(
            evidence_id=f"E{index}",
            name=f"Evidence{index}.kt",
            path=f"src/Evidence{index}.kt",
            lines=lines,
            total_lines=len(lines),
            required_for_decision=True,
            source_line_start=1,
            relevance_score=100 - index,
            coverage_tags=[surface],
        ))

    goal = phase7_regression_goal()
    previous = Path.cwd()
    with tempfile.TemporaryDirectory() as directory:
        os.chdir(directory)
        try:
            client = StageBOnlyClient()
            collaboration = AICollaborationLayer(client, FakeRouter())
            batches = collaboration._pack_stage_a_batches(goal, records)
            assert len(batches) == 7, len(batches)
            checkpoint = collaboration._load_decision_checkpoint(goal, records)
            completed = {}
            for batch_index, batch in enumerate(batches, start=1):
                if batch_index == 4:
                    continue
                record = batch[0]
                surface = record.coverage_tags[0]
                if batch_index <= 3:
                    fact = collaboration._deterministic_fact(record, surface)
                    assert fact is not None
                else:
                    fact = {
                        "evidence_id": record.evidence_id,
                        "line_start": 1,
                        "line_end": 1,
                        "surface": surface,
                        "fact": "This intentionally stale fact cites filler text.",
                    }
                completed[collaboration._batch_fingerprint(batch)] = {
                    "batch_number": batch_index,
                    "record_ids": [record.evidence_id],
                    "facts": [fact],
                    "unknowns": [],
                }
            checkpoint["completed_batches"] = completed
            checkpoint["stage_b_completed"] = True
            checkpoint["stage_b_package"] = _valid_phase7_change_package()
            checkpoint["stage_b_factset_sha256"] = "STALE"
            collaboration._save_decision_checkpoint(goal, records, checkpoint)

            collaboration.request_decision_package(
                "",
                {"summary": "Real seven-batch interruption shape."},
                goal,
                records,
            )
            assert client.calls == [
                "STAGE B — EVIDENCE-GROUNDED ENGINEERING DECISION"
            ]
            updated = collaboration._load_decision_checkpoint(goal, records)
            assert len(updated["completed_batches"]) == 7
            recovery_modes = {
                saved.get("recovery_mode")
                for saved in updated["completed_batches"].values()
            }
            assert "deterministic_interrupted_batch" in recovery_modes
            assert "deterministic_fact_level" in recovery_modes
        finally:
            os.chdir(previous)

def test_phase7_unrecoverable_checkpoint_blocks_before_model_retry() -> None:
    record = EvidenceRecord(
        evidence_id="E1",
        name="PreferenceKeys.kt",
        path="src/PreferenceKeys.kt",
        lines=[
            'val EnableListenTogetherKey = booleanPreferencesKey("enableListenTogether")'
        ],
        total_lines=1,
        required_for_decision=True,
        source_line_start=1,
        relevance_score=100,
        coverage_tags=["preference_declaration"],
    )
    goal = phase7_regression_goal()
    previous = Path.cwd()
    with tempfile.TemporaryDirectory() as directory:
        os.chdir(directory)
        try:
            collaboration = AICollaborationLayer(
                NeverCallClient(),
                FakeRouter(),
            )
            batch = collaboration._pack_stage_a_batches(goal, [record])[0]
            batch_key = collaboration._batch_fingerprint(batch)
            checkpoint = collaboration._load_decision_checkpoint(goal, [record])
            checkpoint["completed_batches"] = {
                batch_key: {
                    "batch_number": 1,
                    "record_ids": ["E1"],
                    "facts": [{
                        "evidence_id": "E1",
                        "line_start": 1,
                        "line_end": 1,
                        "surface": "preference_declaration",
                        "fact": "Collector Mode has a persisted key.",
                    }],
                    "unknowns": [],
                }
            }
            collaboration._save_decision_checkpoint(goal, [record], checkpoint)
            try:
                collaboration.request_decision_package(
                    "",
                    {"summary": "Invalid checkpoint."},
                    goal,
                    [record],
                )
            except RuntimeError as error:
                message = str(error)
                assert "before any local-model retry" in message
                assert "batch 1" in message
            else:
                raise AssertionError("Unrecoverable checkpoint must block.")
            preserved = collaboration._load_decision_checkpoint(goal, [record])
            assert batch_key in preserved["completed_batches"]
        finally:
            os.chdir(previous)


def test_stage_b_factset_fingerprint_rejects_stale_package() -> None:
    goal = "Investigate a navigation function."
    record = EvidenceRecord(
        evidence_id="E1",
        name="Navigation.kt",
        path="src/Navigation.kt",
        lines=["fun navigation() = Unit"],
        total_lines=1,
        required_for_decision=False,
        source_line_start=1,
        relevance_score=100,
        coverage_tags=[],
    )
    fact = {
        "evidence_id": "E1",
        "file": record.path,
        "line_start": 1,
        "line_end": 1,
        "surface": "supporting",
        "fact": "The current source defines the navigation function.",
        "verified_excerpt": record.lines[0],
    }
    previous = Path.cwd()
    with tempfile.TemporaryDirectory() as directory:
        os.chdir(directory)
        try:
            client = StageBOnlyClient(_decision_package(False))
            collaboration = AICollaborationLayer(client, FakeRouter())
            batch_key = collaboration._batch_fingerprint([record])
            factset_sha256 = collaboration._factset_fingerprint([fact], [])
            checkpoint = {
                "completed_batches": {
                    batch_key: {"facts": [fact], "unknowns": []}
                },
                "stage_a_factset_sha256": factset_sha256,
                "stage_b_completed": True,
                "stage_b_package": _decision_package(False),
                "stage_b_factset_sha256": "STALE",
            }
            collaboration._save_decision_checkpoint(goal, [record], checkpoint)
            collaboration.request_decision_package(
                "",
                {"summary": ""},
                goal,
                [record],
            )
            assert client.calls == [
                "STAGE B — EVIDENCE-GROUNDED ENGINEERING DECISION"
            ]
            updated = collaboration._load_decision_checkpoint(goal, [record])
            assert updated["stage_b_factset_sha256"] == factset_sha256
        finally:
            os.chdir(previous)


def test_miscentered_required_preference_window_uses_full_source_anchor() -> None:
    goal = phase7_regression_goal()
    previous = Path.cwd()
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory) / "project"
        source = root / "src" / "PreferenceKeys.kt"
        source.parent.mkdir(parents=True)
        full_lines = [f"// filler {index}" for index in range(1, 781)]
        full_lines[164] = (
            'val EnableListenTogetherKey = booleanPreferencesKey('
            '"enableListenTogether")'
        )
        full_lines[759] = (
            'val CollectorModeKey = booleanPreferencesKey("collectorMode")'
        )
        source.write_text("\n".join(full_lines) + "\n", encoding="utf-8")

        primary_lines = full_lines[159:231]
        record = EvidenceRecord(
            evidence_id="E4",
            name="PreferenceKeys.kt",
            path="src/PreferenceKeys.kt",
            lines=primary_lines,
            total_lines=len(full_lines),
            required_for_decision=True,
            source_line_start=160,
            relevance_score=100,
            coverage_tags=["preference_declaration"],
        )
        before = AICollaborationLayer._record_fingerprint(record)
        collaboration = AICollaborationLayer(NeverCallClient(), FakeRouter())
        collaboration._hydrate_verified_source_ranges(
            str(root), [record], goal
        )
        after = collaboration._record_fingerprint(record)
        assert before == after
        fact = collaboration._deterministic_fact(
            record, "preference_declaration"
        )
        assert fact is not None
        assert 757 <= fact["line_start"] <= 760
        assert fact["line_end"] >= 760
        excerpt = record.excerpt(fact["line_start"], fact["line_end"])
        assert any("CollectorModeKey" in line for line in excerpt)
        facts, unknowns, errors = collaboration._validate_fact_payload(
            {"facts": [fact], "unknowns": []},
            [record],
            goal=goal,
        )
        assert errors == [], errors
        assert facts and unknowns == []
        os.chdir(previous)


def test_phase7_fresh_stage_a_uses_deterministic_source_without_model() -> None:
    goal = phase7_regression_goal()
    previous = Path.cwd()
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory) / "project"
        source_dir = root / "src"
        source_dir.mkdir(parents=True)
        files = {
            "PreferenceKeys.kt": [
                'val CollectorModeKey = booleanPreferencesKey("collectorMode")'
            ],
            "ContentSettings.kt": [
                'val collectorMode = rememberPreference(CollectorModeKey, false)',
                'onCheckedChange = { onCollectorModeChange(it) }',
            ],
            "MainActivity.kt": [
                'val navigationItems = remember(collectorMode) { Screens.MainScreens }',
                'LaunchedEffect(collectorMode, currentRoute) { navController.navigate(Screens.Library.route) }',
                'val homeRoute = Screens.Home.route',
            ],
        }
        for name, lines in files.items():
            (source_dir / name).write_text(
                "\n".join(lines) + "\n", encoding="utf-8"
            )
        records = [
            EvidenceRecord(
                evidence_id="E1", name="PreferenceKeys.kt",
                path="src/PreferenceKeys.kt", lines=files["PreferenceKeys.kt"],
                total_lines=1, required_for_decision=True,
                source_line_start=1, relevance_score=100,
                coverage_tags=["preference_declaration"],
            ),
            EvidenceRecord(
                evidence_id="E2", name="ContentSettings.kt",
                path="src/ContentSettings.kt", lines=files["ContentSettings.kt"],
                total_lines=2, required_for_decision=True,
                source_line_start=1, relevance_score=90,
                coverage_tags=[
                    "preference_write_path",
                    "preference_observation_path",
                ],
            ),
            EvidenceRecord(
                evidence_id="E3", name="MainActivity.kt",
                path="src/MainActivity.kt", lines=files["MainActivity.kt"],
                total_lines=3, required_for_decision=True,
                source_line_start=1, relevance_score=80,
                coverage_tags=[
                    "navigation_graph",
                    "live_destination_transition",
                    "online_home_reachability",
                ],
            ),
        ]
        os.chdir(root)
        try:
            client = StageBOnlyClient()
            collaboration = AICollaborationLayer(client, FakeRouter())
            package = collaboration.request_decision_package(
                "", {"summary": "fresh deterministic Stage A"}, goal, records
            )
            assert isinstance(package, dict)
            assert client.calls == [
                "STAGE B — EVIDENCE-GROUNDED ENGINEERING DECISION"
            ]
            checkpoint = collaboration._load_decision_checkpoint(goal, records)
            assert len(checkpoint["completed_batches"]) >= 1
        finally:
            os.chdir(previous)


def _phase7_compiler_fixture(root: Path, *, already_fixed: bool = False):
    main_path = (
        root / "app" / "src" / "main" / "kotlin" / "com" / "music"
        / "echo" / "MainActivity.kt"
    )
    settings_path = (
        root / "app" / "src" / "main" / "kotlin" / "com" / "music"
        / "echo" / "ui" / "screens" / "settings" / "ContentSettings.kt"
    )
    keys_path = (
        root / "app" / "src" / "main" / "kotlin" / "com" / "music"
        / "echo" / "constants" / "PreferenceKeys.kt"
    )
    library_path = (
        root / "app" / "src" / "main" / "kotlin" / "com" / "music"
        / "echo" / "ui" / "screens" / "library" / "LibraryScreen.kt"
    )
    for path in (main_path, settings_path, keys_path, library_path):
        path.parent.mkdir(parents=True, exist_ok=True)

    transition_lines = [
        "                LaunchedEffect(collectorMode, currentRoute) {",
        "                    if (collectorMode && (currentRoute == Screens.Home.route || currentRoute == Screens.ListenTogether.route)) {",
        "                        navController.navigate(Screens.Library.route) {",
        "                            popUpTo(Screens.Home.route) { inclusive = true }",
        "                        }",
        "                    }",
    ]
    if already_fixed:
        transition_lines.extend(
            [
                "                    else if (previousCollectorMode && !collectorMode) {",
                "                        navController.navigate(Screens.Home.route) {",
                "                            popUpTo(navController.graph.startDestinationId) { inclusive = true }",
                "                            launchSingleTop = true",
                "                        }",
                "                    }",
                "                    previousCollectorMode = collectorMode",
            ]
        )
    transition_lines.append("                }")

    main_lines = [
        "class MainActivity {",
        "    @Composable fun App() {",
        "        val navController = rememberNavController()",
        "        val navBackStackEntry by navController.currentBackStackEntryAsState()",
        "        val (listenTogetherInTopBar) = rememberPreference(ListenTogetherInTopBarKey, defaultValue = true)",
        "        val (collectorMode) = rememberPreference(CollectorModeKey, defaultValue = false)",
    ]
    if already_fixed:
        main_lines.append(
            "        var previousCollectorMode by remember { mutableStateOf(collectorMode) }"
        )
    main_lines.extend(
        [
            "        val navigationItems = remember(listenTogetherInTopBar, collectorMode) {",
            "            if (collectorMode) listOf(Screens.Library, Screens.Search) else Screens.MainScreens",
            "        }",
            "        val defaultOpenTab = remember(collectorMode) {",
            "            if (collectorMode) NavigationTab.LIBRARY else NavigationTab.HOME",
            "        }",
            "        val currentRoute by remember {",
            "            derivedStateOf { navBackStackEntry?.destination?.route }",
            "        }",
        ]
    )
    main_lines.extend(transition_lines)
    main_lines.extend(
        [
            "        NavHost(",
            "            navController = navController,",
            "            startDestination = when (defaultOpenTab) {",
            "                NavigationTab.HOME -> Screens.Home.route",
            "                NavigationTab.LIBRARY -> Screens.Library.route",
            "            },",
            "        ) { navigationBuilder(navController) }",
            "    }",
            "}",
        ]
    )

    settings_lines = [
        "@Composable fun ContentSettings(navController: NavController) {",
        "    val (collectorMode, onCollectorModeChange) = rememberPreference(key = CollectorModeKey, defaultValue = false)",
        "    Switch(",
        "        checked = collectorMode,",
        "        onCheckedChange = { enabled -> onCollectorModeChange(enabled) },",
        "    )",
        "}",
    ]
    key_lines = [
        'val CollectorModeKey = booleanPreferencesKey("collectorMode")',
    ]
    library_lines = [
        "@Composable fun LibraryScreen() {",
        "    val (collectorMode) = rememberPreference(CollectorModeKey, false)",
        "    val defaultFilter = if (collectorMode) LibraryFilter.ALBUMS else LibraryFilter.SONGS",
        "}",
    ]

    main_path.write_text("\n".join(main_lines) + "\n", encoding="utf-8")
    settings_path.write_text("\n".join(settings_lines) + "\n", encoding="utf-8")
    keys_path.write_text("\n".join(key_lines) + "\n", encoding="utf-8")
    library_path.write_text("\n".join(library_lines) + "\n", encoding="utf-8")

    records = [
        EvidenceRecord(
            evidence_id="E1",
            name="MainActivity.kt",
            path=str(main_path.relative_to(root)),
            lines=main_lines,
            total_lines=len(main_lines),
            required_for_decision=True,
            source_line_start=1,
            relevance_score=200,
            coverage_tags=[
                "preference_observation_path",
                "navigation_graph",
                "live_destination_transition",
                "online_home_reachability",
            ],
        ),
        EvidenceRecord(
            evidence_id="E2",
            name="ContentSettings.kt",
            path=str(settings_path.relative_to(root)),
            lines=settings_lines,
            total_lines=len(settings_lines),
            required_for_decision=True,
            source_line_start=1,
            relevance_score=180,
            coverage_tags=["preference_write_path"],
        ),
        EvidenceRecord(
            evidence_id="E3",
            name="PreferenceKeys.kt",
            path=str(keys_path.relative_to(root)),
            lines=key_lines,
            total_lines=len(key_lines),
            required_for_decision=True,
            source_line_start=1,
            relevance_score=160,
            coverage_tags=["preference_declaration"],
        ),
        EvidenceRecord(
            evidence_id="E4",
            name="LibraryScreen.kt",
            path=str(library_path.relative_to(root)),
            lines=library_lines,
            total_lines=len(library_lines),
            required_for_decision=False,
            source_line_start=1,
            relevance_score=100,
            coverage_tags=["preference_observation_path", "navigation_graph"],
        ),
    ]
    return records


def test_phase7_stage_b_compiles_without_any_model() -> None:
    goal = phase7_regression_goal()
    previous = Path.cwd()
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory) / "echo"
        records = _phase7_compiler_fixture(root)
        os.chdir(root)
        try:
            collaboration = AICollaborationLayer(NeverCallClient(), FakeRouter())
            collaboration._prepared_project_path = str(root)
            package = collaboration.request_decision_package(
                "", {"summary": "exact Phase-7 fixture"}, goal, records
            )
            assert package["decision_guard"]["action"] == (
                "DETERMINISTIC_PHASE7_TRANSITION_COMPILER"
            )
            assert package["analysis"]["confidence"] == "HIGH"
            assert package["analysis"]["assumptions"] == []
            assert package["analysis"]["unknowns"] == []
            assert package["plan"]["target_files"] == [records[0].path]
            assert package["plan"]["target_evidence_ids"] == ["E1"]
            assert any(
                "LaunchedEffect(collectorMode, currentRoute)" in task
                and "previousCollectorMode" in task
                and "Screens.Home.route" in task
                for task in package["plan"]["implementation_tasks"]
            )
            assert collaboration.validate_decision_package(
                package, records, goal
            ) == []
            checkpoint = collaboration._load_decision_checkpoint(goal, records)
            assert checkpoint["decision_compiler"] == "phase7-transition-v2.0.0"
            assert checkpoint["stage_b_completed"] is True
        finally:
            os.chdir(previous)


def test_phase7_compiled_decision_resumes_without_model() -> None:
    goal = phase7_regression_goal()
    previous = Path.cwd()
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory) / "echo"
        records = _phase7_compiler_fixture(root)
        os.chdir(root)
        try:
            first = AICollaborationLayer(NeverCallClient(), FakeRouter())
            first._prepared_project_path = str(root)
            initial = first.request_decision_package(
                "", {"summary": "first"}, goal, records
            )
            second_records = _phase7_compiler_fixture(root)
            second = AICollaborationLayer(NeverCallClient(), FakeRouter())
            second._prepared_project_path = str(root)
            resumed = second.request_decision_package(
                "", {"summary": "second"}, goal, second_records
            )
            assert resumed["decision_guard"] == initial["decision_guard"]
            assert resumed["plan"]["implementation_tasks"] == (
                initial["plan"]["implementation_tasks"]
            )
        finally:
            os.chdir(previous)


def test_phase7_already_fixed_compiles_verification_only_without_model() -> None:
    goal = phase7_regression_goal()
    previous = Path.cwd()
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory) / "echo"
        records = _phase7_compiler_fixture(root, already_fixed=True)
        os.chdir(root)
        try:
            collaboration = AICollaborationLayer(NeverCallClient(), FakeRouter())
            collaboration._prepared_project_path = str(root)
            package = collaboration.request_decision_package(
                "", {"summary": "already fixed"}, goal, records
            )
            assert package["plan"]["change_required"] is False
            assert package["plan"]["verification_only"] is True
            assert package["plan"]["implementation_tasks"] == []
            assert package["decision_guard"]["source_state"] == (
                "ALREADY_HAS_DISABLE_TRANSITION"
            )
            assert collaboration.validate_decision_package(
                package, records, goal
            ) == []
        finally:
            os.chdir(previous)


def test_phase7_orchestrator_reaches_approval_without_model() -> None:
    from engines.engineering_analysis import EngineeringAnalysisEngine

    goal = phase7_regression_goal()
    previous = Path.cwd()
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory) / "echo"
        _phase7_compiler_fixture(root)
        os.chdir(root)
        try:
            orchestrator = Orchestrator(max_decision_attempts=2)
            orchestrator.configure(goal=goal)
            collaboration = AICollaborationLayer(NeverCallClient(), FakeRouter())
            result = orchestrator.run_foundation_cycle(
                project_path=str(root),
                project_context="",
                investigation_runner=investigate_request,
                collaboration=collaboration,
                analysis_engine=EngineeringAnalysisEngine(),
                planning_engine=PlanningEngine(),
                review_engine=ReviewEngine(),
            )
            assert result.outcome == "AWAITING_APPROVAL", result.validation_errors
            assert result.attempts == 1
            assert result.package is not None
            assert result.package["decision_guard"]["action"] == (
                "DETERMINISTIC_PHASE7_TRANSITION_COMPILER"
            )
            assert orchestrator.outcome == "AWAITING_APPROVAL"
        finally:
            os.chdir(previous)



def test_v165_stage_b_package_is_replaced_by_compiler_without_model() -> None:
    goal = phase7_regression_goal()
    previous = Path.cwd()
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory) / "echo"
        records = _phase7_compiler_fixture(root)
        os.chdir(root)
        try:
            collaboration = AICollaborationLayer(NeverCallClient(), FakeRouter())
            collaboration._prepared_project_path = str(root)
            batches = collaboration._pack_stage_a_batches(goal, records)
            completed = {}
            all_facts = []
            all_unknowns = []
            for index, batch in enumerate(batches, start=1):
                payload = collaboration._deterministic_stage_a_payload(
                    goal, batch
                )
                facts, unknowns, errors = collaboration._validate_fact_payload(
                    payload, batch, goal=goal
                )
                assert errors == [], errors
                completed[collaboration._batch_fingerprint(batch)] = {
                    "batch_number": index,
                    "record_ids": [record.evidence_id for record in batch],
                    "facts": facts,
                    "unknowns": unknowns,
                }
                all_facts.extend(facts)
                all_unknowns.extend(unknowns)

            old_factset = collaboration._factset_fingerprint(
                all_facts, all_unknowns
            )
            old_package = {
                "analysis": {
                    "evidence_summary": "Old model-generated package.",
                    "evidence_references": [],
                    "root_cause": ["Potential stale state or blocking logic."],
                    "risks": [],
                    "tradeoffs": [],
                    "implementation_strategy": ["Re-evaluate destinations."],
                    "assumptions": ["The active route may remain stale."],
                    "unknowns": ["Exact operation is unknown."],
                    "confidence": "LOW",
                },
                "plan": {
                    "change_required": True,
                    "verification_only": False,
                    "decision_reason": "Old speculative result.",
                    "summary": "Fix navigation.",
                    "target_evidence_ids": ["E1"],
                    "implementation_tasks": ["Remove any blocking logic."],
                    "verification_plan": ["Build."],
                    "rollback_plan": ["Revert."],
                    "risks": [],
                    "expected_outcome": "Home works.",
                    "estimated_impact": "LOW",
                },
            }
            checkpoint = {
                "completed_batches": completed,
                "stage_a_factset_sha256": old_factset,
                "stage_b_completed": True,
                "stage_b_package": old_package,
                "stage_b_factset_sha256": old_factset,
            }
            collaboration._save_decision_checkpoint(goal, records, checkpoint)

            package = collaboration.request_decision_package(
                "", {"summary": "migrate v1.6.5"}, goal, records
            )
            assert package["decision_guard"]["action"] == (
                "DETERMINISTIC_PHASE7_TRANSITION_COMPILER"
            )
            assert package["analysis"]["confidence"] == "HIGH"
            assert package["analysis"]["assumptions"] == []
            assert package["analysis"]["unknowns"] == []
            assert "Potential stale state" not in json.dumps(package)
            updated = collaboration._load_decision_checkpoint(goal, records)
            assert updated["decision_compiler"] == "phase7-transition-v2.0.0"
            assert updated["stage_b_package"]["decision_guard"]["action"] == (
                "DETERMINISTIC_PHASE7_TRANSITION_COMPILER"
            )
        finally:
            os.chdir(previous)



def create_phase7_execution_project(outer_root: Path) -> tuple[str, Path]:
    repo = outer_root / "Echo-Music-main"
    source = repo / "app/src/main/kotlin/com/music/echo/MainActivity.kt"
    source.parent.mkdir(parents=True, exist_ok=True)
    source.write_bytes(
        b'''package com.music.echo

import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember

fun MainContent() {
                val navController = rememberNavController()
                val navBackStackEntry by navController.currentBackStackEntryAsState()
                val (listenTogetherInTopBar) = rememberPreference(ListenTogetherInTopBarKey, defaultValue = true)
                val (collectorMode) = rememberPreference(CollectorModeKey, defaultValue = false)
                val navigationItems = remember(listenTogetherInTopBar, collectorMode) {
                    if (collectorMode) {
                        listOf(Screens.Library, Screens.Search)
                    } else {
                        Screens.MainScreens
                    }
                }
                val defaultOpenTab = remember(collectorMode) {
                    if (collectorMode) NavigationTab.LIBRARY else NavigationTab.HOME
                }
                val currentRoute by remember {
                    derivedStateOf { navBackStackEntry?.destination?.route }
                }

                LaunchedEffect(collectorMode, currentRoute) {
                    if (collectorMode && (currentRoute == Screens.Home.route || currentRoute == Screens.ListenTogether.route)) {
                        navController.navigate(Screens.Library.route) {
                            popUpTo(Screens.Home.route) { inclusive = true }
                        }
                    }
                }
}
'''
    )
    preference_source = (
        repo / "app/src/main/kotlin/com/music/echo/constants/PreferenceKeys.kt"
    )
    preference_source.parent.mkdir(parents=True, exist_ok=True)
    preference_source.write_text(
        'package com.music.echo.constants\n\n'
        'val CollectorModeKey = booleanPreferencesKey("collectorMode")\n',
        encoding="utf-8",
    )
    settings_source = (
        repo
        / "app/src/main/kotlin/com/music/echo/ui/screens/settings/ContentSettings.kt"
    )
    settings_source.parent.mkdir(parents=True, exist_ok=True)
    settings_source.write_text(
        'package com.music.echo.ui.screens.settings\n\n'
        'fun CollectorToggle(collectorMode: Boolean, '
        'onCollectorModeChange: (Boolean) -> Unit) {\n'
        '    onCollectorModeChange(!collectorMode)\n'
        '}\n',
        encoding="utf-8",
    )
    (repo / "settings.gradle.kts").write_bytes(b'rootProject.name = "phase7"\n')
    (repo / ".gitignore").write_bytes(b"**/build/\n")
    fake_gradle = repo / "fake_gradle.py"
    fake_gradle.write_bytes(
        b'''from pathlib import Path
import sys
import zipfile
args = sys.argv[1:]
if args != ['assembleArm64FossDebug']:
    print('FAILURE: unexpected Gradle tasks: ' + repr(args))
    raise SystemExit(17)
artifact = Path('app/build/outputs/apk/arm64Foss/debug/app-arm64-foss-debug.apk')
artifact.parent.mkdir(parents=True, exist_ok=True)
intermediate = Path('app/build/intermediates/classes/debug/generated.jar')
intermediate.parent.mkdir(parents=True, exist_ok=True)
intermediate.write_bytes(b'intermediate')
with zipfile.ZipFile(artifact, 'w', zipfile.ZIP_DEFLATED) as archive:
    archive.writestr('AndroidManifest.xml', b'manifest')
    archive.writestr('classes.dex', b'dex')
print('BUILD SUCCESSFUL')
'''
    )
    wrapper = repo / "gradlew"
    wrapper.write_bytes(
        (
            "#!/bin/sh\n"
            f'"{sys.executable}" "$(dirname "$0")/fake_gradle.py" "$@"\n'
        ).encode("utf-8")
    )
    wrapper.chmod(0o755)
    (repo / "gradlew.bat").write_bytes(
        (
            "@echo off\r\n"
            f'"{sys.executable}" "%~dp0fake_gradle.py" %*\r\n'
            "exit /b %errorlevel%\r\n"
        ).encode("utf-8")
    )
    run(["git", "init"], repo)
    run(["git", "config", "user.name", "Phase7 Test"], repo)
    run(["git", "config", "user.email", "phase7@example.invalid"], repo)
    run(["git", "add", "-A"], repo)
    run(["git", "commit", "-m", "baseline"], repo)
    return source.relative_to(outer_root).as_posix(), source


def phase7_execution_goal() -> str:
    return '''PHASE 7 CLOSURE — REAL ECHO MUSIC INVESTIGATION RERUN

ENGINEERING GOAL
Investigate and fix the Collector Mode live-disable navigation defect so disabling Collector Mode reaches anonymous Online Home without restart.

Build command:
gradlew.bat assembleArm64FossDebug

Expected APK:
app/build/outputs/apk/arm64Foss/debug/app-arm64-foss-debug.apk

MANDATORY SIX-PHASE LIFECYCLE
UNDERSTAND → DECIDE → EXECUTE → BUILD & VERIFY → EVALUATE → LEARN

Complete all desktop work before grouped device verification.
'''


def test_phase7_implementation_compiles_without_model() -> None:
    with tempfile.TemporaryDirectory() as directory:
        outer = Path(directory) / "outer"
        outer.mkdir()
        target, source = create_phase7_execution_project(outer)
        engine = ImplementationEngine(NeverCallClient(), FakeRouter())
        task3 = SimpleNamespace(
            task_id="T003",
            targets=[target],
            description=(
                "In MainActivity.kt, add a previousCollectorMode state adjacent "
                "to rememberPreference(CollectorModeKey) so initial composition "
                "is not treated as a live mode change."
            ),
            payload={},
        )
        patch3 = engine.generate_patch(str(outer), phase7_execution_goal(), task3)
        assert patch3.model == "deterministic-phase7-implementation"
        assert patch3.attempts == 0
        ChangeEngine(str(outer)).replace_exact(
            patch3.changes[0]["relative_path"],
            patch3.changes[0]["old_text"],
            patch3.changes[0]["new_text"],
            expected_sha256=patch3.changes[0]["expected_sha256"],
            expected_occurrences=1,
        )
        task4 = SimpleNamespace(
            task_id="T004",
            targets=task3.targets,
            description=(
                "Update LaunchedEffect(collectorMode, currentRoute): preserve the "
                "existing collectorMode=true redirect to Screens.Library.route; "
                "add a previousCollectorMode && !collectorMode branch that calls "
                "navController.navigate(Screens.Home.route) with "
                "popUpTo(navController.graph.startDestinationId) and "
                "launchSingleTop=true, then set previousCollectorMode=collectorMode."
            ),
            payload={},
        )
        patch4 = engine.generate_patch(str(outer), phase7_execution_goal(), task4)
        assert patch4.model == "deterministic-phase7-implementation"
        assert patch4.attempts == 0
        final = patch4.changes[0]["new_text"]
        assert "previousCollectorMode.value && !collectorMode" in final
        assert "navController.navigate(Screens.Home.route)" in final
        assert "previousCollectorMode.value = collectorMode" in final
        assert source.is_file()


def test_stale_execution_queue_discards_accidental_generic_build() -> None:
    with tempfile.TemporaryDirectory() as directory:
        outer = Path(directory) / "outer"
        outer.mkdir()
        target, _ = create_phase7_execution_project(outer)
        plan = TestPlan(
            goal=phase7_execution_goal(),
            target_files=[target],
            implementation_tasks=[
                (
                    "In MainActivity.kt, add a previousCollectorMode state adjacent "
                    "to rememberPreference(CollectorModeKey) so initial composition "
                    "is not treated as a live mode change."
                ),
                (
                    "Update LaunchedEffect(collectorMode, currentRoute): preserve "
                    "the existing collectorMode=true redirect to Screens.Library.route; "
                    "add a previousCollectorMode && !collectorMode branch that calls "
                    "navController.navigate(Screens.Home.route) with "
                    "popUpTo(navController.graph.startDestinationId) and "
                    "launchSingleTop=true, then set previousCollectorMode=collectorMode."
                ),
            ],
            verification_plan=[
                "Run gradlew.bat assembleArm64FossDebug.",
                "Verify APK integrity and repository diff scope.",
                "Run grouped device verification after desktop completion.",
            ],
        )
        engine = ExecutionEngine(
            implementation_engine=ImplementationEngine(
                NeverCallClient(), FakeRouter()
            ),
            code_review_engine=CodeReviewEngine(
                NeverCallClient(), FakeRouter()
            ),
            verification_engine=VerificationEngine(),
        )
        queue = engine.create_queue(plan)
        build_task = next(
            task for task in queue.tasks
            if task.task_type == ExecutionTaskType.BUILD
        )
        # Reproduce the exact v2.1.0 persisted queue defect. The execution-time
        # guard must narrow it before Gradle sees the command.
        build_task.payload["gradle_tasks"] = [
            "assembleArm64FossDebug", "BUILD"
        ]
        status = engine.run_desktop_tasks(str(outer), queue)
        assert status == "WAITING_FOR_DEVICE_VERIFICATION"
        assert build_task.payload["gradle_tasks"] == [
            "assembleArm64FossDebug"
        ]
        assert any(
            "discarded accidental generic task" in evidence
            for evidence in build_task.evidence
        )
        assert not queue.rollback_performed


def test_phase7_full_desktop_execution_uses_no_model() -> None:
    with tempfile.TemporaryDirectory() as directory:
        outer = Path(directory) / "outer"
        outer.mkdir()
        target, source = create_phase7_execution_project(outer)
        plan = TestPlan(
            goal=phase7_execution_goal(),
            target_files=[target],
            implementation_tasks=[
                (
                    "In MainActivity.kt, add a previousCollectorMode state adjacent "
                    "to rememberPreference(CollectorModeKey) so initial composition "
                    "is not treated as a live mode change."
                ),
                (
                    "Update LaunchedEffect(collectorMode, currentRoute): preserve "
                    "the existing collectorMode=true redirect to Screens.Library.route; "
                    "add a previousCollectorMode && !collectorMode branch that calls "
                    "navController.navigate(Screens.Home.route) with "
                    "popUpTo(navController.graph.startDestinationId) and "
                    "launchSingleTop=true, then set previousCollectorMode=collectorMode."
                ),
            ],
            verification_plan=[
                "Verify the bounded MainActivity navigation change only.",
                "Run gradlew.bat assembleArm64FossDebug.",
                "Verify APK integrity and repository diff scope.",
                "Run grouped device verification after desktop completion.",
            ],
            summary="Fix the live Collector Mode true-to-false transition.",
        )
        engine = ExecutionEngine(
            implementation_engine=ImplementationEngine(
                NeverCallClient(),
                FakeRouter(),
            ),
            code_review_engine=CodeReviewEngine(
                NeverCallClient(),
                FakeRouter(),
            ),
            verification_engine=VerificationEngine(),
        )
        queue = engine.create_queue(plan)
        build_task = next(
            task for task in queue.tasks
            if task.task_type == ExecutionTaskType.BUILD
        )
        assert build_task.payload["gradle_tasks"] == [
            "assembleArm64FossDebug"
        ]
        status = engine.run_desktop_tasks(str(outer), queue)
        assert status == "WAITING_FOR_DEVICE_VERIFICATION", engine.generate_report(queue)
        text = source.read_text(encoding="utf-8")
        assert "val previousCollectorMode = remember { mutableStateOf(collectorMode) }" in text
        assert "else if (previousCollectorMode.value && !collectorMode)" in text
        assert "navController.navigate(Screens.Home.route)" in text
        assert "previousCollectorMode.value = collectorMode" in text
        review = next(task for task in queue.tasks if task.task_type == ExecutionTaskType.CODE_REVIEW)
        assert review.payload["review_result"]["model"] == "deterministic-phase7-code-review"
        assert review.payload["review_result"]["approved"] is True
        modify_tasks = [task for task in queue.tasks if task.task_type == ExecutionTaskType.MODIFY_FILE]
        assert all(
            any("deterministic-phase7-implementation" in evidence for evidence in task.evidence)
            for task in modify_tasks
        )
        build_result = build_task.payload["build_result"]
        apk_records = [
            item for item in build_result["artifacts"]
            if str(item.get("path", "")).lower().endswith(".apk")
        ]
        assert len(apk_records) == 1
        assert apk_records[0]["expected"] is True
        assert apk_records[0]["verified"] is True
        assert not queue.rollback_performed


def _create_up_to_date_apk_project(root: Path, *, create_apk: bool = True) -> Path:
    (root / "settings.gradle.kts").write_text(
        'rootProject.name = "up-to-date-artifact"\n',
        encoding="utf-8",
    )
    artifact = root / "app/build/outputs/apk/arm64Foss/debug/app-arm64-foss-debug.apk"
    if create_apk:
        artifact.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(artifact, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("AndroidManifest.xml", b"manifest")
            archive.writestr("classes.dex", b"dex")
        old = time.time() - 3600
        os.utime(artifact, (old, old))
    fake = root / "fake_gradle.py"
    fake.write_text(
        "import sys\n"
        "assert sys.argv[1:] == ['assembleArm64FossDebug']\n"
        "print('BUILD SUCCESSFUL')\n",
        encoding="utf-8",
    )
    wrapper = root / "gradlew"
    wrapper.write_text(
        f'#!/bin/sh\n"{sys.executable}" "$(dirname "$0")/fake_gradle.py" "$@"\n',
        encoding="utf-8",
    )
    wrapper.chmod(0o755)
    (root / "gradlew.bat").write_text(
        "@echo off\r\n"
        f'"{sys.executable}" "%~dp0fake_gradle.py" %*\r\n'
        "exit /b %errorlevel%\r\n",
        encoding="utf-8",
    )
    return artifact


def test_up_to_date_expected_apk_is_recorded() -> None:
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory) / "repo"
        root.mkdir()
        artifact = _create_up_to_date_apk_project(root)
        goal = (
            "Build command:\n"
            "gradlew.bat assembleArm64FossDebug\n\n"
            "Expected APK:\n"
            "app/build/outputs/apk/arm64Foss/debug/app-arm64-foss-debug.apk\n"
        )
        build = ExecutionTask(
            task_id="T001",
            task_type=ExecutionTaskType.BUILD,
            description="Run approved Gradle task(s): assembleArm64FossDebug",
            payload={
                "gradle_tasks": ["assembleArm64FossDebug"],
                "expected_artifacts": [
                    "app/build/outputs/apk/arm64Foss/debug/app-arm64-foss-debug.apk"
                ],
            },
        )
        queue = ExecutionQueue(goal=goal, tasks=[build])
        engine = ExecutionEngine()
        status = engine.run_desktop_tasks(str(root), queue)
        assert status == "COMPLETED"
        records = build.payload["build_result"]["artifacts"]
        assert len(records) == 1
        assert Path(records[0]["path"]) == artifact.resolve()
        assert records[0]["expected"] is True
        assert records[0]["created_or_updated"] is False
        assert records[0]["sha256"] == DeviceEngine._digest_file(artifact)


def test_missing_expected_apk_fails_build_contract() -> None:
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory) / "repo"
        root.mkdir()
        _create_up_to_date_apk_project(root, create_apk=False)
        build = ExecutionTask(
            task_id="T001",
            task_type=ExecutionTaskType.BUILD,
            description="Run approved Gradle task(s): assembleArm64FossDebug",
            payload={
                "gradle_tasks": ["assembleArm64FossDebug"],
                "expected_artifacts": [
                    "app/build/outputs/apk/arm64Foss/debug/app-arm64-foss-debug.apk"
                ],
            },
        )
        queue = ExecutionQueue(goal="Expected APK: app/build/outputs/apk/arm64Foss/debug/app-arm64-foss-debug.apk", tasks=[build])
        status = ExecutionEngine().run_desktop_tasks(str(root), queue)
        assert status == "FAILED"
        assert "explicitly expected artifact" in build.error


def test_device_preflight_selects_exact_verified_expected_apk() -> None:
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        expected = root / "expected.apk"
        other = root / "larger-wrong-variant.apk"
        for path, extra in ((expected, b""), (other, b"x" * 4096)):
            with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
                archive.writestr("AndroidManifest.xml", b"manifest")
                archive.writestr("classes.dex", b"dex" + extra)
        build = ExecutionTask(
            task_id="T001",
            task_type=ExecutionTaskType.BUILD,
            description="build",
            status=ExecutionTaskStatus.COMPLETED,
            payload={
                "build_result": {
                    "artifacts": [
                        {
                            "path": str(other),
                            "relative_path": other.name,
                            "size_bytes": other.stat().st_size,
                            "sha256": DeviceEngine._digest_file(other),
                            "created_or_updated": True,
                            "expected": False,
                            "verified": True,
                        },
                        {
                            "path": str(expected),
                            "relative_path": expected.name,
                            "size_bytes": expected.stat().st_size,
                            "sha256": DeviceEngine._digest_file(expected),
                            "created_or_updated": False,
                            "expected": True,
                            "verified": True,
                        },
                    ]
                }
            },
        )
        verify = ExecutionTask(
            task_id="T002",
            task_type=ExecutionTaskType.VERIFY,
            description="verify",
            status=ExecutionTaskStatus.COMPLETED,
            payload={"verification_result": {"success": True}},
        )
        queue = ExecutionQueue(goal="device", tasks=[build, verify])
        record = DeviceEngine.verified_apk_record(queue)
        assert Path(record["path"]) == expected.resolve()


def test_device_preflight_rejects_unverified_build_artifact() -> None:
    with tempfile.TemporaryDirectory() as directory:
        apk = Path(directory) / "app.apk"
        with zipfile.ZipFile(apk, "w") as archive:
            archive.writestr("AndroidManifest.xml", b"manifest")
            archive.writestr("classes.dex", b"dex")
        build = ExecutionTask(
            task_id="T001",
            task_type=ExecutionTaskType.BUILD,
            description="build",
            status=ExecutionTaskStatus.COMPLETED,
            payload={
                "build_result": {
                    "artifacts": [{
                        "path": str(apk),
                        "relative_path": "app.apk",
                        "sha256": DeviceEngine._digest_file(apk),
                        "verified": False,
                        "expected": True,
                    }]
                }
            },
        )
        verify = ExecutionTask(
            task_id="T002",
            task_type=ExecutionTaskType.VERIFY,
            description="verify",
            status=ExecutionTaskStatus.COMPLETED,
            payload={"verification_result": {"success": True}},
        )
        queue = ExecutionQueue(goal="device", tasks=[build, verify])
        try:
            DeviceEngine.verified_apk_record(queue)
        except RuntimeError as error:
            assert "no verified APK artifact" in str(error)
        else:
            raise AssertionError("Unverified APK must not reach device execution")


def test_already_fixed_up_to_date_apk_reaches_device_preflight() -> None:
    with tempfile.TemporaryDirectory() as directory:
        outer = Path(directory) / "outer"
        outer.mkdir()
        target, source = create_phase7_execution_project(outer)

        implementation = ImplementationEngine(NeverCallClient(), FakeRouter())
        for task_id, description in (
            (
                "T003",
                "In MainActivity.kt, add a previousCollectorMode state adjacent "
                "to rememberPreference(CollectorModeKey) so initial composition "
                "is not treated as a live mode change.",
            ),
            (
                "T004",
                "Update LaunchedEffect(collectorMode, currentRoute): preserve the "
                "existing collectorMode=true redirect to Screens.Library.route; "
                "add a previousCollectorMode && !collectorMode branch that calls "
                "navController.navigate(Screens.Home.route) with "
                "popUpTo(navController.graph.startDestinationId) and "
                "launchSingleTop=true, then set previousCollectorMode=collectorMode.",
            ),
        ):
            task = SimpleNamespace(
                task_id=task_id,
                targets=[target],
                description=description,
                payload={},
            )
            patch = implementation.generate_patch(
                str(outer), phase7_execution_goal(), task
            )
            ChangeEngine(str(outer)).replace_exact(
                patch.changes[0]["relative_path"],
                patch.changes[0]["old_text"],
                patch.changes[0]["new_text"],
                expected_sha256=patch.changes[0]["expected_sha256"],
                expected_occurrences=1,
            )

        repo = source.parents[7]
        artifact = repo / "app/build/outputs/apk/arm64Foss/debug/app-arm64-foss-debug.apk"
        artifact.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(artifact, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("AndroidManifest.xml", b"manifest")
            archive.writestr("classes.dex", b"dex")
        old = time.time() - 3600
        os.utime(artifact, (old, old))
        (repo / "fake_gradle.py").write_text(
            "import sys\n"
            "assert sys.argv[1:] == ['assembleArm64FossDebug']\n"
            "print('BUILD SUCCESSFUL')\n",
            encoding="utf-8",
        )

        preference_target = (
            repo / "app/src/main/kotlin/com/music/echo/constants/PreferenceKeys.kt"
        ).relative_to(outer).as_posix()
        settings_target = (
            repo
            / "app/src/main/kotlin/com/music/echo/ui/screens/settings/ContentSettings.kt"
        ).relative_to(outer).as_posix()
        plan = TestPlan(
            goal=phase7_execution_goal(),
            target_files=[target, preference_target, settings_target],
            implementation_tasks=[],
            verification_plan=[
                "Run gradlew.bat assembleArm64FossDebug.",
                "Verify APK integrity and repository diff scope.",
                "Run grouped device verification after desktop completion.",
            ],
            verification_only=True,
            summary="Verify the already-corrected Phase 7 state.",
        )
        engine = ExecutionEngine(
            implementation_engine=ImplementationEngine(
                NeverCallClient(), FakeRouter()
            ),
            code_review_engine=CodeReviewEngine(
                NeverCallClient(), FakeRouter()
            ),
            verification_engine=VerificationEngine(),
        )
        queue = engine.create_queue(plan)
        status = engine.run_desktop_tasks(str(outer), queue)
        assert status == "WAITING_FOR_DEVICE_VERIFICATION", engine.generate_report(queue)
        record = DeviceEngine.verified_apk_record(queue)
        assert Path(record["path"]) == artifact.resolve()
        assert record["expected"] is True
        assert record["created_or_updated"] is False
        assert record["verified"] is True



def _fixed_phase7_source_states() -> list[dict[str, str]]:
    return [
        {
            "relative_path": (
                "Echo-Music-main/app/src/main/kotlin/com/music/echo/MainActivity.kt"
            ),
            "content": '''val (collectorMode) = rememberPreference(CollectorModeKey, defaultValue = false)
val previousCollectorMode = remember { mutableStateOf(collectorMode) }
LaunchedEffect(collectorMode, currentRoute) {
    if (collectorMode && (currentRoute == Screens.Home.route || currentRoute == Screens.ListenTogether.route)) {
        navController.navigate(Screens.Library.route) {
            popUpTo(Screens.Home.route) { inclusive = true }
        }
    } else if (previousCollectorMode.value && !collectorMode) {
        navController.navigate(Screens.Home.route) {
            popUpTo(navController.graph.startDestinationId)
            launchSingleTop = true
        }
    }
    previousCollectorMode.value = collectorMode
}
''',
        },
        {
            "relative_path": (
                "Echo-Music-main/app/src/main/kotlin/com/music/echo/constants/PreferenceKeys.kt"
            ),
            "content": 'val CollectorModeKey = booleanPreferencesKey("collectorMode")\n',
        },
        {
            "relative_path": (
                "Echo-Music-main/app/src/main/kotlin/com/music/echo/ui/screens/settings/ContentSettings.kt"
            ),
            "content": 'onClick = { onCollectorModeChange(!collectorMode) }\n',
        },
    ]


def test_phase7_verify_only_current_state_review_uses_no_model() -> None:
    engine = CodeReviewEngine(NeverCallClient(), FakeRouter())
    result = engine.review_existing_state(
        goal=phase7_execution_goal(),
        task_description="Review current source state.",
        source_states=_fixed_phase7_source_states(),
    )
    assert result.approved is True
    assert result.model == "deterministic-phase7-current-state-review"
    assert result.attempts == 0


def test_phase7_verify_only_missing_anchor_blocks_without_model() -> None:
    states = _fixed_phase7_source_states()
    states[0]["content"] = states[0]["content"].replace(
        "else if (previousCollectorMode.value && !collectorMode)",
        "else if (!collectorMode)",
    )
    engine = CodeReviewEngine(NeverCallClient(), FakeRouter())
    result = engine.review_existing_state(
        goal=phase7_execution_goal(),
        task_description="Review current source state.",
        source_states=states,
    )
    assert result.approved is False
    assert result.model == "deterministic-phase7-current-state-review"
    assert result.attempts == 0
    assert any("initial false" in finding.requirement.lower() for finding in result.findings)


def test_verification_only_queue_disables_code_review_repairs() -> None:
    plan = TestPlan(
        goal=phase7_execution_goal(),
        target_files=[state["relative_path"] for state in _fixed_phase7_source_states()],
        implementation_tasks=[],
        verification_plan=["Run gradlew.bat assembleArm64FossDebug."],
        verification_only=True,
    )
    queue = ExecutionEngine().create_queue(plan)
    review = next(
        task for task in queue.tasks
        if task.task_type == ExecutionTaskType.CODE_REVIEW
    )
    assert review.payload["existing_state_review"] is True
    assert review.payload["max_repairs"] == 0




class RuntimeCrashDecisionClient:
    def __init__(self):
        self.calls = 0
        self.last_structured_response_metadata = {"done_reason": "stop"}

    def structured_chat(self, messages, **kwargs):
        self.calls += 1
        prompt = messages[0]["content"]
        marker = "CITATION-VALIDATED IMPLEMENTATION AND RUNTIME FACTS\n"
        assert marker in prompt
        facts_text = prompt.split(marker, 1)[1].split("\n\nUNRESOLVED EVIDENCE QUESTIONS", 1)[0]
        facts = json.loads(facts_text)
        runtime = next(item for item in facts if item["surface"] == "runtime_fatal_exception")
        stack = next(item for item in facts if item["surface"] == "runtime_stack_trace")
        transition = next(item for item in facts if item["surface"] == "live_destination_transition")
        source_frame = next(item for item in facts if item["surface"] == "runtime_source_frame")
        return json.dumps({
            "analysis": {
                "evidence_summary": "Captured Logcat proves a fatal NavController failure during the live Collector Mode transition.",
                "evidence_references": [
                    {"evidence_id": runtime["evidence_id"], "line_start": runtime["line_start"], "line_end": runtime["line_end"], "claim": "Captured fatal exception identifies the failing navigation operation."},
                    {"evidence_id": stack["evidence_id"], "line_start": stack["line_start"], "line_end": stack["line_end"], "claim": "Stack trace reaches MainActivity from the captured runtime failure."},
                    {"evidence_id": source_frame["evidence_id"], "line_start": source_frame["line_start"], "line_end": source_frame["line_end"], "claim": "The exact current source line named by the stack trace contains the failing operation."},
                    {"evidence_id": transition["evidence_id"], "line_start": transition["line_start"], "line_end": transition["line_end"], "claim": "MainActivity performs the live Collector Mode destination transition."}
                ],
                "root_cause": ["MainActivity calls NavController.navigate for Screens.Home while the active NavGraph does not yet contain that destination, producing the captured IllegalArgumentException."],
                "risks": ["Changing transition timing can affect top-level back-stack state."],
                "tradeoffs": ["A bounded graph-ready guard avoids broad navigation refactoring."],
                "implementation_strategy": ["Guard MainActivity's live-disable navigation until Screens.Home is present in the active NavGraph, then perform the existing bounded navigate operation."],
                "assumptions": [],
                "unknowns": [],
                "confidence": "HIGH"
            },
            "plan": {
                "change_required": True,
                "verification_only": False,
                "decision_reason": "Captured runtime and source evidence prove the graph-readiness race.",
                "summary": "Guard the MainActivity live-disable Home navigation until the destination exists.",
                "target_evidence_ids": [source_frame["evidence_id"]],
                "implementation_tasks": ["In MainActivity.kt, update LaunchedEffect(collectorMode, currentRoute) to guard navController.navigate(Screens.Home.route) until navController.graph.findNode(Screens.Home.route) is available, preserving the existing popUpTo and launchSingleTop behavior."],
                "verification_plan": ["Run gradlew.bat assembleArm64FossDebug.", "Verify APK integrity and one grouped live-disable/re-enable runtime block with Logcat."],
                "rollback_plan": ["Restore MainActivity.kt from the pre-execution Git checkpoint."],
                "risks": ["The guard must not suppress the required transition after the graph becomes ready."],
                "expected_outcome": "Disabling Collector Mode live reaches Online Home without a crash and all regression checks pass.",
                "estimated_impact": "MEDIUM"
            }
        })

    def unload_model(self, model):
        return True


class RuntimeCrashRouter(FakeRouter):
    def describe_routes(self):
        return {"decision": ["fake-model"]}

    def installed_models(self):
        return ["fake-model"]


def _create_runtime_crash_evidence_fixture(root: Path) -> tuple[Path, Path]:
    project = root / "repo"
    project.mkdir()
    main_lines = [f"// filler {number}" for number in range(1, 641)]
    main_lines[0] = "val (collectorMode) = rememberPreference(CollectorModeKey, defaultValue = false)"
    main_lines[1] = "val navigationItems = if (collectorMode) listOf(Screens.Library) else Screens.MainScreens"
    main_lines[2] = "NavHost(navController, startDestination = Screens.Home.route) { composable(Screens.Home.route) {} }"
    main_lines[3] = "LaunchedEffect(collectorMode, currentRoute) { navController.navigate(Screens.Home.route) { popUpTo(navController.graph.startDestinationId) } }"
    main_lines[614] = "navController.navigate(Screens.Home.route)"
    (project / "MainActivity.kt").write_text(
        "\n".join(main_lines) + "\n",
        encoding="utf-8",
    )
    (project / "PreferenceKeys.kt").write_text(
        'val CollectorModeKey = booleanPreferencesKey("collectorMode")\n',
        encoding="utf-8",
    )
    (project / "ContentSettings.kt").write_text(
        "onCollectorModeChange(!collectorMode)\n",
        encoding="utf-8",
    )
    logcat = root / "captured crash logcat.txt"
    logcat.write_text(
        "07-18 12:31:47.100 E AndroidRuntime: FATAL EXCEPTION: main\n"
        "07-18 12:31:47.100 E AndroidRuntime: Process: iad1tya.echo.music.debug, PID: 1234\n"
        "07-18 12:31:47.100 E AndroidRuntime: java.lang.IllegalArgumentException: Navigation destination home cannot be found in the navigation graph\n"
        "07-18 12:31:47.100 E AndroidRuntime:     at androidx.navigation.NavController.navigate(NavController.kt:123)\n"
        "07-18 12:31:47.100 E AndroidRuntime:     at com.music.echo.MainActivityKt.invokeSuspend(MainActivity.kt:615)\n",
        encoding="utf-8",
    )
    return project, logcat


def _runtime_crash_goal(logcat: Path) -> str:
    return f"""PHASE 7 RUNTIME CRASH INVESTIGATION — COLLECTOR MODE LIVE DISABLE
Use the captured Logcat:
{logcat}
Collector Mode crashed while disabling live. Parse the fatal exception and stack trace, inspect navigation to Online Home, prove root cause, and complete UNDERSTAND and DECIDE only."""


def test_runtime_crash_investigation_ingests_external_logcat() -> None:
    with tempfile.TemporaryDirectory() as temp:
        project, logcat = _create_runtime_crash_evidence_fixture(Path(temp))
        goal = _runtime_crash_goal(logcat)
        investigation = investigate_request(str(project), goal)
        assert investigation["adequate"] is True
        runtime = [item for item in investigation["files"] if item.get("artifact_kind") == "runtime_evidence"]
        assert runtime
        assert any("runtime_fatal_exception" in item.get("coverage_tags", []) for item in runtime)
        assert any("runtime_stack_trace" in item.get("coverage_tags", []) for item in runtime)


def test_runtime_crash_missing_named_logcat_blocks_before_decide() -> None:
    with tempfile.TemporaryDirectory() as temp:
        project, _ = _create_runtime_crash_evidence_fixture(Path(temp))
        missing = Path(temp) / "missing-logcat.txt"
        investigation = investigate_request(str(project), _runtime_crash_goal(missing))
        assert investigation["adequate"] is False
        assert any("missing or unreadable" in error.lower() for error in investigation["adequacy_errors"])
        assert any("captured fatal exception" in error.lower() or "runtime evidence" in error.lower() for error in investigation["adequacy_errors"])


def test_runtime_crash_goal_bypasses_transition_compiler_and_uses_logcat() -> None:
    with tempfile.TemporaryDirectory() as temp:
        project, logcat = _create_runtime_crash_evidence_fixture(Path(temp))
        goal = _runtime_crash_goal(logcat)
        investigation = investigate_request(str(project), goal)
        client = RuntimeCrashDecisionClient()
        layer = AICollaborationLayer(client, RuntimeCrashRouter())
        records = layer.prepare_evidence(str(project), investigation, goal)
        assert layer._is_phase7_runtime_crash_goal(goal) is True
        assert layer._is_phase7_transition_goal(goal) is False
        package = layer.request_decision_package("", investigation, goal, records)
        assert client.calls == 1
        assert package["plan"]["change_required"] is True
        assert package["plan"]["verification_only"] is False
        cited = {item["evidence_id"] for item in package["analysis"]["evidence_references"]}
        runtime_ids = {record.evidence_id for record in records if record.artifact_kind == "runtime_evidence"}
        assert cited.intersection(runtime_ids)
        assert not layer.validate_decision_package(package, records, goal)


def test_runtime_crash_verify_only_package_is_rejected() -> None:
    with tempfile.TemporaryDirectory() as temp:
        project, logcat = _create_runtime_crash_evidence_fixture(Path(temp))
        goal = _runtime_crash_goal(logcat)
        investigation = investigate_request(str(project), goal)
        layer = AICollaborationLayer(NeverCallClient(), RuntimeCrashRouter())
        records = layer.prepare_evidence(str(project), investigation, goal)
        payload = layer._deterministic_stage_a_payload(goal, records)
        facts, _, errors = layer._validate_fact_payload(payload, records, goal)
        assert not errors
        layer._last_validated_facts = facts
        runtime = next(fact for fact in facts if fact["surface"] == "runtime_fatal_exception")
        package = {
            "analysis": {
                "evidence_summary": "Crash captured.",
                "evidence_references": [{"evidence_id": runtime["evidence_id"], "line_start": runtime["line_start"], "line_end": runtime["line_end"], "claim": "Fatal crash evidence."}],
                "root_cause": ["No static defect."],
                "risks": ["Runtime may fail."],
                "tradeoffs": ["Verify only."],
                "implementation_strategy": ["Verify only."],
                "assumptions": [],
                "unknowns": [],
                "confidence": "HIGH"
            },
            "plan": {
                "change_required": False,
                "verification_only": True,
                "decision_reason": "Source already has branch.",
                "summary": "Verify.",
                "target_evidence_ids": [next(record.evidence_id for record in records if record.name == "MainActivity.kt")],
                "implementation_tasks": [],
                "verification_plan": ["Verify runtime."],
                "rollback_plan": [],
                "risks": ["Crash."],
                "expected_outcome": "No crash.",
                "estimated_impact": "LOW"
            }
        }
        validation = layer.validate_decision_package(package, records, goal)
        assert any("runtime-crash decision gate" in error.lower() for error in validation)



def _create_custom_handler_crash_evidence_fixture(root: Path) -> tuple[Path, Path]:
    project = root / "repo"
    project.mkdir()
    main_lines = [f"// filler {number}" for number in range(1, 651)]
    main_lines[0] = "val (collectorMode) = rememberPreference(CollectorModeKey, defaultValue = false)"
    main_lines[1] = "val navigationItems = if (collectorMode) listOf(Screens.Library) else Screens.MainScreens"
    main_lines[2] = "NavHost(navController, startDestination = Screens.Home.route) { composable(Screens.Home.route) {} }"
    main_lines[3] = "LaunchedEffect(collectorMode, currentRoute) { navController.navigate(Screens.Home.route) { popUpTo(navController.graph.startDestinationId) } }"
    main_lines[626] = "navigationItems.firstOrNull { it.route == currentRoute }!!.route"
    (project / "MainActivity.kt").write_text(
        "\n".join(main_lines) + "\n",
        encoding="utf-8",
    )
    (project / "PreferenceKeys.kt").write_text(
        'val CollectorModeKey = booleanPreferencesKey("collectorMode")\n',
        encoding="utf-8",
    )
    (project / "ContentSettings.kt").write_text(
        "onCollectorModeChange(!collectorMode)\n",
        encoding="utf-8",
    )
    logcat = root / "echo custom handler logcat.txt"
    logcat.write_text(
        "07-18 18:05:46.388 30589 30589 E ComposeInternal: Error was captured in composition.\n"
        "07-18 18:05:46.388 30589 30589 E ComposeInternal: java.lang.NullPointerException: Attempt to invoke virtual method 'java.lang.String iad1tya.echo.music.ui.screens.Screens.getRoute()' on a null object reference\n"
        "07-18 18:05:46.388 30589 30589 E ComposeInternal:     at iad1tya.echo.music.MainActivity.echomusicApp$lambda$14$0(MainActivity.kt:627)\n"
        "07-18 18:05:46.388 30589 30589 E ComposeInternal:     at androidx.compose.runtime.Recomposer.performRecompose(Recomposer.kt:1318)\n"
        "07-18 18:05:46.397 30589 30589 E CrashHandler: App crashed\n"
        "07-18 18:05:46.397 30589 30589 E CrashHandler: java.lang.NullPointerException: Attempt to invoke virtual method 'java.lang.String iad1tya.echo.music.ui.screens.Screens.getRoute()' on a null object reference\n"
        "07-18 18:05:46.397 30589 30589 E CrashHandler:     at iad1tya.echo.music.MainActivity.echomusicApp$lambda$14$0(MainActivity.kt:627)\n"
        "07-18 18:05:46.425 30589 30589 I Process : Process is going to kill itself!\n"
        "07-18 18:05:46.425 30589 30589 I Process :     at iad1tya.echo.music.utils.CrashHandler.uncaughtException(CrashHandler.kt:35)\n"
        "07-18 18:05:46.478 1868 3136 I ActivityManager: Process iad1tya.echo.music.debug (pid 30589) has died: fg TOP\n",
        encoding="utf-8",
    )
    return project, logcat


def test_runtime_crash_custom_handler_logcat_is_detected() -> None:
    with tempfile.TemporaryDirectory() as temp:
        project, logcat = _create_custom_handler_crash_evidence_fixture(Path(temp))
        investigation = investigate_request(str(project), _runtime_crash_goal(logcat))
        assert investigation["adequate"] is True
        runtime = next(
            item for item in investigation["files"]
            if item.get("artifact_kind") == "runtime_evidence"
        )
        assert "runtime_fatal_exception" in runtime.get("coverage_tags", [])
        assert "runtime_stack_trace" in runtime.get("coverage_tags", [])


def test_runtime_crash_custom_handler_stage_a_cites_real_exception() -> None:
    with tempfile.TemporaryDirectory() as temp:
        project, logcat = _create_custom_handler_crash_evidence_fixture(Path(temp))
        goal = _runtime_crash_goal(logcat)
        investigation = investigate_request(str(project), goal)
        layer = AICollaborationLayer(NeverCallClient(), RuntimeCrashRouter())
        records = layer.prepare_evidence(str(project), investigation, goal)
        payload = layer._deterministic_stage_a_payload(goal, records)
        facts, _, errors = layer._validate_fact_payload(payload, records, goal)
        assert not errors
        fatal = next(item for item in facts if item["surface"] == "runtime_fatal_exception")
        stack = next(item for item in facts if item["surface"] == "runtime_stack_trace")
        runtime_record = next(
            record for record in records if record.evidence_id == fatal["evidence_id"]
        )
        fatal_excerpt = "\n".join(runtime_record.excerpt(
            fatal["line_start"], fatal["line_end"]
        ))
        stack_excerpt = "\n".join(runtime_record.excerpt(
            stack["line_start"], stack["line_end"]
        ))
        assert "NullPointerException" in fatal_excerpt
        assert "MainActivity.kt:627" in stack_excerpt


def test_runtime_crash_vendor_noise_does_not_satisfy_gate() -> None:
    with tempfile.TemporaryDirectory() as temp:
        project, _ = _create_custom_handler_crash_evidence_fixture(Path(temp))
        logcat = Path(temp) / "noise-logcat.txt"
        logcat.write_text(
            "07-18 18:01:56.838 I xcrash: Crashlytics init\n"
            "07-18 18:01:57.716 D MiuiCameraCoveredManager: java.lang.NullPointerException: vendor noise\n",
            encoding="utf-8",
        )
        investigation = investigate_request(str(project), _runtime_crash_goal(logcat))
        assert investigation["adequate"] is False
        assert any(
            "captured fatal exception" in error.lower()
            for error in investigation["adequacy_errors"]
        )


def _write_large_custom_logcat(path: Path, *, include_fatal: bool = True) -> int:
    target_before = 115000
    with path.open("w", encoding="utf-8") as handle:
        for number in range(1, target_before + 1):
            handle.write(
                f"07-18 18:00:{number % 60:02d}.000  1868  2000 D VendorNoise: filler-{number:06d} "
                + ("x" * 48)
                + "\n"
            )
        if include_fatal:
            handle.write("07-18 18:05:46.388 30589 30589 E ComposeInternal: Error was captured in composition.\n")
            handle.write("07-18 18:05:46.388 30589 30589 E ComposeInternal: java.lang.NullPointerException: Attempt to invoke virtual method 'java.lang.String iad1tya.echo.music.ui.screens.Screens.getRoute()' on a null object reference\n")
            handle.write("07-18 18:05:46.388 30589 30589 E ComposeInternal:     at iad1tya.echo.music.MainActivity.echomusicApp$lambda$14$0(MainActivity.kt:627)\n")
            handle.write("07-18 18:05:46.388 30589 30589 E ComposeInternal:     at androidx.compose.runtime.Recomposer.performRecompose(Recomposer.kt:1318)\n")
            handle.write("07-18 18:05:46.397 30589 30589 E CrashHandler: App crashed\n")
            handle.write("07-18 18:05:46.397 30589 30589 E CrashHandler: java.lang.NullPointerException: Attempt to invoke virtual method 'java.lang.String iad1tya.echo.music.ui.screens.Screens.getRoute()' on a null object reference\n")
            handle.write("07-18 18:05:46.397 30589 30589 E CrashHandler:     at iad1tya.echo.music.MainActivity.echomusicApp$lambda$14$0(MainActivity.kt:627)\n")
        for number in range(1, 4000):
            handle.write(
                f"07-18 18:06:{number % 60:02d}.000  2572  2572 D LauncherNoise: tail-{number:06d} "
                + ("y" * 48)
                + "\n"
            )
    return target_before + 1


def _create_realistic_runtime_project(root: Path) -> Path:
    project = root / "repo"
    project.mkdir(parents=True, exist_ok=True)
    main_lines = [f"// filler {number}" for number in range(1, 1419)]
    main_lines[0] = "val (collectorMode) = rememberPreference(CollectorModeKey, defaultValue = false)"
    main_lines[1] = "val navigationItems = if (collectorMode) listOf(Screens.Library, Screens.Search) else Screens.MainScreens"
    main_lines[2] = "NavHost(navController, startDestination = Screens.Home.route) { composable(Screens.Home.route) {} }"
    main_lines[3] = "LaunchedEffect(collectorMode, currentRoute) { navController.navigate(Screens.Home.route) { popUpTo(navController.graph.startDestinationId) } }"
    # Mirror the real MainActivity shape: many high-density navigation and
    # preference anchors exist before and after the crashing line. The runtime
    # source frame must still be forced into DECIDE evidence even when the
    # generic window budget is already saturated.
    for base in (80, 220, 380, 780, 980, 1180):
        for number in range(base, base + 28):
            main_lines[number - 1] = (
                f"val collectorModeSnapshot{number} = rememberPreference(CollectorModeKey, defaultValue = false); "
                "navController.navigate(Screens.Home.route); "
                "navigationItems.firstOrNull { it.route == currentRoute }"
            )
    main_lines[626] = "navigationItems.firstOrNull { it.route == currentRoute }!!.route"
    (project / "MainActivity.kt").write_text("\n".join(main_lines) + "\n", encoding="utf-8")
    (project / "PreferenceKeys.kt").write_text('val CollectorModeKey = booleanPreferencesKey("collectorMode")\n', encoding="utf-8")
    (project / "ContentSettings.kt").write_text("onCollectorModeChange(!collectorMode)\n", encoding="utf-8")
    return project


def test_large_runtime_evidence_streams_and_preserves_lines() -> None:
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        project = _create_realistic_runtime_project(root)
        logcat = root / "large captured crash logcat.txt"
        marker_line = _write_large_custom_logcat(logcat, include_fatal=True)
        assert logcat.stat().st_size > 8 * 1024 * 1024
        goal = _runtime_crash_goal(logcat)
        investigation = investigate_request(str(project), goal)
        assert investigation["adequate"] is True
        status = next(item for item in investigation["external_evidence_statuses"] if item["path"] == str(logcat.resolve()))
        assert status["status"] == "selected_crash_block"
        assert status["file_size"] > 8 * 1024 * 1024
        runtime = next(item for item in investigation["files"] if item.get("artifact_kind") == "runtime_evidence")
        assert len(str(runtime.get("content_override", ""))) < 100000
        start = int(runtime.get("original_line_start", 0))
        assert start <= marker_line <= start + len(str(runtime["content_override"]).splitlines())
        layer = AICollaborationLayer(NeverCallClient(), RuntimeCrashRouter())
        records = layer.prepare_evidence(str(project), investigation, goal)
        contract = layer._runtime_crash_contract(records)
        assert contract["exception_simple"] == "NullPointerException"
        assert str(contract["failed_symbol"]).endswith("Screens.getRoute")
        assert contract["source_name"] == "MainActivity.kt"
        assert contract["source_line"] == 627
        payload = layer._deterministic_stage_a_payload(goal, records)
        fatal = next(item for item in payload["facts"] if item["surface"] == "runtime_fatal_exception")
        assert fatal["line_start"] >= marker_line


def test_large_runtime_without_fatal_reports_exact_status() -> None:
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        project = _create_realistic_runtime_project(root)
        logcat = root / "large-no-fatal-logcat.txt"
        _write_large_custom_logcat(logcat, include_fatal=False)
        investigation = investigate_request(str(project), _runtime_crash_goal(logcat))
        assert investigation["adequate"] is False
        assert any(
            "status=no_fatal_block_found" in error
            for error in investigation["adequacy_errors"]
        )


def _runtime_crash_goal_with_preserved_logcat(
    crash_logcat: Path,
    verification_logcat: Path,
) -> str:
    return f"""PHASE 7 RUNTIME CRASH FIX — COLLECTOR MODE LIVE DISABLE

Runtime evidence:
{crash_logcat}

Preserved verified device Logcat:
{verification_logcat}

Collector Mode app crashed while disabling live.
The preserved successful-run Logcat must remain clean.
"""


def _write_small_relevant_runtime_crash(path: Path) -> None:
    path.write_text(
        "07-19 00:49:24.367 12632 12632 E CrashHandler: App crashed\n"
        "07-19 00:49:24.367 12632 12632 E CrashHandler: "
        "java.lang.NullPointerException: Parameter specified as non-null "
        "is null: parameter screen\n"
        "07-19 00:49:24.367 12632 12632 E CrashHandler: "
        "at iad1tya.echo.music.MainActivity."
        "echomusicApp$lambda$14$0(MainActivity.kt:627)\n",
        encoding="utf-8",
    )


def test_preserved_clean_logcat_is_role_aware_and_does_not_block_understand() -> None:
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        project = _create_realistic_runtime_project(root)
        crash_logcat = root / "captured-crash-logcat.txt"
        verification_logcat = root / "preserved-success-logcat.txt"
        _write_small_relevant_runtime_crash(crash_logcat)
        _write_large_custom_logcat(
            verification_logcat,
            include_fatal=False,
        )

        investigation = investigate_request(
            str(project),
            _runtime_crash_goal_with_preserved_logcat(
                crash_logcat,
                verification_logcat,
            ),
        )

        assert investigation["adequate"] is True
        statuses = {
            item["path"]: item
            for item in investigation["external_evidence_statuses"]
        }
        crash_status = statuses[str(crash_logcat.resolve())]
        clean_status = statuses[str(verification_logcat.resolve())]
        assert crash_status["role"] == "crash_required"
        assert crash_status["status"] == "selected_crash_block"
        assert clean_status["role"] == "clean_verification"
        assert clean_status["status"] == "no_fatal_block_found"
        assert investigation["unreadable_file_count"] == 0
        assert not any(
            str(verification_logcat.resolve()) in error
            for error in investigation["adequacy_errors"]
        )


def test_missing_preserved_clean_logcat_blocks_understand() -> None:
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        project = _create_realistic_runtime_project(root)
        crash_logcat = root / "captured-crash-logcat.txt"
        missing_logcat = root / "missing-success-logcat.txt"
        _write_small_relevant_runtime_crash(crash_logcat)

        investigation = investigate_request(
            str(project),
            _runtime_crash_goal_with_preserved_logcat(
                crash_logcat,
                missing_logcat,
            ),
        )

        assert investigation["adequate"] is False
        assert any(
            "role=clean_verification" in error
            and "status=missing" in error
            for error in investigation["adequacy_errors"]
        )


def test_preserved_clean_logcat_with_relevant_fatal_blocks_understand() -> None:
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        project = _create_realistic_runtime_project(root)
        crash_logcat = root / "captured-crash-logcat.txt"
        dirty_verification_logcat = root / "dirty-success-logcat.txt"
        _write_small_relevant_runtime_crash(crash_logcat)
        _write_small_relevant_runtime_crash(dirty_verification_logcat)

        investigation = investigate_request(
            str(project),
            _runtime_crash_goal_with_preserved_logcat(
                crash_logcat,
                dirty_verification_logcat,
            ),
        )

        assert investigation["adequate"] is False
        assert any(
            "Preserved successful-run Logcat contains a relevant fatal block"
            in error
            and "role=clean_verification" in error
            for error in investigation["adequacy_errors"]
        )


def test_runtime_block_isolates_real_crash_from_vendor_noise() -> None:
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        project = _create_realistic_runtime_project(root)
        logcat = root / "mixed-logcat.txt"
        with logcat.open("w", encoding="utf-8") as handle:
            handle.write("07-18 17:00:00.000 2222 2222 E Vendor: java.lang.IllegalArgumentException: unrelated vendor failure\n")
            handle.write("07-18 17:00:00.000 2222 2222 E Vendor:     at vendor.Noise.crash(Noise.java:99)\n")
            for number in range(5000):
                handle.write(f"07-18 17:01:00.000 1000 1000 D Noise: {number}\n")
            handle.write("07-18 18:05:46.388 30589 30589 E ComposeInternal: Error was captured in composition.\n")
            handle.write("07-18 18:05:46.388 30589 30589 E ComposeInternal: java.lang.NullPointerException: Attempt to invoke virtual method 'java.lang.String iad1tya.echo.music.ui.screens.Screens.getRoute()' on a null object reference\n")
            handle.write("07-18 18:05:46.388 30589 30589 E ComposeInternal:     at iad1tya.echo.music.MainActivity.echomusicApp$lambda$14$0(MainActivity.kt:627)\n")
            handle.write("07-18 18:05:46.397 30589 30589 E CrashHandler: App crashed\n")
            handle.write("07-18 18:05:46.397 30589 30589 E CrashHandler: java.lang.NullPointerException: null route\n")
            handle.write("07-18 18:05:46.397 30589 30589 E CrashHandler:     at iad1tya.echo.music.MainActivity.echomusicApp$lambda$14$0(MainActivity.kt:627)\n")
        investigation = investigate_request(str(project), _runtime_crash_goal(logcat))
        assert investigation["adequate"] is True
        layer = AICollaborationLayer(NeverCallClient(), RuntimeCrashRouter())
        records = layer.prepare_evidence(str(project), investigation, _runtime_crash_goal(logcat))
        contract = layer._runtime_crash_contract(records)
        assert contract["exception_simple"] == "NullPointerException"
        assert contract["source_line"] == 627
        runtime_text = "\n".join(
            "\n".join(record.lines)
            for record in records
            if record.artifact_kind == "runtime_evidence"
        )
        assert "vendor.Noise" not in runtime_text


def _runtime_contract_package(layer: AICollaborationLayer, records: list[EvidenceRecord], goal: str, *, wrong: bool) -> dict:
    payload = layer._deterministic_stage_a_payload(goal, records)
    facts, _, errors = layer._validate_fact_payload(payload, records, goal)
    assert not errors
    layer._last_validated_facts = facts
    by_surface = {item["surface"]: item for item in facts}
    runtime = by_surface["runtime_fatal_exception"]
    stack = by_surface["runtime_stack_trace"]
    source = by_surface["runtime_source_frame"]
    transition = by_surface["live_destination_transition"]
    if wrong:
        root = "MainActivity triggers a captured IllegalArgumentException because Screens.Home is missing from NavGraph."
        strategy = "Guard NavController.navigate until Screens.Home exists in the NavGraph."
        task = "In MainActivity.kt guard NavController.navigate for Screens.Home before navigation."
    else:
        root = "MainActivity.kt line 627 dereferences a null navigationItems.firstOrNull result and invokes Screens.getRoute, producing the captured NullPointerException during Compose recomposition."
        strategy = "Replace the non-null assertion around navigationItems.firstOrNull at MainActivity.kt line 627 with a null-safe lookup/fallback before reading Screens.getRoute."
        task = "In MainActivity.kt at line 627, replace navigationItems.firstOrNull { it.route == currentRoute }!!.route with a null-safe branch that never calls Screens.getRoute on a null Screens value."
    return {
        "analysis": {
            "evidence_summary": "Captured runtime and exact source evidence prove the failure.",
            "evidence_references": [
                {"evidence_id": runtime["evidence_id"], "line_start": runtime["line_start"], "line_end": runtime["line_end"], "claim": "Captured fatal exception."},
                {"evidence_id": stack["evidence_id"], "line_start": stack["line_start"], "line_end": stack["line_end"], "claim": "Captured stack trace."},
                {"evidence_id": source["evidence_id"], "line_start": source["line_start"], "line_end": source["line_end"], "claim": "Exact current source line from the stack."},
                {"evidence_id": transition["evidence_id"], "line_start": transition["line_start"], "line_end": transition["line_end"], "claim": "Live transition context."},
            ],
            "root_cause": [root],
            "risks": ["The null-safe fallback must preserve valid top-level destination selection."],
            "tradeoffs": ["A one-expression guard avoids navigation architecture changes."],
            "implementation_strategy": [strategy],
            "assumptions": [],
            "unknowns": [],
            "confidence": "HIGH",
        },
        "plan": {
            "change_required": True,
            "verification_only": False,
            "decision_reason": "Captured exception, stack, and exact source line agree.",
            "summary": "Remove the proven null dereference at MainActivity.kt line 627.",
            "target_evidence_ids": [source["evidence_id"]],
            "implementation_tasks": [task],
            "verification_plan": ["Run gradlew.bat assembleArm64FossDebug.", "Verify live disable/re-enable and regression paths in one grouped phone block."],
            "rollback_plan": ["Restore MainActivity.kt from the pre-execution Git checkpoint."],
            "risks": ["Fallback destination selection could change the highlighted navigation item."],
            "expected_outcome": "Collector Mode disables live without crash and Online Home appears.",
            "estimated_impact": "LOW",
        },
    }


def test_runtime_semantic_gate_rejects_repeated_false_root_cause() -> None:
    with tempfile.TemporaryDirectory() as temp:
        project, logcat = _create_custom_handler_crash_evidence_fixture(Path(temp))
        goal = _runtime_crash_goal(logcat)
        investigation = investigate_request(str(project), goal)
        layer = AICollaborationLayer(NeverCallClient(), RuntimeCrashRouter())
        records = layer.prepare_evidence(str(project), investigation, goal)
        package = _runtime_contract_package(layer, records, goal, wrong=True)
        validation = layer.validate_decision_package(package, records, goal)
        assert any("conflicts with captured evidence" in error for error in validation)
        assert any("NullPointerException" in error for error in validation)


def test_runtime_semantic_gate_accepts_exact_root_cause() -> None:
    with tempfile.TemporaryDirectory() as temp:
        project, logcat = _create_custom_handler_crash_evidence_fixture(Path(temp))
        goal = _runtime_crash_goal(logcat)
        investigation = investigate_request(str(project), goal)
        layer = AICollaborationLayer(NeverCallClient(), RuntimeCrashRouter())
        records = layer.prepare_evidence(str(project), investigation, goal)
        package = _runtime_contract_package(layer, records, goal, wrong=False)
        assert not layer.validate_decision_package(package, records, goal)



class ExactRuntimeDecisionClient:
    def __init__(self):
        self.calls = 0
        self.last_structured_response_metadata = {"done_reason": "stop"}

    def structured_chat(self, messages, **kwargs):
        self.calls += 1
        prompt = messages[0]["content"]
        marker = "CITATION-VALIDATED IMPLEMENTATION AND RUNTIME FACTS\n"
        facts_text = prompt.split(marker, 1)[1].split("\n\nUNRESOLVED EVIDENCE QUESTIONS", 1)[0]
        facts = json.loads(facts_text)
        by_surface = {item["surface"]: item for item in facts}
        runtime = by_surface["runtime_fatal_exception"]
        stack = by_surface["runtime_stack_trace"]
        source = by_surface["runtime_source_frame"]
        transition = by_surface["live_destination_transition"]
        source_fact = str(source.get("fact", ""))
        identifier = "navigationItems.firstOrNull" if "navigationItems" in source_fact else "currentRoute"
        return json.dumps({
            "analysis": {
                "evidence_summary": "The captured NullPointerException, stack, and current source frame identify one null Screens access during Compose recomposition.",
                "evidence_references": [
                    {"evidence_id": runtime["evidence_id"], "line_start": runtime["line_start"], "line_end": runtime["line_end"], "claim": "Captured NullPointerException and failed Screens.getRoute call."},
                    {"evidence_id": stack["evidence_id"], "line_start": stack["line_start"], "line_end": stack["line_end"], "claim": "Captured stack resolves to MainActivity.kt line 627."},
                    {"evidence_id": source["evidence_id"], "line_start": source["line_start"], "line_end": source["line_end"], "claim": "Current source around line 627 contains the null-unsafe route selection expression."},
                    {"evidence_id": transition["evidence_id"], "line_start": transition["line_start"], "line_end": transition["line_end"], "claim": "MainActivity observes and performs the live Collector Mode transition."},
                ],
                "root_cause": [f"MainActivity line 627 evaluates {identifier} {{ it.route == currentRoute }} to null and then invokes Screens.getRoute through the non-null route expression, producing the captured NullPointerException during Compose recomposition after Collector Mode changes."],
                "risks": ["The null-safe fallback must preserve the selected top-level destination and navigation highlight."],
                "tradeoffs": ["A bounded expression-level guard avoids changing NavController or the navigation graph."],
                "implementation_strategy": [f"Replace the exact {identifier} {{ it.route == currentRoute }} non-null route expression at MainActivity.kt line 627 with a bounded null-safe branch before accessing Screens.getRoute, preserving all existing navigation branches."],
                "assumptions": [],
                "unknowns": [],
                "confidence": "HIGH",
            },
            "plan": {
                "change_required": True,
                "verification_only": False,
                "decision_reason": "Runtime exception, stack source frame, and current implementation evidence are consistent.",
                "summary": "Remove the proven null Screens dereference at MainActivity.kt line 627.",
                "target_evidence_ids": [source["evidence_id"]],
                "implementation_tasks": [f"In MainActivity.kt at line 627, replace {identifier} {{ it.route == currentRoute }}!!.route with an explicit nullable result check and a defined top-level fallback before any Screens.getRoute access."],
                "verification_plan": ["Run gradlew.bat assembleArm64FossDebug.", "Verify the APK and complete one grouped Collector Mode disable/re-enable, artwork, local playback, and Dolby runtime block with Logcat."],
                "rollback_plan": ["Restore MainActivity.kt from the pre-execution Git checkpoint."],
                "risks": ["A fallback choice could temporarily select the wrong navigation icon if it is broader than the current route."],
                "expected_outcome": "Disabling Collector Mode live reaches Online Home without a crash; re-enable and existing media paths remain functional.",
                "estimated_impact": "LOW",
            },
        })

    def unload_model(self, model):
        return True



def test_runtime_source_frame_window_survives_dense_realistic_source() -> None:
    candidates = [
        Path.cwd() / "workspace_logs" / "device" / "20260718-123147-048270-UTC-logcat.txt",
        Path("/mnt/data/20260718-123147-048270-UTC-logcat.txt"),
    ]
    logcat = next((item for item in candidates if item.is_file()), None)
    if logcat is None:
        raise AssertionError("The preserved real Phase 7 Logcat is required for dense-source acceptance.")
    with tempfile.TemporaryDirectory() as temp:
        project = _create_realistic_runtime_project(Path(temp))
        goal = _runtime_crash_goal(logcat)
        investigation = investigate_request(str(project), goal)
        assert investigation["adequate"] is True
        layer = AICollaborationLayer(NeverCallClient(), RuntimeCrashRouter())
        records = layer.prepare_evidence(str(project), investigation, goal)
        source_records = [
            record for record in records
            if Path(record.path).name.lower() == "mainactivity.kt"
        ]
        assert any(
            627 in record.runtime_source_frame_lines
            and record.contains_source_range(627, 627)
            for record in source_records
        )
        payload = layer._deterministic_stage_a_payload(goal, records)
        surfaces = {item["surface"] for item in payload["facts"]}
        assert "runtime_source_frame" in surfaces

def test_preserved_real_phase7_logcat_production_path() -> None:
    candidates = [
        Path.cwd() / "workspace_logs" / "device" / "20260718-123147-048270-UTC-logcat.txt",
        Path("/mnt/data/20260718-123147-048270-UTC-logcat.txt"),
    ]
    logcat = next((item for item in candidates if item.is_file()), None)
    if logcat is None:
        raise AssertionError("The preserved real Phase 7 Logcat is required for release acceptance.")

    with tempfile.TemporaryDirectory() as temp:
        # Unit acceptance must be hermetic. Live DAISY34 paths are validated
        # only by machine_preflight.py, never selected conditionally here.
        project = _create_realistic_runtime_project(Path(temp))
        goal = _runtime_crash_goal(logcat)
        investigation = investigate_request(str(project), goal)
        assert investigation["adequate"] is True
        status = next(item for item in investigation["external_evidence_statuses"] if Path(item["path"]).name == logcat.name)
        assert status["status"] == "selected_crash_block"
        assert status["file_size"] == 30011498
        assert status["original_line_start"] <= 29530
        layer = AICollaborationLayer(NeverCallClient(), RuntimeCrashRouter())
        records = layer.prepare_evidence(str(project), investigation, goal)
        contract = layer._runtime_crash_contract(records)
        assert contract["exception_simple"] == "NullPointerException"
        assert str(contract["failed_symbol"]).endswith("Screens.getRoute")
        assert contract["source_name"] == "MainActivity.kt"
        assert contract["source_line"] == 627
        payload = layer._deterministic_stage_a_payload(goal, records)
        surfaces = {item["surface"] for item in payload["facts"]}
        assert {"runtime_fatal_exception", "runtime_stack_trace", "runtime_source_frame"}.issubset(surfaces)



def test_preserved_real_phase7_reaches_valid_decide_package() -> None:
    candidates = [
        Path.cwd() / "workspace_logs" / "device" / "20260718-123147-048270-UTC-logcat.txt",
        Path("/mnt/data/20260718-123147-048270-UTC-logcat.txt"),
    ]
    logcat = next((item for item in candidates if item.is_file()), None)
    if logcat is None:
        raise AssertionError("The preserved real Phase 7 Logcat is required for DECIDE acceptance.")
    with tempfile.TemporaryDirectory() as temp:
        # Unit acceptance must be hermetic. Live DAISY34 paths are validated
        # only by machine_preflight.py, never selected conditionally here.
        project = _create_realistic_runtime_project(Path(temp))
        goal = _runtime_crash_goal(logcat)
        previous_cwd = Path.cwd()
        os.chdir(temp)
        try:
            investigation = investigate_request(str(project), goal)
            assert investigation["adequate"] is True
            client = ExactRuntimeDecisionClient()
            layer = AICollaborationLayer(client, RuntimeCrashRouter())
            records = layer.prepare_evidence(str(project), investigation, goal)
            package = layer.request_decision_package("", investigation, goal, records)
            assert client.calls == 0
            assert package["decision_guard"]["action"] == "DETERMINISTIC_RUNTIME_CRASH_COMPILER"
            assert package["plan"]["change_required"] is True
            assert package["plan"]["verification_only"] is False
            assert not layer.validate_decision_package(package, records, goal)
            root = " ".join(package["analysis"]["root_cause"])
            assert "NullPointerException" in root
            assert "Screens.getRoute" in root
            assert "627" in root
        finally:
            os.chdir(previous_cwd)




def test_runtime_crash_global_surface_reconciliation_across_batches() -> None:
    candidates = [
        Path.cwd() / "workspace_logs" / "device" / "20260718-123147-048270-UTC-logcat.txt",
        Path("/mnt/data/20260718-123147-048270-UTC-logcat.txt"),
    ]
    logcat = next((item for item in candidates if item.is_file()), None)
    if logcat is None:
        raise AssertionError("The preserved real Phase 7 Logcat is required for reconciliation acceptance.")

    class BatchOmittingLayer(AICollaborationLayer):
        @classmethod
        def _deterministic_stage_a_payload(
            cls,
            goal,
            records,
            existing_facts=None,
            existing_unknowns=None,
        ):
            payload = super()._deterministic_stage_a_payload(
                goal,
                records,
                existing_facts=existing_facts,
                existing_unknowns=existing_unknowns,
            )
            # Simulate the exact production failure: every independently valid
            # Stage-A batch omits Online Home, while the complete evidence set
            # can still prove it from an exact source anchor.
            if len(records) < 6:
                payload["facts"] = [
                    fact
                    for fact in payload["facts"]
                    if fact.get("surface") != "online_home_reachability"
                ]
            return payload

    with tempfile.TemporaryDirectory() as temp:
        project = _create_realistic_runtime_project(Path(temp))
        goal = _runtime_crash_goal(logcat)
        previous_cwd = Path.cwd()
        os.chdir(temp)
        try:
            investigation = investigate_request(str(project), goal)
            assert investigation["adequate"] is True
            client = ExactRuntimeDecisionClient()
            layer = BatchOmittingLayer(client, RuntimeCrashRouter())
            records = layer.prepare_evidence(str(project), investigation, goal)
            assert len(records) >= 6
            package = layer.request_decision_package("", investigation, goal, records)
            assert client.calls == 0
            assert package["decision_guard"]["action"] == "DETERMINISTIC_RUNTIME_CRASH_COMPILER"
            assert package["plan"]["change_required"] is True
            assert package["plan"]["verification_only"] is False
        finally:
            os.chdir(previous_cwd)



def _create_windows_nested_phase7_project(root: Path) -> Path:
    outer = root / "Echo-Music-main"
    project = outer / "Echo-Music-main"
    source_root = project / "app" / "src" / "main" / "kotlin" / "com" / "music" / "echo"
    source_root.mkdir(parents=True, exist_ok=True)

    main_lines = [f"// MainActivity filler {number}" for number in range(1, 1419)]
    main_lines[549] = "val (collectorMode) = rememberPreference(CollectorModeKey, defaultValue = false)"
    main_lines[550] = "val previousCollectorMode = remember { mutableStateOf(collectorMode) }"
    main_lines[551] = "val navigationItems = remember(listenTogetherInTopBar, collectorMode) {"
    main_lines[552] = "    if (collectorMode) listOf(Screens.Library, Screens.Search) else Screens.MainScreens"
    main_lines[553] = "}"
    main_lines[560] = "val defaultOpenTab = if (collectorMode) NavigationTab.LIBRARY else NavigationTab.HOME"
    transition = [
        "LaunchedEffect(collectorMode, currentRoute) {",
        "    if (collectorMode && (currentRoute == Screens.Home.route || currentRoute == Screens.ListenTogether.route)) {",
        "        navController.navigate(Screens.Library.route) {",
        "            popUpTo(Screens.Home.route) { inclusive = true }",
        "        }",
        "    } else if (previousCollectorMode.value && !collectorMode) {",
        "        navController.navigate(Screens.Home.route) {",
        "            popUpTo(navController.graph.startDestinationId)",
        "            launchSingleTop = true",
        "        }",
        "    }",
        "    previousCollectorMode.value = collectorMode",
        "}",
    ]
    main_lines[608:608 + len(transition)] = transition
    main_lines[626] = "navigationItems.firstOrNull { it.route == currentRoute }!!.route"
    main_lines[790] = "NavHost(navController = navController, startDestination = Screens.Home.route) {"
    main_lines[791] = "    composable(Screens.Home.route) { HomeScreen(navController) }"
    main_lines[792] = "}"
    (source_root / "MainActivity.kt").write_text("\n".join(main_lines) + "\n", encoding="utf-8")

    constants = source_root / "constants"
    constants.mkdir(parents=True, exist_ok=True)
    preference_lines = [f"// Preference filler {number}" for number in range(1, 781)]
    preference_lines[153] = 'val CollectorModeKey = booleanPreferencesKey("collectorMode")'
    (constants / "PreferenceKeys.kt").write_text("\n".join(preference_lines) + "\n", encoding="utf-8")

    settings = source_root / "ui" / "screens" / "settings"
    settings.mkdir(parents=True, exist_ok=True)
    settings_lines = [f"// Settings filler {number}" for number in range(1, 1260)]
    settings_lines[100] = "fun ContentSettings(collectorMode: Boolean, onCollectorModeChange: (Boolean) -> Unit) {"
    settings_lines[667] = "onClick = { onCollectorModeChange(!collectorMode) }"
    settings_lines[1200] = "val homeTarget = Screens.Home.route"
    settings_lines[1258] = "}"
    (settings / "ContentSettings.kt").write_text("\n".join(settings_lines) + "\n", encoding="utf-8")
    (settings / "AppearanceSettings.kt").write_text(
        "fun AppearanceSettings() { val default = NavigationTab.HOME }\n",
        encoding="utf-8",
    )

    screens = source_root / "ui" / "screens"
    library = screens / "library"
    library.mkdir(parents=True, exist_ok=True)
    (library / "LibraryScreen.kt").write_text(
        "fun LibraryScreen() { val collectorMode = rememberPreference(CollectorModeKey, false) }\n",
        encoding="utf-8",
    )
    (screens / "HomeScreen.kt").write_text(
        "fun HomeScreen(navController: Any) { val onlineHome = true }\n",
        encoding="utf-8",
    )
    (screens / "NavigationBuilder.kt").write_text(
        "fun navigationBuilder() { composable(Screens.Home.route) { HomeScreen(navController) } }\n",
        encoding="utf-8",
    )
    playlist = screens / "playlist"
    playlist.mkdir(parents=True, exist_ok=True)
    (playlist / "OnlinePlaylistScreen.kt").write_text(
        "fun OnlinePlaylistScreen() { val route = Screens.Home.route }\n",
        encoding="utf-8",
    )
    player = source_root / "ui" / "player"
    player.mkdir(parents=True, exist_ok=True)
    (player / "Player.kt").write_text(
        "fun Player() { val navigationRuntimeMode = true }\n",
        encoding="utf-8",
    )
    updater = source_root / "echomusic" / "updater"
    updater.mkdir(parents=True, exist_ok=True)
    (updater / "echomusicupdater.kt").write_text(
        "fun updater() { val runtimeNavigationMode = true }\n",
        encoding="utf-8",
    )
    (project / "CHANGELOG.md").write_text(
        "Collector Mode live disable crash; Online Home investigation.\n",
        encoding="utf-8",
    )
    return outer


def test_runtime_crash_full_source_recovery_handles_windows_nested_real_shape() -> None:
    candidates = [
        Path.cwd() / "workspace_logs" / "device" / "20260718-123147-048270-UTC-logcat.txt",
        Path("/mnt/data/20260718-123147-048270-UTC-logcat.txt"),
    ]
    logcat = next((item for item in candidates if item.is_file()), None)
    if logcat is None:
        raise AssertionError("The preserved real Phase 7 Logcat is required for full-source recovery acceptance.")

    class AlwaysOmitOnlineHomeLayer(AICollaborationLayer):
        @classmethod
        def _deterministic_stage_a_payload(
            cls,
            goal,
            records,
            existing_facts=None,
            existing_unknowns=None,
        ):
            payload = super()._deterministic_stage_a_payload(
                goal,
                records,
                existing_facts=existing_facts,
                existing_unknowns=existing_unknowns,
            )
            payload["facts"] = [
                fact
                for fact in payload["facts"]
                if fact.get("surface") != "online_home_reachability"
            ]
            return payload

    with tempfile.TemporaryDirectory() as temp:
        outer = _create_windows_nested_phase7_project(Path(temp))
        goal = f"""PHASE 7 RUNTIME CRASH INVESTIGATION — COLLECTOR MODE LIVE DISABLE
PROJECT
Echo Music repository: {outer / 'Echo-Music-main'}
Use the already captured Workspace evidence:
{logcat}
Collector Mode was enabled. Disabling Collector Mode live crashed Echo Music. Reopening showed anonymous Online Home. Re-enabling restored local-first Library behavior.
Determine the exact runtime exception and smallest safe correction. Complete UNDERSTAND and DECIDE only. Do not modify source. Do not build. Do not request the phone."""
        previous_cwd = Path.cwd()
        os.chdir(temp)
        try:
            investigation = investigate_request(str(outer), goal)
            assert investigation["adequate"] is True
            client = ExactRuntimeDecisionClient()
            layer = AlwaysOmitOnlineHomeLayer(client, RuntimeCrashRouter())
            records = layer.prepare_evidence(str(outer), investigation, goal)
            assert len(records) >= 8
            package = layer.request_decision_package("", investigation, goal, records)
            assert client.calls == 0
            assert package["decision_guard"]["action"] == "DETERMINISTIC_RUNTIME_CRASH_COMPILER"
            assert not layer.validate_decision_package(package, records, goal)
            assert any(
                fact.get("surface") == "online_home_reachability"
                for fact in layer._last_validated_facts
            )
        finally:
            os.chdir(previous_cwd)


def test_runtime_crash_stage_b_compiles_without_model() -> None:
    with tempfile.TemporaryDirectory() as temp:
        project, logcat = _create_custom_handler_crash_evidence_fixture(Path(temp))
        goal = _runtime_crash_goal(logcat)
        investigation = investigate_request(str(project), goal)
        assert investigation["adequate"] is True
        layer = AICollaborationLayer(NeverCallClient(), RuntimeCrashRouter())
        records = layer.prepare_evidence(str(project), investigation, goal)
        package = layer.request_decision_package("", investigation, goal, records)
        assert package["decision_guard"]["action"] == "DETERMINISTIC_RUNTIME_CRASH_COMPILER"
        assert package["plan"]["change_required"] is True
        assert package["plan"]["verification_only"] is False
        assert not layer.validate_decision_package(package, records, goal)
        root = " ".join(package["analysis"]["root_cause"])
        assert "NullPointerException" in root
        assert "Screens.getRoute" in root
        assert "MainActivity.kt:627" in root


def test_runtime_crash_implementation_and_review_use_no_model() -> None:
    with tempfile.TemporaryDirectory() as temp:
        project = Path(temp)
        target = Path("app/src/main/kotlin/com/music/echo/MainActivity.kt")
        source = project / target
        source.parent.mkdir(parents=True)
        source.write_text(
            "fun currentRoute() = "
            "navigationItems.firstOrNull { it.route == currentRoute }!!.route\n",
            encoding="utf-8",
        )
        goal = (
            "PHASE 7 RUNTIME CRASH INVESTIGATION — COLLECTOR MODE LIVE DISABLE. "
            "The captured crash is a NullPointerException in MainActivity.kt:627."
        )
        task = SimpleNamespace(
            task_id="T001",
            targets=[str(target)],
            description=(
                "In MainActivity.kt at line 627, replace "
                "navigationItems.firstOrNull { it.route == currentRoute }!!.route "
                "with the approved null-safe route fallback."
            ),
            payload={},
        )
        engine = ImplementationEngine(NeverCallClient(), FakeRouter())
        patch = engine.generate_patch(str(project), goal, task)
        assert patch.model == "deterministic-runtime-crash-implementation"
        assert patch.attempts == 0
        assert len(patch.changes) == 1
        change = patch.changes[0]
        assert "!!.route" in change["old_text"]
        assert "?.route" in change["new_text"]
        review = CodeReviewEngine(NeverCallClient(), FakeRouter()).review(
            goal=goal,
            task_description=task.description,
            applied_changes=patch.changes,
        )
        assert review.approved is True
        assert review.model == "deterministic-runtime-crash-code-review"
        assert review.attempts == 0


def test_runtime_crash_exact_production_task_description_uses_no_model() -> None:
    with tempfile.TemporaryDirectory() as temp:
        project = Path(temp)
        target = Path("app/src/main/kotlin/com/music/echo/MainActivity.kt")
        source = project / target
        source.parent.mkdir(parents=True)
        source.write_text(
            "val navigationItemRoutes = remember(navigationItems) {\n"
            "    navigationItems.map { it.route }.toSet()\n"
            "}\n",
            encoding="utf-8",
        )
        goal = (
            "PHASE 7 RUNTIME CRASH INVESTIGATION — COLLECTOR MODE LIVE DISABLE. "
            "The captured crash is a NullPointerException in MainActivity.kt:627."
        )
        task = SimpleNamespace(
            task_id="T003",
            targets=[str(target)],
            description=(
                "In MainActivity.kt, replace exactly "
                "navigationItems.map { it.route }.toSet() with "
                "navigationItems.mapNotNull { it?.route }.toSet(). "
                "Do not modify any other expression, file, route, or behavior."
            ),
            payload={},
        )
        client = NeverCallClient()
        engine = ImplementationEngine(client, FakeRouter())
        patch = engine.generate_patch(str(project), goal, task)
        assert patch.model == "deterministic-runtime-crash-implementation"
        assert patch.attempts == 0
        assert len(patch.changes) == 1
        assert patch.changes[0]["old_text"] == "navigationItems.map { it.route }.toSet()"
        assert patch.changes[0]["new_text"] == "navigationItems.mapNotNull { it?.route }.toSet()"


def test_runtime_crash_fix_goal_exact_production_prompt_uses_no_model() -> None:
    with tempfile.TemporaryDirectory() as temp:
        project = Path(temp)
        target = Path("app/src/main/kotlin/com/music/echo/MainActivity.kt")
        source = project / target
        source.parent.mkdir(parents=True)
        source.write_text(
            "val navigationItemRoutes = remember(navigationItems) {\n"
            "    navigationItems.map { it.route }.toSet()\n"
            "}\n",
            encoding="utf-8",
        )
        goal = """PHASE 7 RUNTIME CRASH FIX — COLLECTOR MODE LIVE DISABLE

Use the current Echo Music source and the preserved runtime evidence.

Known proven crash:
- java.lang.NullPointerException
- Screens.getRoute() called on a null object
- MainActivity.kt:627

Apply the already proven smallest safe correction, build the app, verify the APK, and stop before phone verification."""
        task = SimpleNamespace(
            task_id="T003",
            targets=[str(target)],
            description=(
                "In MainActivity.kt, replace exactly "
                "navigationItems.map { it.route }.toSet() with "
                "navigationItems.mapNotNull { it?.route }.toSet(). "
                "Do not modify any other expression, file, route, or behavior."
            ),
            payload={},
        )
        client = NeverCallClient()
        engine = ImplementationEngine(client, FakeRouter())
        patch = engine.generate_patch(str(project), goal, task)
        assert patch.model == "deterministic-runtime-crash-implementation"
        assert patch.attempts == 0
        assert len(patch.changes) == 1
        review = CodeReviewEngine(client, FakeRouter()).review(
            goal=goal,
            task_description=task.description,
            applied_changes=patch.changes,
        )
        assert review.approved is True
        assert review.model == "deterministic-runtime-crash-code-review"


def test_exact_runtime_crash_plan_runs_build_before_verify() -> None:
    with tempfile.TemporaryDirectory() as directory:
        outer = Path(directory) / "outer"
        repo = outer / "Echo-Music-main"
        source = repo / "app/src/main/kotlin/com/music/echo/MainActivity.kt"
        source.parent.mkdir(parents=True, exist_ok=True)
        fixture = (
            Path(__file__).resolve().parent
            / "release_validation"
            / "DAISY34-MainActivity.kt"
        )
        source.write_bytes(fixture.read_bytes())
        (repo / "settings.gradle.kts").write_text(
            'rootProject.name = "runtime-crash-build-order"\n',
            encoding="utf-8",
        )
        (repo / ".gitignore").write_text("**/build/\n", encoding="utf-8")
        fake = repo / "fake_gradle.py"
        fake.write_text(
            "from pathlib import Path\n"
            "import sys, zipfile\n"
            "assert sys.argv[1:] == ['assembleArm64FossDebug']\n"
            "apk = Path('app/build/outputs/apk/arm64Foss/debug/app-arm64-foss-debug.apk')\n"
            "apk.parent.mkdir(parents=True, exist_ok=True)\n"
            "with zipfile.ZipFile(apk, 'w', zipfile.ZIP_DEFLATED) as z:\n"
            "    z.writestr('AndroidManifest.xml', b'manifest')\n"
            "    z.writestr('classes.dex', b'dex')\n"
            "print('BUILD SUCCESSFUL')\n",
            encoding="utf-8",
        )
        wrapper = repo / "gradlew"
        wrapper.write_text(
            f'#!/bin/sh\n"{sys.executable}" "$(dirname "$0")/fake_gradle.py" "$@"\n',
            encoding="utf-8",
        )
        wrapper.chmod(0o755)
        (repo / "gradlew.bat").write_text(
            "@echo off\r\n"
            f'"{sys.executable}" "%~dp0fake_gradle.py" %*\r\n'
            "exit /b %errorlevel%\r\n",
            encoding="utf-8",
        )
        run(["git", "init"], repo)
        run(["git", "config", "user.name", "Runtime Crash Test"], repo)
        run(["git", "config", "user.email", "runtime@example.invalid"], repo)
        run(["git", "add", "-A"], repo)
        run(["git", "commit", "-m", "baseline"], repo)

        target = source.relative_to(outer).as_posix()
        plan = TestPlan(
            goal=(
                "PHASE 7 RUNTIME CRASH INVESTIGATION — COLLECTOR MODE LIVE DISABLE\n"
                "Complete UNDERSTAND and DECIDE only.\n"
                "Do not modify files. Do not build. Stop at the approval gate."
            ),
            target_files=[target],
            implementation_tasks=[
                "In MainActivity.kt, replace exactly "
                "navigationItems.map { it.route }.toSet() with "
                "navigationItems.mapNotNull { it?.route }.toSet(). "
                "Do not modify any other expression, file, route, or behavior."
            ],
            verification_plan=[
                "Desktop: review the one-expression MainActivity diff, run "
                "gradlew.bat assembleArm64FossDebug, verify the expected APK, "
                "SHA-256, archive integrity, manifest/dex, and repository scope.",
                "Grouped device block: verify Collector Mode live disable and "
                "re-enable behavior on the phone with Logcat.",
            ],
        )
        engine = ExecutionEngine(
            implementation_engine=ImplementationEngine(
                NeverCallClient(), FakeRouter()
            ),
            code_review_engine=CodeReviewEngine(
                NeverCallClient(), FakeRouter()
            ),
            verification_engine=VerificationEngine(),
        )
        queue = engine.create_queue(plan)
        types = [task.task_type for task in queue.tasks]
        assert types.index(ExecutionTaskType.BUILD) < types.index(
            ExecutionTaskType.VERIFY
        )
        status = engine.run_desktop_tasks(str(outer), queue)
        assert status == "WAITING_FOR_DEVICE_VERIFICATION", engine.generate_report(queue)
        text = source.read_text(encoding="utf-8")
        assert "navigationItems.mapNotNull { it?.route }.toSet()" in text
        assert "navigationItems.map { it.route }.toSet()" not in text
        build = next(
            task for task in queue.tasks
            if task.task_type == ExecutionTaskType.BUILD
        )
        verify = next(
            task for task in queue.tasks
            if task.task_type == ExecutionTaskType.VERIFY
        )
        assert build.status == ExecutionTaskStatus.COMPLETED
        assert verify.status == ExecutionTaskStatus.COMPLETED
        assert build.payload["gradle_tasks"] == ["assembleArm64FossDebug"]
        artifacts = build.payload["build_result"]["artifacts"]
        apk = next(item for item in artifacts if item["path"].lower().endswith(".apk"))
        assert apk["verified"] is True
        assert queue.rollback_performed is False


def test_grouped_runtime_queue_excludes_desktop_and_closure_steps() -> None:
    plan = SimpleNamespace(
        goal=(
            "Fix the Collector Mode runtime crash, run gradlew.bat "
            "assembleArm64FossDebug, then complete grouped phone verification."
        ),
        target_files=["app/src/main/kotlin/com/music/echo/MainActivity.kt"],
        implementation_tasks=["Replace the unsafe null route expression."],
        verification_plan=[
            "Desktop: verify the bounded MainActivity navigation change, expected APK, SHA-256, archive integrity, manifest/dex, and repository diff scope.",
            "Grouped device block: prove Collector Mode enabled remains local-first; disable it live and reach anonymous Online Home without a crash; enable it again and restore local-first behavior.",
            "Grouped device block: verify embedded local artwork, ordinary local playback, and Dolby EAC3-JOC remain functional.",
            "Record pass/fail evidence, update learning/project documentation, and commit the verified state with rollback information.",
            "Run the explicitly requested desktop build.",
            "Verify all requested source, build, APK, archive, and repository-scope evidence.",
        ],
        verification_only=False,
    )
    queue = ExecutionEngine().create_queue(plan)
    device = next(task for task in queue.tasks if task.task_type == ExecutionTaskType.DEVICE_VERIFY)
    desktop = next(task for task in queue.tasks if task.task_type == ExecutionTaskType.VERIFY)
    assert len(device.payload["requirements"]) == 2, device.payload["requirements"]
    assert all("Grouped device block" in item for item in device.payload["requirements"])
    assert len(desktop.payload["requirements"]) == 4, desktop.payload["requirements"]
    forbidden = " ".join(device.payload["requirements"]).lower()
    for marker in ("desktop", "documentation", "commit", "sha-256", "repository-scope"):
        assert marker not in forbidden


def test_grouped_device_block_fails_fast_on_captured_crash() -> None:
    class CrashProcess:
        def __init__(self, stdout):
            self.running = True
            stdout.write(
                "07-18 18:05:46.387 30589 30589 E ComposeInternal: Error was captured in composition.\n"
                "07-18 18:05:46.388 30589 30589 E ComposeInternal: java.lang.NullPointerException: Screens.getRoute null object reference\n"
                "07-18 18:05:46.388 30589 30589 E ComposeInternal: at iad1tya.echo.music.MainActivity.echomusicApp(MainActivity.kt:627)\n"
                "07-18 18:05:46.397 30589 30589 E CrashHandler: App crashed\n"
                "07-18 18:05:46.397 30589 30589 E CrashHandler: java.lang.NullPointerException: Screens.getRoute null object reference\n"
                "07-18 18:05:46.397 30589 30589 E CrashHandler: at iad1tya.echo.music.MainActivity.echomusicApp(MainActivity.kt:627)\n"
            )
            stdout.flush()
        def poll(self):
            return None if self.running else 0
        def terminate(self):
            self.running = False
        def wait(self, timeout=None):
            return 0
        def kill(self):
            self.running = False

    def runner(command, **kwargs):
        text = ""
        if command[-1:] == ["devices"]:
            text = "List of devices attached\nSERIAL123\tdevice\n"
        elif command[-5:] == ["settings", "get", "global", "stay_on_while_plugged_in"]:
            text = "0\n"
        elif command[-5:] == ["settings", "get", "system", "screen_off_timeout"]:
            text = "60000\n"
        elif "install" in command:
            text = "Success\n"
        elif "monkey" in command:
            text = "Events injected: 1\n"
        return subprocess.CompletedProcess(command, 0, text, "")

    previous = Path.cwd()
    with tempfile.TemporaryDirectory() as directory:
        os.chdir(directory)
        try:
            apk = Path("app.apk")
            with zipfile.ZipFile(apk, "w") as archive:
                archive.writestr("AndroidManifest.xml", b"manifest")
                archive.writestr("classes.dex", b"dex")
            build = ExecutionTask(
                task_id="T001",
                task_type=ExecutionTaskType.BUILD,
                description="build",
                status=ExecutionTaskStatus.COMPLETED,
                payload={"build_result": {"artifacts": [{
                    "path": str(apk.resolve()),
                    "relative_path": "app.apk",
                    "size_bytes": apk.stat().st_size,
                    "created_or_updated": True,
                    "expected": True,
                    "verified": True,
                    "sha256": DeviceEngine._digest_file(apk),
                }]}},
            )
            verify = ExecutionTask(
                task_id="T002",
                task_type=ExecutionTaskType.VERIFY,
                description="desktop verify",
                status=ExecutionTaskStatus.COMPLETED,
                payload={"verification_result": {"success": True}},
            )
            phone = ExecutionTask(
                task_id="T003",
                task_type=ExecutionTaskType.DEVICE_VERIFY,
                description="grouped runtime",
                requires_phone=True,
                payload={"requirements": [
                    "Disable Collector Mode live and reach Online Home.",
                    "Verify artwork and playback regressions.",
                ]},
            )
            queue = ExecutionQueue(goal="Collector Mode runtime crash", tasks=[build, verify, phone])
            answers = iter(["PASS", "Observed transition."])
            engine = DeviceEngine(
                runner=runner,
                popen_factory=lambda *a, **k: CrashProcess(k["stdout"]),
                input_fn=lambda prompt: next(answers),
                print_fn=lambda *values: None,
            )
            engine.find_adb = lambda: "adb"
            engine.package_name = lambda apk_path, configured="": "iad1tya.echo.music.debug"
            result = engine.run_grouped_block(queue, interactive=True)
            assert result.success is False
            assert len(result.checks) == 1
            assert result.checks[0]["status"] == "FAIL"
            assert "automatically detected NullPointerException" in result.checks[0]["note"]
            assert phone.status == ExecutionTaskStatus.FAILED
        finally:
            os.chdir(previous)




def test_runtime_crash_compiler_ignores_overlapping_required_record_count() -> None:
    with tempfile.TemporaryDirectory() as temp:
        project, logcat = _create_custom_handler_crash_evidence_fixture(Path(temp))
        goal = _runtime_crash_goal(logcat)
        investigation = investigate_request(str(project), goal)
        assert investigation["adequate"] is True
        layer = AICollaborationLayer(NeverCallClient(), RuntimeCrashRouter())
        records = layer.prepare_evidence(str(project), investigation, goal)
        extra_source = project / "app" / "src" / "main" / "kotlin" / "com" / "music" / "echo" / "ui" / "screens" / "RedundantHomeEvidence.kt"
        extra_source.parent.mkdir(parents=True, exist_ok=True)
        extra_source.write_text("fun redundantHomeEvidence() = Screens.Home.route\n", encoding="utf-8")
        extra = EvidenceRecord(
            evidence_id="E99",
            name=extra_source.name,
            path=str(extra_source),
            lines=extra_source.read_text(encoding="utf-8").splitlines(),
            total_lines=1,
            required_for_decision=True,
            coverage_tags=["online_home_reachability"],
            artifact_kind="source",
        )
        records.append(extra)
        facts = layer._deterministic_stage_a_payload(goal, records)["facts"]
        package = layer._compile_runtime_crash_decision(goal, records, facts)
        assert package is not None
        assert package["decision_guard"]["action"] == "DETERMINISTIC_RUNTIME_CRASH_COMPILER"


def test_phase7_supporting_only_batch_may_be_empty_without_model() -> None:
    goal = (
        "PHASE 7 RUNTIME CRASH INVESTIGATION — Collector Mode live disable "
        "must reach Online Home; parse the captured Logcat fatal exception."
    )
    supporting = EvidenceRecord(
        evidence_id="E99",
        name="LocalPlaylistScreen.kt",
        path="app/src/main/kotlin/com/music/echo/ui/screens/playlist/LocalPlaylistScreen.kt",
        lines=["fun localPlaylistScreen() = true"],
        total_lines=1,
        required_for_decision=False,
        coverage_tags=["navigation_graph"],
        artifact_kind="source",
    )
    layer = AICollaborationLayer(NeverCallClient(), RuntimeCrashRouter())
    facts, unknowns, errors = layer._validate_fact_payload(
        {"facts": [], "unknowns": []},
        [supporting],
        goal,
    )
    assert facts == []
    assert unknowns == []
    assert errors == []

    supporting.required_for_decision = True
    _, _, required_errors = layer._validate_fact_payload(
        {"facts": [], "unknowns": []},
        [supporting],
        goal,
    )
    assert any("REQUIRED evidence" in error for error in required_errors)
    assert any("no citation-valid facts" in error for error in required_errors)


def test_phase7_supporting_tail_batch_is_skipped_and_resumes_without_model() -> None:
    with tempfile.TemporaryDirectory() as temp:
        project, logcat = _create_custom_handler_crash_evidence_fixture(Path(temp))
        goal = _runtime_crash_goal(logcat)
        investigation = investigate_request(str(project), goal)
        assert investigation["adequate"] is True

        class SupportingTailLayer(AICollaborationLayer):
            def _pack_stage_a_batches(self, current_goal, current_records):
                support = next(
                    record for record in current_records
                    if record.evidence_id == "E99"
                )
                core = [record for record in current_records if record is not support]
                return super()._pack_stage_a_batches(current_goal, core) + [[support]]

        client = ExactRuntimeDecisionClient()
        layer = SupportingTailLayer(client, RuntimeCrashRouter())
        records = layer.prepare_evidence(str(project), investigation, goal)
        support_path = project / "app" / "src" / "main" / "kotlin" / "com" / "music" / "echo" / "ui" / "screens" / "playlist" / "LocalPlaylistScreen.kt"
        support_path.parent.mkdir(parents=True, exist_ok=True)
        support_path.write_text("fun localPlaylistScreen() = true\n", encoding="utf-8")
        records.append(
            EvidenceRecord(
                evidence_id="E99",
                name=support_path.name,
                path=str(support_path),
                lines=["fun localPlaylistScreen() = true"],
                total_lines=1,
                required_for_decision=False,
                coverage_tags=["navigation_graph"],
                artifact_kind="source",
                relevance_score=1,
            )
        )

        previous = Path.cwd()
        os.chdir(temp)
        try:
            package = layer.request_decision_package(
                "", investigation, goal, records
            )
            assert client.calls == 0
            assert package["decision_guard"]["action"] == "DETERMINISTIC_RUNTIME_CRASH_COMPILER"
            checkpoint = layer._load_decision_checkpoint(goal, records)
            empty_batches = [
                saved for saved in checkpoint.get("completed_batches", {}).values()
                if saved.get("record_ids") == ["E99"]
            ]
            assert len(empty_batches) == 1
            assert empty_batches[0].get("facts") == []

            resumed = layer.request_decision_package(
                "", investigation, goal, records
            )
            assert client.calls == 0
            assert resumed["decision_guard"]["action"] == "DETERMINISTIC_RUNTIME_CRASH_COMPILER"
        finally:
            os.chdir(previous)


def test_runtime_crash_multiline_expression_compiles_and_patches() -> None:
    with tempfile.TemporaryDirectory() as temp:
        project, logcat = _create_custom_handler_crash_evidence_fixture(Path(temp))
        source = next(project.rglob("MainActivity.kt"))
        lines = source.read_text(encoding="utf-8").splitlines()
        lines[626:627] = [
            "navigationItems",
            "    .firstOrNull { it.route == currentRoute }",
            "    !!.route",
        ]
        source.write_bytes(("\r\n".join(lines) + "\r\n").encode("utf-8"))
        goal = _runtime_crash_goal(logcat)
        investigation = investigate_request(str(project), goal)
        assert investigation["adequate"] is True
        layer = AICollaborationLayer(NeverCallClient(), RuntimeCrashRouter())
        records = layer.prepare_evidence(str(project), investigation, goal)
        package = layer.request_decision_package("", investigation, goal, records)
        assert package["decision_guard"]["action"] == "DETERMINISTIC_RUNTIME_CRASH_COMPILER"
        target_record = next(
            record for record in records
            if Path(record.path).name.lower() == "mainactivity.kt"
        )
        task = SimpleNamespace(
            task_id="T001",
            targets=[target_record.path],
            description="In MainActivity.kt:627 replace the null-unsafe navigationItems.firstOrNull route lookup with the approved null-safe fallback.",
            payload={},
        )
        engine = ImplementationEngine(NeverCallClient(), FakeRouter())
        patch = engine.generate_patch(str(project), goal, task)
        assert patch.model == "deterministic-runtime-crash-implementation"
        assert len(patch.changes) == 1
        assert "\n" in patch.changes[0]["old_text"] or "\r" in patch.changes[0]["old_text"]
        review_changes = [dict(patch.changes[0])]
        review_changes[0]["relative_path"] = (
            "app/src/main/kotlin/com/music/echo/MainActivity.kt"
        )
        review = CodeReviewEngine(NeverCallClient(), FakeRouter()).review(
            goal=goal,
            task_description=task.description,
            applied_changes=review_changes,
        )
        assert review.approved is True

def test_console_output_is_utf8_safe_under_cp1252_environment() -> None:
    script = (
        "from support.console import configure_console_output; "
        "configure_console_output(); "
        "print('\u2705 \u26a0 \u2192 \u2014')"
    )
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "cp1252"
    env["PYTHONUTF8"] = "0"
    result = subprocess.run(
        [sys.executable, "-c", script],
        cwd=Path(__file__).resolve().parent,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    assert result.returncode == 0, result.stderr.decode("utf-8", errors="replace")
    assert "UnicodeEncodeError" not in result.stderr.decode("utf-8", errors="replace")
    expected = "✅ ⚠ → —\n".encode("utf-8")
    normalized_stdout = result.stdout.replace(b"\r\n", b"\n")
    assert normalized_stdout == expected, repr(result.stdout)
    simulated_windows_stdout = expected.replace(b"\n", b"\r\n")
    assert simulated_windows_stdout.replace(b"\r\n", b"\n") == expected



def test_daisy34_machine_profile_contract() -> None:
    profile = json.loads(
        (Path(__file__).resolve().parent / "machine_profile.json").read_text(
            encoding="utf-8"
        )
    )
    assert profile["release"] == "v4.0.0-STRICT-DAISY34"
    assert profile["computer_name"] == "DAISY34"
    assert profile["username"] == "91939"
    assert profile["python_version"] == "3.12.10"
    assert profile["cmd_code_page_before_installer"] == 437
    assert profile["python_default_stdout_encoding"] == "cp1252"
    assert profile["first_runtime_logcat_size"] == 30011498
    assert profile["first_runtime_logcat_sha256"] == "F82725C263DA4B919752CEB6460741C02304F1AE2447586A2069D16508D898B1"
    assert profile["runtime_logcat_size"] == 17341104
    assert profile["runtime_logcat_sha256"] == "5FDF779F1BE1B66EA4E6B91ECBD827893E511B4281D45C23E7A88261463E5E73"
    assert profile["main_activity_sha256"] == "CAF88F43A9F3F3AF407C8239094D803D21CE2853B7AFD13CDA92E169B21C8542"
    assert profile["screens_sha256"] == "4938377A5EBA7925BD88D6D5441E5DDA7BF6950735503545CD9EF4E3BCEFC3F5"
    assert profile["floating_navigation_toolbar_sha256"] == "3531999FBC6987EE7ED1813208F2746104E9DC37647FBF72306860AFC7747B98"
    assert profile["runtime_device_report_sha256"] == "E22CEE42F7D79724AEC7C93AE49F63B0E58A8AC7F8D8847777D9AD3C6738E9E6"


def test_machine_preflight_simulation_uses_preserved_real_logcat() -> None:
    candidates = [
        Path.cwd() / "workspace_logs" / "device" / "20260718-191731-925321-UTC-logcat.txt",
        Path("/mnt/data/phase7_second/20260718-191731-925321-UTC-logcat.txt"),
        Path("/mnt/data/20260718-191731-925321-UTC-logcat.txt"),
    ]
    logcat = next((item for item in candidates if item.is_file()), None)
    if logcat is None:
        raise AssertionError("The preserved second-crash Logcat is required for machine-preflight acceptance.")
    first_candidates = [
        Path.cwd() / "workspace_logs" / "device" / "20260718-123147-048270-UTC-logcat.txt",
        Path("/mnt/data/20260718-123147-048270-UTC-logcat.txt"),
    ]
    first_logcat = next((item for item in first_candidates if item.is_file()), None)
    if first_logcat is None:
        raise AssertionError("The preserved first-crash Logcat is required for machine-preflight acceptance.")
    report_candidates = [
        Path.cwd() / "workspace_logs" / "device" / "20260718-191731-925321-UTC-device-report.json",
        Path("/mnt/data/phase7_second/20260718-191731-925321-UTC-device-report.json"),
        Path("/mnt/data/20260718-191731-925321-UTC-device-report.json"),
    ]
    report = next((item for item in report_candidates if item.is_file()), None)
    if report is None:
        raise AssertionError("The preserved second-crash device report is required for machine-preflight acceptance.")

    fixture_root = Path(__file__).resolve().parent / "release_validation"
    main_fixture = fixture_root / "DAISY34-MainActivity-current.kt"
    screens_fixture = fixture_root / "DAISY34-Screens.kt"
    toolbar_fixture = fixture_root / "DAISY34-FloatingNavigationToolbar.kt"
    assert sha256(main_fixture.read_bytes()).hexdigest().upper() == "CAF88F43A9F3F3AF407C8239094D803D21CE2853B7AFD13CDA92E169B21C8542"
    assert sha256(screens_fixture.read_bytes()).hexdigest().upper() == "4938377A5EBA7925BD88D6D5441E5DDA7BF6950735503545CD9EF4E3BCEFC3F5"
    assert sha256(toolbar_fixture.read_bytes()).hexdigest().upper() == "3531999FBC6987EE7ED1813208F2746104E9DC37647FBF72306860AFC7747B98"

    with tempfile.TemporaryDirectory() as temp:
        simulation = Path(temp)
        source = simulation / "ECHO_REPOSITORY" / "app/src/main/kotlin/com/music/echo"
        source.mkdir(parents=True, exist_ok=True)
        shutil.copy2(main_fixture, source / "MainActivity.kt")
        screens = source / "ui/screens"
        screens.mkdir(parents=True, exist_ok=True)
        shutil.copy2(screens_fixture, screens / "Screens.kt")
        toolbar = source / "ui/component"
        toolbar.mkdir(parents=True, exist_ok=True)
        shutil.copy2(toolbar_fixture, toolbar / "FloatingNavigationToolbar.kt")

        constants = source / "constants"
        constants.mkdir(parents=True, exist_ok=True)
        (constants / "PreferenceKeys.kt").write_text(
            'val CollectorModeKey = booleanPreferencesKey("collectorMode")\n',
            encoding="utf-8",
        )
        settings = screens / "settings"
        settings.mkdir(parents=True, exist_ok=True)
        (settings / "ContentSettings.kt").write_text(
            "fun ContentSettings(collectorMode: Boolean, onCollectorModeChange: (Boolean) -> Unit) {\n"
            "    onClick = { onCollectorModeChange(!collectorMode) }\n"
            "    val onlineHome = Screens.Home.route\n"
            "}\n",
            encoding="utf-8",
        )
        library = screens / "library"
        library.mkdir(parents=True, exist_ok=True)
        (library / "LibraryScreen.kt").write_text(
            "fun LibraryScreen() { val collectorMode = rememberPreference(CollectorModeKey, false) }\n",
            encoding="utf-8",
        )
        (screens / "HomeScreen.kt").write_text(
            "fun HomeScreen(navController: Any) { val anonymousOnlineHome = true }\n",
            encoding="utf-8",
        )
        (screens / "NavigationBuilder.kt").write_text(
            "fun navigationBuilder() { composable(Screens.Home.route) { HomeScreen(navController) } }\n",
            encoding="utf-8",
        )
        (simulation / "ECHO_REPOSITORY" / "CHANGELOG.md").write_text(
            "Collector Mode second runtime crash at FloatingNavigationToolbar.kt:251.\n",
            encoding="utf-8",
        )
        device_dir = simulation / "CURRENT_AGENT" / "workspace_logs" / "device"
        device_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(first_logcat, device_dir / first_logcat.name)
        shutil.copy2(logcat, device_dir / logcat.name)
        shutil.copy2(report, device_dir / report.name)

        # The manifest is generated after the release is complete. During the
        # acceptance suite, temporarily make the current candidate manifest
        # self-consistent before invoking machine_preflight in a subprocess.
        manifest_path = Path(__file__).resolve().parent / "release_manifest.json"
        original_manifest = manifest_path.read_bytes()
        try:
            files = {}
            root = Path(__file__).resolve().parent
            for item in sorted(root.rglob("*")):
                if not item.is_file() or item.name == "release_manifest.json":
                    continue
                relative = item.relative_to(root)
                if "__pycache__" in relative.parts or item.suffix in {".pyc", ".pyo"}:
                    continue
                if relative.parts and relative.parts[0] == "workspace_logs":
                    continue
                if relative.parts[:2] == ("runtime", "state"):
                    continue
                if relative.as_posix() == "config.json":
                    continue
                files[relative.as_posix()] = sha256(item.read_bytes()).hexdigest().upper()
            manifest_path.write_text(
                json.dumps({"release": "v4.0.0-STRICT-DAISY34", "files": files}, indent=2) + "\n",
                encoding="utf-8",
            )
            result = subprocess.run(
                [sys.executable, "machine_preflight.py", "--simulation-root", str(simulation)],
                cwd=root,
                env={**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"},
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                check=False,
            )
        finally:
            manifest_path.write_bytes(original_manifest)
        assert result.returncode == 0, result.stdout.decode("utf-8", errors="replace") + result.stderr.decode("utf-8", errors="replace")
        output = result.stdout.decode("utf-8", errors="replace")
        assert "MACHINE VALIDATION: PASS" in output
        assert "Hermetic acceptance source: PASS" in output
        assert "Stale first-crash fail-closed gate: PASS" in output
        assert "JVM initialization-cycle proof: PASS" in output
        assert "Second runtime crash contract: PASS" in output
        assert "MainScreens initialization-cycle DECIDE gate: PASS" in output
        assert "Exact Screens.kt implementation and review gate: PASS" in output
        assert "Device-failure source and APK rollback gate: PASS" in output



def _create_second_crash_fixture(root: Path) -> tuple[Path, Path, Path, Path, list[EvidenceRecord], str]:
    fixtures = Path(__file__).resolve().parent / "release_validation"
    main = root / "app/src/main/kotlin/com/music/echo/MainActivity.kt"
    screens = root / "app/src/main/kotlin/com/music/echo/ui/screens/Screens.kt"
    toolbar = root / "app/src/main/kotlin/com/music/echo/ui/component/FloatingNavigationToolbar.kt"
    for source, target in (
        (fixtures / "DAISY34-MainActivity-current.kt", main),
        (fixtures / "DAISY34-Screens.kt", screens),
        (fixtures / "DAISY34-FloatingNavigationToolbar.kt", toolbar),
    ):
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
    runtime = root / "20260718-191731-925321-UTC-logcat.txt"
    runtime.write_text(
        "java.lang.NullPointerException: Parameter specified as non-null is null: "
        "method iad1tya.echo.music.MainActivity.callback, parameter screen\n"
        "\tat iad1tya.echo.music.ui.component.FloatingNavigationToolbarKt."
        "ToolbarItemsContainer(FloatingNavigationToolbar.kt:251)\n",
        encoding="utf-8",
    )

    def record(
        evidence_id: str,
        path: Path,
        start: int,
        end: int,
        *,
        kind: str = "source",
        coverage: list[str] | None = None,
        runtime_frames: list[int] | None = None,
    ) -> EvidenceRecord:
        all_lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        return EvidenceRecord(
            evidence_id=evidence_id,
            name=path.name,
            path=str(path),
            lines=all_lines[start - 1 : end],
            total_lines=len(all_lines),
            required_for_decision=True,
            selection_reason="required",
            source_line_start=start,
            artifact_kind=kind,
            relevance_score=500,
            runtime_source_frame_lines=runtime_frames or [],
            coverage_tags=coverage or [],
        )

    records = [
        record(
            "E1",
            main,
            545,
            635,
            coverage=[
                "navigation_graph",
                "live_destination_transition",
                "preference_observation_path",
                "online_home_reachability",
            ],
        ),
        record("E2", screens, 1, 48, coverage=["navigation_graph"]),
        record(
            "E3",
            toolbar,
            235,
            265,
            coverage=["navigation_graph", "runtime_source_frame"],
            runtime_frames=[251],
        ),
        record(
            "E4",
            runtime,
            1,
            2,
            kind="runtime_evidence",
            coverage=["runtime_fatal_exception", "runtime_stack_trace"],
        ),
    ]
    goal = (
        "PHASE 7 SECOND RUNTIME CRASH FIX — COLLECTOR MODE LIVE DISABLE\n"
        "Prove the Screens.MainScreens initialization cycle from the captured "
        "parameter screen crash in FloatingNavigationToolbar and apply the second crash fix.\n"
        f"{main}\n{screens}\n{toolbar}\n{runtime}\n"
        "Change Screens.kt only, build with assembleArm64FossDebug, and rollback source "
        "and the pre-build APK on any runtime failure."
    )
    return main, screens, toolbar, runtime, records, goal


def test_second_runtime_crash_contract_and_decision_compile_without_model() -> None:
    with tempfile.TemporaryDirectory() as directory:
        _, _, _, _, records, goal = _create_second_crash_fixture(Path(directory))
        client = NeverCallClient()
        layer = AICollaborationLayer(client, FakeRouter())
        contract = layer._runtime_crash_contract(records)
        assert contract["contract_kind"] == "main_screens_initialization_cycle"
        assert contract["exception_simple"] == "NullPointerException"
        assert contract["parameter_name"] == "screen"
        assert contract["source_name"] == "FloatingNavigationToolbar.kt"
        assert contract["source_line"] == 251
        assert contract["target_record_ids"] == {"E2"}

        package = layer._compile_runtime_crash_decision(goal, records, [])
        assert package is not None
        guard = package["decision_guard"]
        assert guard["action"] == "DETERMINISTIC_MAIN_SCREENS_INIT_COMPILER"
        assert guard["compiler_version"] == "4.0.0"
        assert guard["source_frame"] == "FloatingNavigationToolbar.kt:251"
        assert guard["target"] == "Screens.kt:MainScreens"
        assert layer.validate_decision_package(package, records, goal) == []
        task_text = " ".join(package["plan"]["implementation_tasks"])
        assert "val MainScreens = listOf(Home, Search, ListenTogether, Library)" in task_text
        assert "val MainScreens: List<Screens>" in task_text


def test_second_runtime_crash_implementation_and_review_use_no_model() -> None:
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        _, screens, _, _, _, goal = _create_second_crash_fixture(root)
        relative = "app/src/main/kotlin/com/music/echo/ui/screens/Screens.kt"
        task = SimpleNamespace(
            task_id="T003",
            targets=[relative],
            description=(
                "In Screens.kt, replace exactly val MainScreens = "
                "listOf(Home, Search, ListenTogether, Library) with the typed "
                "computed getter val MainScreens: List<Screens>. Do not modify any other file."
            ),
            payload={},
        )
        client = NeverCallClient()
        patch = ImplementationEngine(client, FakeRouter()).generate_patch(
            str(root), goal, task
        )
        assert patch.model == "deterministic-main-screens-init-implementation"
        assert patch.attempts == 0
        assert len(patch.changes) == 1
        change = patch.changes[0]
        assert change["relative_path"] == relative
        assert change["old_text"] == "val MainScreens = listOf(Home, Search, ListenTogether, Library)"
        assert change["new_text"] == (
            "val MainScreens: List<Screens>\n"
            "            get() = listOf(Home, Search, ListenTogether, Library)"
        )
        review = CodeReviewEngine(client, FakeRouter()).review(
            goal=goal,
            task_description=task.description,
            applied_changes=patch.changes,
        )
        assert review.approved is True
        assert review.model == "deterministic-main-screens-init-code-review"
        assert screens.read_text(encoding="utf-8").count(
            "val MainScreens = listOf(Home, Search, ListenTogether, Library)"
        ) == 1


def test_second_runtime_crash_verify_only_current_state_review_uses_no_model() -> None:
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        _, screens, _, _, _, goal = _create_second_crash_fixture(root)
        eager = (
            "val MainScreens = "
            "listOf(Home, Search, ListenTogether, Library)"
        )
        getter = (
            "val MainScreens: List<Screens>\n"
            "            get() = "
            "listOf(Home, Search, ListenTogether, Library)"
        )
        content = screens.read_text(encoding="utf-8")
        assert content.count(eager) == 1
        content = content.replace(eager, getter, 1)

        result = CodeReviewEngine(
            NeverCallClient(),
            FakeRouter(),
        ).review_existing_state(
            goal=goal,
            task_description=(
                "Review the already-fixed Screens.kt source state."
            ),
            source_states=[
                {
                    "relative_path": (
                        "app/src/main/kotlin/com/music/echo/"
                        "ui/screens/Screens.kt"
                    ),
                    "content": content,
                }
            ],
        )

        assert result.approved is True
        assert result.status == "APPROVED"
        assert (
            result.model
            == "deterministic-main-screens-init-current-state-review"
        )
        assert result.attempts == 0
        assert result.findings == []


def test_second_runtime_crash_verify_only_eager_state_blocks_without_model() -> None:
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        _, screens, _, _, _, goal = _create_second_crash_fixture(root)
        content = screens.read_text(encoding="utf-8")

        result = CodeReviewEngine(
            NeverCallClient(),
            FakeRouter(),
        ).review_existing_state(
            goal=goal,
            task_description="Review current Screens.kt source state.",
            source_states=[
                {
                    "relative_path": (
                        "app/src/main/kotlin/com/music/echo/"
                        "ui/screens/Screens.kt"
                    ),
                    "content": content,
                }
            ],
        )

        assert result.approved is False
        assert result.status == "BLOCKED"
        assert (
            result.model
            == "deterministic-main-screens-init-current-state-review"
        )
        assert result.attempts == 0
        assert any(
            "typed computed mainscreens getter"
            in finding.requirement.lower()
            for finding in result.findings
        )
        assert any(
            "eager mainscreens"
            in finding.requirement.lower()
            for finding in result.findings
        )


def test_device_runtime_failure_rolls_back_screens_and_prebuild_apk() -> None:
    old = "val MainScreens = listOf(Home, Search, ListenTogether, Library)"
    new = (
        "val MainScreens: List<Screens>\n"
        "            get() = listOf(Home, Search, ListenTogether, Library)"
    )
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        project = root / "repo"
        source = project / "app/src/main/kotlin/com/music/echo/ui/screens/Screens.kt"
        source.parent.mkdir(parents=True, exist_ok=True)
        original = "companion object {\n        " + old + "\n    }\n"
        candidate = original.replace(old, new)
        source.write_text(candidate, encoding="utf-8", newline="")
        artifact = project / "app/build/outputs/apk/arm64Foss/debug/app-arm64-foss-debug.apk"
        artifact.parent.mkdir(parents=True, exist_ok=True)
        artifact.write_bytes(b"FAILED-RUNTIME-CANDIDATE")
        backup = root / "artifact-backup.apk"
        backup.write_bytes(b"PRE-BUILD-VERIFIED-APK")

        relative = "app/src/main/kotlin/com/music/echo/ui/screens/Screens.kt"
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
                        "old_text": old,
                        "new_text": new,
                        "expected_occurrences": 1,
                        "before_sha256": sha256(original.encode("utf-8")).hexdigest().upper(),
                        "after_sha256": sha256(candidate.encode("utf-8")).hexdigest().upper(),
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
        queue = ExecutionQueue(
            goal="second runtime crash rollback",
            tasks=[modify, build, device],
            status="FAILED",
        )
        evidence = ExecutionEngine().rollback_after_runtime_failure(
            str(project), queue
        )
        assert source.read_text(encoding="utf-8") == original
        assert artifact.read_bytes() == b"PRE-BUILD-VERIFIED-APK"
        assert queue.rollback_performed is True
        assert any("Rolled back" in item and "Screens.kt" in item for item in evidence)
        assert any("Restored pre-build artifact" in item for item in evidence)
        assert "rolled back safely" in device.error.lower()


def test_main_invokes_transactional_runtime_rollback_on_both_device_paths() -> None:
    source = (Path(__file__).resolve().parent / "main.py").read_text(encoding="utf-8")
    assert source.count("rollback_after_runtime_failure(") == 2
    assert source.count("RUNTIME FAILURE ROLLBACK") == 2


def test_acceptance_suite_is_hermetic_and_never_selects_live_repo() -> None:
    source = Path(__file__).read_text(encoding="utf-8")
    assert 'windows_project = Path(r"C:\\Users' not in source
    forbidden = "windows_project if windows_project." + "is_dir() else"
    assert forbidden not in source
    assert "Live DAISY34 paths are validated" in source


def test_old_runtime_log_with_current_guard_is_stale_no_model() -> None:
    candidates = [
        Path.cwd() / "workspace_logs" / "device" / "20260718-123147-048270-UTC-logcat.txt",
        Path("/mnt/data/20260718-123147-048270-UTC-logcat.txt"),
    ]
    logcat = next((item for item in candidates if item.is_file()), None)
    if logcat is None:
        raise AssertionError("The preserved first-crash Logcat is required.")
    with tempfile.TemporaryDirectory() as temp:
        outer = _create_windows_nested_phase7_project(Path(temp))
        project = outer / "Echo-Music-main"
        main_path = project / "app/src/main/kotlin/com/music/echo/MainActivity.kt"
        source = main_path.read_text(encoding="utf-8")
        source = source.replace(
            "navigationItems.firstOrNull { it.route == currentRoute }!!.route",
            "navigationItems.mapNotNull { it?.route }.toSet()",
        )
        main_path.write_text(source, encoding="utf-8", newline="")
        goal = f"""PHASE 7 RUNTIME CRASH FIX — COLLECTOR MODE LIVE DISABLE
Runtime evidence: {logcat}
Known crash: NullPointerException, Screens.getRoute, MainActivity.kt:627.
Current approved correction: navigationItems.mapNotNull {{ it?.route }}.toSet().
Do not use a model for this exact runtime contract."""
        investigation = investigate_request(str(project), goal)
        assert investigation["adequate"] is True
        layer = AICollaborationLayer(NeverCallClient(), RuntimeCrashRouter())
        records = layer.prepare_evidence(str(project), investigation, goal)
        package = layer.request_decision_package("", investigation, goal, records)
        assert package["decision_guard"]["action"] == "DETERMINISTIC_STALE_RUNTIME_EVIDENCE_BLOCK"
        assert package["plan"]["change_required"] is False
        assert package["plan"]["verification_only"] is False
        assert package["plan"]["verification_plan"] == []
        assert not layer.validate_decision_package(package, records, goal)


def test_strict_decide_contract_drift_blocks_without_model() -> None:
    candidates = [
        Path.cwd() / "workspace_logs" / "device" / "20260718-123147-048270-UTC-logcat.txt",
        Path("/mnt/data/20260718-123147-048270-UTC-logcat.txt"),
    ]
    logcat = next((item for item in candidates if item.is_file()), None)
    if logcat is None:
        raise AssertionError("The preserved first-crash Logcat is required.")
    with tempfile.TemporaryDirectory() as temp:
        outer = _create_windows_nested_phase7_project(Path(temp))
        project = outer / "Echo-Music-main"
        main_path = project / "app/src/main/kotlin/com/music/echo/MainActivity.kt"
        source = main_path.read_text(encoding="utf-8").replace(
            "navigationItems.firstOrNull { it.route == currentRoute }!!.route",
            "navigationItems.customUnknownRouteSet()",
        )
        main_path.write_text(source, encoding="utf-8", newline="")
        goal = f"""PHASE 7 RUNTIME CRASH FIX — COLLECTOR MODE LIVE DISABLE
Runtime evidence: {logcat}
Known crash: NullPointerException, Screens.getRoute, MainActivity.kt:627.
Approved correction: navigationItems.mapNotNull {{ it?.route }}.toSet()."""
        investigation = investigate_request(str(project), goal)
        assert investigation["adequate"] is True
        layer = AICollaborationLayer(NeverCallClient(), RuntimeCrashRouter())
        records = layer.prepare_evidence(str(project), investigation, goal)
        try:
            layer.request_decision_package("", investigation, goal, records)
        except StrictPolicyViolation as error:
            assert "No model fallback is permitted" in str(error)
        else:
            raise AssertionError("Strict deterministic contract drift did not block.")


def test_request_file_removes_optional_end_and_explicit_project_skips_prompt() -> None:
    import main as workspace_main

    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        request = root / "request.txt"
        request.write_text("GOAL LINE 1\nGOAL LINE 2\nEND\n", encoding="utf-8")
        assert workspace_main.load_request_file(str(request)) == "GOAL LINE 1\nGOAL LINE 2"
        selected = workspace_main.select_project(str(root))
        assert Path(selected).resolve() == root.resolve()


def test_jvm_initialization_cycle_is_reproduced_and_getter_eliminates_snapshot() -> None:
    javac = shutil.which("javac")
    java = shutil.which("java")
    assert javac is not None, "javac is required for the JVM initialization-cycle gate"
    assert java is not None, "java is required for the JVM initialization-cycle gate"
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
        static GetterScreens[] main() {
            return new GetterScreens[] { Library.INSTANCE };
        }
    }
    static GetterScreens getterLibrary() { return GetterScreens.Library.INSTANCE; }

    public static void main(String[] args) {
        if (eagerLibrary() == null) throw new AssertionError("Library singleton did not initialize");
        if (EagerScreens.MAIN[0] != null) throw new AssertionError("Eager snapshot did not reproduce null");
        if (getterLibrary() == null) throw new AssertionError("Getter Library singleton did not initialize");
        if (GetterScreens.main()[0] == null) throw new AssertionError("Computed getter retained null");
        System.out.println("JVM_INIT_CYCLE_PROOF_PASS");
    }
}
"""
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        file = root / "CycleProof.java"
        file.write_text(source, encoding="utf-8", newline="")
        compiled = subprocess.run(
            [javac, str(file)],
            cwd=root,
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert compiled.returncode == 0, compiled.stderr
        executed = subprocess.run(
            [java, "-cp", str(root), "CycleProof"],
            cwd=root,
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert executed.returncode == 0, executed.stderr
        assert "JVM_INIT_CYCLE_PROOF_PASS" in executed.stdout



def _phase8_audio_information_goal() -> str:
    return """ECHO MUSIC — PHASE 8
READ-ONLY DETAILED LOCAL AUDIO INFORMATION

======================================================================
CLOSED MILESTONES — PRESERVE, DO NOT REINVESTIGATE
======================================================================
Embedded local artwork is fixed through EmbeddedArtworkFetcher.kt and App.kt.
Collector Mode and Phase 7 navigation are closed.
Do not modify Collector Mode or navigation behavior.

======================================================================
PHASE 8 GOAL
======================================================================
Implement an accurate, read-only detailed audio-information experience for local songs.
Expose MIME type, codec when reliable, sample rate, bit depth when reliable, bitrate,
channel count, duration, and file size without changing playback.

======================================================================
UNRESOLVED-STATE GATE
======================================================================
Inspect SongEntity.kt, LocalSongScanner.kt, LocalSongScreen.kt, existing information UI,
and MediaMetadataRetriever usage. Prove the feature is unresolved before implementation.

======================================================================
PHASE 1 — UNDERSTAND
======================================================================
Collect implementation evidence for the local audio-information data path.

======================================================================
PHASE 2 — DECIDE
======================================================================
Choose the smallest accurate read-only implementation.

======================================================================
PHASE 4 — BUILD & VERIFY
======================================================================
Capture Logcat during grouped device testing.
Fail immediately on an Echo Music fatal exception.
Verify Collector Mode remains functional and no crash or ANR occurs.

======================================================================
GOAL_ACHIEVED
======================================================================
Collector Mode remains functional and the information view has no crash.
"""


def test_phase8_guardrails_do_not_activate_phase7_runtime_crash_protocol() -> None:
    goal = _phase8_audio_information_goal()
    assert is_runtime_crash_goal(goal) is False
    assert requires_collector_navigation_coverage(goal) is False
    assert required_architecture_coverage(goal) == []
    assert AICollaborationLayer._is_phase7_runtime_crash_goal(goal) is False
    assert AICollaborationLayer._required_architecture_coverage(goal) == []


def test_phase8_task_projection_excludes_closed_and_verification_sections() -> None:
    projected = active_investigation_text(_phase8_audio_information_goal())
    lower = projected.lower()
    assert "songentity.kt" in lower
    assert "localsongscanner.kt" in lower
    assert "localsongscreen.kt" in lower
    assert "mediametadataretriever" in lower
    assert "embeddedartworkfetcher.kt" not in lower
    assert "capture logcat" not in lower
    assert "fail immediately" not in lower
    assert "collector mode remains functional" not in lower


def test_phase8_understand_is_not_blocked_by_missing_crash_evidence() -> None:
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        files = {
            "app/src/main/kotlin/example/SongEntity.kt": (
                "data class SongEntity(val duration: Long, val mimeType: String?)\n"
            ),
            "app/src/main/kotlin/example/LocalSongScanner.kt": (
                "class LocalSongScanner { val sampleRate = 48000; val bitrate = 320000 }\n"
            ),
            "app/src/main/kotlin/example/LocalSongScreen.kt": (
                "fun showAudioInformation(song: SongEntity) = Unit\n"
            ),
            "app/src/main/kotlin/example/EmbeddedArtworkFetcher.kt": (
                "class EmbeddedArtworkFetcher\n"
            ),
            "PROJECT_STATE.md": "# Current state\nAudio information remains unresolved.\n",
            "CHANGELOG.md": "# Changelog\n",
        }
        for relative, content in files.items():
            path = root / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")

        investigation = investigate_request(
            str(root),
            _phase8_audio_information_goal(),
        )
        assert investigation["adequate"] is True
        assert investigation["required_coverage"] == []
        assert not any(
            "crash" in error.lower() or "stack trace" in error.lower()
            for error in investigation["adequacy_errors"]
        )
        selected_names = {
            item["name"] for item in investigation["files"]
        }
        assert "SongEntity.kt" in selected_names
        assert "LocalSongScanner.kt" in selected_names
        assert "LocalSongScreen.kt" in selected_names


def test_positive_phase7_crash_and_transition_intent_remain_supported() -> None:
    goal = """PHASE 7 RUNTIME CRASH INVESTIGATION — COLLECTOR MODE LIVE DISABLE
Collector Mode crashed while disabling live. Parse the fatal exception and stack trace,
inspect navigation to Online Home, prove root cause, and complete UNDERSTAND and DECIDE."""
    expected = [
        "preference_declaration",
        "preference_write_path",
        "preference_observation_path",
        "navigation_graph",
        "live_destination_transition",
        "online_home_reachability",
        "runtime_fatal_exception",
        "runtime_stack_trace",
        "runtime_source_frame",
    ]
    assert is_runtime_crash_goal(goal) is True
    assert requires_collector_navigation_coverage(goal) is True
    assert required_architecture_coverage(goal) == expected
    assert AICollaborationLayer._is_phase7_runtime_crash_goal(goal) is True
    assert AICollaborationLayer._required_architecture_coverage(goal) == expected


def test_positive_one_line_crash_goal_survives_verification_clause() -> None:
    goal = (
        "Fix the app crash when Collector Mode is disabled; "
        "verify the correction with Logcat."
    )
    assert is_runtime_crash_goal(goal) is True
    assert "runtime_fatal_exception" in required_architecture_coverage(goal)


def test_navigation_crash_without_named_runtime_evidence_keeps_legacy_scope() -> None:
    goal = phase7_regression_goal()
    assert is_runtime_crash_goal(goal) is False
    assert requires_collector_navigation_coverage(goal) is True
    assert required_architecture_coverage(goal) == [
        "preference_declaration",
        "preference_write_path",
        "preference_observation_path",
        "navigation_graph",
        "live_destination_transition",
        "online_home_reachability",
    ]


def test_negated_collector_navigation_guardrail_is_not_active_scope() -> None:
    goal = "Do not modify Collector Mode or navigation behavior."
    assert is_runtime_crash_goal(goal) is False
    assert requires_collector_navigation_coverage(goal) is False
    assert required_architecture_coverage(goal) == []


def test_transactional_installer_prevalidation_failure_leaves_active_untouched() -> None:
    from support.transactional_installer import (
        InstallFailure,
        ValidationCommand,
        transactional_install,
    )

    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        candidate = root / "candidate"
        candidate.mkdir()
        (candidate / "release_manifest.json").write_text("{}\n", encoding="utf-8")
        (candidate / "candidate.txt").write_text("candidate\n", encoding="utf-8")
        failing = candidate / "fail.py"
        failing.write_text("raise SystemExit(17)\n", encoding="utf-8")
        base = root / "workspace"
        active = base / "Agent"
        active.mkdir(parents=True)
        (active / "sentinel.txt").write_text("original\n", encoding="utf-8")
        try:
            transactional_install(
                candidate,
                base,
                prevalidators=[ValidationCommand("forced pre-failure", (sys.executable, str(failing)), 30)],
                postvalidators=[],
            )
        except InstallFailure:
            pass
        else:
            raise AssertionError("prevalidation failure did not block installation")
        assert (active / "sentinel.txt").read_text(encoding="utf-8") == "original\n"
        assert not (active / "candidate.txt").exists()
        assert not list(base.glob("Agent-staging-v4.0.0-*"))


def test_transactional_installer_postvalidation_failure_restores_active() -> None:
    from support.transactional_installer import (
        InstallFailure,
        ValidationCommand,
        transactional_install,
    )

    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        candidate = root / "candidate"
        candidate.mkdir()
        (candidate / "release_manifest.json").write_text("{}\n", encoding="utf-8")
        (candidate / "candidate.txt").write_text("candidate\n", encoding="utf-8")
        passing = candidate / "pass.py"
        passing.write_text("print('PASS')\n", encoding="utf-8")
        failing = candidate / "fail.py"
        failing.write_text("raise SystemExit(23)\n", encoding="utf-8")
        base = root / "workspace"
        active = base / "Agent"
        active.mkdir(parents=True)
        (active / "sentinel.txt").write_text("original\n", encoding="utf-8")
        try:
            transactional_install(
                candidate,
                base,
                prevalidators=[ValidationCommand("pre-pass", (sys.executable, str(passing)), 30)],
                postvalidators=[ValidationCommand("forced post-failure", (sys.executable, str(failing)), 30)],
            )
        except InstallFailure:
            pass
        else:
            raise AssertionError("postvalidation failure did not roll back")
        assert (active / "sentinel.txt").read_text(encoding="utf-8") == "original\n"
        assert not (active / "candidate.txt").exists()
        failed = list(base.glob("Agent-failed-v4.0.0-*"))
        assert len(failed) == 1
        assert (failed[0] / "candidate.txt").is_file()


def test_phase7_runner_contains_project_and_request_file_with_end() -> None:
    root = Path(__file__).resolve().parent
    runner = (root / "RUN_PHASE7_SECOND_RUNTIME_CRASH.cmd").read_text(encoding="utf-8")
    request = (root / "requests" / "PHASE7_SECOND_RUNTIME_CRASH.txt").read_text(encoding="utf-8")
    assert "--project" in runner
    assert "--request-file" in runner
    assert request.rstrip().endswith("END")
    assert "DEVICE_VERIFY" in request
    assert "automatically on any desktop or runtime failure" in request


def main() -> int:
    tests = [
        test_phase8_guardrails_do_not_activate_phase7_runtime_crash_protocol,
        test_phase8_task_projection_excludes_closed_and_verification_sections,
        test_phase8_understand_is_not_blocked_by_missing_crash_evidence,
        test_positive_phase7_crash_and_transition_intent_remain_supported,
        test_positive_one_line_crash_goal_survives_verification_clause,
        test_navigation_crash_without_named_runtime_evidence_keeps_legacy_scope,
        test_negated_collector_navigation_guardrail_is_not_active_scope,
        test_transactional_installer_prevalidation_failure_leaves_active_untouched,
        test_transactional_installer_postvalidation_failure_restores_active,
        test_phase7_runner_contains_project_and_request_file_with_end,
        test_acceptance_suite_is_hermetic_and_never_selects_live_repo,
        test_old_runtime_log_with_current_guard_is_stale_no_model,
        test_strict_decide_contract_drift_blocks_without_model,
        test_request_file_removes_optional_end_and_explicit_project_skips_prompt,
        test_jvm_initialization_cycle_is_reproduced_and_getter_eliminates_snapshot,
        test_second_runtime_crash_contract_and_decision_compile_without_model,
        test_second_runtime_crash_implementation_and_review_use_no_model,
        test_second_runtime_crash_verify_only_current_state_review_uses_no_model,
        test_second_runtime_crash_verify_only_eager_state_blocks_without_model,
        test_device_runtime_failure_rolls_back_screens_and_prebuild_apk,
        test_main_invokes_transactional_runtime_rollback_on_both_device_paths,
        test_daisy34_machine_profile_contract,
        test_runtime_crash_compiler_ignores_overlapping_required_record_count,
        test_phase7_supporting_only_batch_may_be_empty_without_model,
        test_phase7_supporting_tail_batch_is_skipped_and_resumes_without_model,
        test_runtime_crash_multiline_expression_compiles_and_patches,
        test_machine_preflight_simulation_uses_preserved_real_logcat,
        test_console_output_is_utf8_safe_under_cp1252_environment,
        test_build_resolution,
        test_specific_task_supersedes_accidental_generic_build,
        test_phase7_long_goal_schedules_only_approved_variant,
        test_build_artifact_evidence_excludes_intermediates,
        test_queue_normalization,
        test_build_command_inside_verification_plan_creates_build_task,
        test_timber_contract_guard,
        test_false_no_change_is_overridden,
        test_verification_only_no_change_cycle,
        test_production_crlf_patch_normalization,
        test_full_desktop_cycle,
        test_code_review_auto_repair,
        test_failed_build_rolls_back,
        test_repair_cycle_shape,
        test_phase7_evidence_selection_prefers_navigation_sources,
        test_phase7_supporting_runtime_cannot_crowd_out_exact_decision_sources,
        test_source_line_windows_and_strict_citations,
        test_evidence_adequacy_blocks_documentation_only_code_decision,
        test_repair_prompt_exposes_valid_citation_bounds,
        test_phase7_multiregion_windows_cover_architecture,
        test_decision_timeout_retries_with_fallback_model,
        test_double_decision_timeout_blocks_without_workspace_crash,
        test_evidence_overlap_dedup_and_minimal_required_set,
        test_prompt_budget_splits_large_evidence,
        test_phase7_shape_uses_practical_stage_a_batches,
        test_incomplete_outer_json_never_salvages_nested_fact,
        test_markdown_fenced_complete_json_is_accepted,
        test_stage_a_output_budget_scales_with_required_records,
        test_done_reason_length_is_classified_before_nested_json,
        test_stage_a_prompt_and_schema_constrain_surface_contract,
        test_stage_a_fallback_receives_exact_validation_feedback,
        test_v156_stage_a_checkpoint_compatibility_is_preserved,
        test_stage_b_phase7_prompt_reserves_full_output_budget,
        test_stage_b_truncation_fallback_expands_output_budget,
        test_stage_b_schema_has_concise_bounded_fields,
        test_decision_repair_prompt_is_compact_by_construction,
        test_deterministic_citation_repair_uses_only_validated_facts,
        test_stage_b_complete_package_resumes_without_model_call,
        test_deterministic_repair_is_checkpointed_without_model,
        test_repair_schema_is_bounded_to_known_evidence,
        test_stage_b_claim_scoped_citations_do_not_require_every_surface,
        test_desktop_and_device_verification_are_separated,
        test_parent_selection_resolves_single_nested_git_gradle_project,
        test_source_scan_excludes_newer_sibling_backup_and_marks_git_authority,
        test_explicit_parent_project_selection_returns_canonical_root,
        test_plain_non_repository_project_remains_supported,
        test_ambiguous_nested_projects_block_instead_of_mixing_sources,
        test_project_documentation_root_is_target_project,
        test_grouped_device_block_restores_phone_state,
        test_git_closure_commits_only_approved_paths,
        test_stage_a_checkpoint_resume,
        test_streaming_structured_chat_records_progress,
        test_stage_b_citations_must_reuse_validated_facts,
        test_low_confidence_speculative_change_is_blocked_before_approval,
        test_precise_high_confidence_change_passes_quality_gate,
        test_repair_schema_can_patch_analysis_quality_fields,
        test_review_engine_defense_blocks_low_confidence_change,
        test_semantic_surface_validation_rejects_irrelevant_preference_fact,
        test_phase7_required_supporting_fact_must_be_goal_relevant,
        test_checkpoint_revalidation_regenerates_only_invalid_stage_a,
        test_phase7_invalid_saved_facts_recover_without_stage_a_model,
        test_phase7_interrupted_missing_batch_reconstructs_without_model,
        test_real_seven_batch_resume_repairs_without_stage_a_models,
        test_phase7_unrecoverable_checkpoint_blocks_before_model_retry,
        test_miscentered_required_preference_window_uses_full_source_anchor,
        test_phase7_fresh_stage_a_uses_deterministic_source_without_model,
        test_phase7_stage_b_compiles_without_any_model,
        test_phase7_compiled_decision_resumes_without_model,
        test_phase7_already_fixed_compiles_verification_only_without_model,
        test_phase7_orchestrator_reaches_approval_without_model,
        test_v165_stage_b_package_is_replaced_by_compiler_without_model,
        test_phase7_implementation_compiles_without_model,
        test_stale_execution_queue_discards_accidental_generic_build,
        test_phase7_full_desktop_execution_uses_no_model,
        test_up_to_date_expected_apk_is_recorded,
        test_missing_expected_apk_fails_build_contract,
        test_device_preflight_selects_exact_verified_expected_apk,
        test_device_preflight_rejects_unverified_build_artifact,
        test_phase7_verify_only_current_state_review_uses_no_model,
        test_phase7_verify_only_missing_anchor_blocks_without_model,
        test_verification_only_queue_disables_code_review_repairs,
        test_already_fixed_up_to_date_apk_reaches_device_preflight,
        test_runtime_crash_investigation_ingests_external_logcat,
        test_runtime_crash_missing_named_logcat_blocks_before_decide,
        test_runtime_crash_goal_bypasses_transition_compiler_and_uses_logcat,
        test_runtime_crash_verify_only_package_is_rejected,
        test_runtime_crash_custom_handler_logcat_is_detected,
        test_runtime_crash_custom_handler_stage_a_cites_real_exception,
        test_runtime_crash_vendor_noise_does_not_satisfy_gate,
        test_large_runtime_evidence_streams_and_preserves_lines,
        test_large_runtime_without_fatal_reports_exact_status,
        test_preserved_clean_logcat_is_role_aware_and_does_not_block_understand,
        test_missing_preserved_clean_logcat_blocks_understand,
        test_preserved_clean_logcat_with_relevant_fatal_blocks_understand,
        test_runtime_block_isolates_real_crash_from_vendor_noise,
        test_runtime_semantic_gate_rejects_repeated_false_root_cause,
        test_runtime_semantic_gate_accepts_exact_root_cause,
        test_runtime_source_frame_window_survives_dense_realistic_source,
        test_preserved_real_phase7_logcat_production_path,
        test_preserved_real_phase7_reaches_valid_decide_package,
        test_runtime_crash_global_surface_reconciliation_across_batches,
        test_runtime_crash_full_source_recovery_handles_windows_nested_real_shape,
        test_runtime_crash_stage_b_compiles_without_model,
        test_runtime_crash_implementation_and_review_use_no_model,
        test_runtime_crash_exact_production_task_description_uses_no_model,
        test_runtime_crash_fix_goal_exact_production_prompt_uses_no_model,
        test_exact_runtime_crash_plan_runs_build_before_verify,
        test_grouped_runtime_queue_excludes_desktop_and_closure_steps,
        test_grouped_device_block_fails_fast_on_captured_crash,
        test_stage_b_factset_fingerprint_rejects_stale_package,
    ]
    for test in tests:
        test()
        print(f"[PASS] {test.__name__}")
    print("\nAI ENGINEERING WORKSPACE v4.0.0 STRICT ACCEPTANCE: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
