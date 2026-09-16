from __future__ import annotations

from dataclasses import asdict
import json
import tempfile
import unittest
from unittest import mock
from pathlib import Path

from workspace.errors import ContractError, ProviderProtocolError
from workspace.io_utils import atomic_write_json, sha256_file
from workspace.models import ProjectProfile, TaskRequest, Verdict
from workspace.orchestrator import WorkspaceOrchestrator
from workspace.protocol import (
    review_prompt_payload,
    review_response_contract,
    validate_review_response,
)
from workspace.providers import ProviderRouter, _validate_response_contract
from workspace.repository import GitRepository

from helpers import init_repo


APP = "app/src/main/kotlin/com/music/echo/App.kt"
MAIN = "app/src/main/kotlin/com/music/echo/MainActivity.kt"
EQ = "app/src/main/kotlin/com/music/echo/eq/audio/CustomEqualizerAudioProcessor.kt"
FETCHER = "app/src/main/kotlin/com/music/echo/utils/EmbeddedArtworkFetcher.kt"
FACT = "82fac14678daeedc6ef5"


class Gate4ReviewAuthorizationTests(unittest.TestCase):
    @staticmethod
    def _request() -> TaskRequest:
        return TaskRequest(
            task_id="echo-baseline-reconciliation-20260801-production-facts",
            project_id="echo-music",
            goal=(
                "Reconcile the exact current dirty baseline. Preserve the exact current owner bytes of App.kt, "
                "CustomEqualizerAudioProcessor.kt, and EmbeddedArtworkFetcher.kt as explicitly "
                "authorized ADOPT targets; modify only MainActivity.kt."
            ),
            requested_roles=["source"],
            forbidden_scope=[],
            success_criteria=["All exact gates pass."],
            adopt_existing_paths=[APP, EQ, FETCHER],
            required_file_sha256={
                APP: "a" * 64,
                MAIN: "d" * 64,
                EQ: "b" * 64,
                FETCHER: "c" * 64,
            },
            require_device=False,
            allow_project_documentation=False,
            apply_verified_state=True,
            commit_verified_state=True,
            require_independent_review=True,
        )

    @staticmethod
    def _targets():
        return [
            {"path": APP, "action": "ADOPT", "before_sha256": "a" * 64, "after_sha256": "a" * 64, "rationale_fact_ids": [FACT], "unified_diff": "+add factory\n"},
            {"path": EQ, "action": "ADOPT", "before_sha256": "b" * 64, "after_sha256": "b" * 64, "rationale_fact_ids": [FACT], "unified_diff": "-old\n+new\n"},
            {"path": FETCHER, "action": "ADOPT", "before_sha256": "c" * 64, "after_sha256": "c" * 64, "rationale_fact_ids": [FACT], "unified_diff": "--- /dev/null\n+++ b/fetcher\n"},
            {"path": MAIN, "action": "MODIFY", "before_sha256": "d" * 64, "after_sha256": "e" * 64, "rationale_fact_ids": [FACT], "unified_diff": "-Log.d\n"},
        ]

    def test_review_prompt_marks_adopt_diffs_as_explicitly_authorized(self):
        payload = review_prompt_payload(self._request(), {}, [], self._targets())
        matrix = {item["path"]: item for item in payload["controller_authorization"]}
        self.assertEqual(matrix[APP]["authorization_basis"], "OWNER_EXPLICIT_EXACT_CURRENT_BYTES")
        self.assertEqual(matrix[FETCHER]["authorization_basis"], "OWNER_EXPLICIT_EXACT_CURRENT_BYTES")
        joined = " ".join(payload["review_rules"])
        self.assertIn("cannot be blocked merely as unauthorized", joined)
        self.assertIn("new-file shape", joined)

    def test_old_free_form_false_review_fails_closed_schema(self):
        contract = review_response_contract(self._targets(), [FACT])
        old_payload = {
            "approved": False,
            "fact_ids": [],
            "findings": [{
                "description": (
                    "The unified_diff for app/src/main/kotlin/com/music/echo/App.kt includes an "
                    "addition which is not explicitly authorized in the owner_goal."
                ),
                "fact_id": FACT,
            }],
        }
        with self.assertRaises(ProviderProtocolError):
            _validate_response_contract(old_payload, contract)

    def test_structured_false_adopt_authorization_is_protocol_invalid(self):
        payload = {
            "approved": False,
            "fact_ids": [FACT],
            "findings": [{
                "code": "MISSING_INTEGRATION",
                "path": APP,
                "description": "EmbeddedArtworkFetcher.Factory() is not explicitly authorized in the owner_goal.",
                "fact_id": FACT,
            }],
        }
        _validate_response_contract(payload, review_response_contract(self._targets(), [FACT]))
        with self.assertRaises(ProviderProtocolError):
            validate_review_response(payload, self._request(), self._targets(), [FACT])

    def test_speculative_owner_adopt_risk_is_protocol_invalid(self):
        payload = {
            "approved": False,
            "fact_ids": [FACT],
            "findings": [{
                "code": "UNSAFE_STATE_CHANGE",
                "path": FETCHER,
                "description": (
                    "The adoption of EmbeddedArtworkFetcher introduces a new component to the ImageLoader "
                    "that handles embedded artwork extraction. This change could potentially introduce unsafe "
                    "state changes or unexpected behavior if not properly tested."
                ),
                "fact_id": FACT,
            }],
        }
        _validate_response_contract(payload, review_response_contract(self._targets(), [FACT]))
        with self.assertRaises(ProviderProtocolError) as captured:
            validate_review_response(payload, self._request(), self._targets(), [FACT])
        self.assertEqual(captured.exception.details.get("kind"), "speculative_review_finding")
        self.assertIn("could", captured.exception.details.get("markers", []))

    def test_concrete_unsafe_state_finding_remains_blocking_and_valid(self):
        payload = {
            "approved": False,
            "fact_ids": [FACT],
            "findings": [{
                "code": "UNSAFE_STATE_CHANGE",
                "path": FETCHER,
                "description": "The fetcher writes to a shared mutable registry from an unsynchronized callback.",
                "fact_id": FACT,
            }],
        }
        _validate_response_contract(payload, review_response_contract(self._targets(), [FACT]))
        validate_review_response(payload, self._request(), self._targets(), [FACT])

    def test_concrete_adopt_compile_finding_remains_blocking_and_valid(self):
        payload = {
            "approved": False,
            "fact_ids": [FACT],
            "findings": [{
                "code": "COMPILE_RISK",
                "path": APP,
                "description": "The imported Factory symbol is absent from the supplied target evidence.",
                "fact_id": FACT,
            }],
        }
        _validate_response_contract(payload, review_response_contract(self._targets(), [FACT]))
        validate_review_response(payload, self._request(), self._targets(), [FACT])

    def test_approved_review_requires_empty_findings_and_fact_ids(self):
        payload = {"approved": True, "findings": [], "fact_ids": []}
        _validate_response_contract(payload, review_response_contract(self._targets(), [FACT]))
        validate_review_response(payload, self._request(), self._targets(), [FACT])


    def test_guarded_baseline_desktop_plan_cannot_use_old_apk_as_build_proof(self):
        request = self._request()
        profile = ProjectProfile(
            project_id="echo-music",
            project_root="C:/owner",
            project_type="android-existing",
            source_roots=["app/src/main/kotlin"],
            document_paths=[],
            include_extensions=[".kt"],
            exclude_globs=[],
            build_wrapper="gradlew.bat",
            build_tasks=["assembleArm64FossDebug"],
            artifact_paths=["app/build/outputs/apk/arm64Foss/debug/app-arm64-foss-debug.apk"],
            package_name="iad1tya.echo.music.debug",
            version_name="5.2.22",
            version_code="516",
        )
        checks = WorkspaceOrchestrator._controller_desktop_checks(
            request,
            profile,
            ["The old APK already exists and therefore the build succeeded: 29F6228C."],
        )
        joined = " ".join(checks)
        self.assertIn("Remove every pre-existing configured artifact", joined)
        self.assertIn("gradlew.bat assembleArm64FossDebug", joined)
        self.assertIn("package=iad1tya.echo.music.debug", joined)
        self.assertNotIn("29F6228C", joined)

    def test_exact_false_review_transaction_is_archived_without_owner_mutation(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            owner = root / "owner"
            init_repo(owner, {
                APP: "head app\n",
                MAIN: "head main\n",
                EQ: "head eq\n",
            })
            (owner / APP).write_text("current app with fetcher factory\n", encoding="utf-8")
            (owner / MAIN).write_text("current main with diagnostic\n", encoding="utf-8")
            (owner / EQ).write_text("current eq multichannel\n", encoding="utf-8")
            (owner / FETCHER).parent.mkdir(parents=True, exist_ok=True)
            (owner / FETCHER).write_text("current embedded artwork fetcher\n", encoding="utf-8")
            owner_state = GitRepository(owner).inspect()

            runtime = root / "runtime"
            config_path = root / "config.json"
            config_path.write_text(json.dumps({
                "runtime_root": str(runtime),
                "providers": [],
                "routes": {},
                "apply_verified_state": True,
                "commit_verified_state": True,
            }), encoding="utf-8")
            profile = ProjectProfile(
                project_id="echo-music",
                project_root=str(owner),
                project_type="android-existing",
                source_roots=["app/src/main/kotlin"],
                document_paths=[],
                include_extensions=[".kt"],
                exclude_globs=[],
                build_wrapper=None,
                build_tasks=[],
                artifact_paths=[],
            )
            request = self._request()
            request = TaskRequest(**{
                **asdict(request),
                "required_git_head": owner_state.head,
                "required_status_sha256": owner_state.status_sha256,
                "required_file_sha256": {
                    APP: sha256_file(owner / APP),
                    MAIN: sha256_file(owner / MAIN),
                    EQ: sha256_file(owner / EQ),
                    FETCHER: sha256_file(owner / FETCHER),
                },
            })
            orchestrator = WorkspaceOrchestrator(config_path, router=ProviderRouter([], {}))
            task_root = runtime / "tasks" / request.task_id
            task_root.mkdir(parents=True)
            orchestrator._save_inputs(task_root, profile, request)
            store = orchestrator._state_store(task_root)
            state = store.create(request.task_id, request.project_id, task_root)
            orchestrator._write_run_context(
                task_root,
                task_root / "inputs" / "project-profile.json",
                task_root / "inputs" / "task-request.json",
            )
            state.completed_phases = ["UNDERSTAND"]
            state.current_phase = "DECIDE"
            state.verdict = Verdict.FAILED_DESKTOP_VERIFICATION.value
            state.baseline = asdict(owner_state)
            state.evidence = {"checkpointed_chunks": 49, "fact_count": 207}
            state.completed_side_effects = []

            decision = {"target_paths": [APP, EQ, FETCHER, MAIN]}
            atomic_write_json(task_root / "decision" / "decision.json", decision)
            final_targets = self._targets()
            review_user = {
                "owner_goal": request.goal,
                "owner_adopt_existing_paths": request.adopt_existing_paths,
                "final_targets": final_targets,
            }
            request_raw = {
                "messages": [
                    {"role": "system", "content": "old review prompt"},
                    {"role": "user", "content": json.dumps(review_user)},
                ]
            }
            review_call = task_root / "provider_calls" / "review" / "provider-1-ollama-analysis-review"
            atomic_write_json(review_call / "request.raw.json", request_raw)
            expected_findings = [
                {
                    "description": "The unified_diff for app/src/main/kotlin/com/music/echo/App.kt includes an addition of 'EmbeddedArtworkFetcher.Factory()' which is not explicitly authorized in the owner_goal.",
                    "fact_id": FACT,
                },
                {
                    "description": "The unified_diff for app/src/main/kotlin/com/music/echo/utils/EmbeddedArtworkFetcher.kt shows a new file being added, which is not explicitly authorized in the owner_goal.",
                    "fact_id": FACT,
                },
            ]
            review = {"approved": False, "fact_ids": [], "findings": expected_findings}
            atomic_write_json(task_root / "decision" / "review.json", review)
            atomic_write_json(task_root / "decision" / "review-provider.json", {"provider_id": "old", "model": "old"})
            review_response = json.dumps(review, ensure_ascii=False, indent=2) + "\n"
            (review_call / "response-content.txt").parent.mkdir(parents=True, exist_ok=True)
            (review_call / "response-content.txt").write_text(review_response, encoding="utf-8")
            candidate_main = task_root / "candidate" / "files" / MAIN
            candidate_main.parent.mkdir(parents=True, exist_ok=True)
            candidate_main.write_text("current main without diagnostic\n", encoding="utf-8")
            failure = {
                "phase": "DECIDE",
                "verdict": Verdict.FAILED_DESKTOP_VERIFICATION.value,
                "code": "DESKTOP_VERIFICATION",
                "message": "Independent review blocked the candidate.",
                "details": {"findings": expected_findings},
            }
            atomic_write_json(task_root / "failure.json", failure)
            state.failure = failure
            store.save(state)

            signature = {
                "failure_sha256": sha256_file(task_root / "failure.json"),
                "decision_sha256": sha256_file(task_root / "decision" / "decision.json"),
                "review_sha256": sha256_file(task_root / "decision" / "review.json"),
                "review_provider_sha256": sha256_file(task_root / "decision" / "review-provider.json"),
                "review_request_sha256": sha256_file(review_call / "request.raw.json"),
                "review_response_sha256": sha256_file(review_call / "response-content.txt"),
                "candidate_mainactivity_sha256": sha256_file(candidate_main),
                "fact_id": FACT,
                "paths": [APP, FETCHER],
            }
            before_owner = {path: (owner / path).read_bytes() for path in [APP, MAIN, EQ, FETCHER]}
            before_state = (task_root / "state.json").read_bytes()
            wrong_signature = dict(signature)
            wrong_signature["review_sha256"] = "0" * 64
            with mock.patch.dict("workspace.orchestrator._GATE4_FALSE_ADOPT_REVIEW_SIGNATURE", wrong_signature, clear=True):
                with self.assertRaises(ContractError):
                    orchestrator.prepare_required_target_plan(
                        request.task_id,
                        "This mismatched seal must fail without state change.",
                    )
            self.assertEqual((task_root / "state.json").read_bytes(), before_state)
            self.assertTrue((task_root / "decision" / "review.json").is_file())
            for path, data in before_owner.items():
                self.assertEqual((owner / path).read_bytes(), data)

            with mock.patch.dict("workspace.orchestrator._GATE4_FALSE_ADOPT_REVIEW_SIGNATURE", signature, clear=True):
                reopened = orchestrator.prepare_required_target_plan(
                    request.task_id,
                    "Archive the exact false owner-ADOPT authorization review and redraw safely.",
                )
            self.assertEqual(reopened.current_phase, "DECIDE")
            self.assertEqual(reopened.verdict, Verdict.PENDING.value)
            self.assertIsNone(reopened.failure)
            self.assertEqual(reopened.evidence["checkpointed_chunks"], 49)
            self.assertEqual(reopened.evidence["fact_count"], 207)
            receipt = json.loads((task_root / "review_retry_current.json").read_text(encoding="utf-8"))
            self.assertEqual(receipt["recovery_basis"], "exact-false-owner-adopt-authorization-review-signature")
            self.assertTrue(Path(receipt["archive_path"]).is_dir())
            self.assertFalse((task_root / "decision").exists())
            self.assertFalse((task_root / "candidate").exists())
            for path, data in before_owner.items():
                self.assertEqual((owner / path).read_bytes(), data)

    def test_exact_speculative_review_transaction_is_archived_without_owner_mutation(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            owner = root / "owner"
            init_repo(owner, {
                APP: "head app\n",
                MAIN: "head main\n",
                EQ: "head eq\n",
            })
            (owner / APP).write_text("current app with fetcher factory\n", encoding="utf-8")
            (owner / MAIN).write_text("current main with diagnostic\n", encoding="utf-8")
            (owner / EQ).write_text("current eq multichannel\n", encoding="utf-8")
            (owner / FETCHER).parent.mkdir(parents=True, exist_ok=True)
            (owner / FETCHER).write_text("current embedded artwork fetcher\n", encoding="utf-8")
            owner_state = GitRepository(owner).inspect()

            runtime = root / "runtime"
            config_path = root / "config.json"
            config_path.write_text(json.dumps({
                "runtime_root": str(runtime),
                "providers": [],
                "routes": {},
                "apply_verified_state": True,
                "commit_verified_state": True,
            }), encoding="utf-8")
            profile = ProjectProfile(
                project_id="echo-music",
                project_root=str(owner),
                project_type="android-existing",
                source_roots=["app/src/main/kotlin"],
                document_paths=[],
                include_extensions=[".kt"],
                exclude_globs=[],
                build_wrapper=None,
                build_tasks=[],
                artifact_paths=[],
            )
            request = self._request()
            required_hashes = {
                APP: sha256_file(owner / APP),
                MAIN: sha256_file(owner / MAIN),
                EQ: sha256_file(owner / EQ),
                FETCHER: sha256_file(owner / FETCHER),
            }
            request = TaskRequest(**{
                **asdict(request),
                "required_git_head": owner_state.head,
                "required_status_sha256": owner_state.status_sha256,
                "required_file_sha256": required_hashes,
            })
            orchestrator = WorkspaceOrchestrator(config_path, router=ProviderRouter([], {}))
            task_root = runtime / "tasks" / request.task_id
            task_root.mkdir(parents=True)
            orchestrator._save_inputs(task_root, profile, request)
            store = orchestrator._state_store(task_root)
            state = store.create(request.task_id, request.project_id, task_root)
            orchestrator._write_run_context(
                task_root,
                task_root / "inputs" / "project-profile.json",
                task_root / "inputs" / "task-request.json",
            )
            state.completed_phases = ["UNDERSTAND"]
            state.current_phase = "DECIDE"
            state.verdict = Verdict.FAILED_DESKTOP_VERIFICATION.value
            state.baseline = asdict(owner_state)
            state.evidence = {"checkpointed_chunks": 49, "fact_count": 207}
            state.completed_side_effects = []

            candidate_main = task_root / "candidate" / "files" / MAIN
            candidate_main.parent.mkdir(parents=True, exist_ok=True)
            candidate_main.write_text("current main without diagnostic\n", encoding="utf-8")
            candidate_hash = sha256_file(candidate_main)
            final_targets = [
                {"path": APP, "action": "ADOPT", "before_sha256": required_hashes[APP], "after_sha256": required_hashes[APP]},
                {"path": EQ, "action": "ADOPT", "before_sha256": required_hashes[EQ], "after_sha256": required_hashes[EQ]},
                {"path": FETCHER, "action": "ADOPT", "before_sha256": required_hashes[FETCHER], "after_sha256": required_hashes[FETCHER]},
                {"path": MAIN, "action": "MODIFY", "before_sha256": required_hashes[MAIN], "after_sha256": candidate_hash},
            ]
            authorization = [
                {
                    "path": item["path"],
                    "action": item["action"],
                    "authorization_basis": (
                        "OWNER_EXPLICIT_EXACT_CURRENT_BYTES"
                        if item["action"] == "ADOPT"
                        else "CONTROLLER_BOUNDED_TARGET"
                    ),
                    "before_sha256": item["before_sha256"],
                    "after_sha256": item["after_sha256"],
                }
                for item in final_targets
            ]
            decision = {"target_paths": [APP, MAIN, EQ, FETCHER]}
            atomic_write_json(task_root / "decision" / "decision.json", decision)
            review_user = {
                "owner_goal": request.goal,
                "owner_adopt_existing_paths": request.adopt_existing_paths,
                "controller_authorization": authorization,
                "final_targets": final_targets,
            }
            request_raw = {
                "messages": [
                    {"role": "system", "content": "concrete review only"},
                    {"role": "user", "content": json.dumps(review_user)},
                ]
            }
            review_call = task_root / "provider_calls" / "review" / "provider-1-ollama-analysis-review"
            atomic_write_json(review_call / "request.raw.json", request_raw)
            finding = {
                "code": "UNSAFE_STATE_CHANGE",
                "description": (
                    "The adoption of EmbeddedArtworkFetcher introduces a new component to the ImageLoader "
                    "that handles embedded artwork extraction. This change could potentially introduce unsafe "
                    "state changes or unexpected behavior if not properly tested."
                ),
                "fact_id": FACT,
                "path": FETCHER,
            }
            review = {"approved": False, "fact_ids": [FACT], "findings": [finding]}
            atomic_write_json(task_root / "decision" / "review.json", review)
            atomic_write_json(task_root / "decision" / "review-provider.json", {"provider_id": "local", "model": "review"})
            (review_call / "response-content.txt").parent.mkdir(parents=True, exist_ok=True)
            (review_call / "response-content.txt").write_text(json.dumps(review), encoding="utf-8")
            failure = {
                "phase": "DECIDE",
                "verdict": Verdict.FAILED_DESKTOP_VERIFICATION.value,
                "code": "DESKTOP_VERIFICATION",
                "message": "Independent review blocked the candidate.",
                "details": {"findings": [finding]},
            }
            atomic_write_json(task_root / "failure.json", failure)
            state.failure = failure
            store.save(state)

            signature = {
                "candidate_mainactivity_sha256": candidate_hash,
                "finding": finding,
                "authorization_basis": "OWNER_EXPLICIT_EXACT_CURRENT_BYTES",
                "recovery_basis": "exact-speculative-owner-adopt-review-signature",
            }
            before_owner = {path: (owner / path).read_bytes() for path in [APP, MAIN, EQ, FETCHER]}
            before_state = (task_root / "state.json").read_bytes()
            wrong_signature = dict(signature)
            wrong_signature["candidate_mainactivity_sha256"] = "0" * 64
            with mock.patch.dict(
                "workspace.orchestrator._GATE4_SPECULATIVE_ADOPT_REVIEW_SIGNATURE",
                wrong_signature,
                clear=True,
            ):
                with self.assertRaises(ContractError):
                    orchestrator.prepare_required_target_plan(
                        request.task_id,
                        "A mismatched candidate seal must fail without state change.",
                    )
            self.assertEqual((task_root / "state.json").read_bytes(), before_state)
            for path, data in before_owner.items():
                self.assertEqual((owner / path).read_bytes(), data)

            with mock.patch.dict(
                "workspace.orchestrator._GATE4_SPECULATIVE_ADOPT_REVIEW_SIGNATURE",
                signature,
                clear=True,
            ):
                reopened = orchestrator.prepare_required_target_plan(
                    request.task_id,
                    "Archive the exact hypothetical finding and redraw concrete review safely.",
                )
            self.assertEqual(reopened.current_phase, "DECIDE")
            self.assertEqual(reopened.verdict, Verdict.PENDING.value)
            self.assertIsNone(reopened.failure)
            self.assertEqual(reopened.evidence["checkpointed_chunks"], 49)
            self.assertEqual(reopened.evidence["fact_count"], 207)
            receipt = json.loads((task_root / "review_retry_current.json").read_text(encoding="utf-8"))
            self.assertEqual(receipt["recovery_basis"], "exact-speculative-owner-adopt-review-signature")
            self.assertEqual(receipt["recovery_mode"], "speculative-owner-adopt-risk")
            self.assertEqual(receipt["blocked_adopt_paths"], [FETCHER])
            self.assertTrue(Path(receipt["archive_path"]).is_dir())
            self.assertFalse((task_root / "decision").exists())
            self.assertFalse((task_root / "candidate").exists())
            for path, data in before_owner.items():
                self.assertEqual((owner / path).read_bytes(), data)

    def test_false_adopt_authorization_claim_fails_closed_as_review_protocol(self):
        # A broad DESKTOP_VERIFICATION recovery is forbidden; only the exact authorization
        # contradiction is protocol-invalid, while concrete supported findings remain blocking.
        request = self._request()
        payload = {
            "approved": False,
            "fact_ids": [FACT],
            "findings": [{
                "code": "MISSING_INTEGRATION",
                "path": FETCHER,
                "description": "The new file is not explicitly authorized.",
                "fact_id": FACT,
            }],
        }
        with self.assertRaises(ProviderProtocolError):
            validate_review_response(payload, request, self._targets(), [FACT])


if __name__ == "__main__":
    unittest.main()
