from __future__ import annotations

import json
import os
import stat
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from workspace.contracts import approval_phrase, load_contract, seal_contract
from workspace.errors import ContractError, EvidenceError, ProviderProtocolError, ScopeViolation
from workspace.io_utils import atomic_write_json, canonical_json_bytes, sha256_bytes, sha256_file
from workspace.models import ContractTarget, Fact, Phase, ProjectProfile, TaskRequest, Verdict
from workspace.orchestrator import WorkspaceOrchestrator
from workspace.repository import (
    GitRepository,
    apply_verified_targets_to_owner,
    create_isolated_snapshot,
    verify_contract_baseline,
)
from workspace.state_store import StateStore

from helpers import DEFAULT_BUILD_WRAPPER, init_repo, make_contract, run_git, write_python_build_wrapper
import test_orchestrator_integration as _orchestrator_tests


class CountingFixtureProvider(_orchestrator_tests.FixtureProvider):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.calls: dict[str, int] = {}

    def call_json(self, **kwargs):
        purpose = kwargs["purpose"]
        self.calls[purpose] = self.calls.get(purpose, 0) + 1
        return super().call_json(**kwargs)


class WorkspaceFixtureMixin:
    def fixture(self, root: Path, provider: _orchestrator_tests.FixtureProvider | None = None, *, adopt: bool = False):
        harness = _orchestrator_tests.OrchestratorIntegrationTests(methodName="test_complete_six_phase_flow_and_resume")
        return harness._fixture(root, provider, adopt=adopt)

    def start_ready(self, root: Path, provider: _orchestrator_tests.FixtureProvider | None = None):
        owner, config, profile, request, runtime, provider, router = self.fixture(root, provider)
        orchestrator = WorkspaceOrchestrator(config, router=router)
        state = orchestrator.start(profile, request)
        self.assertEqual(state.verdict, Verdict.READY_FOR_OWNER_APPROVAL.value, state.failure)
        contract = load_contract(state.contract_path)
        orchestrator.approve(state.task_id, approval_phrase(contract))
        return owner, config, profile, request, runtime, provider, router, orchestrator, state, contract


