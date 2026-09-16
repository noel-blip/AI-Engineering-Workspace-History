from __future__ import annotations

import json
from dataclasses import replace
import tempfile
import unittest
import warnings
import zipfile
from pathlib import Path

from workspace.contracts import approval_phrase, save_contract, seal_contract, write_approval
from workspace.evaluator import evaluate_task
from workspace.evidence_bundle import create_evidence_bundle, verify_evidence_bundle
from workspace.errors import EvidenceError
from workspace.models import DeviceStep, TaskState

from helpers import make_contract
from workspace.constants import ECHO_AUTONOMOUS_BASELINE_DEVICE_CRITERION


class EvidenceBundleTests(unittest.TestCase):
    def test_bundle_round_trip(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            task = root / "task"
            task.mkdir()
            (task / "state.json").write_text('{"verdict":"GOAL_ACHIEVED"}\n')
            (task / "log.txt").write_text("ok\n")
            record = create_evidence_bundle(task, root / "bundle.zip")
            verified = verify_evidence_bundle(root / "bundle.zip")
            self.assertTrue(verified["verified"])
            self.assertEqual(verified["archive_sha256"], record["archive_sha256"])


    def test_bundle_redacts_detected_secret_and_records_original_hash(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            task = root / "task"
            task.mkdir()
            (task / "request.json").write_text('api_key = "SUPERSECRETVALUE"\n')
            create_evidence_bundle(task, root / "bundle.zip")
            with zipfile.ZipFile(root / "bundle.zip", "r") as archive:
                bundled = archive.read("request.json").decode("utf-8")
                manifest = json.loads(archive.read("EVIDENCE_BUNDLE_MANIFEST.json"))
            self.assertNotIn("SUPERSECRETVALUE", bundled)
            self.assertIn("<REDACTED>", bundled)
            record = next(item for item in manifest["files"] if item["path"] == "request.json")
            self.assertTrue(record["redacted"])
            self.assertIn("original_sha256", record)


    def test_binary_evidence_is_preserved_byte_for_byte(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            task = root / "task"
            task.mkdir()
            payload = b"\x89PNG\r\n\x1a\n\x00secret=sk-THIS_IS_BINARY_NOT_TEXT\xff"
            (task / "screen.png").write_bytes(payload)
            bundle = create_evidence_bundle(task, root / "evidence.zip")
            import zipfile
            with zipfile.ZipFile(bundle["archive_path"], "r") as archive:
                self.assertEqual(archive.read("screen.png"), payload)

    def test_bundle_tamper_is_detected(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            task = root / "task"
            task.mkdir()
            (task / "state.json").write_text("ok")
            create_evidence_bundle(task, root / "bundle.zip")
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", UserWarning)
                with zipfile.ZipFile(root / "bundle.zip", "a") as archive:
                    archive.writestr("state.json", "tampered")
            with self.assertRaises(EvidenceError):
                verify_evidence_bundle(root / "bundle.zip")


class EvaluatorTests(unittest.TestCase):
    def test_goal_requires_every_gate(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            contract = make_contract(root)
            contract_path = root / "contract.json"
            save_contract(contract_path, contract)
            approval = root / "approval.json"
            write_approval(approval, contract, approval_phrase(contract))
            state = TaskState(
                protocol_version="7",
                task_id="task-1",
                project_id="project-1",
                current_phase="LEARN",
                verdict="PENDING",
                task_root=str(root),
                contract_path=str(contract_path),
                approval_path=str(approval),
                execution={"scope_verified": True, "changed_paths": ["app.txt"], "owner_closure_applied": True, "owner_commit": "abc", "owner_root": str(root)},
                build={"success": True},
                device={"success": True, "settings_restored": True},
            )
            result = evaluate_task(root, state, require_owner_closure=True, require_commit=True)
            self.assertTrue(result.success)
            self.assertEqual(result.verdict, "GOAL_ACHIEVED")


    def test_autonomous_product_gate_requires_existing_evidence_receipt(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            criterion = ECHO_AUTONOMOUS_BASELINE_DEVICE_CRITERION
            base = make_contract(
                root,
                require_device=True,
                device_steps=[DeviceStep(
                    "echo_autonomous_verification",
                    {
                        "criteria": [criterion],
                        "component": "iad1tya.echo.music.debug/iad1tya.echo.music.MainActivityAlias",
                    },
                )],
            )
            contract = seal_contract(replace(
                base,
                task_id="echo-autonomous-evaluator-test",
                project_id="echo-music",
                goal_achieved_condition=[criterion],
                contract_sha256="",
            ))
            contract_path = root / "contract.json"
            save_contract(contract_path, contract)
            approval = root / "approval.json"
            write_approval(approval, contract, approval_phrase(contract))
            evidence_path = root / "device" / "echo" / "AUTONOMOUS_ECHO_VERIFICATION.json"
            state = TaskState(
                protocol_version="7",
                task_id=contract.task_id,
                project_id=contract.project_id,
                current_phase="LEARN",
                verdict="PENDING",
                task_root=str(root),
                contract_path=str(contract_path),
                approval_path=str(approval),
                execution={
                    "scope_verified": True,
                    "changed_paths": ["app.txt"],
                    "owner_closure_applied": True,
                    "owner_commit": "abc",
                    "owner_root": str(root),
                },
                build={"success": True},
                device={
                    "success": True,
                    "settings_restored": True,
                    "autonomous_verification": True,
                    "autonomous_criteria": [criterion],
                    "product_evidence_path": str(evidence_path),
                },
            )

            missing = evaluate_task(
                root,
                state,
                require_owner_closure=True,
                require_commit=True,
            )
            self.assertFalse(missing.success)
            self.assertIn(
                "autonomous product verification",
                " ".join(missing.failures).casefold(),
            )

            evidence_path.parent.mkdir(parents=True, exist_ok=True)
            evidence_path.write_text('{"success":true}\n', encoding="utf-8")
            present = evaluate_task(
                root,
                state,
                require_owner_closure=True,
                require_commit=True,
            )
            self.assertTrue(present.success, present.failures)
            gate = next(
                item
                for item in present.gates
                if item.name == "AUTONOMOUS_PRODUCT_VERIFICATION"
            )
            self.assertTrue(gate.passed)
            self.assertEqual(gate.evidence, str(evidence_path))

    def test_missing_build_blocks_goal(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            contract = make_contract(root)
            contract_path = root / "contract.json"
            save_contract(contract_path, contract)
            approval = root / "approval.json"
            write_approval(approval, contract, approval_phrase(contract))
            state = TaskState(
                protocol_version="7", task_id="task-1", project_id="project-1", current_phase="LEARN", verdict="PENDING", task_root=str(root),
                contract_path=str(contract_path), approval_path=str(approval),
                execution={"scope_verified": True, "changed_paths": ["app.txt"], "owner_closure_applied": True, "owner_commit": "abc"},
                build={"success": False}, device={"success": True, "settings_restored": True},
            )
            result = evaluate_task(root, state, require_owner_closure=True, require_commit=True)
            self.assertFalse(result.success)
            self.assertIn("Desktop build", " ".join(result.failures))


if __name__ == "__main__":
    unittest.main()
