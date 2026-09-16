from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path

from workspace.contracts import (
    approval_phrase,
    apply_line_edits,
    load_contract,
    load_contract_for_rejection,
    seal_contract,
    validate_contract,
)
from workspace.errors import ContractError, ProviderProtocolError
from workspace.io_utils import atomic_write_json, sha256_bytes
from workspace.models import (
    ArtifactSpec,
    ContractTarget,
    DeviceStep,
    Fact,
    LineEdit,
    ProjectProfile,
    SealedContract,
    TaskRequest,
)
from workspace.orchestrator import WorkspaceOrchestrator, _SUPPORTED_DEVICE_ACTIONS
from workspace.protocol import (
    bounded_implementation_target,
    decision_response_contract,
    exact_diagnostic_removal_lines,
    implementation_response_contract,
    seal_implementation_line_edits,
)
from workspace.providers import _validate_response_contract


from workspace.models import Verdict
from workspace.repository import GitRepository
import test_orchestrator_integration as integration_fixture

_GOAL = (
    "Modify only MainActivity.kt to remove the temporary high-refresh-rate Log.d diagnostic "
    "while preserving the existing Collector Mode and Online Home navigation correction and every unrelated byte."
)
_DEVICE_CRITERION = (
    "Grouped device verification proves embedded local artwork across list/album/player and restart persistence, "
    "multichannel EAC3/EAC3-JOC playback without the prior equalizer format rejection, Collector Mode and Online Home "
    "switching without crash, and no fatal exception or ANR. Missing exact test media, navigation, or expected "
    "observations blocks rather than guesses."
)
_SOURCE = (
    "fun screen() {\r\n"
    "    LaunchedEffect(enableHighRefreshRate) {\r\n"
    "        window.attributes = params\r\n"
    '        Log.d("EchoMusic", "Applied high refresh rate setting: $enableHighRefreshRate")\r\n'
    "    }\r\n"
    "    val darkTheme = true\r\n"
    "}\r\n"
)


