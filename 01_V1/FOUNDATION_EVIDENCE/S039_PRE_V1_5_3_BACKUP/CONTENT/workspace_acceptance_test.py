"""Offline acceptance suite for AI Engineering Workspace v1.5.2 hardening.

Run from the Agent root:
    python workspace_acceptance_test.py

The suite uses only temporary repositories and fake local-model responses.
It does not touch Echo Music, Ollama, Open WebUI, ADB, or a phone.
"""

from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
import json
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile

from core.execution_engine import (
    ExecutionEngine,
    ExecutionTaskType,
)
from engines.code_review_engine import CodeReviewEngine
from engines.evaluation_engine import EvaluationEngine
from engines.implementation_engine import (
    ImplementationEngine,
    ImplementationPatch,
)
from engines.change_engine import ChangeEngine
from engines.learning_engine import LearningEngine
from engines.verification_engine import VerificationEngine
from engines.planning_engine import PlanningEngine
from engines.review_engine import ReviewEngine
from integrations.ai_collaboration import (
    AICollaborationLayer,
    EvidenceRecord,
)
from support.build_task_resolver import BuildTaskResolver
from support.git_engine import GitEngine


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


def main() -> int:
    tests = [
        test_build_resolution,
        test_queue_normalization,
        test_timber_contract_guard,
        test_false_no_change_is_overridden,
        test_verification_only_no_change_cycle,
        test_production_crlf_patch_normalization,
        test_full_desktop_cycle,
        test_code_review_auto_repair,
        test_failed_build_rolls_back,
        test_repair_cycle_shape,
    ]
    for test in tests:
        test()
        print(f"[PASS] {test.__name__}")
    print("\nAI ENGINEERING WORKSPACE v1.5.2 ACCEPTANCE: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
