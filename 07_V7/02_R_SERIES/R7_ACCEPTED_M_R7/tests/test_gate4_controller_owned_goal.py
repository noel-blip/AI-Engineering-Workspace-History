from __future__ import annotations

import json
import tempfile
import threading
import unittest
from unittest import mock
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from workspace.constants import DEFAULT_DECISION_REQUEST_MAX_BYTES
from workspace.errors import ContractError, ProviderProtocolError
from workspace.io_utils import atomic_write_json, canonical_json_bytes, sha256_bytes
from workspace.models import Fact, ProjectProfile, TaskRequest, Verdict
from workspace.orchestrator import WorkspaceOrchestrator, _SUPPORTED_DEVICE_ACTIONS
from workspace.protocol import (
    decision_prompt_payload,
    decision_response_contract,
    decision_system_prompt,
    required_decision_fact_ids,
    required_decision_target_paths,
)
from workspace.providers import OllamaProvider
from workspace.repository import GitRepository

import test_orchestrator_integration as integration_fixture


class _DecisionHandler(BaseHTTPRequestHandler):
    response_model = "fixture-model"
    response_payloads = []
    requests = []

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        request = json.loads(self.rfile.read(length).decode("utf-8"))
        type(self).requests.append(request)
        payload = type(self).response_payloads.pop(0)
        content = json.dumps(payload)
        split = max(1, len(content) // 2)
        events = [
            {
                "model": type(self).response_model,
                "done": False,
                "message": {"role": "assistant", "content": content[:split]},
            },
            {
                "model": type(self).response_model,
                "done": True,
                "message": {"role": "assistant", "content": content[split:]},
                "prompt_eval_count": 1,
                "eval_count": 1,
            },
        ]
        body = b"".join((json.dumps(item) + "\n").encode("utf-8") for item in events)
        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format, *args):
        return