class GitBoundaryTests(unittest.TestCase, WorkspaceFixtureMixin):
    def test_branch_index_staged_tracked_and_untracked_drift_block_independently(self):
        scenarios = ["branch", "index", "staged", "tracked", "untracked"]
        for scenario in scenarios:
            with self.subTest(scenario=scenario), tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                owner, config, profile, request, runtime, provider, router, orchestrator, state, contract = self.start_ready(root)
                if scenario == "branch":
                    run_git(owner, "branch", "other")
                    run_git(owner, "checkout", "-q", "other")
                elif scenario == "index":
                    run_git(owner, "update-index", "--assume-unchanged", "app.txt")
                elif scenario == "staged":
                    (owner / "app.txt").write_text("staged drift\n")
                    run_git(owner, "add", "app.txt")
                elif scenario == "tracked":
                    (owner / "app.txt").write_text("tracked drift\n")
                elif scenario == "untracked":
                    (owner / "new-drift.txt").write_text("untracked drift\n")
                result = orchestrator.resume(state.task_id)
                self.assertEqual(result.verdict, Verdict.BLOCKED_CONTRACT_INVALID.value, result.failure)
                self.assertEqual(run_git(owner, "rev-parse", "HEAD"), GitRepository(owner).inspect().head)

    def test_verify_contract_baseline_checks_branch_and_index_even_when_status_matches(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            repo = init_repo(root, {"app.txt": "before\n"})
            baseline = repo.inspect()
            contract = make_contract(
                root,
                baseline_head=baseline.head,
                baseline_branch=baseline.branch,
                baseline_status_sha256=baseline.status_sha256,
                baseline_index_sha256=baseline.index_sha256,
            )
            run_git(root, "branch", "other")
            run_git(root, "checkout", "-q", "other")
            with self.assertRaises(ContractError):
                verify_contract_baseline(contract, repo.inspect())

            run_git(root, "checkout", "-q", baseline.branch)
            run_git(root, "update-index", "--assume-unchanged", "app.txt")
            current = repo.inspect()
            self.assertEqual(current.status_sha256, baseline.status_sha256)
            self.assertNotEqual(current.index_sha256, baseline.index_sha256)
            with self.assertRaises(ContractError):
                verify_contract_baseline(contract, current)

    def test_nested_repo_and_snapshot_boundaries_block_transactionally(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            owner = root / "owner"
            init_repo(owner, {"app.txt": "ok\n"})
            nested = owner / "nested"
            init_repo(nested, {"nested.txt": "bad\n"})
            destination = root / "snapshot"
            with self.assertRaises(ScopeViolation):
                create_isolated_snapshot(owner, destination, exclude_globs=[])
            self.assertFalse(destination.exists())

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            owner = root / "owner"
            init_repo(owner, {"a.txt": "a", "b.txt": "b"})
            destination = root / "snapshot"
            with self.assertRaises(ScopeViolation):
                create_isolated_snapshot(owner, destination, exclude_globs=[], max_files=1)
            self.assertFalse(destination.exists())
            with self.assertRaises(ScopeViolation):
                create_isolated_snapshot(owner, destination, exclude_globs=[], max_bytes=1)
            self.assertFalse(destination.exists())

    @unittest.skipIf(os.name == "nt", "Git mode-only semantics are disabled on typical Windows filesystems")
    def test_mode_only_adopt_is_explicitly_rejected_and_atomic_write_preserves_mode(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            repo = init_repo(root, {"app.txt": "same\n"})
            path = root / "app.txt"
            path.chmod(path.stat().st_mode | stat.S_IXUSR)
            self.assertTrue(repo.has_mode_change("app.txt"))
            profile = ProjectProfile(
                project_id="p",
                project_root=str(root),
                project_type="generic-git",
                source_roots=["."],
                document_paths=[],
                include_extensions=[".txt"],
                exclude_globs=[],
            )
            request = TaskRequest(
                task_id="t",
                project_id="p",
                goal="adopt",
                requested_roles=["source"],
                forbidden_scope=[],
                success_criteria=["done"],
                adopt_existing_paths=["app.txt"],
            )
            facts = [Fact("f", "k", 1, 1, "claim", "x")]
            decision = {
                "status": "READY_FOR_IMPLEMENTATION",
                "target_paths": ["app.txt"],
                "approved_paths": ["app.txt"],
                "risks": [],
                "desktop_checks": ["check"],
                "device_steps": [],
                "documentation_targets": [],
                "goal_achieved_condition": ["done"],
                "fact_ids": ["f"],
            }
            with self.assertRaises(ProviderProtocolError):
                WorkspaceOrchestrator._validate_decision(decision, profile, request, facts)

            before_mode = stat.S_IMODE(path.stat().st_mode)
            from workspace.io_utils import atomic_write_bytes
            atomic_write_bytes(path, b"changed\n")
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), before_mode)


class IntegrityTamperTests(unittest.TestCase, WorkspaceFixtureMixin):
    def test_state_run_context_and_input_tampering_block_before_resume(self):
        scenarios = ["state", "run-context", "profile", "request", "config"]
        for scenario in scenarios:
            with self.subTest(scenario=scenario), tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                owner, config, profile, request, runtime, provider, router = self.fixture(root)
                orchestrator = WorkspaceOrchestrator(config, router=router)
                state = orchestrator.start(profile, request)
                task_root = Path(state.task_root)
                if scenario == "state":
                    data = json.loads((task_root / "state.json").read_text())
                    data["current_phase"] = Phase.COMPLETED.value
                    (task_root / "state.json").write_text(json.dumps(data))
                elif scenario == "run-context":
                    data = json.loads((task_root / "run-context.json").read_text())
                    data["project_id"] = "tampered"
                    (task_root / "run-context.json").write_text(json.dumps(data))
                elif scenario == "profile":
                    data = json.loads((task_root / "inputs" / "project-profile.json").read_text())
                    data["project_root"] = str(root / "elsewhere")
                    (task_root / "inputs" / "project-profile.json").write_text(json.dumps(data))
                elif scenario == "request":
                    data = json.loads((task_root / "inputs" / "task-request.json").read_text())
                    data["goal"] = "tampered"
                    (task_root / "inputs" / "task-request.json").write_text(json.dumps(data))
                elif scenario == "config":
                    data = json.loads(config.read_text())
                    data["apply_verified_state"] = False
                    config.write_text(json.dumps(data))
                with self.assertRaises(EvidenceError):
                    WorkspaceOrchestrator(config, router=router).resume(state.task_id)
                self.assertEqual((owner / "app.txt").read_text(), "before\n")

    def test_contract_approval_candidate_manifest_facts_and_decision_tamper_block(self):
        scenarios = ["contract", "approval", "candidate", "manifest", "facts", "decision"]
        for scenario in scenarios:
            with self.subTest(scenario=scenario), tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                owner, config, profile, request, runtime, provider, router, orchestrator, state, contract = self.start_ready(root)
                task_root = Path(state.task_root)
                if scenario == "contract":
                    data = json.loads(Path(state.contract_path).read_text())
                    data["rollback_policy"] = "tampered"
                    Path(state.contract_path).write_text(json.dumps(data))
                elif scenario == "approval":
                    path = task_root / "approval" / "owner-approval.json"
                    data = json.loads(path.read_text())
                    data["typed_phrase_sha256"] = "0" * 64
                    path.write_text(json.dumps(data))
                elif scenario == "candidate":
                    target = next(item for item in contract.targets if item.candidate_relpath)
                    (task_root / "candidate" / target.candidate_relpath).write_text("tampered\n")
                elif scenario == "manifest":
                    path = task_root / "evidence" / "selection_manifest.json"
                    data = json.loads(path.read_text())
                    data["inventory_count"] += 1
                    path.write_text(json.dumps(data))
                elif scenario == "facts":
                    path = task_root / "evidence" / "facts.json"
                    data = json.loads(path.read_text())
                    data[0]["claim"] = "tampered"
                    path.write_text(json.dumps(data))
                elif scenario == "decision":
                    path = task_root / "decision" / "decision.json"
                    data = json.loads(path.read_text())
                    data["risks"].append("tampered")
                    path.write_text(json.dumps(data))
                result = orchestrator.resume(state.task_id)
                self.assertIn(
                    result.verdict,
                    {Verdict.BLOCKED_CONTRACT_INVALID.value, Verdict.BLOCKED_MISSING_EVIDENCE.value},
                    result.failure,
                )
                self.assertEqual((owner / "app.txt").read_text(), "before\n")

    def test_approval_is_idempotent_but_wrong_second_phrase_never_rewrites_it(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            owner, config, profile, request, runtime, provider, router = self.fixture(root)
            orchestrator = WorkspaceOrchestrator(config, router=router)
            state = orchestrator.start(profile, request)
            contract = load_contract(state.contract_path)
            first = orchestrator.approve(state.task_id, approval_phrase(contract))
            approval = Path(first.approval_path)
            before = approval.read_bytes()
            second = orchestrator.approve(state.task_id, "wrong phrase")
            self.assertEqual(second.approval_path, first.approval_path)
            self.assertEqual(approval.read_bytes(), before)


class ClosureRollbackTests(unittest.TestCase):
    def _closure_fixture(self, root: Path):
        owner = root / "owner"
        repo = init_repo(owner, {
            "a.txt": "a-before\n",
            "b.txt": "b-before\n",
            "delete.txt": "delete-before\n",
            "staged.txt": "staged-base\n",
            "unstaged.txt": "unstaged-base\n",
        })
        (owner / "staged.txt").write_bytes(b"staged-owner\n")
        run_git(owner, "add", "staged.txt")
        (owner / "unstaged.txt").write_bytes(b"unstaged-owner\n")
        (owner / "untracked.txt").write_bytes(b"untracked-owner\n")
        baseline = repo.inspect()
        execution = root / "execution"
        create_isolated_snapshot(owner, execution, exclude_globs=[])
        (execution / "a.txt").write_bytes(b"a-after\n")
        (execution / "b.txt").write_bytes(b"b-after\n")
        (execution / "delete.txt").unlink()
        (execution / "created" / "new.txt").parent.mkdir(parents=True)
        (execution / "created" / "new.txt").write_bytes(b"new-after\n")
        targets = [
            ContractTarget("a.txt", "MODIFY", sha256_bytes(b"a-before\n"), "files/a.txt", sha256_bytes(b"a-after\n"), ["f"]),
            ContractTarget("b.txt", "MODIFY", sha256_bytes(b"b-before\n"), "files/b.txt", sha256_bytes(b"b-after\n"), ["f"]),
            ContractTarget("delete.txt", "DELETE", sha256_bytes(b"delete-before\n"), None, None, ["f"]),
            ContractTarget("created/new.txt", "CREATE", None, "files/created/new.txt", sha256_bytes(b"new-after\n"), ["f"]),
        ]
        contract = make_contract(
            owner,
            targets=targets,
            baseline_head=baseline.head,
            baseline_branch=baseline.branch,
            baseline_status_sha256=baseline.status_sha256,
            baseline_index_sha256=baseline.index_sha256,
        )
        return owner, repo, baseline, execution, contract

    def test_every_owner_write_index_commit_ref_and_receipt_boundary_rolls_back_exactly(self):
        checkpoints = [
            "after_owner_target_write",
            "after_temp_index_target",
            "after_commit_object",
            "after_ref_update",
            "after_real_index_reset",
            "after_closure_post_state",
        ]
        for checkpoint in checkpoints:
            with self.subTest(checkpoint=checkpoint), tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                owner, repo, baseline, execution, contract = self._closure_fixture(root)
                fired = False

                def inject(name, details):
                    nonlocal fired
                    if name == checkpoint and not fired:
                        fired = True
                        raise KeyboardInterrupt(f"injected at {name}")

                with self.assertRaises(KeyboardInterrupt):
                    apply_verified_targets_to_owner(
                        owner,
                        execution,
                        contract,
                        baseline,
                        commit_message="verified target",
                        rollback_journal_root=root / "journal",
                        fault_injector=inject,
                    )
                self.assertTrue(fired)
                self.assertEqual(repo.inspect(), baseline)
                self.assertEqual((owner / "a.txt").read_bytes(), b"a-before\n")
                self.assertEqual((owner / "b.txt").read_bytes(), b"b-before\n")
                self.assertEqual((owner / "delete.txt").read_bytes(), b"delete-before\n")
                self.assertFalse((owner / "created" / "new.txt").exists())
                self.assertEqual((owner / "staged.txt").read_text(), "staged-owner\n")
                self.assertEqual((owner / "unstaged.txt").read_text(), "unstaged-owner\n")
                self.assertEqual((owner / "untracked.txt").read_text(), "untracked-owner\n")


class ResumeAndLearnTests(unittest.TestCase, WorkspaceFixtureMixin):
    def test_interruptions_after_each_prelearn_phase_resume_without_repeating_completed_provider_work(self):
        boundaries = [
            Phase.UNDERSTAND.value,
            Phase.DECIDE.value,
            Phase.EXECUTE.value,
            Phase.BUILD_VERIFY.value,
            Phase.EVALUATE.value,
        ]
        for boundary in boundaries:
            with self.subTest(boundary=boundary), tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                provider = CountingFixtureProvider()
                owner, config, profile, request, runtime, provider, router = self.fixture(root, provider)
                orchestrator = WorkspaceOrchestrator(config, router=router)
                original = StateStore.mark_phase_complete
                fired = False

                def interrupting(store, state, phase, next_phase):
                    nonlocal fired
                    original(store, state, phase, next_phase)
                    if phase == boundary and not fired:
                        fired = True
                        raise KeyboardInterrupt(f"interrupt after {phase}")

                if boundary in {Phase.UNDERSTAND.value, Phase.DECIDE.value}:
                    with patch.object(StateStore, "mark_phase_complete", new=interrupting):
                        interrupted = orchestrator.start(profile, request)
                else:
                    ready = orchestrator.start(profile, request)
                    contract = load_contract(ready.contract_path)
                    orchestrator.approve(ready.task_id, approval_phrase(contract))
                    with patch.object(StateStore, "mark_phase_complete", new=interrupting):
                        interrupted = orchestrator.resume(ready.task_id)
                self.assertTrue(fired)
                self.assertEqual(interrupted.verdict, Verdict.INTERRUPTED_RESUMABLE.value)
                counts_at_interrupt = dict(provider.calls)
                restarted = WorkspaceOrchestrator(config, router=router)
                resumed = restarted.resume(interrupted.task_id)
                if resumed.verdict == Verdict.READY_FOR_OWNER_APPROVAL.value:
                    contract = load_contract(resumed.contract_path)
                    restarted.approve(resumed.task_id, approval_phrase(contract))
                    resumed = restarted.resume(resumed.task_id)
                self.assertEqual(resumed.verdict, Verdict.GOAL_ACHIEVED.value, resumed.failure)
                if boundary == Phase.UNDERSTAND.value:
                    self.assertEqual(provider.calls.get("selection", 0), counts_at_interrupt.get("selection", 0))
                    self.assertEqual(provider.calls.get("facts", 0), counts_at_interrupt.get("facts", 0))
                elif boundary == Phase.DECIDE.value:
                    for purpose in ("selection", "facts", "decision", "implementation"):
                        self.assertEqual(provider.calls.get(purpose, 0), counts_at_interrupt.get(purpose, 0))
                self.assertEqual((owner / "app.txt").read_text(), "after\n")

    def test_learn_bundle_failure_rolls_back_then_resumes_without_duplicate_reachable_commit(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            provider = CountingFixtureProvider()
            owner, config, profile, request, runtime, provider, router, orchestrator, state, contract = self.start_ready(root, provider)
            baseline_head = run_git(owner, "rev-parse", "HEAD")
            with patch("workspace.orchestrator.create_evidence_bundle", side_effect=OSError("injected bundle failure")):
                failed = orchestrator.resume(state.task_id)
            self.assertEqual(failed.verdict, Verdict.FAILED_AND_ROLLED_BACK.value, failed.failure)
            self.assertEqual(run_git(owner, "rev-parse", "HEAD"), baseline_head)
            self.assertEqual((owner / "app.txt").read_text(), "before\n")
            counts = dict(provider.calls)
            completed = WorkspaceOrchestrator(config, router=router).resume(state.task_id)
            self.assertEqual(completed.verdict, Verdict.GOAL_ACHIEVED.value, completed.failure)
            self.assertEqual(run_git(owner, "rev-list", "--count", f"{baseline_head}..HEAD"), "1")
            self.assertEqual(provider.calls, counts)

    def test_hard_kill_after_owner_commit_is_rolled_back_before_safe_reclosure(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            provider = CountingFixtureProvider()
            owner, config, profile, request, runtime, provider, router, orchestrator, state, contract = self.start_ready(root, provider)
            original = StateStore.mark_phase_complete
            fired = False

            def interrupt_after_evaluate(store, current_state, phase, next_phase):
                nonlocal fired
                original(store, current_state, phase, next_phase)
                if phase == Phase.EVALUATE.value and not fired:
                    fired = True
                    raise KeyboardInterrupt("stop before learn")

            with patch.object(StateStore, "mark_phase_complete", new=interrupt_after_evaluate):
                interrupted = orchestrator.resume(state.task_id)
            self.assertEqual(interrupted.current_phase, Phase.LEARN.value)
            baseline = GitRepository(owner).inspect()
            # baseline for closure is the task's original owner state, not the current identical inspect object.
            from workspace.models import TaskState
            task_state = StateStore(Path(interrupted.task_root) / "state.json").load()
            from workspace.repository import GitState
            sealed_baseline = GitState(**task_state.baseline)
            execution = Path(task_state.execution["execution_root"])
            journal = Path(task_state.task_root) / "closure" / "rollback-journal"
            first_commit = apply_verified_targets_to_owner(
                owner,
                execution,
                contract,
                sealed_baseline,
                commit_message="fixture-task: Change fixture source and prove build",
                rollback_journal_root=journal,
            )
            self.assertEqual(run_git(owner, "rev-parse", "HEAD"), first_commit)
            # State intentionally still says LEARN with no closure receipt: equivalent to process death.
            completed = WorkspaceOrchestrator(config, router=router).resume(state.task_id)
            self.assertEqual(completed.verdict, Verdict.GOAL_ACHIEVED.value, completed.failure)
            self.assertEqual(run_git(owner, "rev-list", "--count", f"{sealed_baseline.head}..HEAD"), "1")
            self.assertEqual((owner / "app.txt").read_text(), "after\n")

    def test_completed_resume_is_idempotent_and_tampered_bundle_is_quarantined_then_rebuilt(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            provider = CountingFixtureProvider()
            owner, config, profile, request, runtime, provider, router, orchestrator, state, contract = self.start_ready(root, provider)
            completed = orchestrator.resume(state.task_id)
            self.assertEqual(completed.verdict, Verdict.GOAL_ACHIEVED.value, completed.failure)
            head = run_git(owner, "rev-parse", "HEAD")
            archive = runtime / "evidence_bundles" / "fixture-task.zip"
            archive_hash = sha256_file(archive)
            counts = dict(provider.calls)
            for _ in range(3):
                again = WorkspaceOrchestrator(config, router=router).resume(state.task_id)
                self.assertEqual(again.verdict, Verdict.GOAL_ACHIEVED.value, again.failure)
            self.assertEqual(run_git(owner, "rev-parse", "HEAD"), head)
            self.assertEqual(sha256_file(archive), archive_hash)
            self.assertEqual(provider.calls, counts)

            archive.write_bytes(archive.read_bytes() + b"tamper")
            blocked = WorkspaceOrchestrator(config, router=router).resume(state.task_id)
            self.assertEqual(blocked.current_phase, Phase.LEARN.value)
            self.assertNotEqual(blocked.verdict, Verdict.GOAL_ACHIEVED.value)
            repaired = WorkspaceOrchestrator(config, router=router).resume(state.task_id)
            self.assertEqual(repaired.verdict, Verdict.GOAL_ACHIEVED.value, repaired.failure)
            quarantines = list((runtime / "evidence_bundles" / "quarantine").glob("fixture-task-*"))
            self.assertEqual(len(quarantines), 1)
            self.assertTrue(archive.is_file())


class DocumentationSafetyTests(unittest.TestCase):
    def test_decision_requires_exact_configured_document_target(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            init_repo(root, {"app.txt": "x", "PROJECT_STATE.md": "old"})
            profile = ProjectProfile(
                project_id="p",
                project_root=str(root),
                project_type="generic-git",
                source_roots=["."],
                document_paths=["PROJECT_STATE.md"],
                include_extensions=[".txt", ".md"],
                exclude_globs=[],
            )
            request = TaskRequest(
                task_id="t",
                project_id="p",
                goal="docs",
                requested_roles=["source"],
                forbidden_scope=[],
                success_criteria=["done"],
                allow_project_documentation=True,
            )
            facts = [Fact("f", "k", 1, 1, "claim", "x")]
            base = {
                "status": "READY_FOR_IMPLEMENTATION",
                "target_paths": ["app.txt", "PROJECT_STATE.md"],
                "approved_paths": ["app.txt", "PROJECT_STATE.md"],
                "risks": [],
                "desktop_checks": ["check"],
                "device_steps": [],
                "goal_achieved_condition": ["done"],
                "fact_ids": ["f"],
            }
            for docs in ([], ["OTHER.md"], ["PROJECT_STATE.md", "OTHER.md"]):
                decision = dict(base)
                decision["documentation_targets"] = docs
                with self.assertRaises(ProviderProtocolError):
                    WorkspaceOrchestrator._validate_decision(decision, profile, request, facts)
            decision = dict(base)
            decision["documentation_targets"] = ["PROJECT_STATE.md"]
            validated = WorkspaceOrchestrator._validate_decision(decision, profile, request, facts)
            self.assertEqual(validated["documentation_targets"], ["PROJECT_STATE.md"])


if __name__ == "__main__":
    unittest.main()
