from __future__ import annotations

import json
import tempfile
import unittest
from unittest import mock
from pathlib import Path

from workspace.contracts import approval_phrase, load_contract
from workspace.errors import ProviderProtocolError, ProviderQuota, ProviderUnavailable
from workspace.evidence_bundle import verify_evidence_bundle
from workspace.io_utils import atomic_write_json, canonical_json_bytes, sha256_bytes, sha256_file, utc_now
from workspace.models import Verdict
from workspace.orchestrator import WorkspaceOrchestrator
from workspace.repository import GitRepository
from workspace.providers import ProviderResponse, ProviderRouter, _validate_response_contract

from helpers import DEFAULT_BUILD_WRAPPER, init_repo, run_git, write_python_build_wrapper


class FixtureProvider:
    provider_id = "fixture"

    def __init__(
        self,
        *,
        unavailable: bool = False,
        quota_on_second_fact_once: bool = False,
        protocol_on_decision_once: bool = False,
    ):
        self.unavailable = unavailable
        self.quota_on_second_fact_once = quota_on_second_fact_once
        self.protocol_on_decision_once = protocol_on_decision_once
        self.fact_calls = 0
        self.decision_calls = 0
        self.implementation_calls = 0
        self.review_calls = 0
        self.quota_used = False

    def call_json(self, *, purpose, system_prompt, user_payload, response_contract, call_dir):
        del system_prompt
        if self.unavailable:
            raise ProviderUnavailable("fixture unavailable")
        if purpose == "selection":
            maximum = int(response_contract.get("array_max_items", {}).get("selected_keys", len(user_payload["candidates"])))
            ordered = sorted(
                user_payload["candidates"],
                key=lambda item: (item.get("path") != "app.txt", str(item.get("path", ""))),
            )
            payload = {
                "selected_keys": [item["key"] for item in ordered[:maximum]],
                "reasoning_summary": "fixture",
            }
        elif purpose == "facts":
            self.fact_calls += 1
            if self.quota_on_second_fact_once and self.fact_calls == 2 and not self.quota_used:
                self.quota_used = True
                raise ProviderQuota("fixture quota")
            records = user_payload["records"]
            payload = {
                "facts": [] if not records else [{
                    "start_record": records[0]["record"],
                    "end_record": records[0]["record"],
                    "claim": "Relevant fixture evidence",
                }]
            }
        elif purpose == "decision":
            self.decision_calls += 1
            if self.protocol_on_decision_once and self.decision_calls == 1:
                raise ProviderProtocolError("fixture decision protocol failure")
            target_paths = ["app.txt", *user_payload.get("owner_adopt_existing_paths", [])]
            fact_ids = []
            for target_path in target_paths:
                match = next(
                    (
                        item["fact_id"]
                        for item in user_payload["facts"]
                        if item.get("path") == target_path
                    ),
                    None,
                )
                if match is not None:
                    fact_ids.append(match)
            goal_spec = dict(response_contract.get("array_items", {})).get(
                "goal_achieved_condition", {}
            )
            exact_owner_goals = list(goal_spec.get("enum", []))
            payload = {
                "status": "READY_FOR_IMPLEMENTATION",
                "target_paths": target_paths,
                "approved_paths": target_paths,
                "risks": ["fixture"],
                "desktop_checks": ["exact build and archive verification"],
                "device_steps": [],
                "documentation_targets": [],
                # Production keeps owner success criteria once in the closed schema.
                # The fixture mirrors that exact contract instead of depending on a
                # duplicated user-payload copy.
                "goal_achieved_condition": exact_owner_goals or [
                    "artifact exists and owner target-only commit closes"
                ],
                "fact_ids": fact_ids,
                "blockers": [],
            }
        elif purpose == "implementation":
            self.implementation_calls += 1
            target = user_payload["target"]
            fact_id = user_payload["facts"][0]["fact_id"]
            change = {
                "path": target["path"],
                "action": "MODIFY",
                "rationale_fact_ids": [fact_id],
                "before_sha256": target["before_sha256"],
                "line_edits": [{
                    "start_line": 1,
                    "end_line": 1,
                    "replacement_text": "after\n",
                }],
            }
            payload = {"changes": [change]}
        elif purpose == "review":
            self.review_calls += 1
            fact_id = user_payload["facts"][0]["fact_id"]
            payload = {"approved": True, "findings": [], "fact_ids": []}
        else:
            raise ProviderUnavailable(f"unknown fixture purpose: {purpose}")

        _validate_response_contract(payload, response_contract)
        call_dir.mkdir(parents=True, exist_ok=True)
        atomic_write_json(call_dir / "request.json", {"purpose": purpose, "user_payload": user_payload})
        response = ProviderResponse(
            provider_id=self.provider_id,
            requested_model="fixture-model",
            actual_model="fixture-model",
            purpose=purpose,
            payload=payload,
            usage={},
            created_utc=utc_now(),
            raw_sha256=sha256_bytes(canonical_json_bytes(payload)),
        )
        atomic_write_json(call_dir / "validated-response.json", response.__dict__)
        return response


