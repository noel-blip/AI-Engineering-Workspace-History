from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from workspace.contracts import load_contract, seal_contract
from workspace.errors import ProviderProtocolError
from workspace.io_utils import atomic_write_json, sha256_file
from workspace.models import Fact, ProjectProfile, TaskRequest, Verdict
from workspace.orchestrator import WorkspaceOrchestrator
from workspace.protocol import (
    decision_prompt_payload,
    decision_response_contract,
    required_decision_target_paths,
)
from workspace.providers import _validate_response_contract
from workspace.repository import GitRepository

import test_orchestrator_integration as integration_fixture


APP = "app/src/main/kotlin/com/music/echo/App.kt"
MAIN = "app/src/main/kotlin/com/music/echo/MainActivity.kt"
EQ = "app/src/main/kotlin/com/music/echo/eq/audio/CustomEqualizerAudioProcessor.kt"
ART = "app/src/main/kotlin/com/music/echo/utils/EmbeddedArtworkFetcher.kt"


class Gate4RequiredTargetCompletenessTests(unittest.TestCase):
    def _request(self) -> TaskRequest:
        return TaskRequest(
            task_id="echo-baseline",
            project_id="echo",
            goal=(
                "Reconcile the exact current dirty Echo Music baseline into one verified clean Git commit. "
                "Preserve App.kt, CustomEqualizerAudioProcessor.kt, and EmbeddedArtworkFetcher.kt as ADOPT; "
                "modify only MainActivity.kt to remove the temporary diagnostic."
            ),
            requested_roles=["source"],
            forbidden_scope=[],
            success_criteria=["all four exact source pieces close", "GOAL_ACHIEVED only after every gate"],
            adopt_existing_paths=[APP, EQ, ART],
            required_file_sha256={APP: "a" * 64, MAIN: "b" * 64, EQ: "c" * 64, ART: "d" * 64},
            commit_verified_state=True,
        )

    def test_guarded_baseline_derives_all_four_owner_required_targets(self):
        self.assertEqual(
            required_decision_target_paths(self._request()),
            [APP, MAIN, EQ, ART],
        )

    def test_decision_contract_rejects_real_three_of_four_target_shape(self):
        request = self._request()
        required = required_decision_target_paths(request)
        fact_ids = ["f-app", "f-main", "f-eq", "f-art"]
        contract = decision_response_contract(
            fact_ids,
            required,
            [],
            ["launch_activity", "manual_observation"],
            request.success_criteria,
            required,
            fact_ids,
        )
        incomplete = {
            "status": "READY_FOR_IMPLEMENTATION",
            "target_paths": [APP, EQ, ART],
            "approved_paths": [APP, EQ, ART],
            "risks": [],
            "desktop_checks": ["Build the exact APK."],
            "device_steps": [],
            "documentation_targets": [],
            "goal_achieved_condition": list(request.success_criteria),
            "fact_ids": ["f-app", "f-eq", "f-art"],
            "blockers": [],
        }
        with self.assertRaisesRegex(ProviderProtocolError, "at least 4|controller-required"):
            _validate_response_contract(incomplete, contract)

        complete = dict(incomplete)
        complete["target_paths"] = list(required)
        complete["approved_paths"] = list(required)
        complete["fact_ids"] = list(fact_ids)
        _validate_response_contract(complete, contract)

    def test_decision_validator_rejects_missing_owner_goal_criterion(self):
        request = TaskRequest(
            task_id="task",
            project_id="project",
            goal="Change app.txt.",
            requested_roles=["source"],
            forbidden_scope=[],
            success_criteria=["first exact criterion", "second exact criterion"],
        )
        facts = [Fact("f-app", "k", 1, 1, "fact", "0" * 64)]
        profile = ProjectProfile(
            project_id="project",
            project_root=".",
            project_type="generic-git",
            source_roots=["."],
            document_paths=[],
            include_extensions=[".txt"],
            exclude_globs=[],
        )
        decision = {
            "status": "READY_FOR_IMPLEMENTATION",
            "target_paths": ["app.txt"],
            "approved_paths": ["app.txt"],
            "risks": [],
            "desktop_checks": ["Build."],
            "device_steps": [],
            "documentation_targets": [],
            "goal_achieved_condition": [request.success_criteria[0]],
            "fact_ids": ["f-app"],
            "blockers": [],
        }
        with self.assertRaisesRegex(ProviderProtocolError, "exact complete owner"):
            WorkspaceOrchestrator._validate_decision(
                decision, profile, request, facts, [], ["f-app"]
            )


    def test_non_target_documentation_suggestion_is_discarded_without_widening_scope(self):
        request = TaskRequest(
            task_id="task",
            project_id="project",
            goal="Change app.txt and do not widen scope.",
            requested_roles=["source"],
            forbidden_scope=[],
            success_criteria=["done"],
            allow_project_documentation=True,
        )
        facts = [Fact("f-app", "app-key", 1, 1, "change app", "0" * 64)]
        profile = ProjectProfile(
            project_id="project",
            project_root=".",
            project_type="generic-git",
            source_roots=["."],
            document_paths=["PROJECT_STATE.md"],
            include_extensions=[".txt", ".md"],
            exclude_globs=[],
        )
        decision = {
            "status": "READY_FOR_IMPLEMENTATION",
            "target_paths": ["app.txt"],
            "approved_paths": ["app.txt"],
            "risks": [],
            "desktop_checks": ["Build."],
            "device_steps": [],
            "documentation_targets": ["PROJECT_STATE.md"],
            "goal_achieved_condition": ["done"],
            "fact_ids": ["f-app"],
            "blockers": [],
        }
        validated = WorkspaceOrchestrator._validate_decision(
            decision, profile, request, facts, [], ["f-app"]
        )
        self.assertEqual(validated["target_paths"], ["app.txt"])
        self.assertEqual(validated["documentation_targets"], [])
        self.assertEqual(
            validated["controller_documentation_normalization"][
                "discarded_non_target_documentation_targets"
            ],
            ["PROJECT_STATE.md"],
        )

    def test_decision_prompt_requires_documentation_to_be_an_exact_target(self):
        request = TaskRequest(
            task_id="task",
            project_id="project",
            goal="Change app.txt.",
            requested_roles=["source"],
            forbidden_scope=[],
            success_criteria=["done"],
            allow_project_documentation=True,
        )
        profile = ProjectProfile(
            project_id="project",
            project_root=".",
            project_type="generic-git",
            source_roots=["."],
            document_paths=["PROJECT_STATE.md"],
            include_extensions=[".txt", ".md"],
            exclude_globs=[],
        )
        manifest = {
            "selected": [{"key": "app-key", "relative_path": "app.txt"}],
            "missing_roles": [],
        }
        payload = decision_prompt_payload(
            request,
            profile,
            manifest,
            [Fact("f-app", "app-key", 1, 1, "change app", "0" * 64)],
        )
        self.assertTrue(any(
            "documentation_targets must be empty unless each document is also present in target_paths" in rule
            for rule in payload["rules"]
        ))

    def test_current_incomplete_unapproved_contract_is_discovered_and_quarantined_without_hash_copy(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            fixture = integration_fixture.OrchestratorIntegrationTests()
            owner, config, profile, request_path, runtime, provider, router = fixture._fixture(root, adopt=True)
            request = json.loads(request_path.read_text(encoding="utf-8"))
            request["goal"] = "Reconcile the exact current dirty fixture baseline into one verified clean Git commit."
            request["required_file_sha256"]["app.txt"] = sha256_file(owner / "app.txt")
            request_path.write_text(json.dumps(request), encoding="utf-8")

            orchestrator = WorkspaceOrchestrator(config, router=router)
            state = orchestrator.start(profile, request_path)
            self.assertEqual(state.verdict, Verdict.READY_FOR_OWNER_APPROVAL.value, state.failure)
            contract = load_contract(state.contract_path)
            self.assertEqual({target.path for target in contract.targets}, {"app.txt", "adopted.txt", "new.txt"})

            # Recreate the real owner-visible defect: the MODIFY target is absent while the
            # two exact ADOPT targets remain, and no approval or side effect exists.
            contract.targets = [target for target in contract.targets if target.path != "app.txt"]
            contract.approved_paths = [path for path in contract.approved_paths if path != "app.txt"]
            seal_contract(contract)
            atomic_write_json(state.contract_path, contract)
            state.contract_sha256 = contract.contract_sha256
            orchestrator._state_store(Path(state.task_root)).save(state)
            owner_before = GitRepository(owner).inspect()

            reopened = orchestrator.prepare_required_target_plan(
                state.task_id,
                "Visible worksite proved that the mandatory MODIFY target was omitted.",
            )
            self.assertEqual(reopened.current_phase, "DECIDE")
            self.assertEqual(reopened.completed_phases, ["UNDERSTAND"])
            self.assertIsNone(reopened.contract_path)
            self.assertEqual(reopened.evidence["fact_count"], state.evidence["fact_count"])
            archives = list((Path(state.task_root) / "contract_rejections").glob("rejected-*"))
            self.assertEqual(len(archives), 1)
            self.assertTrue((archives[0] / "REJECTION_RECEIPT.json").is_file())
            owner_after = GitRepository(owner).inspect()
            self.assertEqual(owner_after.head, owner_before.head)
            self.assertEqual(owner_after.status_sha256, owner_before.status_sha256)
            self.assertEqual(owner_after.index_sha256, owner_before.index_sha256)


if __name__ == "__main__":
    unittest.main()
