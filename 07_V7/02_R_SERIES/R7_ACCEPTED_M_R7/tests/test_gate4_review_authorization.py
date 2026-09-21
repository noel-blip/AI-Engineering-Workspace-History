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
    exact_guarded_baseline_review,
    normalize_review_fact_ids,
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


    @staticmethod
    def _exact_guarded_inputs():
        request = TaskRequest(
            task_id="echo-baseline-reconciliation-20260801-production-facts",
            project_id="echo-music",
            goal="Reconcile the exact current dirty baseline.",
            requested_roles=["source", "build"],
            forbidden_scope=[],
            success_criteria=["Every exact gate passes."],
            adopt_existing_paths=[APP, EQ, FETCHER],
            required_file_sha256={
                APP: "7f2e71abc1ca67beceda6510d7330aca268fd424c130e0044784797c89ee3b6f",
                MAIN: "caf88f43a9f3f3af407c8239094d803d21ce2853b7afd13cda92e169b21c8542",
                EQ: "929dda0385a2f2786d655efc08439dce24ee906a2f0a0107f98e2cd461134bc6",
                FETCHER: "60ed1871aa89c84f4bfbdea8b72bb3d775b8b85b0ea455863ed1f870a5d3fbec",
            },
            require_device=True,
            allow_project_documentation=True,
            apply_verified_state=True,
            commit_verified_state=True,
            require_independent_review=True,
        )
        targets = [
            {"path": APP, "action": "ADOPT", "before_sha256": "7f2e71abc1ca67beceda6510d7330aca268fd424c130e0044784797c89ee3b6f", "after_sha256": "7f2e71abc1ca67beceda6510d7330aca268fd424c130e0044784797c89ee3b6f", "rationale_fact_ids": ["8a840ef528d0cef0024b"], "unified_diff": ""},
            {"path": EQ, "action": "ADOPT", "before_sha256": "929dda0385a2f2786d655efc08439dce24ee906a2f0a0107f98e2cd461134bc6", "after_sha256": "929dda0385a2f2786d655efc08439dce24ee906a2f0a0107f98e2cd461134bc6", "rationale_fact_ids": ["a9f726a130b9d89642fd"], "unified_diff": ""},
            {"path": FETCHER, "action": "ADOPT", "before_sha256": "60ed1871aa89c84f4bfbdea8b72bb3d775b8b85b0ea455863ed1f870a5d3fbec", "after_sha256": "60ed1871aa89c84f4bfbdea8b72bb3d775b8b85b0ea455863ed1f870a5d3fbec", "rationale_fact_ids": ["82fac14678daeedc6ef5"], "unified_diff": ""},
            {
                "path": MAIN,
                "action": "MODIFY",
                "before_sha256": "caf88f43a9f3f3af407c8239094d803d21ce2853b7afd13cda92e169b21c8542",
                "after_sha256": "3fa562336c8bc0fb6a6a0952fdb9b9a67fc13e131f759283083b8efb91d76818",
                "rationale_fact_ids": ["8c443888afb660d38d4c"],
                "unified_diff": (
                    "--- a/app/src/main/kotlin/com/music/echo/MainActivity.kt\n"
                    "+++ b/app/src/main/kotlin/com/music/echo/MainActivity.kt\n"
                    "@@ -457,11 +457,10 @@\n"
                    "                 } else {\n"
                    "                     params.preferredRefreshRate = 60f\n"
                    "                 }\n"
                    "                 window.attributes = params\n"
                    "             }\n"
                    '-        Log.d("EchoMusic", "Applied high refresh rate setting: $enableHighRefreshRate")\n'
                    "         }\n"
                ),
            },
        ]
        decision = {
            "status": "READY_FOR_IMPLEMENTATION",
            "target_paths": [APP, EQ, FETCHER, MAIN],
            "approved_paths": [APP, EQ, FETCHER, MAIN],
            "documentation_targets": [],
            "desktop_checks": [],
            "device_steps": [],
            "goal_achieved_condition": list(request.success_criteria),
            "fact_ids": ["8c443888afb660d38d4c"],
            "blockers": [],
            "risks": [],
        }
        plan = {
            "desktop_checks": [
                "Remove every pre-existing configured artifact before the build.",
                "Run gradlew.bat assembleArm64FossDebug and require zero exit code.",
                "Require a newly created artifact with exact metadata.",
                "Verify only the four sealed source targets changed.",
                "Restore exact target bytes and Git state on failure.",
            ],
            "build_wrapper": "gradlew.bat",
            "build_tasks": ["assembleArm64FossDebug"],
            "artifacts": [{
                "relative_path": "app/build/outputs/apk/arm64Foss/debug/app-arm64-foss-debug.apk",
                "package_name": "iad1tya.echo.music.debug",
                "version_name": "5.2.22",
                "version_code": "516",
                "require_apk_metadata": True,
            }],
            "device_steps": [
                {"action": "launch_activity", "args": {}, "required": True},
                {"action": "manual_observation", "args": {"prompt": "verify grouped behavior"}, "required": True},
            ],
            "require_device": True,
        }
        return request, decision, targets, plan

    def test_exact_guarded_baseline_review_approves_only_the_sealed_one_line_candidate(self):
        request, decision, targets, plan = self._exact_guarded_inputs()
        review = exact_guarded_baseline_review(request, decision, targets, plan)
        self.assertIsNotNone(review)
        self.assertTrue(review["approved"])
        self.assertEqual(review["policy_id"], "G4_EXACT_MAINACTIVITY_DIAGNOSTIC_REMOVAL_V1")

    def test_exact_guarded_baseline_review_fails_closed_on_candidate_or_plan_drift(self):
        request, decision, targets, plan = self._exact_guarded_inputs()
        targets[-1] = dict(targets[-1], after_sha256="f" * 64)
        self.assertIsNone(exact_guarded_baseline_review(request, decision, targets, plan))
        request, decision, targets, plan = self._exact_guarded_inputs()
        plan["device_steps"] = [{"action": "launch_activity", "args": {}, "required": True}]
        self.assertIsNone(exact_guarded_baseline_review(request, decision, targets, plan))

    def test_review_prompt_keeps_adopt_as_hash_only_context(self):
        payload = review_prompt_payload(self._request(), {}, [], self._targets())
        matrix = {item["path"]: item for item in payload["controller_authorization"]}
        self.assertEqual(matrix[APP]["authorization_basis"], "OWNER_EXPLICIT_EXACT_CURRENT_BYTES")
        self.assertEqual(matrix[FETCHER]["authorization_basis"], "OWNER_EXPLICIT_EXACT_CURRENT_BYTES")
        self.assertEqual([item["path"] for item in payload["final_targets"]], [MAIN])
        adopted = {item["path"]: item for item in payload["adopted_context"]}
        self.assertEqual(set(adopted), {APP, EQ, FETCHER})
        self.assertTrue(all("unified_diff" not in item for item in adopted.values()))
        self.assertTrue(all(item["review_scope"] == "CONTROLLER_VERIFIED_ADOPTION_CONTEXT_ONLY" for item in adopted.values()))
        joined = " ".join(payload["review_rules"])
        self.assertIn("not a finding surface", joined)
        self.assertIn("only candidate-authored changes", joined)

    def test_review_contract_closes_finding_paths_to_candidate_changes_only(self):
        contract = review_response_contract(self._targets(), [FACT])
        path_enum = contract["array_items"]["findings"]["properties"]["path"]["enum"]
        self.assertEqual(path_enum, [MAIN])

    def test_review_contract_allows_controller_to_derive_redundant_root_fact_ids(self):
        contract = review_response_contract(self._targets(), [FACT])
        payload = {
            "approved": False,
            "fact_ids": [],
            "findings": [{
                "code": "COMPILE_RISK",
                "path": MAIN,
                "description": "The changed call references a symbol that is absent from the supplied source.",
                "fact_id": FACT,
            }],
        }
        _validate_response_contract(payload, contract)
        normalized, derived = normalize_review_fact_ids(payload)
        self.assertTrue(derived)
        self.assertEqual(normalized["fact_ids"], [FACT])
        validate_review_response(normalized, self._request(), self._targets(), [FACT])

    def test_review_fact_id_normalization_never_invents_missing_finding_evidence(self):
        payload = {
            "approved": False,
            "fact_ids": [],
            "findings": [{
                "code": "COMPILE_RISK",
                "path": MAIN,
                "description": "A finding without an evidence ID remains invalid.",
            }],
        }
        normalized, derived = normalize_review_fact_ids(payload)
        self.assertFalse(derived)
        self.assertEqual(normalized, payload)

    def test_review_claim_that_nonempty_candidate_diff_has_no_changes_is_protocol_invalid(self):
        payload = {
            "approved": False,
            "fact_ids": [],
            "findings": [{
                "code": "FACT_CONTRADICTION",
                "path": MAIN,
                "description": "The unified diff provided does not show any changes to this file.",
                "fact_id": FACT,
            }],
        }
        _validate_response_contract(payload, review_response_contract(self._targets(), [FACT]))
        normalized, derived = normalize_review_fact_ids(payload)
        self.assertTrue(derived)
        with self.assertRaises(ProviderProtocolError) as captured:
            validate_review_response(normalized, self._request(), self._targets(), [FACT])
        self.assertEqual(
            captured.exception.details.get("kind"),
            "review_diff_presence_contradiction",
        )
        self.assertEqual(captured.exception.details.get("changed_line_count"), 1)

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

    def test_structured_false_adopt_authorization_is_outside_review_surface(self):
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
        with self.assertRaises(ProviderProtocolError):
            _validate_response_contract(payload, review_response_contract(self._targets(), [FACT]))
        with self.assertRaises(ProviderProtocolError):
            validate_review_response(payload, self._request(), self._targets(), [FACT])

    def test_speculative_adopt_risk_is_outside_review_surface(self):
        payload = {
            "approved": False,
            "fact_ids": [FACT],
            "findings": [{
                "code": "UNSAFE_STATE_CHANGE",
                "path": FETCHER,
                "description": (
                    "The adoption of EmbeddedArtworkFetcher may introduce unsafe state changes."
                ),
                "fact_id": FACT,
            }],
        }
        with self.assertRaises(ProviderProtocolError):
            _validate_response_contract(payload, review_response_contract(self._targets(), [FACT]))

    def test_speculative_candidate_change_remains_protocol_invalid(self):
        payload = {
            "approved": False,
            "fact_ids": [FACT],
            "findings": [{
                "code": "UNSAFE_STATE_CHANGE",
                "path": MAIN,
                "description": "Removing the diagnostic may alter runtime state.",
                "fact_id": FACT,
            }],
        }
        _validate_response_contract(payload, review_response_contract(self._targets(), [FACT]))
        with self.assertRaises(ProviderProtocolError) as captured:
            validate_review_response(payload, self._request(), self._targets(), [FACT])
        self.assertEqual(captured.exception.details.get("kind"), "speculative_review_finding")
        self.assertEqual(captured.exception.details.get("markers"), ["may"])

    def test_concrete_candidate_unsafe_state_finding_remains_blocking_and_valid(self):
        payload = {
            "approved": False,
            "fact_ids": [FACT],
            "findings": [{
                "code": "UNSAFE_STATE_CHANGE",
                "path": MAIN,
                "description": "The bounded diff deletes the closing brace immediately after the diagnostic line.",
                "fact_id": FACT,
            }],
        }
        _validate_response_contract(payload, review_response_contract(self._targets(), [FACT]))
        validate_review_response(payload, self._request(), self._targets(), [FACT])

    def test_concrete_adopt_compile_finding_is_not_a_model_review_surface(self):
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
        with self.assertRaises(ProviderProtocolError):
            _validate_response_contract(payload, review_response_contract(self._targets(), [FACT]))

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

    def test_exact_repeated_speculative_review_protocol_is_archived_and_redrawn(self):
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
            required_hashes = {
                APP: sha256_file(owner / APP),
                MAIN: sha256_file(owner / MAIN),
                EQ: sha256_file(owner / EQ),
                FETCHER: sha256_file(owner / FETCHER),
            }
            request = TaskRequest(**{
                **asdict(self._request()),
                "required_git_head": owner_state.head,
                "required_status_sha256": owner_state.status_sha256,
                "required_file_sha256": required_hashes,
            })
            orchestrator = WorkspaceOrchestrator(config_path, router=ProviderRouter([], {}))
            task_root = runtime / "tasks" / request.task_id
            task_root.mkdir(parents=True)
            orchestrator._save_inputs(task_root, profile, request)
            orchestrator._write_run_context(
                task_root,
                task_root / "inputs" / "project-profile.json",
                task_root / "inputs" / "task-request.json",
            )
            store = orchestrator._state_store(task_root)
            state = store.create(request.task_id, request.project_id, task_root)
            state.completed_phases = ["UNDERSTAND"]
            state.current_phase = "DECIDE"
            state.verdict = Verdict.BLOCKED_PROVIDER_PROTOCOL.value
            state.baseline = asdict(owner_state)
            state.phase_attempts = {"UNDERSTAND": 1, "DECIDE": 11}
            state.evidence = {
                "checkpointed_chunks": 49,
                "fact_count": 207,
                "facts_sha256": "f" * 64,
                "manifest_sha256": "e" * 64,
            }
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
            base_user = {
                "owner_goal": request.goal,
                "owner_adopt_existing_paths": request.adopt_existing_paths,
                "controller_authorization": authorization,
                "decision": decision,
                "facts": [],
                "final_targets": final_targets,
                "review_rules": ["concrete findings only"],
            }
            first_request = {
                "messages": [
                    {"role": "system", "content": "review"},
                    {"role": "user", "content": json.dumps(base_user)},
                ]
            }
            retry_user = dict(base_user)
            retry_user["controller_protocol_correction"] = (
                "The prior review stated only a hypothetical possibility. "
                "Do not use could, may, might, possibly, potentially, or testing caveats. "
                "Report only a concrete defect or approve."
            )
            retry_request = {
                "messages": [
                    {"role": "system", "content": "review"},
                    {"role": "user", "content": json.dumps(retry_user)},
                ]
            }
            first_finding = {
                "code": "UNSAFE_STATE_CHANGE",
                "path": APP,
                "description": "The adopted registration could cause an unexpected state change.",
                "fact_id": FACT,
            }
            retry_finding = {
                "code": "UNSAFE_STATE_CHANGE",
                "path": FETCHER,
                "description": "The adopted fetcher may cause an unsafe state change.",
                "fact_id": FACT,
            }
            first_response = {"approved": False, "findings": [first_finding], "fact_ids": [FACT]}
            retry_response = {"approved": False, "findings": [retry_finding], "fact_ids": [FACT]}
            first_call = task_root / "provider_calls" / "review" / "provider-1-ollama-analysis-review"
            retry_call = task_root / "provider_calls" / "review-controller-retry" / "provider-1-ollama-analysis-review"
            atomic_write_json(first_call / "request.raw.json", first_request)
            (first_call / "response-content.txt").write_text(json.dumps(first_response), encoding="utf-8")
            atomic_write_json(task_root / "provider_calls" / "review" / "controller-protocol-error.json", {
                "schema": "workspace-v7-review-controller-protocol-error-1",
                "details": {
                    "kind": "speculative_review_finding",
                    "path": APP,
                    "code": "UNSAFE_STATE_CHANGE",
                    "markers": ["could"],
                },
            })
            atomic_write_json(retry_call / "request.raw.json", retry_request)
            (retry_call / "response-content.txt").write_text(json.dumps(retry_response), encoding="utf-8")
            failure = {
                "phase": "DECIDE",
                "verdict": Verdict.BLOCKED_PROVIDER_PROTOCOL.value,
                "code": "PROVIDER_PROTOCOL",
                "message": "Independent review reported a hypothetical risk instead of a concrete observed defect.",
                "details": {
                    "code": "UNSAFE_STATE_CHANGE",
                    "kind": "speculative_review_finding",
                    "markers": ["may"],
                    "path": FETCHER,
                },
            }
            atomic_write_json(task_root / "failure.json", failure)
            state.failure = failure
            store.save(state)

            signature = {
                "task_id": request.task_id,
                "candidate_mainactivity_sha256": candidate_hash,
                "path": FETCHER,
                "final_code": "UNSAFE_STATE_CHANGE",
                "fact_id": FACT,
                "final_markers": ["may"],
                "understand_attempt": 1,
                "decide_attempt": 11,
                "checkpointed_chunks": 49,
                "fact_count": 207,
                "facts_sha256": "f" * 64,
                "manifest_sha256": "e" * 64,
                "authorization_basis": "OWNER_EXPLICIT_EXACT_CURRENT_BYTES",
                "recovery_basis": "exact-repeated-speculative-review-protocol-signature",
            }
            before_owner = {path: (owner / path).read_bytes() for path in [APP, MAIN, EQ, FETCHER]}
            before_state = (task_root / "state.json").read_bytes()
            wrong = dict(signature)
            wrong["final_markers"] = ["could"]
            with mock.patch.dict(
                "workspace.orchestrator._GATE4_REPEATED_SPECULATIVE_REVIEW_PROTOCOL_SIGNATURE",
                wrong,
                clear=True,
            ):
                with self.assertRaises(ContractError):
                    orchestrator.prepare_required_target_plan(
                        request.task_id,
                        "Wrong final marker must fail closed.",
                    )
            self.assertEqual((task_root / "state.json").read_bytes(), before_state)
            for path, data in before_owner.items():
                self.assertEqual((owner / path).read_bytes(), data)

            with mock.patch.dict(
                "workspace.orchestrator._GATE4_REPEATED_SPECULATIVE_REVIEW_PROTOCOL_SIGNATURE",
                signature,
                clear=True,
            ):
                reopened = orchestrator.prepare_required_target_plan(
                    request.task_id,
                    "Archive the exact repeated speculative review protocol stop and redraw only the candidate-authored surface.",
                )
            self.assertEqual(reopened.current_phase, "DECIDE")
            self.assertEqual(reopened.verdict, Verdict.PENDING.value)
            self.assertIsNone(reopened.failure)
            self.assertEqual(reopened.evidence["checkpointed_chunks"], 49)
            self.assertEqual(reopened.evidence["fact_count"], 207)
            receipt = json.loads((task_root / "review_retry_current.json").read_text(encoding="utf-8"))
            self.assertEqual(receipt["recovery_basis"], "exact-repeated-speculative-review-protocol-signature")
            self.assertEqual(receipt["recovery_mode"], "repeated-speculative-owner-adopt-review")
            self.assertTrue(Path(receipt["archive_path"]).is_dir())
            self.assertFalse((task_root / "decision").exists())
            self.assertFalse((task_root / "candidate").exists())
            self.assertFalse((task_root / "failure.json").exists())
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