class Gate4ControllerOwnedGoalTests(unittest.TestCase):
    def _server(self, payloads):
        _DecisionHandler.response_payloads = list(payloads)
        _DecisionHandler.requests = []
        server = ThreadingHTTPServer(("127.0.0.1", 0), _DecisionHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        return server

    def test_real_owner_goal_checklist_is_controller_stamped_without_retry(self):
        root = Path(__file__).resolve().parents[1]
        replay = json.loads((root / "GATE4_DECISION_DUPLICATED_SUCCESS_REAL_EVIDENCE_REPLAY.json").read_text(encoding="utf-8"))
        task = TaskRequest(**replay["replay"]["task_request"])
        profile = ProjectProfile(**replay["replay"]["project_profile"])
        manifest = replay["replay"]["manifest"]
        facts = [Fact(**item) for item in replay["replay"]["decision_facts"]]
        required_targets = required_decision_target_paths(task)
        required_facts = required_decision_fact_ids(task, manifest, facts, required_targets)
        document_paths = sorted({item.replace("\\", "/") for item in profile.document_paths})
        allowed_targets = list(required_targets)
        if task.allow_project_documentation:
            allowed_targets.extend(path for path in document_paths if path not in allowed_targets)
        response = {
            "status": "READY_FOR_IMPLEMENTATION",
            "target_paths": list(required_targets),
            "approved_paths": list(required_targets),
            "risks": ["Preserve the three adopted files and remove only the diagnostic line."],
            "desktop_checks": ["Run the exact configured build and verify the expected APK."],
            "device_steps": [],
            "documentation_targets": [],
            # Recreate the real owner run: the model returned only one of eleven exact items.
            "goal_achieved_condition": [task.success_criteria[-1]],
            "fact_ids": list(required_facts),
            "blockers": [],
        }
        server = self._server([response])
        try:
            provider = OllamaProvider(
                "local",
                f"http://127.0.0.1:{server.server_port}",
                {"decision": "fixture-model"},
                high_risk_allowed=True,
                allow_sensitive_payload=True,
            )
            with tempfile.TemporaryDirectory() as temp:
                call_dir = Path(temp)
                result = provider.call_json(
                    purpose="decision",
                    system_prompt=decision_system_prompt(),
                    user_payload=decision_prompt_payload(
                        task, profile, manifest, facts, required_targets, required_facts
                    ),
                    response_contract=decision_response_contract(
                        [fact.fact_id for fact in facts],
                        allowed_targets,
                        document_paths,
                        sorted(_SUPPORTED_DEVICE_ACTIONS),
                        task.success_criteria,
                        required_targets,
                        required_facts,
                    ),
                    call_dir=call_dir,
                )
                self.assertEqual(result.payload["goal_achieved_condition"], task.success_criteria)
                self.assertEqual(len(_DecisionHandler.requests), 1)
                self.assertTrue((call_dir / "controller-normalization.json").is_file())
                receipt = json.loads((call_dir / "controller-normalization.json").read_text(encoding="utf-8"))
                self.assertEqual(receipt["model_item_count"], 1)
                self.assertEqual(receipt["controller_item_count"], len(task.success_criteria))
                self.assertFalse((call_dir / "retry-2").exists())
                self.assertLessEqual((call_dir / "request.raw.json").stat().st_size, DEFAULT_DECISION_REQUEST_MAX_BYTES)
        finally:
            server.shutdown()
            server.server_close()

    def test_protocol_repair_hint_does_not_repeat_schema_owned_values(self):
        first = {
            "status": "READY_FOR_IMPLEMENTATION",
            "target_paths": ["a.txt"],
            "approved_paths": ["a.txt"],
            "risks": [],
            "desktop_checks": ["Build."],
            "device_steps": [],
            "documentation_targets": [],
            "goal_achieved_condition": ["done"],
            "fact_ids": ["f-a"],
            "blockers": [],
        }
        second = dict(first)
        second["target_paths"] = ["a.txt", "very/long/controller-owned-required-target-b.txt"]
        second["approved_paths"] = list(second["target_paths"])
        second["fact_ids"] = ["f-a", "f-b"]
        server = self._server([first, second])
        try:
            provider = OllamaProvider(
                "local",
                f"http://127.0.0.1:{server.server_port}",
                {"decision": "fixture-model"},
                high_risk_allowed=True,
                allow_sensitive_payload=True,
            )
            with tempfile.TemporaryDirectory() as temp:
                result = provider.call_json(
                    purpose="decision",
                    system_prompt="strict",
                    user_payload={"facts": []},
                    response_contract=decision_response_contract(
                        ["f-a", "f-b"],
                        ["a.txt", "very/long/controller-owned-required-target-b.txt"],
                        [],
                        ["launch_activity"],
                        ["done"],
                        ["a.txt", "very/long/controller-owned-required-target-b.txt"],
                        ["f-a", "f-b"],
                    ),
                    call_dir=Path(temp),
                )
            self.assertEqual(result.payload["target_paths"], second["target_paths"])
            self.assertEqual(len(_DecisionHandler.requests), 2)
            retry_prompt = _DecisionHandler.requests[1]["messages"][0]["content"]
            self.assertIn("must contain at least 2 items", retry_prompt)
            self.assertNotIn("very/long/controller-owned-required-target-b.txt", retry_prompt)
        finally:
            server.shutdown()
            server.server_close()


    def test_retry_boundary_summary_preserves_the_first_protocol_error(self):
        first = {
            "status": "READY_FOR_IMPLEMENTATION",
            "target_paths": ["a.txt"],
            "approved_paths": ["a.txt"],
            "risks": [],
            "desktop_checks": ["Build."],
            "device_steps": [],
            "documentation_targets": [],
            "goal_achieved_condition": ["done"],
            "fact_ids": ["f-a"],
            "blockers": [],
        }
        server = self._server([first])
        try:
            provider = OllamaProvider(
                "local",
                f"http://127.0.0.1:{server.server_port}",
                {"decision": "fixture-model"},
                high_risk_allowed=True,
                allow_sensitive_payload=True,
            )
            with tempfile.TemporaryDirectory() as temp:
                call_dir = Path(temp)
                with mock.patch("workspace.providers.DEFAULT_DECISION_REQUEST_MAX_BYTES", 4096), mock.patch(
                    "workspace.providers._compact_protocol_repair_hint", return_value="x" * 5000
                ):
                    with self.assertRaises(ProviderProtocolError):
                        provider.call_json(
                            purpose="decision",
                            system_prompt="strict",
                            user_payload={"facts": []},
                            response_contract=decision_response_contract(
                                ["f-a", "f-b"],
                                ["a.txt", "b.txt"],
                                [],
                                ["launch_activity"],
                                ["done"],
                                ["a.txt", "b.txt"],
                                ["f-a", "f-b"],
                            ),
                            call_dir=call_dir,
                        )
                summary = json.loads((call_dir / "attempt-summary.json").read_text(encoding="utf-8"))
                self.assertEqual(summary["status"], "BLOCKED_PROVIDER_PROTOCOL")
                self.assertEqual(len(summary["attempts"]), 2)
                self.assertEqual(summary["attempts"][0]["attempt"], 1)
                self.assertEqual(summary["attempts"][1]["attempt"], 2)
                self.assertEqual(summary["attempts"][1]["kind"], "request_too_large")
                self.assertTrue((call_dir / "protocol-error.json").is_file())
                self.assertTrue((call_dir / "retry-2" / "request-boundary-error.json").is_file())
        finally:
            server.shutdown()
            server.server_close()

    def test_exact_failed_decide_transaction_is_archived_before_redraw(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            fixture = integration_fixture.OrchestratorIntegrationTests()
            owner, config, profile_path, request_path, runtime, provider, router = fixture._fixture(root, adopt=True)
            request_data = json.loads(request_path.read_text(encoding="utf-8"))
            owner_state = GitRepository(owner).inspect()
            request_data["goal"] = "Reconcile the exact current dirty fixture baseline into one verified clean Git commit."
            request_data["required_git_head"] = owner_state.head
            request_data["required_status_sha256"] = owner_state.status_sha256
            request_data["required_file_sha256"]["app.txt"] = sha256_bytes((owner / "app.txt").read_bytes())
            request_path.write_text(json.dumps(request_data), encoding="utf-8")

            orchestrator = WorkspaceOrchestrator(config, router=router)
            state = orchestrator.start(profile_path, request_path)
            task_root = Path(state.task_root)
            # Replace the completed DECIDE transaction with the exact current real failure shape.
            for relative in ["contract", "candidate", "decision", "provider_calls/decision"]:
                path = task_root / relative
                if path.is_dir():
                    import shutil
                    shutil.rmtree(path)
                elif path.exists():
                    path.unlink()
            decision_calls = task_root / "provider_calls" / "decision"
            (decision_calls / "retry-2").mkdir(parents=True)
            atomic_write_json(decision_calls / "protocol-error.json", {
                "message": "Provider key 'goal_achieved_condition' omitted controller-required items: ['x']",
            })
            atomic_write_json(decision_calls / "retry-2" / "request-boundary-error.json", {
                "status": "BLOCKED_PROVIDER_PROTOCOL",
                "kind": "request_too_large",
                "attempt": 2,
                "request_sha256": "3ff87d1bb2d687f5a8100db96a10dad4f1d153088ddde1fed0065b68c345737b",
                "request_bytes": 15550,
                "max_request_bytes": 14336,
            })
            state.completed_phases = ["UNDERSTAND"]
            state.current_phase = "DECIDE"
            state.verdict = "BLOCKED_PROVIDER_PROTOCOL"
            state.contract_path = None
            state.contract_sha256 = None
            state.approval_path = None
            state.completed_side_effects = []
            state.decision = {}
            state.failure = {
                "phase": "DECIDE",
                "verdict": "BLOCKED_PROVIDER_PROTOCOL",
                "code": "PROVIDER_PROTOCOL",
                "message": "Provider request exceeds the configured byte boundary.",
                "details": {
                    "kind": "request_too_large",
                    "attempt": 2,
                    "request_sha256": "3ff87d1bb2d687f5a8100db96a10dad4f1d153088ddde1fed0065b68c345737b",
                    "request_bytes": 15550,
                    "max_request_bytes": 14336,
                },
            }
            atomic_write_json(task_root / "failure.json", state.failure)
            orchestrator._state_store(task_root).save(state)
            checkpoints = state.evidence["checkpointed_chunks"]
            facts = state.evidence["fact_count"]

            reopened = orchestrator.prepare_required_target_plan(
                state.task_id,
                "Archive the exact incomplete owner-checklist response and oversized repair retry.",
            )
            self.assertEqual(reopened.current_phase, "DECIDE")
            self.assertEqual(reopened.verdict, Verdict.PENDING.value)
            self.assertIsNone(reopened.failure)
            self.assertEqual(reopened.evidence["checkpointed_chunks"], checkpoints)
            self.assertEqual(reopened.evidence["fact_count"], facts)
            self.assertFalse(decision_calls.exists())
            receipt = json.loads((task_root / "decision_retry_current.json").read_text(encoding="utf-8"))
            self.assertEqual(receipt["retry_request_bytes"], 15550)
            self.assertEqual(receipt["retry_request_max_bytes"], 14336)
            self.assertEqual(receipt["recovery_basis"], "per-attempt-files-and-state-signature")
            self.assertTrue(Path(receipt["archive_path"]).is_dir())
            self.assertEqual((owner / "app.txt").read_text(encoding="utf-8"), "before\n")


    def test_exact_failed_decide_recovers_from_durable_state_signature_when_old_attempt_files_are_absent(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            fixture = integration_fixture.OrchestratorIntegrationTests()
            owner, config, profile_path, request_path, runtime, provider, router = fixture._fixture(root, adopt=True)
            request_data = json.loads(request_path.read_text(encoding="utf-8"))
            owner_state = GitRepository(owner).inspect()
            request_data["goal"] = "Reconcile the exact current dirty fixture baseline into one verified clean Git commit."
            request_data["required_git_head"] = owner_state.head
            request_data["required_status_sha256"] = owner_state.status_sha256
            request_data["required_file_sha256"]["app.txt"] = sha256_bytes((owner / "app.txt").read_bytes())
            request_path.write_text(json.dumps(request_data), encoding="utf-8")

            orchestrator = WorkspaceOrchestrator(config, router=router)
            state = orchestrator.start(profile_path, request_path)
            task_root = Path(state.task_root)
            for relative in ["contract", "candidate", "decision", "provider_calls/decision"]:
                path = task_root / relative
                if path.is_dir():
                    import shutil
                    shutil.rmtree(path)
                elif path.exists():
                    path.unlink()
            state.completed_phases = ["UNDERSTAND"]
            state.current_phase = "DECIDE"
            state.verdict = "BLOCKED_PROVIDER_PROTOCOL"
            state.contract_path = None
            state.contract_sha256 = None
            state.approval_path = None
            state.completed_side_effects = []
            state.decision = {}
            state.failure = {
                "phase": "DECIDE",
                "verdict": "BLOCKED_PROVIDER_PROTOCOL",
                "code": "PROVIDER_PROTOCOL",
                "message": "Provider request exceeds the configured byte boundary.",
                "details": {
                    "status": "BLOCKED_PROVIDER_PROTOCOL",
                    "kind": "request_too_large",
                    "attempt": 2,
                    "request_sha256": "3ff87d1bb2d687f5a8100db96a10dad4f1d153088ddde1fed0065b68c345737b",
                    "request_bytes": 15550,
                    "max_request_bytes": 14336,
                },
            }
            atomic_write_json(task_root / "failure.json", state.failure)
            orchestrator._state_store(task_root).save(state)
            checkpoints = state.evidence["checkpointed_chunks"]
            facts = state.evidence["fact_count"]

            reopened = orchestrator.prepare_required_target_plan(
                state.task_id,
                "Archive the exact owner-checklist retry identified by its durable request seal.",
            )
            self.assertEqual(reopened.current_phase, "DECIDE")
            self.assertEqual(reopened.verdict, Verdict.PENDING.value)
            self.assertIsNone(reopened.failure)
            self.assertEqual(reopened.evidence["checkpointed_chunks"], checkpoints)
            self.assertEqual(reopened.evidence["fact_count"], facts)
            receipt = json.loads((task_root / "decision_retry_current.json").read_text(encoding="utf-8"))
            self.assertEqual(receipt["recovery_basis"], "exact-state-boundary-signature")
            self.assertFalse(receipt["first_protocol_error_present"])
            self.assertFalse(receipt["retry_boundary_error_present"])
            self.assertEqual(receipt["retry_request_sha256"], "3ff87d1bb2d687f5a8100db96a10dad4f1d153088ddde1fed0065b68c345737b")
            self.assertTrue(Path(receipt["archive_path"]).is_dir())
            self.assertEqual((owner / "app.txt").read_text(encoding="utf-8"), "before\n")

    def test_exact_failed_decide_recovers_from_legacy_state_signature_without_attempt_field(self):
        """Replay the exact durable shape emitted by G4_FOUR_PIECE_FIX.

        That older provider sealed the retry hash/bytes/max/status/kind but did not yet
        include `attempt` in request-boundary-error details. Recovery must accept only
        this exact legacy omission while retaining every other identity guard.
        """
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            fixture = integration_fixture.OrchestratorIntegrationTests()
            owner, config, profile_path, request_path, runtime, provider, router = fixture._fixture(root, adopt=True)
            request_data = json.loads(request_path.read_text(encoding="utf-8"))
            owner_state = GitRepository(owner).inspect()
            request_data["required_git_head"] = owner_state.head
            request_data["required_status_sha256"] = owner_state.status_sha256
            request_data["required_file_sha256"]["app.txt"] = sha256_bytes((owner / "app.txt").read_bytes())
            request_path.write_text(json.dumps(request_data), encoding="utf-8")

            orchestrator = WorkspaceOrchestrator(config, router=router)
            state = orchestrator.start(profile_path, request_path)
            task_root = Path(state.task_root)
            for relative in ["contract", "candidate", "decision", "provider_calls/decision"]:
                path = task_root / relative
                if path.is_dir():
                    import shutil
                    shutil.rmtree(path)
                elif path.exists():
                    path.unlink()
            state.completed_phases = ["UNDERSTAND"]
            state.current_phase = "DECIDE"
            state.verdict = "BLOCKED_PROVIDER_PROTOCOL"
            state.contract_path = None
            state.contract_sha256 = None
            state.approval_path = None
            state.completed_side_effects = []
            state.decision = {}
            state.failure = {
                "phase": "DECIDE",
                "verdict": "BLOCKED_PROVIDER_PROTOCOL",
                "code": "PROVIDER_PROTOCOL",
                "message": "Provider request exceeds the configured byte boundary.",
                "details": {
                    "status": "BLOCKED_PROVIDER_PROTOCOL",
                    "kind": "request_too_large",
                    # Deliberately no `attempt`: exact legacy G4_FOUR_PIECE_FIX shape.
                    "request_sha256": "3ff87d1bb2d687f5a8100db96a10dad4f1d153088ddde1fed0065b68c345737b",
                    "request_bytes": 15550,
                    "max_request_bytes": 14336,
                },
            }
            atomic_write_json(task_root / "failure.json", state.failure)
            orchestrator._state_store(task_root).save(state)
            checkpoints = state.evidence["checkpointed_chunks"]
            facts = state.evidence["fact_count"]

            reopened = orchestrator.prepare_required_target_plan(
                state.task_id,
                "Archive the exact legacy owner-checklist retry identified by its durable request seal.",
            )
            self.assertEqual(reopened.current_phase, "DECIDE")
            self.assertEqual(reopened.verdict, Verdict.PENDING.value)
            self.assertIsNone(reopened.failure)
            self.assertEqual(reopened.evidence["checkpointed_chunks"], checkpoints)
            self.assertEqual(reopened.evidence["fact_count"], facts)
            receipt = json.loads((task_root / "decision_retry_current.json").read_text(encoding="utf-8"))
            self.assertEqual(receipt["recovery_basis"], "exact-legacy-state-boundary-signature")
            self.assertTrue(receipt["legacy_attempt_field_missing"])
            self.assertEqual(receipt["retry_request_sha256"], "3ff87d1bb2d687f5a8100db96a10dad4f1d153088ddde1fed0065b68c345737b")
            self.assertEqual(receipt["retry_request_bytes"], 15550)
            self.assertEqual(receipt["retry_request_max_bytes"], 14336)
            self.assertTrue(Path(receipt["archive_path"]).is_dir())
            self.assertEqual((owner / "app.txt").read_text(encoding="utf-8"), "before\n")

    def test_current_durable_owner_checklist_signature_without_attempt_field_recovers_exactly(self):
        """Replay the exact durable signature observed in the 2026-08-03 owner run."""
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            fixture = integration_fixture.OrchestratorIntegrationTests()
            owner, config, profile_path, request_path, runtime, provider, router = fixture._fixture(root, adopt=True)
            request_data = json.loads(request_path.read_text(encoding="utf-8"))
            owner_state = GitRepository(owner).inspect()
            request_data["required_git_head"] = owner_state.head
            request_data["required_status_sha256"] = owner_state.status_sha256
            request_data["required_file_sha256"]["app.txt"] = sha256_bytes((owner / "app.txt").read_bytes())
            request_path.write_text(json.dumps(request_data), encoding="utf-8")

            orchestrator = WorkspaceOrchestrator(config, router=router)
            state = orchestrator.start(profile_path, request_path)
            task_root = Path(state.task_root)
            for relative in ["contract", "candidate", "decision", "provider_calls/decision"]:
                path = task_root / relative
                if path.is_dir():
                    import shutil
                    shutil.rmtree(path)
                elif path.exists():
                    path.unlink()
            state.completed_phases = ["UNDERSTAND"]
            state.current_phase = "DECIDE"
            state.verdict = "BLOCKED_PROVIDER_PROTOCOL"
            state.contract_path = None
            state.contract_sha256 = None
            state.approval_path = None
            state.completed_side_effects = []
            state.decision = {}
            state.failure = {
                "phase": "DECIDE",
                "verdict": "BLOCKED_PROVIDER_PROTOCOL",
                "code": "PROVIDER_PROTOCOL",
                "message": "Provider request exceeds the configured byte boundary.",
                "details": {
                    "status": "BLOCKED_PROVIDER_PROTOCOL",
                    "kind": "request_too_large",
                    "request_sha256": "7095139b328684257ef9022eec74c0e79f1d0ad3b077c08ebcc56b2424400044",
                    "request_bytes": 15550,
                    "max_request_bytes": 14336,
                },
            }
            atomic_write_json(task_root / "failure.json", state.failure)
            orchestrator._state_store(task_root).save(state)
            checkpoints = state.evidence["checkpointed_chunks"]
            facts = state.evidence["fact_count"]

            reopened = orchestrator.prepare_required_target_plan(
                state.task_id,
                "Archive the exact current owner-checklist retry identified by its durable request seal.",
            )
            self.assertEqual(reopened.current_phase, "DECIDE")
            self.assertEqual(reopened.verdict, Verdict.PENDING.value)
            self.assertIsNone(reopened.failure)
            self.assertEqual(reopened.evidence["checkpointed_chunks"], checkpoints)
            self.assertEqual(reopened.evidence["fact_count"], facts)
            receipt = json.loads((task_root / "decision_retry_current.json").read_text(encoding="utf-8"))
            self.assertEqual(receipt["recovery_basis"], "exact-legacy-state-boundary-signature")
            self.assertEqual(receipt["retry_signature_id"], "durable-owner-checklist-retry-v2")
            self.assertTrue(receipt["legacy_attempt_field_missing"])
            self.assertEqual(receipt["retry_request_sha256"], "7095139b328684257ef9022eec74c0e79f1d0ad3b077c08ebcc56b2424400044")
            self.assertEqual(receipt["retry_request_bytes"], 15550)
            self.assertEqual(receipt["retry_request_max_bytes"], 14336)
            self.assertTrue(Path(receipt["archive_path"]).is_dir())
            self.assertEqual((owner / "app.txt").read_text(encoding="utf-8"), "before\n")

    def test_legacy_missing_attempt_with_wrong_exact_hash_fails_closed(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            fixture = integration_fixture.OrchestratorIntegrationTests()
            owner, config, profile_path, request_path, runtime, provider, router = fixture._fixture(root, adopt=True)
            request_data = json.loads(request_path.read_text(encoding="utf-8"))
            owner_state = GitRepository(owner).inspect()
            request_data["required_git_head"] = owner_state.head
            request_data["required_status_sha256"] = owner_state.status_sha256
            request_data["required_file_sha256"]["app.txt"] = sha256_bytes((owner / "app.txt").read_bytes())
            request_path.write_text(json.dumps(request_data), encoding="utf-8")
            orchestrator = WorkspaceOrchestrator(config, router=router)
            state = orchestrator.start(profile_path, request_path)
            task_root = Path(state.task_root)
            for relative in ["contract", "candidate", "decision", "provider_calls/decision"]:
                path = task_root / relative
                if path.is_dir():
                    import shutil
                    shutil.rmtree(path)
                elif path.exists():
                    path.unlink()
            state.completed_phases = ["UNDERSTAND"]
            state.current_phase = "DECIDE"
            state.verdict = "BLOCKED_PROVIDER_PROTOCOL"
            state.contract_path = None
            state.contract_sha256 = None
            state.completed_side_effects = []
            state.failure = {
                "phase": "DECIDE",
                "verdict": "BLOCKED_PROVIDER_PROTOCOL",
                "code": "PROVIDER_PROTOCOL",
                "message": "Provider request exceeds the configured byte boundary.",
                "details": {
                    "status": "BLOCKED_PROVIDER_PROTOCOL",
                    "kind": "request_too_large",
                    "request_sha256": "0" * 64,
                    "request_bytes": 15550,
                    "max_request_bytes": 14336,
                },
            }
            atomic_write_json(task_root / "failure.json", state.failure)
            orchestrator._state_store(task_root).save(state)
            before = (task_root / "state.json").read_bytes()
            with self.assertRaises(ContractError):
                orchestrator.prepare_required_target_plan(state.task_id, "Wrong legacy seal must block.")
            self.assertEqual((task_root / "state.json").read_bytes(), before)
            self.assertEqual((owner / "app.txt").read_text(encoding="utf-8"), "before\n")

    def test_current_durable_signature_with_explicit_wrong_attempt_fails_closed(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            fixture = integration_fixture.OrchestratorIntegrationTests()
            owner, config, profile_path, request_path, runtime, provider, router = fixture._fixture(root, adopt=True)
            request_data = json.loads(request_path.read_text(encoding="utf-8"))
            owner_state = GitRepository(owner).inspect()
            request_data["required_git_head"] = owner_state.head
            request_data["required_status_sha256"] = owner_state.status_sha256
            request_data["required_file_sha256"]["app.txt"] = sha256_bytes((owner / "app.txt").read_bytes())
            request_path.write_text(json.dumps(request_data), encoding="utf-8")
            orchestrator = WorkspaceOrchestrator(config, router=router)
            state = orchestrator.start(profile_path, request_path)
            task_root = Path(state.task_root)
            for relative in ["contract", "candidate", "decision", "provider_calls/decision"]:
                path = task_root / relative
                if path.is_dir():
                    import shutil
                    shutil.rmtree(path)
                elif path.exists():
                    path.unlink()
            state.completed_phases = ["UNDERSTAND"]
            state.current_phase = "DECIDE"
            state.verdict = "BLOCKED_PROVIDER_PROTOCOL"
            state.contract_path = None
            state.contract_sha256 = None
            state.completed_side_effects = []
            state.failure = {
                "phase": "DECIDE",
                "verdict": "BLOCKED_PROVIDER_PROTOCOL",
                "code": "PROVIDER_PROTOCOL",
                "message": "Provider request exceeds the configured byte boundary.",
                "details": {
                    "status": "BLOCKED_PROVIDER_PROTOCOL",
                    "kind": "request_too_large",
                    "attempt": 1,
                    "request_sha256": "7095139b328684257ef9022eec74c0e79f1d0ad3b077c08ebcc56b2424400044",
                    "request_bytes": 15550,
                    "max_request_bytes": 14336,
                },
            }
            atomic_write_json(task_root / "failure.json", state.failure)
            orchestrator._state_store(task_root).save(state)
            before = (task_root / "state.json").read_bytes()
            with self.assertRaises(ContractError):
                orchestrator.prepare_required_target_plan(state.task_id, "Explicit wrong attempt must block.")
            self.assertEqual((task_root / "state.json").read_bytes(), before)
            self.assertEqual((owner / "app.txt").read_text(encoding="utf-8"), "before\n")

    def test_missing_attempt_files_with_wrong_state_signature_fail_closed(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            fixture = integration_fixture.OrchestratorIntegrationTests()
            owner, config, profile_path, request_path, runtime, provider, router = fixture._fixture(root, adopt=True)
            request_data = json.loads(request_path.read_text(encoding="utf-8"))
            owner_state = GitRepository(owner).inspect()
            request_data["required_git_head"] = owner_state.head
            request_data["required_status_sha256"] = owner_state.status_sha256
            request_data["required_file_sha256"]["app.txt"] = sha256_bytes((owner / "app.txt").read_bytes())
            request_path.write_text(json.dumps(request_data), encoding="utf-8")
            orchestrator = WorkspaceOrchestrator(config, router=router)
            state = orchestrator.start(profile_path, request_path)
            task_root = Path(state.task_root)
            for relative in ["contract", "candidate", "decision", "provider_calls/decision"]:
                path = task_root / relative
                if path.is_dir():
                    import shutil
                    shutil.rmtree(path)
                elif path.exists():
                    path.unlink()
            state.completed_phases = ["UNDERSTAND"]
            state.current_phase = "DECIDE"
            state.verdict = "BLOCKED_PROVIDER_PROTOCOL"
            state.contract_path = None
            state.contract_sha256 = None
            state.completed_side_effects = []
            state.failure = {
                "phase": "DECIDE",
                "verdict": "BLOCKED_PROVIDER_PROTOCOL",
                "code": "PROVIDER_PROTOCOL",
                "message": "Provider request exceeds the configured byte boundary.",
                "details": {
                    "kind": "request_too_large",
                    "attempt": 2,
                    "request_sha256": "0" * 64,
                    "request_bytes": 15550,
                    "max_request_bytes": 14336,
                },
            }
            atomic_write_json(task_root / "failure.json", state.failure)
            orchestrator._state_store(task_root).save(state)
            before = (task_root / "state.json").read_bytes()
            with self.assertRaises(ContractError):
                orchestrator.prepare_required_target_plan(state.task_id, "Wrong seal must block.")
            self.assertEqual((task_root / "state.json").read_bytes(), before)
            self.assertEqual((owner / "app.txt").read_text(encoding="utf-8"), "before\n")


if __name__ == "__main__":
    unittest.main()