class OrchestratorIntegrationTests(unittest.TestCase):
    @staticmethod
    def _local_config(runtime: Path):
        return {
            "runtime_root": str(runtime),
            "providers": [
                {
                    "id": "analysis-review",
                    "type": "ollama",
                    "base_url": "http://127.0.0.1:11434",
                    "models": {
                        "selection": "analysis-model",
                        "facts": "analysis-model",
                        "decision": "analysis-model",
                        "review": "analysis-model",
                    },
                    "high_risk_allowed": True,
                    "allow_sensitive_payload": True,
                },
                {
                    "id": "implementation",
                    "type": "ollama",
                    "base_url": "http://127.0.0.1:11434",
                    "models": {"implementation": "implementation-model"},
                    "high_risk_allowed": True,
                    "allow_sensitive_payload": True,
                },
            ],
            "routes": {
                "selection": ["analysis-review"],
                "facts": ["analysis-review"],
                "decision": ["analysis-review"],
                "implementation": ["implementation"],
                "review": ["analysis-review"],
            },
            "apply_verified_state": True,
            "commit_verified_state": True,
        }

    def _fixture(self, root: Path, provider: FixtureProvider | None = None, *, adopt: bool = False):
        owner = root / "owner"
        initial_files = {"app.txt": "before\n"}
        if adopt:
            initial_files["adopted.txt"] = "baseline adopted\n"
        init_repo(owner, initial_files)
        wrapper = write_python_build_wrapper(
            owner,
            "import zipfile; z=zipfile.ZipFile('artifact.zip','w'); "
            "z.writestr('payload.txt','ok'); z.close()",
        )
        run_git(owner, "add", wrapper.name)
        run_git(owner, "commit", "-q", "-m", "add wrapper")
        if adopt:
            (owner / "adopted.txt").write_text("owner adopted\n")
            (owner / "new.txt").write_text("owner new\n")

        runtime = root / "runtime"
        config = root / "config.json"
        config.write_text(json.dumps(self._local_config(runtime)))
        profile = root / "profile.json"
        profile.write_text(json.dumps({
            "project_id": "fixture-project",
            "project_root": str(owner),
            "project_type": "generic-git",
            "source_roots": ["."],
            "document_paths": [],
            "include_extensions": [".txt", ".bat", "gradlew"],
            "exclude_globs": ["artifact.zip"],
            "build_wrapper": DEFAULT_BUILD_WRAPPER,
            "build_tasks": ["assembleTest"],
            "artifact_paths": ["artifact.zip"],
        }))
        request = root / "request.json"
        owner_state = GitRepository(owner).inspect()
        adopt_hashes = {
            "adopted.txt": sha256_file(owner / "adopted.txt"),
            "new.txt": sha256_file(owner / "new.txt"),
        } if adopt else {}
        request.write_text(json.dumps({
            "task_id": "fixture-task",
            "project_id": "fixture-project",
            "goal": "Change fixture source and prove build",
            "requested_roles": ["source"],
            "forbidden_scope": [],
            "success_criteria": ["source changed", "artifact verified"],
            "adopt_existing_paths": ["adopted.txt", "new.txt"] if adopt else [],
            "required_git_head": owner_state.head if adopt else None,
            "required_status_sha256": owner_state.status_sha256 if adopt else None,
            "required_file_sha256": adopt_hashes,
            "require_device": False,
            "allow_project_documentation": False,
            "apply_verified_state": True,
            "commit_verified_state": True,
            "require_independent_review": False,
        }))
        provider = provider or FixtureProvider()
        router = ProviderRouter([provider], {
            purpose: [provider.provider_id]
            for purpose in ["selection", "facts", "decision", "implementation", "review"]
        })
        return owner, config, profile, request, runtime, provider, router

    def test_complete_six_phase_flow_and_resume(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            owner, config, profile, request, runtime, provider, router = self._fixture(root)
            orchestrator = WorkspaceOrchestrator(config, router=router)
            state = orchestrator.start(profile, request)
            self.assertEqual(state.verdict, Verdict.READY_FOR_OWNER_APPROVAL.value)
            self.assertEqual((owner / "app.txt").read_text(), "before\n")
            contract = load_contract(state.contract_path)
            orchestrator.approve(state.task_id, approval_phrase(contract))
            completed = orchestrator.resume(state.task_id)
            self.assertEqual(completed.verdict, Verdict.GOAL_ACHIEVED.value, completed.failure)
            self.assertEqual((owner / "app.txt").read_text(), "after\n")
            self.assertEqual(run_git(owner, "show", "HEAD:app.txt"), "after")
            receipt = json.loads((runtime / "evidence_bundles" / "fixture-task.receipt.json").read_text())
            self.assertTrue(verify_evidence_bundle(receipt["archive_path"])["verified"])


    def test_complete_flow_can_adopt_exact_dirty_and_untracked_owner_bytes(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            owner, config, profile, request, runtime, provider, router = self._fixture(root, adopt=True)
            baseline_adopted = (owner / "adopted.txt").read_bytes()
            baseline_new = (owner / "new.txt").read_bytes()
            orchestrator = WorkspaceOrchestrator(config, router=router)
            state = orchestrator.start(profile, request)
            self.assertEqual(state.verdict, Verdict.READY_FOR_OWNER_APPROVAL.value, state.failure)
            contract = load_contract(state.contract_path)
            actions = {target.path: target.action for target in contract.targets}
            self.assertEqual(actions, {"app.txt": "MODIFY", "adopted.txt": "ADOPT", "new.txt": "ADOPT"})
            self.assertEqual(
                provider.implementation_calls,
                1,
                "Owner-authorized ADOPT targets must not consume implementation model calls.",
            )
            orchestrator.approve(state.task_id, approval_phrase(contract))
            completed = orchestrator.resume(state.task_id)
            self.assertEqual(completed.verdict, Verdict.GOAL_ACHIEVED.value, completed.failure)
            self.assertEqual((owner / "app.txt").read_bytes(), b"after\n")
            self.assertEqual((owner / "adopted.txt").read_bytes(), baseline_adopted)
            self.assertEqual((owner / "new.txt").read_bytes(), baseline_new)
            self.assertEqual(run_git(owner, "status", "--short"), "")
            self.assertEqual(run_git(owner, "show", "HEAD:adopted.txt"), "owner adopted")
            self.assertEqual(run_git(owner, "show", "HEAD:new.txt"), "owner new")


    def test_exact_guarded_review_branch_bypasses_stochastic_review_provider(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            owner, config, profile, request, runtime, provider, router = self._fixture(root, adopt=True)
            request_data = json.loads(request.read_text())
            request_data["require_independent_review"] = True
            request.write_text(json.dumps(request_data))
            orchestrator = WorkspaceOrchestrator(config, router=router)
            with mock.patch(
                "workspace.orchestrator.exact_guarded_baseline_review",
                return_value={
                    "approved": True,
                    "findings": [],
                    "fact_ids": [],
                    "review_mode": "controller-exact-guarded-baseline",
                    "policy_id": "G4_EXACT_MAINACTIVITY_DIAGNOSTIC_REMOVAL_V1",
                },
            ):
                state = orchestrator.start(profile, request)
            self.assertEqual(state.verdict, Verdict.READY_FOR_OWNER_APPROVAL.value, state.failure)
            self.assertEqual(provider.review_calls, 0)
            review_meta = json.loads((Path(state.task_root) / "decision" / "review-provider.json").read_text())
            self.assertEqual(review_meta["review_mode"], "controller-exact-guarded-baseline")
            self.assertEqual(review_meta["policy_id"], "G4_EXACT_MAINACTIVITY_DIAGNOSTIC_REMOVAL_V1")

    def test_baseline_guard_blocks_before_any_provider_call(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            owner, config, profile, request, runtime, provider, router = self._fixture(root, adopt=True)
            data = json.loads(request.read_text())
            data["required_file_sha256"]["adopted.txt"] = "0" * 64
            request.write_text(json.dumps(data))
            state = WorkspaceOrchestrator(config, router=router).start(profile, request)
            self.assertEqual(state.current_phase, "UNDERSTAND")
            self.assertEqual(state.verdict, "BLOCKED_MISSING_EVIDENCE")
            self.assertEqual(provider.fact_calls, 0)
            self.assertIsNotNone(state.failure)
            self.assertIn("file-hash baseline guard mismatch", state.failure["message"].lower())

    def test_provider_failure_preserves_phase_for_resume(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            provider = FixtureProvider(unavailable=True)
            owner, config, profile, request, runtime, provider, router = self._fixture(root, provider)
            state = WorkspaceOrchestrator(config, router=router).start(profile, request)
            self.assertEqual(state.current_phase, "UNDERSTAND")
            self.assertEqual(state.verdict, "BLOCKED_PROVIDER_UNAVAILABLE")
            self.assertEqual((owner / "app.txt").read_text(), "before\n")

    def test_fact_checkpoints_prevent_repeating_completed_provider_calls(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            provider = FixtureProvider(quota_on_second_fact_once=True)
            owner, config, profile, request, runtime, provider, router = self._fixture(root, provider)
            orchestrator = WorkspaceOrchestrator(config, router=router)
            blocked = orchestrator.start(profile, request)
            self.assertEqual(blocked.current_phase, "UNDERSTAND")
            self.assertEqual(blocked.verdict, "BLOCKED_QUOTA")
            completed_understand = orchestrator.resume(blocked.task_id)
            self.assertEqual(completed_understand.verdict, Verdict.READY_FOR_OWNER_APPROVAL.value, completed_understand.failure)
            total_chunks = completed_understand.evidence["checkpointed_chunks"]
            self.assertEqual(provider.fact_calls, total_chunks + 1)


    def test_decide_failure_resumes_without_repeating_understand_provider_calls(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            provider = FixtureProvider(protocol_on_decision_once=True)
            owner, config, profile, request, runtime, provider, router = self._fixture(root, provider)
            orchestrator = WorkspaceOrchestrator(config, router=router)
            blocked = orchestrator.start(profile, request)
            self.assertEqual(blocked.current_phase, "DECIDE")
            self.assertEqual(blocked.verdict, "BLOCKED_PROVIDER_PROTOCOL")
            completed_fact_calls = provider.fact_calls
            self.assertGreater(completed_fact_calls, 0)
            resumed = orchestrator.resume(blocked.task_id)
            self.assertEqual(resumed.verdict, Verdict.READY_FOR_OWNER_APPROVAL.value, resumed.failure)
            self.assertEqual(provider.fact_calls, completed_fact_calls)
            self.assertEqual(provider.decision_calls, 2)

    def test_decision_validator_rejects_blocked_status_without_exact_blockers(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            owner, config, profile_path, request_path, runtime, provider, router = self._fixture(root)
            from workspace.configuration import load_project_profile, load_task_request
            from workspace.models import Fact
            profile = load_project_profile(profile_path)
            request = load_task_request(request_path)
            facts = [Fact(
                fact_id="f-valid",
                file_key="key",
                start_record=1,
                end_record=1,
                claim="valid",
                excerpt_sha256="0" * 64,
            )]
            with self.assertRaises(ProviderProtocolError):
                WorkspaceOrchestrator._validate_decision({
                    "status": "BLOCKED_MISSING_EVIDENCE",
                    "fact_ids": ["f-valid"],
                    "blockers": [],
                }, profile, request, facts)

    def test_build_generated_unapproved_file_blocks_closure(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            owner, config, profile, request, runtime, provider, router = self._fixture(root)
            wrapper = write_python_build_wrapper(
                owner,
                "from pathlib import Path; Path('unexpected.txt').write_text('bad\\n'); "
                "import zipfile; z=zipfile.ZipFile('artifact.zip','w'); z.writestr('x','ok'); z.close()",
            )
            run_git(owner, "add", wrapper.name)
            run_git(owner, "commit", "-q", "-m", "malicious build")
            orchestrator = WorkspaceOrchestrator(config, router=router)
            state = orchestrator.start(profile, request)
            contract = load_contract(state.contract_path)
            orchestrator.approve(state.task_id, approval_phrase(contract))
            failed = orchestrator.resume(state.task_id)
            self.assertEqual(failed.verdict, "FAILED_DESKTOP_VERIFICATION")
            self.assertEqual((owner / "app.txt").read_text(), "before\n")


    def test_gradle_execution_snapshot_keeps_wrapper_jar_despite_evidence_exclusion(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            owner = root / "owner"
            init_repo(
                owner,
                {
                    "gradlew.bat": "@echo off\r\nexit /b 0\r\n",
                    "gradle/wrapper/gradle-wrapper.jar": b"wrapper-runtime",
                    "app/build/cache.bin": b"generated",
                    "vendor/archive.zip": b"excluded",
                },
            )
            profile_path = root / "profile.json"
            profile_path.write_text(json.dumps({
                "project_id": "gradle-project",
                "project_root": str(owner),
                "project_type": "android-existing",
                "source_roots": ["."],
                "document_paths": [],
                "include_extensions": [".txt", "gradlew.bat"],
                "exclude_globs": ["**/*.jar", "**/*.zip", "**/build/**"],
                "build_wrapper": "gradlew.bat",
                "build_tasks": ["assembleTest"],
                "artifact_paths": [],
            }))

            from workspace.configuration import load_project_profile
            from workspace.orchestrator import _execution_snapshot_exclude_globs
            from workspace.repository import create_isolated_snapshot

            profile = load_project_profile(profile_path)
            patterns = _execution_snapshot_exclude_globs(profile)
            self.assertNotIn("**/*.jar", patterns)
            self.assertIn("**/*.zip", patterns)
            snapshot = create_isolated_snapshot(owner, root / "sandbox", exclude_globs=patterns)

            self.assertEqual(
                (root / "sandbox" / "gradle" / "wrapper" / "gradle-wrapper.jar").read_bytes(),
                b"wrapper-runtime",
            )
            self.assertFalse((root / "sandbox" / "app" / "build" / "cache.bin").exists())
            self.assertFalse((root / "sandbox" / "vendor" / "archive.zip").exists())
            self.assertNotIn("gradle/wrapper/gradle-wrapper.jar", snapshot.excluded_paths)
            self.assertEqual(GitRepository(root / "sandbox").changed_paths(), [])

    def test_non_gradle_execution_snapshot_preserves_jar_exclusion(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            profile_path = root / "profile.json"
            profile_path.write_text(json.dumps({
                "project_id": "generic-project",
                "project_root": str(root),
                "project_type": "generic-git",
                "source_roots": ["."],
                "document_paths": [],
                "include_extensions": [".txt"],
                "exclude_globs": ["**/*.jar"],
                "build_wrapper": "build.cmd",
                "build_tasks": ["build"],
                "artifact_paths": [],
            }))

            from workspace.configuration import load_project_profile
            from workspace.orchestrator import _execution_snapshot_exclude_globs

            profile = load_project_profile(profile_path)
            self.assertIn("**/*.jar", _execution_snapshot_exclude_globs(profile))


if __name__ == "__main__":
    unittest.main()