class Gate4ContractSemanticTests(unittest.TestCase):
    def test_exact_diagnostic_policy_selects_only_the_log_line(self):
        self.assertEqual(exact_diagnostic_removal_lines(_GOAL, _SOURCE), [4])
        target = bounded_implementation_target(
            {
                "path": "MainActivity.kt",
                "exists": True,
                "before_sha256": sha256_bytes(_SOURCE.encode("utf-8")),
                "encoding": "utf-8",
                "text": _SOURCE,
            },
            _GOAL,
            [Fact("fact-1", "key", 1, 7, "Temporary Log.d diagnostic exists.", "a" * 64)],
        )
        self.assertEqual(
            target["controller_exact_edit_policy"],
            {
                "mode": "DELETE_EXACT_DIAGNOSTIC_LINES",
                "line_numbers": [4],
                "replacement_text": "",
            },
        )

    def test_exact_contract_rejects_the_real_destructive_4_to_5_shape(self):
        before = sha256_bytes(_SOURCE.encode("utf-8"))
        contract = implementation_response_contract(
            "MainActivity.kt",
            {"fact-1"},
            target_exists=True,
            before_sha256=before,
            adopt_authorized=False,
            exact_delete_line_numbers=[4],
        )
        bad = {
            "changes": [{
                "path": "MainActivity.kt",
                "action": "MODIFY",
                "before_sha256": before,
                "rationale_fact_ids": ["fact-1"],
                "line_edits": [{
                    "start_line": 4,
                    "end_line": 5,
                    "replacement_text": "",
                }],
            }]
        }
        with self.assertRaises(ProviderProtocolError):
            _validate_response_contract(bad, contract)

    def test_sealer_rejects_adjacent_structural_brace(self):
        before = sha256_bytes(_SOURCE.encode("utf-8"))
        bad = {
            "changes": [{
                "path": "MainActivity.kt",
                "action": "MODIFY",
                "before_sha256": before,
                "rationale_fact_ids": ["fact-1"],
                "line_edits": [{
                    "start_line": 4,
                    "end_line": 5,
                    "replacement_text": "",
                }],
            }]
        }
        with self.assertRaisesRegex(ProviderProtocolError, "one exact controller-authorized line"):
            seal_implementation_line_edits(
                bad,
                "MainActivity.kt",
                _SOURCE.encode("utf-8"),
                exact_delete_line_numbers=[4],
            )

    def test_exact_log_deletion_preserves_closing_brace_and_expected_hash(self):
        before = _SOURCE.encode("utf-8")
        region = b'        Log.d("EchoMusic", "Applied high refresh rate setting: $enableHighRefreshRate")\r\n'
        sealed = seal_implementation_line_edits(
            {
                "changes": [{
                    "path": "MainActivity.kt",
                    "action": "MODIFY",
                    "before_sha256": sha256_bytes(before),
                    "rationale_fact_ids": ["fact-1"],
                    "line_edits": [{
                        "start_line": 4,
                        "end_line": 4,
                        "replacement_text": "",
                    }],
                }]
            },
            "MainActivity.kt",
            before,
            exact_delete_line_numbers=[4],
        )
        edit = sealed["changes"][0]["line_edits"][0]
        self.assertEqual(edit["expected_region_sha256"], sha256_bytes(region))
        after = apply_line_edits(
            before,
            [LineEdit(4, 4, edit["expected_region_sha256"], "")],
        )
        self.assertNotIn(b"Log.d", after)
        self.assertIn(b"    }\r\n    val darkTheme", after)
        self.assertEqual(
            sha256_bytes(after),
            sha256_bytes(before.replace(region, b"")),
        )

    def test_decision_contract_rejects_truncated_owner_success_criterion(self):
        contract = decision_response_contract(
            ["fact-1"],
            ["MainActivity.kt"],
            [],
            ["launch_activity", "manual_observation"],
            [_DEVICE_CRITERION],
        )
        base = {
            "status": "READY_FOR_IMPLEMENTATION",
            "target_paths": ["MainActivity.kt"],
            "approved_paths": ["MainActivity.kt"],
            "risks": [],
            "desktop_checks": ["Build succeeds."],
            "device_steps": [],
            "documentation_targets": [],
            "goal_achieved_condition": [_DEVICE_CRITERION],
            "fact_ids": ["fact-1"],
            "blockers": [],
        }
        _validate_response_contract(base, contract)
        bad = dict(base)
        bad["goal_achieved_condition"] = [_DEVICE_CRITERION[:-6]]
        with self.assertRaises(ProviderProtocolError):
            _validate_response_contract(bad, contract)

    def test_controller_device_plan_carries_exact_owner_criterion(self):
        # The autonomous Echo action is controller-owned. It must never enter
        # the model-authored decision action enum or alter the sealed decision
        # request packet.
        self.assertNotIn("echo_autonomous_verification", _SUPPORTED_DEVICE_ACTIONS)

        request = TaskRequest(
            task_id="task",
            project_id="echo-music",
            goal="goal",
            requested_roles=["source"],
            forbidden_scope=[],
            success_criteria=[_DEVICE_CRITERION],
            require_device=True,
        )
        profile = ProjectProfile(
            project_id="echo-music",
            project_root=".",
            project_type="android-existing",
            source_roots=["app"],
            document_paths=[],
            include_extensions=[".kt"],
            exclude_globs=[],
            launcher_activity="pkg/.MainActivity",
        )
        steps = WorkspaceOrchestrator._controller_device_steps(
            request,
            profile,
            [{"action": "launch_activity", "args": {}, "required": True}],
        )
        self.assertEqual([step.action for step in steps], ["launch_activity", "echo_autonomous_verification"])
        self.assertEqual(steps[0].args["component"], "pkg/.MainActivity")
        self.assertEqual(steps[1].args["criteria"], [_DEVICE_CRITERION])
        self.assertEqual(steps[1].args["component"], "pkg/.MainActivity")

    def test_contract_rejects_device_criterion_without_manual_observation(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            target = ContractTarget(
                path="MainActivity.kt",
                action="MODIFY",
                before_sha256="a" * 64,
                candidate_relpath="files/MainActivity.kt",
                after_sha256="b" * 64,
                rationale_fact_ids=["fact-1"],
            )
            contract = SealedContract(
                protocol_version="7",
                contract_id="contract",
                task_id="task",
                project_id="echo-music",
                project_root=str(root),
                baseline_head="c" * 40,
                baseline_branch="master",
                baseline_status_sha256="d" * 64,
                baseline_index_sha256="e" * 64,
                evidence_manifest_sha256="f" * 64,
                facts_sha256="1" * 64,
                decision_sha256="2" * 64,
                targets=[target],
                approved_paths=["MainActivity.kt"],
                build_wrapper="gradlew.bat",
                build_tasks=["assemble"],
                artifacts=[ArtifactSpec("app.apk")],
                desktop_checks=["Build succeeds."],
                device_steps=[DeviceStep("launch_activity", {"component": "pkg/.Main"}, True)],
                require_device=True,
                documentation_targets=[],
                rollback_policy="Rollback.",
                goal_achieved_condition=[_DEVICE_CRITERION],
            )
            seal_contract(contract)
            with self.assertRaisesRegex(ContractError, "autonomous verification steps"):
                validate_contract(contract)


    def test_rejection_loader_accepts_exact_sealed_semantically_invalid_contract(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            target = ContractTarget(
                path="MainActivity.kt",
                action="MODIFY",
                before_sha256="a" * 64,
                candidate_relpath="files/MainActivity.kt",
                after_sha256="b" * 64,
                rationale_fact_ids=["fact-1"],
            )
            contract = SealedContract(
                protocol_version="7",
                contract_id="contract",
                task_id="task",
                project_id="echo-music",
                project_root=str(root),
                baseline_head="c" * 40,
                baseline_branch="master",
                baseline_status_sha256="d" * 64,
                baseline_index_sha256="e" * 64,
                evidence_manifest_sha256="f" * 64,
                facts_sha256="1" * 64,
                decision_sha256="2" * 64,
                targets=[target],
                approved_paths=["MainActivity.kt"],
                build_wrapper="gradlew.bat",
                build_tasks=["assemble"],
                artifacts=[ArtifactSpec("app.apk")],
                desktop_checks=["Build succeeds."],
                device_steps=[DeviceStep("launch_activity", {"component": "pkg/.Main"}, True)],
                require_device=True,
                documentation_targets=[],
                rollback_policy="Rollback.",
                goal_achieved_condition=[_DEVICE_CRITERION],
            )
            seal_contract(contract)
            path = root / "sealed-contract.json"
            atomic_write_json(path, contract)

            with self.assertRaisesRegex(ContractError, "autonomous verification steps"):
                load_contract(path)
            loaded = load_contract_for_rejection(path)
            self.assertEqual(loaded.contract_sha256, contract.contract_sha256)
            self.assertEqual(loaded.task_id, "task")

    def test_semantically_invalid_sealed_contract_can_be_rejected_without_echo_mutation(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            fixture = integration_fixture.OrchestratorIntegrationTests()
            owner, config, profile, request, runtime, provider, router = fixture._fixture(root)
            orchestrator = WorkspaceOrchestrator(config, router=router)
            state = orchestrator.start(profile, request)
            self.assertEqual(state.verdict, Verdict.READY_FOR_OWNER_APPROVAL.value, state.failure)
            contract = load_contract(state.contract_path)
            contract.require_device = True
            contract.device_steps = [DeviceStep("launch_activity", {"component": "pkg/.Main"}, True)]
            contract.goal_achieved_condition = [_DEVICE_CRITERION]
            seal_contract(contract)
            atomic_write_json(state.contract_path, contract)
            state.contract_sha256 = contract.contract_sha256
            orchestrator._state_store(Path(state.task_root)).save(state)
            owner_before = GitRepository(owner).inspect()
            evidence_before = dict(state.evidence)

            reopened = orchestrator.reject_contract(
                state.task_id,
                contract.contract_sha256,
                "Independent owner review proved the sealed contract is semantically unsafe.",
            )

            self.assertEqual(reopened.current_phase, "DECIDE")
            self.assertEqual(reopened.completed_phases, ["UNDERSTAND"])
            self.assertEqual(reopened.evidence, evidence_before)
            self.assertIsNone(reopened.contract_path)
            archives = list((Path(state.task_root) / "contract_rejections").glob("rejected-*"))
            self.assertEqual(len(archives), 1)
            self.assertTrue((archives[0] / "REJECTION_RECEIPT.json").is_file())
            owner_after = GitRepository(owner).inspect()
            self.assertEqual(owner_after.head, owner_before.head)
            self.assertEqual(owner_after.status_sha256, owner_before.status_sha256)
            self.assertEqual(owner_after.index_sha256, owner_before.index_sha256)


    def test_second_reject_command_recovers_real_post_rejection_stale_decide_failure(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            fixture = integration_fixture.OrchestratorIntegrationTests()
            owner, config, profile, request, runtime, provider, router = fixture._fixture(root)
            orchestrator = WorkspaceOrchestrator(config, router=router)
            state = orchestrator.start(profile, request)
            contract = load_contract(state.contract_path)
            rejected_sha = contract.contract_sha256

            reopened = orchestrator.reject_contract(
                state.task_id,
                rejected_sha,
                "Independent review rejected the exact unsafe contract.",
            )
            task_root = Path(reopened.task_root)
            rejection_archive = next((task_root / "contract_rejections").glob("rejected-*"))

            # Recreate the exact real failure shape from the first rejection release:
            # active stale decision/provider files were reused and then failed validation.
            shutil.copytree(rejection_archive / "decision", task_root / "decision")
            shutil.copytree(
                rejection_archive / "provider_calls" / "decision",
                task_root / "provider_calls" / "decision",
            )
            if (rejection_archive / "provider_calls" / "implementation").is_dir():
                shutil.copytree(
                    rejection_archive / "provider_calls" / "implementation",
                    task_root / "provider_calls" / "implementation",
                )
            persisted = orchestrator._state_store(task_root).load()
            persisted.verdict = Verdict.BLOCKED_PROVIDER_PROTOCOL.value
            persisted.failure = {
                "phase": "DECIDE",
                "verdict": Verdict.BLOCKED_PROVIDER_PROTOCOL.value,
                "code": "PROVIDER_PROTOCOL",
                "message": "Decision altered or invented owner GOAL_ACHIEVED criteria.",
                "details": {"unknown_goal_items": ["truncated criterion"]},
            }
            orchestrator._state_store(task_root).save(persisted)
            atomic_write_json(task_root / "failure.json", persisted.failure)
            decision_calls_before = provider.decision_calls

            recovered = orchestrator.reject_contract(
                state.task_id,
                rejected_sha,
                "Recover the already archived exact rejection and quarantine stale DECIDE output.",
            )

            self.assertEqual(recovered.current_phase, "DECIDE")
            self.assertEqual(recovered.verdict, Verdict.PENDING.value)
            self.assertIsNone(recovered.failure)
            self.assertEqual(recovered.completed_phases, ["UNDERSTAND"])
            self.assertFalse((task_root / "decision").exists())
            self.assertFalse((task_root / "provider_calls" / "decision").exists())
            recovery_archives = list((task_root / "post_rejection_recoveries").glob("recovery-*"))
            self.assertEqual(len(recovery_archives), 1)
            self.assertTrue((recovery_archives[0] / "RECOVERY_RECEIPT.json").is_file())
            self.assertTrue((recovery_archives[0] / "decision" / "decision.json").is_file())

            resumed = orchestrator.resume(state.task_id)
            self.assertEqual(resumed.verdict, Verdict.READY_FOR_OWNER_APPROVAL.value, resumed.failure)
            self.assertEqual(provider.decision_calls, decision_calls_before + 1)
            owner_after = GitRepository(owner).inspect()
            self.assertEqual(owner_after.head, state.baseline["head"])
            self.assertEqual(owner_after.status_sha256, state.baseline["status_sha256"])

    def test_semantically_invalid_rejection_requires_state_contract_hash_identity(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            fixture = integration_fixture.OrchestratorIntegrationTests()
            owner, config, profile, request, runtime, provider, router = fixture._fixture(root)
            orchestrator = WorkspaceOrchestrator(config, router=router)
            state = orchestrator.start(profile, request)
            original_state_hash = state.contract_sha256
            contract = load_contract(state.contract_path)
            contract.require_device = True
            contract.device_steps = [DeviceStep("launch_activity", {"component": "pkg/.Main"}, True)]
            contract.goal_achieved_condition = [_DEVICE_CRITERION]
            seal_contract(contract)
            atomic_write_json(state.contract_path, contract)

            with self.assertRaisesRegex(ContractError, "Task state contract hash"):
                orchestrator.reject_contract(
                    state.task_id,
                    contract.contract_sha256,
                    "This must fail because durable state still references another seal.",
                )

            persisted = orchestrator._state_store(Path(state.task_root)).load()
            self.assertEqual(persisted.contract_sha256, original_state_hash)
            self.assertTrue(Path(state.contract_path).is_file())
            self.assertFalse((Path(state.task_root) / "contract_rejections").exists())


    def test_exact_unapproved_contract_rejection_preserves_understand_and_reopens_decide(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            fixture = integration_fixture.OrchestratorIntegrationTests()
            owner, config, profile, request, runtime, provider, router = fixture._fixture(root)
            orchestrator = WorkspaceOrchestrator(config, router=router)
            state = orchestrator.start(profile, request)
            self.assertEqual(state.verdict, Verdict.READY_FOR_OWNER_APPROVAL.value, state.failure)
            contract = load_contract(state.contract_path)
            evidence_before = dict(state.evidence)
            owner_before = GitRepository(owner).inspect()

            reopened = orchestrator.reject_contract(
                state.task_id,
                contract.contract_sha256,
                "Independent review proved the candidate changed an unrelated structural line.",
            )

            self.assertEqual(reopened.current_phase, "DECIDE")
            self.assertEqual(reopened.verdict, Verdict.PENDING.value)
            self.assertEqual(reopened.completed_phases, ["UNDERSTAND"])
            self.assertEqual(reopened.evidence, evidence_before)
            self.assertIsNone(reopened.contract_path)
            self.assertIsNone(reopened.contract_sha256)
            task_root = runtime / "tasks" / state.task_id
            self.assertFalse((task_root / "contract").exists())
            self.assertFalse((task_root / "decision").exists())
            self.assertFalse((task_root / "provider_calls" / "decision").exists())
            self.assertFalse((task_root / "provider_calls" / "implementation").exists())
            archives = list((task_root / "contract_rejections").glob("rejected-*"))
            self.assertEqual(len(archives), 1)
            self.assertTrue((archives[0] / "REJECTION_RECEIPT.json").is_file())
            self.assertTrue((archives[0] / "decision" / "decision.json").is_file())
            self.assertTrue((archives[0] / "provider_calls" / "decision").is_dir())

            decision_calls_before_resume = provider.decision_calls
            resumed = orchestrator.resume(state.task_id)
            self.assertEqual(resumed.verdict, Verdict.READY_FOR_OWNER_APPROVAL.value, resumed.failure)
            self.assertEqual(provider.decision_calls, decision_calls_before_resume + 1)
            self.assertTrue((task_root / "decision" / "decision.json").is_file())
            self.assertTrue((task_root / "provider_calls" / "decision").is_dir())

            owner_after = GitRepository(owner).inspect()
            self.assertEqual(owner_after.head, owner_before.head)
            self.assertEqual(owner_after.status_sha256, owner_before.status_sha256)
            self.assertEqual(owner_after.index_sha256, owner_before.index_sha256)


    def test_contract_rejection_wrong_hash_fails_closed_without_state_change(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            fixture = integration_fixture.OrchestratorIntegrationTests()
            owner, config, profile, request, runtime, provider, router = fixture._fixture(root)
            orchestrator = WorkspaceOrchestrator(config, router=router)
            state = orchestrator.start(profile, request)
            self.assertEqual(state.verdict, Verdict.READY_FOR_OWNER_APPROVAL.value, state.failure)
            state_path = runtime / "tasks" / state.task_id / "state.json"
            state_before = state_path.read_bytes()
            contract_before = Path(state.contract_path).read_bytes()

            with self.assertRaisesRegex(ContractError, "hash does not match"):
                orchestrator.reject_contract(
                    state.task_id,
                    "0" * 64,
                    "Evidence-backed rejection reason.",
                )

            self.assertEqual(state_path.read_bytes(), state_before)
            self.assertEqual(Path(state.contract_path).read_bytes(), contract_before)
            self.assertFalse((runtime / "tasks" / state.task_id / "contract_rejections").exists())
            self.assertEqual(GitRepository(owner).inspect().head, state.baseline["head"])

    def test_contract_rejection_after_owner_approval_is_forbidden(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            fixture = integration_fixture.OrchestratorIntegrationTests()
            owner, config, profile, request, runtime, provider, router = fixture._fixture(root)
            orchestrator = WorkspaceOrchestrator(config, router=router)
            state = orchestrator.start(profile, request)
            contract = load_contract(state.contract_path)
            orchestrator.approve(state.task_id, approval_phrase(contract))

            with self.assertRaisesRegex(ContractError, "approved contract"):
                orchestrator.reject_contract(
                    state.task_id,
                    contract.contract_sha256,
                    "This must never reopen an approved contract.",
                )

            self.assertTrue(
                (runtime / "tasks" / state.task_id / "approval" / "owner-approval.json").is_file()
            )
            self.assertTrue(Path(state.contract_path).is_file())
            self.assertEqual(GitRepository(owner).inspect().head, state.baseline["head"])

    def test_contract_rejection_blocks_when_owner_git_state_drifted(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            fixture = integration_fixture.OrchestratorIntegrationTests()
            owner, config, profile, request, runtime, provider, router = fixture._fixture(root)
            orchestrator = WorkspaceOrchestrator(config, router=router)
            state = orchestrator.start(profile, request)
            contract = load_contract(state.contract_path)
            state_path = runtime / "tasks" / state.task_id / "state.json"
            state_before = state_path.read_bytes()
            (owner / "unrelated-owner-drift.txt").write_text("drift", encoding="utf-8")

            with self.assertRaises(ContractError):
                orchestrator.reject_contract(
                    state.task_id,
                    contract.contract_sha256,
                    "Rejection cannot proceed after owner drift.",
                )

            self.assertEqual(state_path.read_bytes(), state_before)
            self.assertTrue(Path(state.contract_path).is_file())
            self.assertFalse((runtime / "tasks" / state.task_id / "contract_rejections").exists())


if __name__ == "__main__":
    unittest.main()
