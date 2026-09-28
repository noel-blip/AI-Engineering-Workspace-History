from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from typing import Any, Dict, Iterable, List

WORKSPACE_ROOT = Path(__file__).resolve().parent
if str(WORKSPACE_ROOT) not in sys.path:
    sys.path.insert(0, str(WORKSPACE_ROOT))

from core import analysis_runner
from core.contract_runner import run_contract_cycle
from core.immutable_execution import (
    ImmutableExecutionEngine, ExecutionQueue, ExecutionTask,
    ExecutionTaskStatus, ExecutionTaskType,
)
from engines.build_engine import BuildArtifact, BuildEngine, BuildResult
from engines.contract_review_engine import ContractReviewEngine, ContractReviewResult
from engines.device_engine import DeviceEngine
from engines.verification_engine import VerificationEngine
from support.execution_contract import ExecutionContract, ExecutionContractError
from support.git_engine import GitEngine
from support.transactional_installer import ValidationCommand, transactional_install
from support.install_entrypoint import resolve_install_paths


def digest_bytes(data: bytes) -> str:
    return sha256(data).hexdigest().upper()


def digest_text(text: str) -> str:
    return digest_bytes(text.encode("utf-8"))


def write_text_exact(path: Path, text: str) -> None:
    """Write UTF-8 fixture bytes without platform newline translation."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))


def run(command: List[str], cwd: Path) -> str:
    completed = subprocess.run(
        command,
        cwd=cwd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=True,
    )
    return completed.stdout.strip()


def init_repo(root: Path, files: Dict[str, str]) -> str:
    root.mkdir(parents=True, exist_ok=True)
    run(["git", "init", "-q"], root)
    run(["git", "config", "user.email", "acceptance@local.invalid"], root)
    run(["git", "config", "user.name", "Workspace Acceptance"], root)
    for relative, text in files.items():
        path = root / relative
        write_text_exact(path, text)
    run(["git", "add", "-A"], root)
    run(["git", "commit", "-qm", "baseline"], root)
    return run(["git", "rev-parse", "HEAD"], root).upper()


def contract_payload(
    root: Path,
    *,
    operations: List[Dict[str, Any]] | None = None,
    device: bool = False,
    contract_id: str = "ACCEPTANCE-CONTRACT",
) -> Dict[str, Any]:
    head = run(["git", "rev-parse", "HEAD"], root).upper()
    evidence = root / "evidence.txt"
    if not evidence.is_file():
        write_text_exact(evidence, "evidence contract\n")
        run(["git", "add", "evidence.txt"], root)
        run(["git", "commit", "-qm", "add evidence"], root)
        head = run(["git", "rev-parse", "HEAD"], root).upper()
    if operations is None:
        old_bytes = (root / "target.txt").read_bytes()
        old = old_bytes.decode("utf-8")
        new = "final approved content\n"
        operations = [
            {
                "operation": "replace_file",
                "relative_path": "target.txt",
                "new_text": new,
                "expected_before_sha256": digest_bytes(old_bytes),
                "expected_after_sha256": digest_text(new),
            }
        ]
    return {
        "contract_version": "1.0",
        "contract_id": contract_id,
        "owner_approval": True,
        "goal": "Apply one pre-reviewed exact final state and prove it without repairs.",
        "risk": "MEDIUM",
        "expected_git_head": head,
        "evidence_files": [
            {
                "relative_path": "evidence.txt",
                "sha256": digest_bytes(evidence.read_bytes()),
                "role": "architecture and requirement evidence",
            }
        ],
        "operations": operations,
        "build": {
            "tasks": ["assembleAcceptance"],
            "expected_artifacts": ["out/app.jar"],
        },
        "desktop_verification": [
            "Exact target hashes, complete-context review, build log, artifact, and scope must pass."
        ],
        "device_verification": ["One grouped runtime confirmation."] if device else [],
        "success_condition": "GOAL_ACHIEVED only after every approved gate passes.",
        "semantic_review_required": True,
    }


class FakeRouter:
    def resolve(self, capability: str, prompt: str = "") -> str:
        return f"fake-{capability}"

    def describe_routes(self) -> Dict[str, List[str]]:
        return {"investigation": ["fake"], "decision": ["fake"], "code_review": ["fake"]}


class QueueClient:
    def __init__(self, responses: Iterable[Dict[str, Any] | str]) -> None:
        self.responses = list(responses)
        self.prompts: List[str] = []

    def structured_chat(self, messages: List[Dict[str, str]], **_: Any) -> str:
        self.prompts.append(messages[-1]["content"])
        if not self.responses:
            raise RuntimeError("No queued fake response.")
        value = self.responses.pop(0)
        if isinstance(value, BaseException):
            raise value
        return value if isinstance(value, str) else json.dumps(value)


class FixedReview:
    def __init__(self, approved: bool = True) -> None:
        self.approved = approved
        self.calls = 0

    def review(self, **_: Any) -> ContractReviewResult:
        self.calls += 1
        return ContractReviewResult(
            approved=self.approved,
            status="APPROVED" if self.approved else "BLOCKED",
            summary="Complete immutable package approved." if self.approved else "Grounded blocking finding.",
            findings=[],
            model="acceptance-review",
            attempts=1,
            log_path="",
        )

    @staticmethod
    def generate_report(result: ContractReviewResult) -> str:
        return f"ACCEPTANCE REVIEW: {result.status}"


class FakeBuildEngine:
    artifact_relative = "out/app.jar"
    fail = False
    transient = False

    def __init__(self, project_root: str) -> None:
        self.root = Path(project_root).resolve()
        self.log = self.root.parent / "fake-build.log"

    def find_build_root(self) -> Path:
        return self.root

    def run_gradle(self, tasks: List[str], extra_args: List[str] | None = None, print_output: bool = False) -> BuildResult:
        del extra_args, print_output
        artifact = self.root / self.artifact_relative
        artifact.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(artifact, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")
        if self.fail:
            self.log.write_text("BUILD FAILED\ncompilation error\n", encoding="utf-8")
            errors = ["Gradle daemon disappeared unexpectedly"] if self.transient else ["compilation error"]
            return BuildResult(
                success=False,
                command=["gradlew", *tasks],
                working_directory=str(self.root),
                exit_code=1,
                duration_seconds=0.01,
                log_path=str(self.log),
                output_tail=errors,
                error_lines=errors,
            )
        self.log.write_text("BUILD SUCCESSFUL in 1s\n", encoding="utf-8")
        return BuildResult(
            success=True,
            command=["gradlew", *tasks],
            working_directory=str(self.root),
            exit_code=0,
            duration_seconds=0.01,
            log_path=str(self.log),
            output_tail=["BUILD SUCCESSFUL"],
            error_lines=[],
        )

    def inspect_artifact(self, path: Path, build_root: Path | None = None) -> BuildArtifact | None:
        path = Path(path)
        if not path.is_file():
            return None
        root = Path(build_root or self.root).resolve()
        data = path.read_bytes()
        return BuildArtifact(
            path=str(path.resolve()),
            relative_path=path.resolve().relative_to(root).as_posix(),
            size_bytes=len(data),
            sha256=digest_bytes(data),
            modified_utc=datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc).isoformat(),
            created_or_updated=True,
        )


@contextmanager
def patched_workspace_logs(path: Path):
    import core.immutable_execution as immutable_module
    import core.contract_runner as contract_module
    old_immutable = immutable_module.LOGS_ROOT
    old_contract_logs = contract_module.CONTRACT_LOGS_ROOT
    old_contract_root = contract_module.LOGS_ROOT
    immutable_module.LOGS_ROOT = path
    contract_module.LOGS_ROOT = path
    contract_module.CONTRACT_LOGS_ROOT = path / "contracts"
    try:
        yield
    finally:
        immutable_module.LOGS_ROOT = old_immutable
        contract_module.CONTRACT_LOGS_ROOT = old_contract_logs
        contract_module.LOGS_ROOT = old_contract_root


class WorkspaceV6Acceptance(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory(prefix="workspace-v6-acceptance-")
        self.root = Path(self.temp.name)

    def tearDown(self) -> None:
        self.temp.cleanup()

    def make_repo(self) -> Path:
        repo = self.root / "repo"
        init_repo(repo, {"target.txt": "original content\n", "evidence.txt": "evidence contract\n"})
        return repo

    def test_01_release_identity_and_clean_production_graph(self) -> None:
        self.assertIn('WORKSPACE_RELEASE = "6.3.0"', (WORKSPACE_ROOT / "main.py").read_text(encoding="utf-8"))
        self.assertIn('RELEASE_VERSION = "6.3.0"', (WORKSPACE_ROOT / "support/transactional_installer.py").read_text(encoding="utf-8"))
        forbidden = [
            "machine_preflight.py", "workspace_acceptance_test.py", "workspace_organizer.py",
            "RUN_PHASE7_SECOND_RUNTIME_CRASH.cmd", "core/execution_engine.py", "core/orchestrator.py",
            "engines/implementation_engine.py", "engines/code_review_engine.py",
            "engines/evaluation_engine.py", "engines/learning_engine.py",
            "integrations/ai_collaboration.py", "integrations/openwebui_client.py",
        ]
        for relative in forbidden:
            self.assertFalse((WORKSPACE_ROOT / relative).exists(), relative)
        production = [
            WORKSPACE_ROOT / "main.py",
            *(WORKSPACE_ROOT / "core").glob("*.py"),
            *(WORKSPACE_ROOT / "engines").glob("*.py"),
            *(WORKSPACE_ROOT / "support").glob("*.py"),
            *(WORKSPACE_ROOT / "integrations").glob("*.py"),
        ]
        corpus = "\n".join(path.read_text(encoding="utf-8") for path in production if path.is_file())
        self.assertNotIn("max_code_review_repairs", corpus)
        self.assertNotIn("max_engineering_cycles", corpus)
        self.assertNotIn("PHASE7_SECOND_RUNTIME_CRASH", corpus)
        self.assertNotIn("ImplementationEngine", corpus)
        self.assertNotIn("OpenWebUIClient", corpus)

    def test_02_contract_rejects_unsafe_duplicate_hash_and_skipped_review(self) -> None:
        repo = self.make_repo()
        base = contract_payload(repo)
        bad = json.loads(json.dumps(base))
        bad["operations"][0]["relative_path"] = "../escape.txt"
        with self.assertRaises(ExecutionContractError):
            ExecutionContract.from_dict(bad)

        bad = json.loads(json.dumps(base))
        bad["operations"].append(dict(bad["operations"][0]))
        with self.assertRaises(ExecutionContractError):
            ExecutionContract.from_dict(bad)

        bad = json.loads(json.dumps(base))
        bad["operations"][0]["expected_after_sha256"] = "0" * 64
        with self.assertRaises(ExecutionContractError):
            ExecutionContract.from_dict(bad)

        bad = json.loads(json.dumps(base))
        bad["semantic_review_required"] = False
        with self.assertRaises(ExecutionContractError):
            ExecutionContract.from_dict(bad)

    def test_03_contract_preflight_rejects_git_evidence_target_and_staging_drift(self) -> None:
        repo = self.make_repo()
        base = contract_payload(repo)

        bad = json.loads(json.dumps(base))
        bad["expected_git_head"] = "A" * 40
        with self.assertRaisesRegex(ExecutionContractError, "Git HEAD drift"):
            ExecutionContract.from_dict(bad).prepare(str(repo))

        bad = json.loads(json.dumps(base))
        bad["evidence_files"][0]["sha256"] = "B" * 64
        with self.assertRaisesRegex(ExecutionContractError, "Evidence hash drift"):
            ExecutionContract.from_dict(bad).prepare(str(repo))

        bad = json.loads(json.dumps(base))
        bad["evidence_files"][0]["relative_path"] = "target.txt"
        bad["evidence_files"][0]["sha256"] = digest_bytes((repo / "target.txt").read_bytes())
        with self.assertRaisesRegex(ExecutionContractError, "both supporting evidence and a mutable target"):
            ExecutionContract.from_dict(bad).prepare(str(repo))

        run(["git", "add", "target.txt"], repo)
        # Git does not show an unchanged file as staged, so create a staged target drift.
        (repo / "target.txt").write_text("staged drift\n", encoding="utf-8")
        run(["git", "add", "target.txt"], repo)
        with self.assertRaisesRegex(ExecutionContractError, "already staged"):
            ExecutionContract.from_dict(base).prepare(str(repo))

    def test_04_contract_queue_is_one_cycle_ordered_and_has_no_repair(self) -> None:
        repo = self.make_repo()
        prepared = ExecutionContract.from_dict(contract_payload(repo)).prepare(str(repo))
        types = [task.task_type for task in prepared.queue.tasks]
        self.assertEqual(prepared.queue.cycle_count, 1)
        self.assertEqual(
            types,
            [
                ExecutionTaskType.READ_SOURCE,
                ExecutionTaskType.GIT_CHECKPOINT,
                ExecutionTaskType.MODIFY_FILE,
                ExecutionTaskType.CODE_REVIEW,
                ExecutionTaskType.BUILD,
                ExecutionTaskType.VERIFY,
            ],
        )
        self.assertEqual(prepared.queue.get_task("T004").payload["max_repairs"], 0)
        for current, following in zip(prepared.queue.tasks, prepared.queue.tasks[1:]):
            self.assertEqual(following.depends_on, [current.task_id])

    def test_05_complete_context_review_supplies_all_text_and_exact_excerpt_gate(self) -> None:
        repo = self.make_repo()
        payload = contract_payload(repo)
        contract = ExecutionContract.from_dict(payload)
        new_text = payload["operations"][0]["new_text"]
        old_text = (repo / "target.txt").read_text(encoding="utf-8")
        (repo / "target.txt").write_text(new_text, encoding="utf-8")
        applied = [{
            "relative_path": "target.txt", "operation": "replace_exact",
            "old_text": old_text, "new_text": new_text,
            "before_sha256": digest_text(old_text), "after_sha256": digest_text(new_text),
        }]
        client = QueueClient([{"status": "APPROVED", "summary": "Grounded and coherent.", "findings": []}])
        review = ContractReviewEngine(client, FakeRouter(), project_root=str(repo), contract=contract, logs_dir=str(self.root / "review"))
        result = review.review(goal="ignored", task_description="review", applied_changes=applied)
        self.assertTrue(result.approved)
        prompt = client.prompts[0]
        self.assertIn(json.dumps(new_text), prompt)
        self.assertIn("evidence contract", prompt)

        invalid = {
            "status": "BLOCKED",
            "summary": "bad",
            "findings": [{
                "severity": "HIGH", "requirement": "r", "evidence_path": "evidence.txt",
                "evidence_excerpt": "invented excerpt", "recommendation": "stop",
            }],
        }
        client = QueueClient([invalid, invalid])
        review = ContractReviewEngine(client, FakeRouter(), project_root=str(repo), contract=contract, logs_dir=str(self.root / "review2"))
        result = review.review(goal="ignored", task_description="review", applied_changes=applied)
        self.assertFalse(result.approved)
        self.assertEqual(result.attempts, 2)

    def _engine(self, review: FixedReview, build_cls: type[FakeBuildEngine] = FakeBuildEngine) -> ImmutableExecutionEngine:
        return ImmutableExecutionEngine(
            verification_engine=VerificationEngine(),
            code_review_engine=review,
            build_engine_factory=build_cls,
        )

    def test_06_full_desktop_transaction_passes_with_real_deterministic_verification(self) -> None:
        repo = self.make_repo()
        prepared = ExecutionContract.from_dict(contract_payload(repo)).prepare(str(repo))
        with patched_workspace_logs(self.root / "logs"):
            engine = self._engine(FixedReview(True))
            status = engine.run_desktop_tasks(str(repo), prepared.queue)
        self.assertEqual(status, "COMPLETED")
        self.assertEqual((repo / "target.txt").read_text(encoding="utf-8"), "final approved content\n")
        self.assertTrue((repo / "out/app.jar").is_file())
        self.assertFalse(prepared.queue.rollback_performed)
        self.assertTrue(all(task.status == ExecutionTaskStatus.COMPLETED for task in prepared.queue.tasks))

    def test_07_blocking_review_rolls_back_exact_source(self) -> None:
        repo = self.make_repo()
        original = (repo / "target.txt").read_bytes()
        prepared = ExecutionContract.from_dict(contract_payload(repo)).prepare(str(repo))
        with patched_workspace_logs(self.root / "logs"):
            status = self._engine(FixedReview(False)).run_desktop_tasks(str(repo), prepared.queue)
        self.assertEqual(status, "FAILED")
        self.assertEqual((repo / "target.txt").read_bytes(), original)
        self.assertTrue(prepared.queue.rollback_performed)
        self.assertFalse((repo / "out/app.jar").exists())

    def test_08_build_failure_removes_generated_artifact_and_restores_source(self) -> None:
        repo = self.make_repo()
        original = (repo / "target.txt").read_bytes()
        prepared = ExecutionContract.from_dict(contract_payload(repo)).prepare(str(repo))

        class FailingBuild(FakeBuildEngine):
            fail = True

        with patched_workspace_logs(self.root / "logs"):
            status = self._engine(FixedReview(True), FailingBuild).run_desktop_tasks(str(repo), prepared.queue)
        self.assertEqual(status, "FAILED")
        self.assertEqual((repo / "target.txt").read_bytes(), original)
        self.assertFalse((repo / "out/app.jar").exists())
        self.assertTrue(prepared.queue.rollback_performed)

    def test_09_late_second_target_drift_rolls_back_first_target(self) -> None:
        repo = self.make_repo()
        write_text_exact(repo / "second.txt", "second original\n")
        run(["git", "add", "second.txt"], repo)
        run(["git", "commit", "-qm", "second target"], repo)
        first_old_bytes = (repo / "target.txt").read_bytes()
        second_old_bytes = (repo / "second.txt").read_bytes()
        first_old = first_old_bytes.decode("utf-8")
        second_old = second_old_bytes.decode("utf-8")
        first_new = "first final\n"
        second_new = "second final\n"
        operations = [
            {"operation": "replace_file", "relative_path": "target.txt", "new_text": first_new,
             "expected_before_sha256": digest_bytes(first_old_bytes), "expected_after_sha256": digest_text(first_new)},
            {"operation": "replace_file", "relative_path": "second.txt", "new_text": second_new,
             "expected_before_sha256": digest_bytes(second_old_bytes), "expected_after_sha256": digest_text(second_new)},
        ]
        prepared = ExecutionContract.from_dict(contract_payload(repo, operations=operations)).prepare(str(repo))

        from engines.change_engine import ChangeEngine
        class DriftingChangeEngine(ChangeEngine):
            triggered = False
            def replace_exact(self, relative_path: str, old_text: str, new_text: str, **kwargs: Any):
                result = super().replace_exact(relative_path, old_text, new_text, **kwargs)
                if not kwargs.get("dry_run") and relative_path == "target.txt" and not type(self).triggered:
                    type(self).triggered = True
                    (self.project_root / "second.txt").write_text("external drift\n", encoding="utf-8")
                return result

        engine = ImmutableExecutionEngine(
            verification_engine=VerificationEngine(),
            code_review_engine=FixedReview(True),
            change_engine_factory=DriftingChangeEngine,
            build_engine_factory=FakeBuildEngine,
        )
        with patched_workspace_logs(self.root / "logs"):
            status = engine.run_desktop_tasks(str(repo), prepared.queue)
        self.assertEqual(status, "FAILED")
        self.assertEqual((repo / "target.txt").read_text(encoding="utf-8"), first_old)
        # External drift is deliberately not overwritten by rollback; it is surfaced as evidence.
        self.assertEqual((repo / "second.txt").read_text(encoding="utf-8"), "external drift\n")
        self.assertTrue(prepared.queue.rollback_performed)

    def test_10_device_work_is_deferred_until_every_desktop_gate_passes(self) -> None:
        repo = self.make_repo()
        prepared = ExecutionContract.from_dict(contract_payload(repo, device=True)).prepare(str(repo))
        with patched_workspace_logs(self.root / "logs"):
            status = self._engine(FixedReview(True)).run_desktop_tasks(str(repo), prepared.queue)
        self.assertEqual(status, "WAITING_FOR_DEVICE_VERIFICATION")
        device = [task for task in prepared.queue.tasks if task.task_type == ExecutionTaskType.DEVICE_VERIFY][0]
        self.assertEqual(device.status, ExecutionTaskStatus.PENDING)
        self.assertTrue(all(
            task.status == ExecutionTaskStatus.COMPLETED
            for task in prepared.queue.tasks
            if task.task_type != ExecutionTaskType.DEVICE_VERIFY
        ))

    def test_11_full_six_phase_runner_commits_only_targets_and_preserves_unrelated_dirty_state(self) -> None:
        repo = self.make_repo()
        (repo / "unrelated.txt").write_text("baseline\n", encoding="utf-8")
        run(["git", "add", "unrelated.txt"], repo)
        run(["git", "commit", "-qm", "unrelated baseline"], repo)
        (repo / "unrelated.txt").write_text("owner staged work\n", encoding="utf-8")
        run(["git", "add", "unrelated.txt"], repo)
        payload = contract_payload(repo, contract_id="RUNNER-SUCCESS")
        contract_file = self.root / "contract.json"
        contract_file.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        engine = self._engine(FixedReview(True))
        with patched_workspace_logs(self.root / "logs"):
            status = run_contract_cycle(
                project_path=str(repo), contract_path=str(contract_file), client=None,
                model_router=None, config={}, interactive=False,
                code_review_engine=engine.code_review_engine,
                verification_engine=engine.verification_engine,
                execution_engine=engine,
            )
        self.assertEqual(status, "GOAL_ACHIEVED")
        committed = run(["git", "show", "--pretty=format:", "--name-only", "HEAD"], repo).splitlines()
        self.assertEqual([line for line in committed if line.strip()], ["target.txt"])
        self.assertEqual((repo / "unrelated.txt").read_text(encoding="utf-8"), "owner staged work\n")
        status_lines = run(["git", "status", "--porcelain"], repo)
        self.assertIn("M  unrelated.txt", status_lines)

    def test_12_create_file_closure_commits_only_new_target_and_preserves_owner_stage(self) -> None:
        repo = self.make_repo()
        (repo / "unrelated.txt").write_text("baseline\n", encoding="utf-8")
        run(["git", "add", "unrelated.txt"], repo)
        run(["git", "commit", "-qm", "unrelated baseline"], repo)
        (repo / "unrelated.txt").write_text("owner staged work\n", encoding="utf-8")
        run(["git", "add", "unrelated.txt"], repo)

        created_text = "new immutable source\n"
        operations = [{
            "operation": "create_file",
            "relative_path": "created.txt",
            "new_text": created_text,
            "expected_before_sha256": "ABSENT",
            "expected_after_sha256": digest_text(created_text),
        }]
        payload = contract_payload(
            repo,
            operations=operations,
            contract_id="RUNNER-CREATE-SUCCESS",
        )
        contract_file = self.root / "contract-create.json"
        contract_file.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        engine = self._engine(FixedReview(True))
        with patched_workspace_logs(self.root / "logs"):
            status = run_contract_cycle(
                project_path=str(repo), contract_path=str(contract_file), client=None,
                model_router=None, config={}, interactive=False,
                code_review_engine=engine.code_review_engine,
                verification_engine=engine.verification_engine,
                execution_engine=engine,
            )
        self.assertEqual(status, "GOAL_ACHIEVED")
        committed = run(["git", "show", "--pretty=format:", "--name-only", "HEAD"], repo).splitlines()
        self.assertEqual([line for line in committed if line.strip()], ["created.txt"])
        self.assertEqual((repo / "created.txt").read_text(encoding="utf-8"), created_text)
        self.assertEqual((repo / "unrelated.txt").read_text(encoding="utf-8"), "owner staged work\n")
        status_lines = run(["git", "status", "--porcelain"], repo)
        self.assertIn("M  unrelated.txt", status_lines)

    def test_13_runner_failure_rolls_back_and_does_not_commit(self) -> None:
        repo = self.make_repo()
        before_head = run(["git", "rev-parse", "HEAD"], repo)
        original = (repo / "target.txt").read_bytes()
        payload = contract_payload(repo, contract_id="RUNNER-FAIL")
        contract_file = self.root / "contract-fail.json"
        contract_file.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        engine = self._engine(FixedReview(False))
        with patched_workspace_logs(self.root / "logs"):
            status = run_contract_cycle(
                project_path=str(repo), contract_path=str(contract_file), client=None,
                model_router=None, config={}, interactive=False,
                code_review_engine=engine.code_review_engine,
                verification_engine=engine.verification_engine,
                execution_engine=engine,
            )
        self.assertNotEqual(status, "GOAL_ACHIEVED")
        self.assertEqual(run(["git", "rev-parse", "HEAD"], repo), before_head)
        self.assertEqual((repo / "target.txt").read_bytes(), original)

    def test_14_read_only_analysis_packages_complete_selected_source_without_mutation(self) -> None:
        project = self.root / "analysis-project"
        source = project / "src/A.kt"
        source.parent.mkdir(parents=True)
        source.write_text("package demo\nclass A\n", encoding="utf-8")
        report = project / "app/build/reports/phase/report.txt"
        report.parent.mkdir(parents=True)
        report.write_text("bounded runtime evidence\n", encoding="utf-8")
        generated = project / "app/build/intermediates/generated.kt"
        generated.parent.mkdir(parents=True)
        generated.write_text("must not be inventoried\n", encoding="utf-8")
        git_hidden = project / ".git/hidden.txt"
        git_hidden.parent.mkdir(parents=True)
        git_hidden.write_text("must not be inventoried\n", encoding="utf-8")
        before = source.read_bytes()
        evidence_claim = "The project has class A."
        fact_id = "F-" + digest_text(
            "project/src/A.kt|1|2|2|" + evidence_claim
        )[:20]
        client = QueueClient([
            {
                "summary": "Select complete call-site evidence.",
                "selected_files": [{"key": "project/src/A.kt", "reason": "Exact implementation surface."}],
                "missing_evidence": [],
            },
            {
                "file_key": "project/src/A.kt",
                "chunk_index": 1,
                "relevant": True,
                "facts": [{
                    "claim": evidence_claim,
                    "record_start": 2,
                    "record_end": 2,
                }],
                "referenced_symbols": [],
                "missing_evidence": [],
            },
            {
                "status": "READY_FOR_CONTRACT",
                "summary": "Evidence supports one bounded new file.",
                "evidence_claims": [{
                    "claim": evidence_claim,
                    "fact_ids": [fact_id],
                }],
                "target_operations": [{
                    "operation": "create_file", "relative_path": "src/B.kt", "reason": "Add bounded companion type."
                }],
                "missing_evidence": [], "risks": ["Compile compatibility."],
                "build": {"tasks": ["assembleTest"], "expected_artifacts": ["out/app.jar"]},
                "desktop_verification": ["Compile and inspect artifact."],
                "device_verification": [],
                "success_condition": "GOAL_ACHIEVED after exact source and build gates pass.",
            },
        ])
        old_logs, old_root = analysis_runner.LOGS_ROOT, analysis_runner.WORKSPACE_ROOT
        analysis_runner.LOGS_ROOT = self.root / "analysis-logs"
        analysis_runner.WORKSPACE_ROOT = self.root / "workspace"
        try:
            result = analysis_runner.run_analysis(
                project_path=str(project), request="Investigate adding src/B.kt beside src/A.kt",
                client=client, model_router=FakeRouter(),
            )
        finally:
            analysis_runner.LOGS_ROOT, analysis_runner.WORKSPACE_ROOT = old_logs, old_root
        self.assertEqual(source.read_bytes(), before)
        self.assertFalse((project / "src/B.kt").exists())
        zip_path = Path(result["zip_path"])
        self.assertTrue(zip_path.is_file())
        with zipfile.ZipFile(zip_path) as archive:
            names = set(archive.namelist())
            self.assertIn("selected_source/project/src/A.kt", names)
            self.assertIn("03-evidence-ledger.json", names)
            self.assertIn("03-analysis-result.json", names)
            self.assertIn("EVIDENCE-MANIFEST.json", names)
            self.assertEqual(archive.read("selected_source/project/src/A.kt"), before)
            inventory = json.loads(archive.read("01-inventory.json").decode("utf-8"))
            inventory_keys = {item["key"] for item in inventory["files"]}
            self.assertIn("project/app/build/reports/phase/report.txt", inventory_keys)
            self.assertNotIn("project/app/build/intermediates/generated.kt", inventory_keys)
            self.assertNotIn("project/.git/hidden.txt", inventory_keys)

    def test_15_analysis_validation_rejects_ungrounded_claim_and_invented_replace_target(self) -> None:
        project = self.root / "analysis-validation"
        project.mkdir()
        path = project / "A.kt"
        path.write_text("class A\n", encoding="utf-8")
        item = analysis_runner.InventoryFile(
            key="project/A.kt", absolute_path=path, source_kind="project",
            relative_path="A.kt", size_bytes=path.stat().st_size,
            modified_utc=datetime.now(timezone.utc).isoformat(),
        )
        selected = [analysis_runner.SelectedSource(item=item, sha256=digest_bytes(path.read_bytes()), text="class A\n")]
        evidence_ledger = {
            "files": [{
                "key": "project/A.kt",
                "chunks": [{
                    "response": {
                        "facts": [{
                            "fact_id": "F-VALID",
                            "claim": "The file contains class A.",
                            "file_line_start": 1,
                            "file_line_end": 1,
                            "exact_excerpt": "class A\n",
                        }],
                        "missing_evidence": [],
                    }
                }],
            }]
        }
        decision = {
            "status": "READY_FOR_CONTRACT", "summary": "bad",
            "evidence_claims": [{
                "claim": "invented",
                "fact_ids": ["F-NOT-IN-LEDGER"],
            }],
            "target_operations": [{"operation": "replace_file", "relative_path": "Missing.kt", "reason": "bad"}],
            "missing_evidence": [], "risks": [],
            "build": {"tasks": ["assemble"], "expected_artifacts": ["out/app.jar"]},
            "desktop_verification": ["verify"], "device_verification": [], "success_condition": "done",
        }
        errors = analysis_runner._validate_decision(
            decision,
            selected,
            project.resolve(),
            evidence_ledger,
        )
        self.assertTrue(any("unknown fact_id" in error for error in errors))
        self.assertTrue(any("was not supplied" in error for error in errors))

    def test_16_paths_are_workspace_anchored_not_current_directory_anchored(self) -> None:
        import support.workspace_paths as paths
        old = Path.cwd()
        os.chdir(self.root)
        try:
            self.assertEqual(paths.WORKSPACE_ROOT, WORKSPACE_ROOT)
            self.assertEqual(paths.CONFIG_PATH, WORKSPACE_ROOT / "config.json")
            self.assertEqual(paths.LOGS_ROOT, WORKSPACE_ROOT / "workspace_logs")
        finally:
            os.chdir(old)

    def test_17_transactional_installer_preserves_state_and_restores_on_post_failure(self) -> None:
        base = self.root / "install-base"
        active = base / "Agent"
        candidate = self.root / "candidate"
        active.mkdir(parents=True)
        (active / "old.txt").write_text("old release\n", encoding="utf-8")
        (active / "config.json").write_text('{"secret":"preserve"}\n', encoding="utf-8")
        (active / "runtime/state").mkdir(parents=True)
        (active / "runtime/state/last_project.txt").write_text("PROJECT_PATH=X\n", encoding="utf-8")
        (active / "workspace_logs").mkdir()
        (active / "workspace_logs/history.txt").write_text("history\n", encoding="utf-8")
        candidate.mkdir()
        (candidate / "new.txt").write_text("new release\n", encoding="utf-8")
        (candidate / "release_manifest.json").write_text("{}\n", encoding="utf-8")
        result = transactional_install(candidate, base, prevalidators=[], postvalidators=[])
        self.assertEqual(result["status"], "INSTALLED")
        self.assertTrue((active / "new.txt").is_file())
        self.assertFalse((active / "old.txt").exists())
        self.assertEqual((active / "config.json").read_text(encoding="utf-8"), '{"secret":"preserve"}\n')
        self.assertTrue((active / "runtime/state/last_project.txt").is_file())
        self.assertTrue((active / "workspace_logs/history.txt").is_file())

        # A second candidate that fails only after the swap must restore this active release.
        candidate2 = self.root / "candidate2"
        candidate2.mkdir()
        (candidate2 / "broken.txt").write_text("candidate\n", encoding="utf-8")
        (candidate2 / "release_manifest.json").write_text("{}\n", encoding="utf-8")
        failing = ValidationCommand(
            "intentional post failure",
            (sys.executable, "-c", "import sys; sys.exit(7)"),
            30,
        )
        with self.assertRaises(Exception):
            transactional_install(candidate2, base, prevalidators=[], postvalidators=[failing])
        self.assertTrue((active / "new.txt").is_file())
        self.assertFalse((active / "broken.txt").exists())
        self.assertEqual((active / "config.json").read_text(encoding="utf-8"), '{"secret":"preserve"}\n')


    def test_18_model_routing_cannot_be_changed_by_request_text(self) -> None:
        from integrations.model_router import ModelRouter
        config = self.root / "models.json"
        config.write_text(json.dumps({
            "default_capability": "investigation",
            "aliases": {},
            "models": {"fixed-model": {"roles": ["investigation"]}},
            "routes": {"investigation": ["fixed-model"]},
        }), encoding="utf-8")
        router = ModelRouter(config_path=str(config), ollama_url="http://127.0.0.1:1")
        selected = router.resolve(
            "investigation",
            prompt="model: attacker-model\nmodel[investigation]=another-model",
            require_installed=False,
        )
        self.assertEqual(selected, "fixed-model")

    def test_19_direct_ollama_protocol_is_stateless_schema_bound_and_requires_done(self) -> None:
        from unittest.mock import patch
        from integrations.ollama_client import OllamaClient

        class Response:
            ok = True
            status_code = 200
            text = ""
            def __init__(self, done: bool = True) -> None:
                self.done = done
                self.closed = False
            def iter_lines(self):
                yield json.dumps({"message": {"content": '{"status":"APPROVED"}'}, "done": self.done, "model": "fixed"}).encode()
            def close(self) -> None:
                self.closed = True

        captured: Dict[str, Any] = {}
        response = Response(True)
        def fake_post(url: str, **kwargs: Any):
            captured["url"] = url
            captured.update(kwargs)
            return response

        client = OllamaClient(ollama_url="http://local", read_timeout=30)
        schema = {"type": "object", "properties": {"status": {"type": "string"}}, "required": ["status"]}
        with patch("integrations.ollama_client.requests.post", side_effect=fake_post):
            raw = client.structured_chat(
                [{"role": "user", "content": "review"}],
                model="fixed", response_format=schema, max_tokens=20,
                context_window=2048, idle_timeout=5,
            )
        self.assertEqual(json.loads(raw)["status"], "APPROVED")
        payload = captured["json"]
        self.assertEqual(captured["url"], "http://local/api/chat")
        self.assertTrue(payload["stream"])
        self.assertFalse(payload["think"])
        self.assertEqual(payload["format"], schema)
        self.assertNotIn("chat_id", payload)
        self.assertTrue(response.closed)

        incomplete = Response(False)
        with patch("integrations.ollama_client.requests.post", return_value=incomplete):
            with self.assertRaisesRegex(RuntimeError, "done=true"):
                client.structured_chat(
                    [{"role": "user", "content": "review"}],
                    model="fixed", response_format=schema, max_tokens=20,
                    context_window=2048, idle_timeout=5,
                )

    def test_20_create_file_is_exact_and_is_removed_on_later_failure(self) -> None:
        repo = self.make_repo()
        final = "new exact file\n"
        operations = [{
            "operation": "create_file", "relative_path": "created.txt",
            "new_text": final, "expected_before_sha256": "ABSENT",
            "expected_after_sha256": digest_text(final),
        }]
        prepared = ExecutionContract.from_dict(contract_payload(repo, operations=operations)).prepare(str(repo))
        with patched_workspace_logs(self.root / "logs-create-pass"):
            status = self._engine(FixedReview(True)).run_desktop_tasks(str(repo), prepared.queue)
        self.assertEqual(status, "COMPLETED")
        self.assertEqual((repo / "created.txt").read_text(encoding="utf-8"), final)

        repo2 = self.root / "repo-create-fail"
        init_repo(repo2, {"target.txt": "original content\n", "evidence.txt": "evidence contract\n"})
        prepared2 = ExecutionContract.from_dict(contract_payload(repo2, operations=operations)).prepare(str(repo2))
        with patched_workspace_logs(self.root / "logs-create-fail"):
            status = self._engine(FixedReview(False)).run_desktop_tasks(str(repo2), prepared2.queue)
        self.assertEqual(status, "FAILED")
        self.assertFalse((repo2 / "created.txt").exists())

    def test_21_complete_review_context_limit_fails_before_mutation(self) -> None:
        repo = self.make_repo()
        large = repo / "large-evidence.txt"
        large.write_text("X" * (65 * 1024), encoding="utf-8")
        run(["git", "add", "large-evidence.txt"], repo)
        run(["git", "commit", "-qm", "large evidence"], repo)
        payload = contract_payload(repo)
        payload["expected_git_head"] = run(["git", "rev-parse", "HEAD"], repo).upper()
        payload["evidence_files"] = [{
            "relative_path": "large-evidence.txt",
            "sha256": digest_bytes(large.read_bytes()),
            "role": "intentionally oversized complete review context",
        }]
        original = (repo / "target.txt").read_bytes()
        with self.assertRaisesRegex(ExecutionContractError, "review context exceeds"):
            ExecutionContract.from_dict(payload).prepare(str(repo))
        self.assertEqual((repo / "target.txt").read_bytes(), original)


    def test_22_device_engine_rejects_noninteractive_before_adb(self) -> None:
        class NeverTouchAdb(DeviceEngine):
            def find_adb(self) -> str:
                raise AssertionError("ADB must not be located in non-interactive mode")

        engine = NeverTouchAdb(logs_dir=str(self.root / "device-no-touch"))
        with self.assertRaisesRegex(RuntimeError, "DEVICE_INTERACTION_REQUIRED"):
            engine.run_grouped_block(object(), interactive=False)

    def test_23_noninteractive_contract_with_device_gate_rolls_back_without_adb(self) -> None:
        repo = self.make_repo()
        before_head = run(["git", "rev-parse", "HEAD"], repo)
        original = (repo / "target.txt").read_bytes()
        payload = contract_payload(repo, device=True, contract_id="DEVICE-NONINTERACTIVE")
        contract_file = self.root / "device-noninteractive.json"
        contract_file.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        execution = self._engine(FixedReview(True))

        class ForbiddenDevice:
            calls = 0
            def run_grouped_block(self, *_: Any, **__: Any):
                type(self).calls += 1
                raise AssertionError("Device engine must not run")

        with patched_workspace_logs(self.root / "logs-device-noninteractive"):
            status = run_contract_cycle(
                project_path=str(repo),
                contract_path=str(contract_file),
                client=None,
                model_router=None,
                config={},
                interactive=False,
                code_review_engine=execution.code_review_engine,
                verification_engine=execution.verification_engine,
                execution_engine=execution,
                device_engine=ForbiddenDevice(),
            )
        self.assertEqual(status, "DEVICE_INTERACTION_REQUIRED_ROLLED_BACK")
        self.assertEqual(ForbiddenDevice.calls, 0)
        self.assertEqual((repo / "target.txt").read_bytes(), original)
        self.assertEqual(run(["git", "rev-parse", "HEAD"], repo), before_head)

    def _device_queue(self, apk: Path) -> ExecutionQueue:
        apk_hash = digest_bytes(apk.read_bytes())
        build = ExecutionTask(
            "B1", ExecutionTaskType.BUILD, "build", status=ExecutionTaskStatus.COMPLETED,
            payload={
                "build_result": {
                    "artifacts": [{
                        "path": str(apk.resolve()),
                        "relative_path": "out/app.apk",
                        "sha256": apk_hash,
                        "expected": True,
                        "verified": True,
                    }]
                }
            },
        )
        verify = ExecutionTask(
            "V1", ExecutionTaskType.VERIFY, "verify", status=ExecutionTaskStatus.COMPLETED,
            payload={"verification_result": {"success": True}},
        )
        device = ExecutionTask(
            "D1", ExecutionTaskType.DEVICE_VERIFY, "device",
            status=ExecutionTaskStatus.PENDING, requires_phone=True,
            payload={"requirements": ["Open the player and confirm the approved behavior."]},
        )
        return ExecutionQueue(goal="Device acceptance", tasks=[build, verify, device])

    def _fake_device_runner(self, captured: List[List[str]]):
        def fake(command: List[str], **_: Any) -> subprocess.CompletedProcess:
            captured.append(list(command))
            joined = " ".join(command)
            stdout = ""
            if command == ["adb", "devices"]:
                stdout = "List of devices attached\nSERIAL123\tdevice\n"
            elif "settings get global stay_on_while_plugged_in" in joined:
                stdout = "0\n"
            elif "settings get system screen_off_timeout" in joined:
                stdout = "60000\n"
            elif " install -r -t " in (" " + joined + " "):
                stdout = "Success\n"
            elif "dumpsys package" in joined:
                stdout = "Package [iad1tya.echo.music.debug]\nversionCode=516\n"
            elif "dumpsys window windows" in joined:
                stdout = "mCurrentFocus=Window{ iad1tya.echo.music.debug/MainActivity }\n"
            return subprocess.CompletedProcess(command, 0, stdout=stdout, stderr="")
        return fake

    @staticmethod
    def _fake_logcat_process_factory(crash: bool = False):
        class FakeProcess:
            def __init__(self, stdout_handle: Any) -> None:
                self.returncode = None
                if crash:
                    stdout_handle.write(
                        "07-29 23:00:00.000 100 100 E AndroidRuntime: FATAL EXCEPTION: main\n"
                        "07-29 23:00:00.001 100 100 E AndroidRuntime: Process: iad1tya.echo.music.debug, PID: 100\n"
                    )
                    stdout_handle.flush()
            def poll(self):
                return self.returncode
            def terminate(self):
                self.returncode = 0
            def wait(self, timeout: int | None = None):
                del timeout
                self.returncode = 0
                return 0
            def kill(self):
                self.returncode = -9

        def factory(*_: Any, **kwargs: Any):
            return FakeProcess(kwargs["stdout"])
        return factory

    def test_24_interactive_device_gate_requires_owner_note_and_restores_settings(self) -> None:
        apk = self.root / "app.apk"
        with zipfile.ZipFile(apk, "w") as archive:
            archive.writestr("AndroidManifest.xml", b"manifest")
            archive.writestr("classes.dex", b"dex")
        queue = self._device_queue(apk)
        captured: List[List[str]] = []
        answers = iter(["PASS", "Player opened and the approved behavior was visible."])

        class TestDevice(DeviceEngine):
            def find_adb(self) -> str:
                return "adb"

        engine = TestDevice(
            logs_dir=str(self.root / "device-success"),
            runner=self._fake_device_runner(captured),
            popen_factory=self._fake_logcat_process_factory(False),
            input_fn=lambda _: next(answers),
            print_fn=lambda *args, **kwargs: None,
        )
        result = engine.run_grouped_block(
            queue,
            configured_package="iad1tya.echo.music.debug",
            interactive=True,
        )
        self.assertTrue(result.success)
        self.assertTrue(result.restored)
        device_task = queue.get_task("D1")
        self.assertEqual(device_task.status, ExecutionTaskStatus.COMPLETED)
        commands = [" ".join(command) for command in captured]
        self.assertTrue(any("settings put global stay_on_while_plugged_in 0" in value for value in commands))
        self.assertTrue(any("settings put system screen_off_timeout 60000" in value for value in commands))

    def test_25_captured_app_crash_overrides_manual_device_pass_and_restores(self) -> None:
        apk = self.root / "crash-app.apk"
        with zipfile.ZipFile(apk, "w") as archive:
            archive.writestr("AndroidManifest.xml", b"manifest")
            archive.writestr("classes.dex", b"dex")
        queue = self._device_queue(apk)
        captured: List[List[str]] = []
        answers = iter(["PASS", "The screen initially looked correct."])

        class TestDevice(DeviceEngine):
            def find_adb(self) -> str:
                return "adb"

        engine = TestDevice(
            logs_dir=str(self.root / "device-crash"),
            runner=self._fake_device_runner(captured),
            popen_factory=self._fake_logcat_process_factory(True),
            input_fn=lambda _: next(answers),
            print_fn=lambda *args, **kwargs: None,
        )
        result = engine.run_grouped_block(
            queue,
            configured_package="iad1tya.echo.music.debug",
            interactive=True,
        )
        self.assertFalse(result.success)
        self.assertTrue(result.restored)
        self.assertEqual(queue.get_task("D1").status, ExecutionTaskStatus.FAILED)
        self.assertTrue(any("fatal marker" in failure.casefold() for failure in result.failures))

    def test_26_silent_gradle_process_obeys_real_wall_clock_timeout(self) -> None:
        project = self.root / "silent-gradle"
        project.mkdir()
        (project / "settings.gradle").write_text("rootProject.name='silent'\n", encoding="utf-8")
        if os.name == "nt":
            wrapper = project / "gradlew.bat"
            wrapper.write_text(
                "@echo off\r\n"
                + f'"{sys.executable}" -c "import time; time.sleep(5)"\r\n',
                encoding="utf-8",
            )
        else:
            wrapper = project / "gradlew"
            wrapper.write_text("#!/bin/sh\nsleep 5\n", encoding="utf-8")
            wrapper.chmod(0o755)
        engine = BuildEngine(
            str(project),
            logs_dir=str(self.root / "silent-build-logs"),
            timeout_seconds=1,
        )
        result = engine.run_gradle(["assembleSilent"], print_output=False)
        self.assertFalse(result.success)
        self.assertTrue(result.timed_out)
        self.assertLess(result.duration_seconds, 4.0)

    def test_27_windows_installer_launcher_avoids_trailing_backslash_argv_bug(self) -> None:
        launcher = (WORKSPACE_ROOT / "INSTALL_WORKSPACE_V6.cmd").read_text(encoding="utf-8")
        self.assertIn('python "%~dp0support\\install_entrypoint.py"', launcher)
        self.assertNotIn("--candidate-root", launcher)
        self.assertNotIn("--workspace-base", launcher)
        self.assertNotIn('set "CANDIDATE=%~dp0"', launcher)

        fake_script = (
            self.root / "Downloads" / "AI_ENGINEERING_WORKSPACE_V6_0_1"
            / "Agent" / "support" / "install_entrypoint.py"
        )
        fake_profile = self.root / "UserProfile"
        candidate, base = resolve_install_paths(
            script_file=fake_script,
            user_profile=fake_profile,
        )
        self.assertEqual(candidate, fake_script.resolve().parents[1])
        self.assertEqual(base, (fake_profile / "Documents" / "Evidence Collection on Agent").resolve())
        self.assertFalse(str(candidate).endswith("\\"))

        entrypoint = WORKSPACE_ROOT / "support" / "install_entrypoint.py"
        completed = subprocess.run(
            [sys.executable, str(entrypoint), "--help"],
            cwd=self.root,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=30,
            check=False,
        )
        self.assertEqual(completed.returncode, 0, completed.stdout)
        self.assertIn("Install AI Engineering Workspace v6 safely", completed.stdout)


    def test_28_crlf_selected_source_is_packaged_byte_exact(self) -> None:
        project = self.root / "crlf-analysis"
        source = project / "src/A.kt"
        source.parent.mkdir(parents=True)
        original = b"package demo\r\nclass A\r\n"
        source.write_bytes(original)
        item = analysis_runner.InventoryFile(
            key="project/src/A.kt",
            absolute_path=source,
            source_kind="project",
            relative_path="src/A.kt",
            size_bytes=len(original),
            modified_utc=datetime.now(timezone.utc).isoformat(),
        )
        selected = analysis_runner._read_selected([item])[0]
        destination_root = self.root / "crlf-package"
        copied = analysis_runner._copy_package_source(selected, destination_root)
        packaged = destination_root / copied
        self.assertEqual(packaged.read_bytes(), original)
        self.assertEqual(digest_bytes(packaged.read_bytes()), selected.sha256)

    def test_29_contract_preflight_uses_actual_crlf_target_bytes(self) -> None:
        repo = self.root / "crlf-contract"
        init_repo(
            repo,
            {
                "target.txt": "original content\r\n",
                "evidence.txt": "evidence contract\r\n",
            },
        )
        payload = contract_payload(repo)
        actual_before = digest_bytes((repo / "target.txt").read_bytes())
        self.assertEqual(payload["operations"][0]["expected_before_sha256"], actual_before)
        prepared = ExecutionContract.from_dict(payload).prepare(str(repo))
        with patched_workspace_logs(self.root / "logs-crlf"):
            status = self._engine(FixedReview(True)).run_desktop_tasks(str(repo), prepared.queue)
        self.assertEqual(status, "COMPLETED")
        self.assertEqual((repo / "target.txt").read_bytes(), b"final approved content\n")


    def test_30_bounded_candidate_discovery_preserves_complete_android_flow(self) -> None:
        project = self.root / "candidate-android"
        request = (WORKSPACE_ROOT / "examples/PHASE8_READ_ONLY_ANALYSIS_REQUEST.txt").read_text(encoding="utf-8")

        relevant = {
            "app/src/main/kotlin/com/music/echo/ui/utils/ShowMediaInfo.kt": (
                "package demo\nclass ShowMediaInfo { val bitrate = 1; val sampleRate = 2; "
                "val channelCount = 2; val bitDepth = 16; val fileSize = 3; val duration = 4 }\n"
            ),
            "app/src/main/kotlin/com/music/echo/ui/menu/SongMenu.kt": (
                "package demo\nfun songMenu() = ShowMediaInfo()\n"
            ),
            "app/src/main/kotlin/com/music/echo/localmedia/LocalSongScanner.kt": (
                "package demo\nclass LocalSongScanner { val codec = \"flac\"; val bitrate = 1; "
                "val sampleRate = 2; val channelCount = 2; val bitDepth = 24; "
                "val fileSize = 3; val duration = 4 }\n"
            ),
            "app/src/main/kotlin/com/music/echo/db/entities/SongEntity.kt": (
                "package demo\ndata class SongEntity(val duration: Long, val localPath: String)\n"
            ),
            "app/src/main/kotlin/com/music/echo/db/entities/FormatEntity.kt": (
                "package demo\ndata class FormatEntity(val format: String, val bitrate: Int, val sampleRate: Int)\n"
            ),
            "app/src/main/res/values/strings.xml": (
                "<resources><string name=\"media_info\">Technical information</string></resources>\n"
            ),
            "app/build.gradle.kts": "plugins { id(\"com.android.application\") }\n",
            "PROJECT_STATE.md": "# Project State\nLocal metadata technical-information work remains unresolved.\n",
            "KNOWLEDGE_BASE.md": "# Knowledge Base\nLocal songs use scanner and entities.\n",
            "INVESTIGATION_LOG.md": "# Investigation Log\nNo Phase 8 conclusion yet.\n",
            "CHANGELOG.md": "# Changelog\nPhase 7 closed.\n",
            "VISION.md": "# Vision\nPremium offline music player.\n",
            "WORKSPACE_SPECIFICATION.md": "# Workspace Specification\nEvidence first.\n",
        }
        for relative, text in relevant.items():
            write_text_exact(project / relative, text)

        for index in range(1000):
            write_text_exact(
                project / f"app/src/main/kotlin/com/music/echo/noise/Noise{index:04d}.kt",
                f"package noise\nclass Noise{index:04d}\n",
            )
        for locale in range(80):
            write_text_exact(
                project / f"app/src/main/res/values-x{locale:02d}/strings.xml",
                "<resources><string name=\"unrelated\">Noise</string></resources>\n",
            )

        inventory = analysis_runner._project_inventory(project)
        candidates = analysis_runner._build_selection_candidates(inventory, request)
        prompt = analysis_runner._selection_prompt(request, candidates, [])
        keys = {candidate.item.key for candidate in candidates}

        expected = {"project/" + relative for relative in relevant}
        self.assertTrue(expected.issubset(keys), sorted(expected - keys))
        self.assertLessEqual(len(candidates), analysis_runner.MAX_SELECTION_CANDIDATES)
        self.assertLessEqual(
            len(prompt.encode("utf-8")),
            analysis_runner.MAX_SELECTION_PROMPT_BYTES,
        )
        localized = [
            key for key in keys
            if "/res/values-" in key and key.endswith("/strings.xml")
        ]
        self.assertEqual(localized, [])

    def test_31_analysis_sends_bounded_candidates_not_full_inventory(self) -> None:
        project = self.root / "bounded-analysis"
        source = project / "src/TechnicalInfo.kt"
        write_text_exact(
            source,
            "package demo\nclass TechnicalInfo { val bitrate = 1; val sampleRate = 2 }\n",
        )
        for index in range(500):
            write_text_exact(
                project / f"src/noise/Noise{index:04d}.kt",
                f"package noise\nclass Noise{index:04d}\n",
            )

        client = QueueClient([
            {
                "summary": "Select the technical-information implementation.",
                "selected_files": [{
                    "key": "project/src/TechnicalInfo.kt",
                    "reason": "Contains the requested bitrate and sample-rate data.",
                }],
                "missing_evidence": [],
            },
            {
                "file_key": "project/src/TechnicalInfo.kt",
                "chunk_index": 1,
                "relevant": True,
                "facts": [{
                    "claim": "The file exposes bitrate and sample rate.",
                    "record_start": 2,
                    "record_end": 2,
                }],
                "referenced_symbols": [],
                "missing_evidence": ["The UI call site is not present in this chunk."],
            },
            {
                "status": "BLOCKED_MISSING_EVIDENCE",
                "summary": "The selected file does not prove its UI call site.",
                "evidence_claims": [],
                "target_operations": [],
                "missing_evidence": ["UI call-site evidence is missing."],
                "risks": [],
                "build": {"tasks": [], "expected_artifacts": []},
                "desktop_verification": [],
                "device_verification": [],
                "success_condition": "",
            },
        ])
        old_logs, old_root = analysis_runner.LOGS_ROOT, analysis_runner.WORKSPACE_ROOT
        analysis_runner.LOGS_ROOT = self.root / "bounded-analysis-logs"
        analysis_runner.WORKSPACE_ROOT = self.root / "bounded-workspace"
        try:
            result = analysis_runner.run_analysis(
                project_path=str(project),
                request="Investigate bitrate and sample rate technical information.",
                client=client,
                model_router=FakeRouter(),
            )
        finally:
            analysis_runner.LOGS_ROOT, analysis_runner.WORKSPACE_ROOT = old_logs, old_root

        first_prompt = client.prompts[0]
        self.assertIn("project/src/TechnicalInfo.kt", first_prompt)
        self.assertNotIn("project/src/noise/Noise0499.kt", first_prompt)
        self.assertLessEqual(
            len(first_prompt.encode("utf-8")),
            analysis_runner.MAX_SELECTION_PROMPT_BYTES,
        )
        with zipfile.ZipFile(Path(result["zip_path"])) as archive:
            full_inventory = json.loads(archive.read("01-inventory.json").decode("utf-8"))
            candidate_index = json.loads(archive.read("01-candidate-index.json").decode("utf-8"))
        self.assertGreater(len(full_inventory["files"]), candidate_index["candidate_count"])
        self.assertLessEqual(
            candidate_index["candidate_count"],
            analysis_runner.MAX_SELECTION_CANDIDATES,
        )

    def test_32_oversized_candidate_prompt_fails_before_model_call(self) -> None:
        candidates: List[analysis_runner.SelectionCandidate] = []
        for index in range(analysis_runner.MAX_SELECTION_CANDIDATES):
            path = self.root / f"very-long-{index}.kt"
            write_text_exact(path, "class X\n")
            item = analysis_runner.InventoryFile(
                key="project/" + ("x" * 700) + f"-{index}.kt",
                absolute_path=path,
                source_kind="project",
                relative_path=("x" * 700) + f"-{index}.kt",
                size_bytes=path.stat().st_size,
                modified_utc=datetime.now(timezone.utc).isoformat(),
            )
            candidates.append(
                analysis_runner.SelectionCandidate(
                    item=item,
                    score=1,
                    matched_terms=("technical",),
                    signals=("content:technical:1",),
                )
            )
        with self.assertRaisesRegex(analysis_runner.AnalysisError, "fail-closed limit"):
            analysis_runner._selection_prompt("Investigate technical information.", candidates, [])


    def test_33_exact_v602_phase8_inventory_regression_is_bounded_and_complete(self) -> None:
        fixture = json.loads(
            (WORKSPACE_ROOT / "examples/PHASE8_V602_FAILED_INVENTORY_REGRESSION.json").read_text(encoding="utf-8")
        )
        self.assertEqual(fixture["source_release"], "6.0.2")
        self.assertEqual(fixture["entry_count"], 1463)
        self.assertEqual(len(fixture["files"]), 1463)

        request = (WORKSPACE_ROOT / "examples/PHASE8_READ_ONLY_ANALYSIS_REQUEST.txt").read_text(encoding="utf-8")
        source_text = {
            "app/src/main/kotlin/com/music/echo/ui/utils/ShowMediaInfo.kt": (
                "class ShowMediaInfo { val bitrate = 1; val sampleRate = 2; "
                "val channelCount = 2; val bitDepth = 24; val fileSize = 3; val duration = 4 }\n"
            ),
            "app/src/main/kotlin/com/music/echo/ui/menu/SongMenu.kt": "fun menu() = ShowMediaInfo()\n",
            "app/src/main/kotlin/com/music/echo/localmedia/LocalSongScanner.kt": (
                "class LocalSongScanner { val codec = \"flac\"; val bitrate = 1; "
                "val sampleRate = 2; val channelCount = 2; val bitDepth = 24; "
                "val fileSize = 3; val duration = 4 }\n"
            ),
            "app/src/main/kotlin/com/music/echo/db/entities/SongEntity.kt": (
                "data class SongEntity(val duration: Long, val localPath: String)\n"
            ),
            "app/src/main/kotlin/com/music/echo/db/entities/FormatEntity.kt": (
                "data class FormatEntity(val format: String, val bitrate: Int, val sampleRate: Int)\n"
            ),
            "app/src/main/res/values/strings.xml": (
                "<resources><string name=\"media_info\">Technical information</string></resources>\n"
            ),
            "app/build.gradle.kts": "plugins { id(\"com.android.application\") }\n",
            "PROJECT_STATE.md": "Local technical metadata remains unresolved.\n",
            "KNOWLEDGE_BASE.md": "Scanner, entities, and UI evidence are required.\n",
            "INVESTIGATION_LOG.md": "No Phase 8 conclusion.\n",
            "CHANGELOG.md": "Phase 7 closed.\n",
            "VISION.md": "Premium offline player.\n",
            "WORKSPACE_SPECIFICATION.md": "Evidence first.\n",
        }

        root = self.root / "exact-v602-regression"
        items: List[analysis_runner.InventoryFile] = []
        for entry in fixture["files"]:
            relative = entry["relative_path"]
            source_kind = entry["source_kind"]
            path = root / source_kind / relative
            text = source_text.get(relative, "package irrelevant\nclass Placeholder\n")
            write_text_exact(path, text)
            items.append(
                analysis_runner.InventoryFile(
                    key=entry["key"],
                    absolute_path=path,
                    source_kind=source_kind,
                    relative_path=relative,
                    size_bytes=path.stat().st_size,
                    modified_utc=datetime.now(timezone.utc).isoformat(),
                )
            )

        candidates = analysis_runner._build_selection_candidates(items, request)
        prompt = analysis_runner._selection_prompt(request, candidates, [])
        keys = [candidate.item.key for candidate in candidates]
        required = [
            "project/app/src/main/kotlin/com/music/echo/localmedia/LocalSongScanner.kt",
            "project/app/src/main/kotlin/com/music/echo/ui/menu/SongMenu.kt",
            "project/app/build.gradle.kts",
            "project/app/src/main/kotlin/com/music/echo/ui/utils/ShowMediaInfo.kt",
            "project/app/src/main/kotlin/com/music/echo/db/entities/SongEntity.kt",
            "project/app/src/main/kotlin/com/music/echo/db/entities/FormatEntity.kt",
            "project/app/src/main/res/values/strings.xml",
            "project/PROJECT_STATE.md",
            "project/KNOWLEDGE_BASE.md",
            "project/INVESTIGATION_LOG.md",
            "project/CHANGELOG.md",
            "project/VISION.md",
            "project/WORKSPACE_SPECIFICATION.md",
        ]
        for key in required:
            self.assertIn(key, keys)
        self.assertEqual(len(candidates), analysis_runner.MAX_SELECTION_CANDIDATES)
        self.assertLessEqual(len(prompt.encode("utf-8")), analysis_runner.MAX_SELECTION_PROMPT_BYTES)
        self.assertFalse(
            any("/res/values-" in key and key.endswith("/strings.xml") for key in keys)
        )


    def test_34_exact_v610_failed_candidate_index_is_compacted_below_model_limit(self) -> None:
        fixture_path = WORKSPACE_ROOT / "examples/PHASE8_V610_FAILED_CANDIDATE_INDEX.json"
        fixture = json.loads(fixture_path.read_text(encoding="utf-8"))
        self.assertEqual(fixture["candidate_count"], 180)
        self.assertGreater(fixture_path.stat().st_size, analysis_runner.MAX_SELECTION_PROMPT_BYTES)

        candidates: List[analysis_runner.SelectionCandidate] = []
        for entry in fixture["files"]:
            relative = entry["relative_path"]
            item = analysis_runner.InventoryFile(
                key=entry["key"],
                absolute_path=self.root / "prompt-only" / relative,
                source_kind=entry["source_kind"],
                relative_path=relative,
                size_bytes=entry["size_bytes"],
                modified_utc=datetime.now(timezone.utc).isoformat(),
            )
            candidates.append(
                analysis_runner.SelectionCandidate(
                    item=item,
                    score=entry["score"],
                    matched_terms=tuple(entry["matched_terms"]),
                    signals=tuple(entry["signals"]),
                )
            )

        request = (
            WORKSPACE_ROOT / "examples/PHASE8_READ_ONLY_ANALYSIS_REQUEST.txt"
        ).read_text(encoding="utf-8")
        prompt = analysis_runner._selection_prompt(request, candidates, [])
        self.assertLessEqual(
            len(prompt.encode("utf-8")),
            analysis_runner.MAX_SELECTION_PROMPT_BYTES,
        )
        self.assertNotIn('"signals"', prompt)
        self.assertNotIn('"matched_terms"', prompt)
        self.assertIn(
            "project/app/src/main/kotlin/com/music/echo/ui/utils/ShowMediaInfo.kt",
            prompt,
        )

    def test_35_exact_v610_inventory_keeps_flow_and_suppresses_recursive_noise(self) -> None:
        fixture = json.loads(
            (
                WORKSPACE_ROOT
                / "examples/PHASE8_V610_FAILED_INVENTORY.json"
            ).read_text(encoding="utf-8")
        )
        self.assertEqual(len(fixture["files"]), 1467)
        request = (
            WORKSPACE_ROOT / "examples/PHASE8_READ_ONLY_ANALYSIS_REQUEST.txt"
        ).read_text(encoding="utf-8")

        source_text = {
            "app/src/main/kotlin/com/music/echo/ui/utils/ShowMediaInfo.kt":
                "class ShowMediaInfo { val bitrate = 1; val sampleRate = 2; val channelCount = 2 }\n",
            "app/src/main/kotlin/com/music/echo/ui/menu/SongMenu.kt":
                "fun menu() = ShowMediaInfo()\n",
            "app/src/main/kotlin/com/music/echo/localmedia/LocalSongScanner.kt":
                "class LocalSongScanner { val codec = \"flac\"; val bitDepth = 24 }\n",
            "app/src/main/kotlin/com/music/echo/db/entities/SongEntity.kt":
                "data class SongEntity(val duration: Long)\n",
            "app/src/main/kotlin/com/music/echo/db/entities/FormatEntity.kt":
                "data class FormatEntity(val format: String, val bitrate: Int)\n",
            "app/src/main/res/values/strings.xml":
                "<resources><string name=\"media_info\">Technical information</string></resources>\n",
            "app/build.gradle.kts":
                "plugins { id(\"com.android.application\") }\n",
        }
        root = self.root / "exact-v610-regression"
        items: List[analysis_runner.InventoryFile] = []
        for entry in fixture["files"]:
            relative = entry["relative_path"]
            source_kind = entry["source_kind"]
            path = root / source_kind / relative
            text = source_text.get(relative)
            if text is None:
                if path.suffix.casefold() in {".kt", ".java", ".py"}:
                    text = f"class {path.stem.replace('-', '_') or 'Placeholder'}\n"
                elif path.suffix.casefold() == ".xml":
                    text = "<resources></resources>\n"
                else:
                    text = "placeholder\n"
            write_text_exact(path, text)
            items.append(
                analysis_runner.InventoryFile(
                    key=entry["key"],
                    absolute_path=path,
                    source_kind=source_kind,
                    relative_path=relative,
                    size_bytes=entry["size_bytes"],
                    modified_utc=entry.get(
                        "modified_utc", datetime.now(timezone.utc).isoformat()
                    ),
                )
            )

        candidates = analysis_runner._build_selection_candidates(items, request)
        keys = [candidate.item.key for candidate in candidates]
        required = {
            "project/app/src/main/kotlin/com/music/echo/localmedia/LocalSongScanner.kt",
            "project/app/src/main/kotlin/com/music/echo/ui/menu/SongMenu.kt",
            "project/app/src/main/kotlin/com/music/echo/ui/utils/ShowMediaInfo.kt",
            "project/app/src/main/kotlin/com/music/echo/db/entities/SongEntity.kt",
            "project/app/src/main/kotlin/com/music/echo/db/entities/FormatEntity.kt",
            "project/app/src/main/res/values/strings.xml",
            "project/app/build.gradle.kts",
        }
        self.assertTrue(required.issubset(set(keys)), sorted(required - set(keys)))
        self.assertFalse(
            any(
                "/res/values-" in key.casefold() and key.casefold().endswith(".xml")
                for key in keys
            )
        )
        self.assertFalse(
            any("/workspace_logs/analysis/" in ("/" + key.casefold()) for key in keys)
        )
        prompt = analysis_runner._selection_prompt(request, candidates, [])
        self.assertLessEqual(
            len(prompt.encode("utf-8")),
            analysis_runner.MAX_SELECTION_PROMPT_BYTES,
        )

    def test_36_real_phase8_known_flow_size_is_accepted_and_chunked_completely(self) -> None:
        fixture = json.loads(
            (
                WORKSPACE_ROOT
                / "examples/PHASE8_V610_FAILED_INVENTORY.json"
            ).read_text(encoding="utf-8")
        )
        size_by_key = {entry["key"]: entry["size_bytes"] for entry in fixture["files"]}
        keys = [
            "project/app/src/main/kotlin/com/music/echo/localmedia/LocalSongScanner.kt",
            "project/app/src/main/kotlin/com/music/echo/ui/menu/SongMenu.kt",
            "project/app/src/main/kotlin/com/music/echo/ui/utils/ShowMediaInfo.kt",
            "project/app/src/main/kotlin/com/music/echo/db/entities/SongEntity.kt",
            "project/app/src/main/kotlin/com/music/echo/db/entities/FormatEntity.kt",
            "project/app/src/main/res/values/strings.xml",
            "project/app/build.gradle.kts",
            "project/PROJECT_STATE.md",
            "project/KNOWLEDGE_BASE.md",
            "project/INVESTIGATION_LOG.md",
            "project/CHANGELOG.md",
            "project/VISION.md",
            "project/WORKSPACE_SPECIFICATION.md",
        ]
        inventory: Dict[str, analysis_runner.InventoryFile] = {}
        for key in keys:
            size = size_by_key[key]
            relative = key.removeprefix("project/")
            path = self.root / "known-flow" / relative
            seed = "technical evidence line\n"
            text = (seed * ((size // len(seed)) + 2)).encode("utf-8")[:size].decode("utf-8")
            write_text_exact(path, text)
            inventory[key] = analysis_runner.InventoryFile(
                key=key,
                absolute_path=path,
                source_kind="project",
                relative_path=relative,
                size_bytes=size,
                modified_utc=datetime.now(timezone.utc).isoformat(),
            )

        response = {
            "selected_files": [
                {"key": key, "reason": "Required complete flow evidence."}
                for key in keys
            ]
        }
        errors, selected_items = analysis_runner._validate_selection(response, inventory)
        self.assertEqual(errors, [])
        total = sum(item.size_bytes for item in selected_items)
        self.assertEqual(total, 165325)
        self.assertGreater(total, 64 * 1024)
        selected = analysis_runner._read_selected(selected_items)
        chunks = [chunk for source in selected for chunk in analysis_runner._source_chunks(source)]
        self.assertLessEqual(len(chunks), analysis_runner.MAX_EVIDENCE_CHUNKS)
        for source in selected:
            self.assertEqual(
                "".join(chunk["text"] for chunk in analysis_runner._source_chunks(source)),
                source.text,
            )

    def test_37_chunk_ledger_reads_every_chunk_and_keeps_decision_prompt_bounded(self) -> None:
        selected: List[analysis_runner.SelectedSource] = []
        for index, size in enumerate((40000, 30000), start=1):
            path = self.root / "chunk-ledger" / f"File{index}.kt"
            text = ("technical evidence line\n" * 3000).encode("utf-8")[:size].decode("utf-8")
            write_text_exact(path, text)
            item = analysis_runner.InventoryFile(
                key=f"project/src/File{index}.kt",
                absolute_path=path,
                source_kind="project",
                relative_path=f"src/File{index}.kt",
                size_bytes=size,
                modified_utc=datetime.now(timezone.utc).isoformat(),
            )
            selected.append(
                analysis_runner.SelectedSource(
                    item=item,
                    sha256=digest_bytes(path.read_bytes()),
                    text=text,
                )
            )

        chunks = [chunk for source in selected for chunk in analysis_runner._source_chunks(source)]
        responses = [
            {
                "file_key": chunk["file_key"],
                "chunk_index": chunk["chunk_index"],
                "relevant": False,
                "facts": [],
                "referenced_symbols": [],
                "missing_evidence": [],
            }
            for chunk in chunks
        ]
        client = QueueClient(responses)
        ledger = analysis_runner._build_evidence_ledger(
            request="Investigate technical evidence.",
            selected=selected,
            client=client,
            model="fake-investigation",
            run_dir=self.root / "chunk-ledger-logs",
        )
        self.assertEqual(ledger["total_files"], 2)
        self.assertEqual(ledger["total_chunks"], len(chunks))
        self.assertEqual(len(client.prompts), len(chunks))
        prompt = analysis_runner._decision_prompt(
            "Investigate technical evidence.", selected, ledger, []
        )
        self.assertLessEqual(
            len(prompt.encode("utf-8")),
            analysis_runner.MAX_DECISION_PROMPT_BYTES,
        )

    def test_38_chunk_evidence_rejects_model_supplied_excerpt_and_bad_range(self) -> None:
        path = self.root / "bad-excerpt.kt"
        write_text_exact(path, "class ExactEvidence\n")
        item = analysis_runner.InventoryFile(
            key="project/bad-excerpt.kt",
            absolute_path=path,
            source_kind="project",
            relative_path="bad-excerpt.kt",
            size_bytes=path.stat().st_size,
            modified_utc=datetime.now(timezone.utc).isoformat(),
        )
        source = analysis_runner.SelectedSource(
            item=item,
            sha256=digest_bytes(path.read_bytes()),
            text=path.read_text(encoding="utf-8"),
        )
        chunk = analysis_runner._source_chunks(source)[0]
        errors = analysis_runner._validate_evidence_response(
            {
                "file_key": item.key,
                "chunk_index": 1,
                "relevant": True,
                "facts": [{
                    "claim": "Invented.",
                    "record_start": 2,
                    "record_end": 2,
                    "exact_excerpt": "class MissingEvidence",
                }],
                "referenced_symbols": [],
                "missing_evidence": [],
            },
            chunk,
        )
        self.assertTrue(any("unsupported fields" in error for error in errors))
        self.assertTrue(any("outside 1-1" in error for error in errors))


    def test_39_chunking_preserves_crlf_text_exactly(self) -> None:
        path = self.root / "chunk-crlf.kt"
        original = (b"class Evidence\r\n" * 2500)
        path.write_bytes(original)
        item = analysis_runner.InventoryFile(
            key="project/chunk-crlf.kt",
            absolute_path=path,
            source_kind="project",
            relative_path="chunk-crlf.kt",
            size_bytes=len(original),
            modified_utc=datetime.now(timezone.utc).isoformat(),
        )
        source = analysis_runner.SelectedSource(
            item=item,
            sha256=digest_bytes(original),
            text=original.decode("utf-8"),
        )
        chunks = analysis_runner._source_chunks(source)
        rebuilt = "".join(chunk["text"] for chunk in chunks).encode("utf-8")
        self.assertEqual(rebuilt, original)
        self.assertGreater(len(chunks), 1)
        self.assertTrue(all(len(chunk["text"].encode("utf-8")) <= analysis_runner.MAX_EVIDENCE_CHUNK_BYTES for chunk in chunks))


    def test_40_exact_v620_crlf_failure_uses_record_ranges_and_system_excerpts(self) -> None:
        fixture = (
            WORKSPACE_ROOT
            / "examples/PHASE8_V620_FAILURE_FIXTURE"
            / "project/app/src/main/kotlin/com/music/echo/localmedia/LocalSongScanner.kt"
        )
        original = fixture.read_bytes()
        self.assertEqual(
            digest_bytes(original),
            "BA5599FB1A4D0244170C998FC15B47A7C35337296BD5E1A1527B93FEEF785636",
        )
        self.assertIn(b"\r\n", original)

        item = analysis_runner.InventoryFile(
            key="project/app/src/main/kotlin/com/music/echo/localmedia/LocalSongScanner.kt",
            absolute_path=fixture,
            source_kind="project",
            relative_path="app/src/main/kotlin/com/music/echo/localmedia/LocalSongScanner.kt",
            size_bytes=len(original),
            modified_utc=datetime.now(timezone.utc).isoformat(),
        )
        source = analysis_runner.SelectedSource(
            item=item,
            sha256=digest_bytes(original),
            text=original.decode("utf-8"),
        )
        chunk = analysis_runner._source_chunks(source)[0]

        def record_for(needle: str) -> int:
            matches = [
                record["record_index"]
                for record in chunk["records"]
                if needle in record["text"]
            ]
            self.assertEqual(len(matches), 1, needle)
            return matches[0]

        bitrate_record = record_for("bitrate = 0,")
        sample_record = record_for("sampleRate = null,")
        duration_start = record_for(
            "durationSeconds = (cursor.getLong(durationIndex)"
        )
        duration_end = record_for(".toInt(),")

        response = {
            "file_key": item.key,
            "chunk_index": 1,
            "relevant": True,
            "facts": [
                {
                    "claim": "The scanner writes a zero bitrate placeholder.",
                    "record_start": bitrate_record,
                    "record_end": bitrate_record,
                },
                {
                    "claim": "The scanner writes a null sample-rate placeholder.",
                    "record_start": sample_record,
                    "record_end": sample_record,
                },
                {
                    "claim": "Duration milliseconds are converted to bounded seconds.",
                    "record_start": duration_start,
                    "record_end": duration_end,
                },
            ],
            "referenced_symbols": [
                "FormatEntity.bitrate",
                "FormatEntity.sampleRate",
                "MediaStore.Audio.Media.DURATION",
            ],
            "missing_evidence": [],
        }

        client = QueueClient([
            RuntimeError("synthetic first-attempt timeout"),
            response,
        ])
        ledger = analysis_runner._build_evidence_ledger(
            request=(
                WORKSPACE_ROOT
                / "examples/PHASE8_V620_FAILURE_FIXTURE/REQUEST.txt"
            ).read_text(encoding="utf-8"),
            selected=[source],
            client=client,
            model="fake-investigation",
            run_dir=self.root / "v620-exact-regression",
        )
        self.assertEqual(len(client.prompts), 2)
        facts = ledger["files"][0]["chunks"][0]["response"]["facts"]
        self.assertEqual(len(facts), 3)
        for fact in facts:
            excerpt_bytes = fact["exact_excerpt"].encode("utf-8")
            self.assertIn(excerpt_bytes, original)
            self.assertIn("\r\n", fact["exact_excerpt"])
            self.assertTrue(fact["fact_id"].startswith("F-"))
        self.assertNotIn("exact_excerpt", client.prompts[-1])
        self.assertIn("record_start", client.prompts[-1])

    def test_41_exact_v620_model_selection_is_completed_by_deterministic_coverage(self) -> None:
        fixture_root = WORKSPACE_ROOT / "examples/PHASE8_V620_FAILURE_FIXTURE"
        candidate_fixture = json.loads(
            (fixture_root / "01-candidate-index.json").read_text(encoding="utf-8")
        )
        selection_fixture = json.loads(
            (fixture_root / "02-selection.json").read_text(encoding="utf-8")
        )
        request = (fixture_root / "REQUEST.txt").read_text(encoding="utf-8")

        candidate_root = self.root / "v620-selection"
        candidates: List[analysis_runner.SelectionCandidate] = []
        items: Dict[str, analysis_runner.InventoryFile] = {}

        for entry in candidate_fixture["files"]:
            key = entry["key"]
            if key.startswith("project/"):
                relative = key.removeprefix("project/")
                exact_fixture = fixture_root / "project" / relative
                path = (
                    exact_fixture
                    if exact_fixture.is_file()
                    else candidate_root / "project" / relative
                )
                source_kind = "project"
            else:
                relative = key.removeprefix("workspace/")
                path = candidate_root / "workspace" / relative
                source_kind = "workspace_evidence"

            if not path.is_file():
                write_text_exact(path, f"placeholder for {key}\n")

            item = analysis_runner.InventoryFile(
                key=key,
                absolute_path=path,
                source_kind=source_kind,
                relative_path=relative,
                size_bytes=int(entry["size_bytes"]),
                modified_utc=datetime.now(timezone.utc).isoformat(),
            )
            items[key] = item
            candidates.append(
                analysis_runner.SelectionCandidate(
                    item=item,
                    score=int(entry["score"]),
                    matched_terms=tuple(entry.get("matched_terms", [])),
                    signals=tuple(entry.get("signals", [])),
                )
            )

        model_selected = [
            items[entry["key"]]
            for entry in selection_fixture["selection"]["selected_files"]
        ]
        expanded, additions = analysis_runner._expand_selection_for_coverage(
            request=request,
            selected_items=model_selected,
            candidates=candidates,
        )
        keys = {item.key for item in expanded}
        required = {
            "project/app/src/main/kotlin/com/music/echo/localmedia/LocalSongScanner.kt",
            "project/app/src/main/kotlin/com/music/echo/ui/menu/SongMenu.kt",
            "project/app/src/main/kotlin/com/music/echo/ui/utils/ShowMediaInfo.kt",
            "project/app/src/main/kotlin/com/music/echo/db/entities/SongEntity.kt",
            "project/app/src/main/kotlin/com/music/echo/db/entities/FormatEntity.kt",
            "project/app/src/main/res/values/strings.xml",
            "project/app/build.gradle.kts",
            "project/PROJECT_STATE.md",
            "project/KNOWLEDGE_BASE.md",
            "project/INVESTIGATION_LOG.md",
            "project/CHANGELOG.md",
            "project/VISION.md",
            "project/WORKSPACE_SPECIFICATION.md",
        }
        self.assertTrue(required.issubset(keys), sorted(required - keys))
        self.assertLessEqual(len(expanded), analysis_runner.MAX_SELECTED_FILES)
        self.assertLessEqual(
            sum(item.size_bytes for item in expanded),
            analysis_runner.MAX_SELECTED_BYTES,
        )
        added_keys = {entry["key"] for entry in additions}
        self.assertIn(
            "project/app/src/main/kotlin/com/music/echo/db/entities/FormatEntity.kt",
            added_keys,
        )
        self.assertIn(
            "project/app/src/main/kotlin/com/music/echo/ui/menu/SongMenu.kt",
            added_keys,
        )
        self.assertIn(
            "project/app/src/main/kotlin/com/music/echo/ui/utils/ShowMediaInfo.kt",
            added_keys,
        )

    def test_42_decision_fact_ids_materialize_exact_crlf_evidence(self) -> None:
        project = self.root / "decision-facts"
        path = project / "Target.kt"
        path.parent.mkdir(parents=True)
        original = b"class Target\r\n"
        path.write_bytes(original)
        item = analysis_runner.InventoryFile(
            key="project/Target.kt",
            absolute_path=path,
            source_kind="project",
            relative_path="Target.kt",
            size_bytes=len(original),
            modified_utc=datetime.now(timezone.utc).isoformat(),
        )
        selected = [
            analysis_runner.SelectedSource(
                item=item,
                sha256=digest_bytes(original),
                text=original.decode("utf-8"),
            )
        ]
        ledger = {
            "files": [{
                "key": item.key,
                "chunks": [{
                    "response": {
                        "facts": [{
                            "fact_id": "F-EXACT-CRLF",
                            "claim": "The target class exists.",
                            "file_line_start": 1,
                            "file_line_end": 1,
                            "exact_excerpt": "class Target\r\n",
                        }],
                        "missing_evidence": [],
                    }
                }],
            }]
        }
        decision = {
            "status": "READY_FOR_CONTRACT",
            "summary": "One existing target is grounded.",
            "evidence_claims": [{
                "claim": "The target class exists.",
                "fact_ids": ["F-EXACT-CRLF"],
            }],
            "target_operations": [{
                "operation": "replace_file",
                "relative_path": "Target.kt",
                "reason": "Bounded exact target.",
            }],
            "missing_evidence": [],
            "risks": ["Compile compatibility."],
            "build": {
                "tasks": ["assembleTest"],
                "expected_artifacts": ["out/app.jar"],
            },
            "desktop_verification": ["Compile and inspect artifact."],
            "device_verification": [],
            "success_condition": "GOAL_ACHIEVED after every exact gate passes.",
        }
        errors = analysis_runner._validate_decision(
            decision,
            selected,
            project.resolve(),
            ledger,
        )
        self.assertEqual(errors, [])
        materialized = analysis_runner._materialize_decision(decision, ledger)
        evidence = materialized["evidence_claims"][0]["evidence"][0]
        self.assertEqual(evidence["exact_excerpt"].encode("utf-8"), original)

    def test_43_launchers_release_agent_directory_before_pause(self) -> None:
        for relative in (
            "RUN_PHASE8_READ_ONLY_ANALYSIS.cmd",
            "START_WORKSPACE_V6.cmd",
        ):
            text = (WORKSPACE_ROOT / relative).read_text(encoding="ascii").casefold()
            self.assertIn("pushd", text)
            self.assertIn("popd", text)
            self.assertIn("pause", text)
            self.assertLess(text.index("popd"), text.index("pause"))


    def test_44_exact_phase8_read_only_path_completes_with_protocol_client(self) -> None:
        fixture_root = WORKSPACE_ROOT / "examples/PHASE8_V620_FAILURE_FIXTURE"
        project = self.root / "exact-phase8-project"
        shutil.copytree(fixture_root / "project", project)

        write_text_exact(
            project / "app/src/main/res/values/echo_strings.xml",
            "<resources><string name=\"technical_information\">Technical information</string></resources>\n",
        )
        write_text_exact(
            project / "app/schemas/com.music.echo.db.InternalDatabase/38.json",
            '{"entities":[{"tableName":"Format","fields":["bitrate","sampleRate"]}]}\n',
        )
        write_text_exact(
            project / "app/build/reports/dolby-validation-20260713/final-online-playback-logcat.txt",
            "historical runtime log with bitrate sample rate channel count codec metadata\n",
        )

        selection_fixture = json.loads(
            (fixture_root / "02-selection.json").read_text(encoding="utf-8")
        )
        model_selection = selection_fixture["selection"]
        request = (fixture_root / "REQUEST.txt").read_text(encoding="utf-8")
        before = {
            path.relative_to(project).as_posix(): digest_bytes(path.read_bytes())
            for path in project.rglob("*")
            if path.is_file()
        }

        class ExactProtocolClient:
            def __init__(self) -> None:
                self.prompts: List[str] = []
                self.last_structured_response_metadata: Dict[str, Any] = {}

            def structured_chat(
                self,
                messages: List[Dict[str, str]],
                **_: Any,
            ) -> str:
                prompt = messages[-1]["content"]
                self.prompts.append(prompt)
                if "UNDERSTAND source-selection gate" in prompt:
                    return json.dumps(model_selection)
                if "read-only evidence extraction gate" in prompt:
                    key = prompt.split("FILE KEY\n", 1)[1].split("\n", 1)[0]
                    chunk_index = int(
                        prompt.split("CHUNK\n", 1)[1].split(" of ", 1)[0]
                    )
                    return json.dumps(
                        {
                            "file_key": key,
                            "chunk_index": chunk_index,
                            "relevant": False,
                            "facts": [],
                            "referenced_symbols": [],
                            "missing_evidence": [],
                        }
                    )
                if "You are the DECIDE gate" in prompt:
                    return json.dumps(
                        {
                            "status": "BLOCKED_MISSING_EVIDENCE",
                            "summary": (
                                "Offline protocol replay intentionally provides no "
                                "semantic facts, so implementation remains blocked."
                            ),
                            "evidence_claims": [],
                            "target_operations": [],
                            "missing_evidence": [
                                "Semantic project evidence was intentionally omitted by the acceptance client."
                            ],
                            "risks": [],
                            "build": {"tasks": [], "expected_artifacts": []},
                            "desktop_verification": [],
                            "device_verification": [],
                            "success_condition": "",
                        }
                    )
                raise RuntimeError("Unexpected protocol prompt.")

        client = ExactProtocolClient()
        old_logs, old_root = analysis_runner.LOGS_ROOT, analysis_runner.WORKSPACE_ROOT
        analysis_runner.LOGS_ROOT = self.root / "exact-phase8-logs"
        analysis_runner.WORKSPACE_ROOT = self.root / "exact-phase8-workspace"
        try:
            result = analysis_runner.run_analysis(
                project_path=str(project),
                request=request,
                client=client,
                model_router=FakeRouter(),
            )
        finally:
            analysis_runner.LOGS_ROOT, analysis_runner.WORKSPACE_ROOT = old_logs, old_root

        self.assertEqual(result["result"]["decision"]["status"], "BLOCKED_MISSING_EVIDENCE")
        after = {
            path.relative_to(project).as_posix(): digest_bytes(path.read_bytes())
            for path in project.rglob("*")
            if path.is_file()
        }
        self.assertEqual(after, before)
        with zipfile.ZipFile(Path(result["zip_path"])) as archive:
            selection = json.loads(
                archive.read("02-selection.json").decode("utf-8")
            )
            keys = {entry["key"] for entry in selection["selected"]}
            self.assertIn(
                "project/app/src/main/kotlin/com/music/echo/db/entities/FormatEntity.kt",
                keys,
            )
            self.assertIn(
                "project/app/src/main/kotlin/com/music/echo/ui/utils/ShowMediaInfo.kt",
                keys,
            )
            self.assertIn(
                "project/app/build.gradle.kts",
                keys,
            )
            self.assertIn("03-evidence-ledger.json", archive.namelist())
            self.assertIn("03-analysis-result.json", archive.namelist())


    def test_45_worst_case_grounded_decision_prompt_stays_bounded(self) -> None:
        selected: List[analysis_runner.SelectedSource] = []
        for index in range(analysis_runner.MAX_SELECTED_FILES):
            relative = (
                "app/src/main/kotlin/com/music/echo/feature/"
                f"VeryLongGroundedFeatureFile{index:02d}.kt"
            )
            item = analysis_runner.InventoryFile(
                key="project/" + relative,
                absolute_path=self.root / relative,
                source_kind="project",
                relative_path=relative,
                size_bytes=analysis_runner.MAX_FILE_BYTES,
                modified_utc=datetime.now(timezone.utc).isoformat(),
            )
            selected.append(
                analysis_runner.SelectedSource(
                    item=item,
                    sha256="A" * 64,
                    text="",
                )
            )

        files: List[Dict[str, Any]] = []
        fact_number = 0
        for chunk_index in range(analysis_runner.MAX_EVIDENCE_CHUNKS):
            facts: List[Dict[str, Any]] = []
            for _ in range(analysis_runner.MAX_FACTS_PER_CHUNK):
                fact_number += 1
                facts.append(
                    {
                        "fact_id": f"F-{fact_number:020d}",
                        "claim": "C" * analysis_runner.MAX_FACT_CLAIM_CHARACTERS,
                        "file_line_start": 1,
                        "file_line_end": 2,
                        "exact_excerpt": (
                            "E" * analysis_runner.MAX_EXCERPT_CHARACTERS
                        ),
                    }
                )
            files.append(
                {
                    "key": selected[chunk_index % len(selected)].item.key,
                    "chunks": [
                        {
                            "response": {
                                "facts": facts,
                                "missing_evidence": [
                                    "M"
                                    * analysis_runner.MAX_MISSING_EVIDENCE_CHARACTERS
                                ],
                            }
                        }
                    ],
                }
            )

        ledger = {"files": files}
        request = "R" * 1600
        prompt = analysis_runner._decision_prompt(
            request,
            selected,
            ledger,
            [],
        )
        prompt_bytes = len(prompt.encode("utf-8"))
        self.assertLessEqual(
            prompt_bytes,
            analysis_runner.MAX_DECISION_PROMPT_BYTES,
        )
        self.assertLessEqual(prompt_bytes, 92 * 1024)


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(WorkspaceV6Acceptance)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    print("\nWORKSPACE V6 OFFLINE ACCEPTANCE: " + ("PASS" if result.wasSuccessful() else "FAIL"))
    raise SystemExit(0 if result.wasSuccessful() else 1)
