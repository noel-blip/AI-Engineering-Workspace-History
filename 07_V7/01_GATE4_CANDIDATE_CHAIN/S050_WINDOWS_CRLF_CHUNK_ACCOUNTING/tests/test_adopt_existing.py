from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from workspace.configuration import load_task_request
from workspace.contracts import materialize_candidate, seal_contract, validate_contract
from workspace.errors import ContractError, ProviderProtocolError
from workspace.io_utils import sha256_bytes, sha256_file
from workspace.models import Fact, ProjectProfile, ProposedChange, TaskRequest
from workspace.orchestrator import WorkspaceOrchestrator
from workspace.protocol import parse_proposed_changes
from workspace.repository import apply_candidate_targets, create_isolated_snapshot, validate_changed_scope

from helpers import init_repo, make_contract


class AdoptExistingTests(unittest.TestCase):
    def test_task_request_duplicate_adopt_paths_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "request.json"
            path.write_text(json.dumps({
                "task_id": "t",
                "project_id": "p",
                "goal": "g",
                "requested_roles": ["source"],
                "forbidden_scope": [],
                "success_criteria": ["done"],
                "adopt_existing_paths": ["app.txt", "app.txt"],
            }))
            with self.assertRaises(ContractError):
                load_task_request(path)

    def test_parse_requires_explicit_owner_adopt_authorization(self):
        payload = {"changes": [{
            "path": "app.txt",
            "action": "ADOPT",
            "rationale_fact_ids": ["f"],
            "before_sha256": "hash",
        }]}
        with self.assertRaises(ProviderProtocolError):
            parse_proposed_changes(payload, ["app.txt"], {"f"})
        changes = parse_proposed_changes(payload, ["app.txt"], {"f"}, ["app.txt"])
        self.assertEqual(changes[0].action, "ADOPT")

    def test_owner_adopt_path_cannot_be_rewritten(self):
        payload = {"changes": [{
            "path": "app.txt",
            "action": "MODIFY",
            "rationale_fact_ids": ["f"],
            "before_sha256": "hash",
            "replacement_text": "rewritten",
        }]}
        with self.assertRaises(ProviderProtocolError):
            parse_proposed_changes(payload, ["app.txt"], {"f"}, ["app.txt"])

    def test_materialize_adopt_seals_exact_current_bytes_without_candidate_copy(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            baseline = root / "baseline"
            baseline.mkdir()
            current = b"owner current bytes\n"
            (baseline / "app.txt").write_bytes(current)
            targets = materialize_candidate(
                baseline,
                root / "candidate",
                [ProposedChange(
                    path="app.txt",
                    action="ADOPT",
                    rationale_fact_ids=["f"],
                    before_sha256=sha256_bytes(current),
                )],
            )
            target = targets[0]
            self.assertEqual(target.action, "ADOPT")
            self.assertEqual(target.before_sha256, sha256_bytes(current))
            self.assertEqual(target.after_sha256, sha256_bytes(current))
            self.assertIsNone(target.candidate_relpath)
            self.assertFalse((root / "candidate" / "files" / "app.txt").exists())

    def test_contract_rejects_invalid_adopt_hashes(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            from workspace.models import ContractTarget
            target = ContractTarget(
                path="app.txt",
                action="ADOPT",
                before_sha256="before",
                candidate_relpath=None,
                after_sha256="after",
                rationale_fact_ids=["f"],
            )
            contract = make_contract(root, targets=[target])
            seal_contract(contract)
            with self.assertRaises(ContractError):
                validate_contract(contract)

    def test_scope_accepts_unchanged_adopt_and_changed_modify(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            owner = root / "owner"
            init_repo(owner, {"app.txt": "before\n", "adopted.txt": "base\n"})
            (owner / "adopted.txt").write_text("owner dirty\n")
            execution = root / "execution"
            create_isolated_snapshot(owner, execution, exclude_globs=[])
            candidate = root / "candidate"
            changes = [
                ProposedChange(
                    "app.txt", "MODIFY", ["f"], sha256_file(owner / "app.txt"), replacement_text="after\n"
                ),
                ProposedChange(
                    "adopted.txt", "ADOPT", ["f"], sha256_file(owner / "adopted.txt")
                ),
            ]
            targets = materialize_candidate(owner, candidate, changes)
            apply_candidate_targets(execution, candidate, targets)
            self.assertEqual(validate_changed_scope(execution, targets), ["app.txt"])

    def test_decision_rejects_clean_adopt_path(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            init_repo(root, {"app.txt": "clean\n"})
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
                goal="adopt exact bytes",
                requested_roles=["source"],
                forbidden_scope=[],
                success_criteria=["done"],
                adopt_existing_paths=["app.txt"],
            )
            facts = [Fact("f", "file", 1, 1, "claim", "excerpt")]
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

    def test_adopt_review_diff_compares_head_to_current_owner_bytes(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            init_repo(root, {"app.txt": "head\n"})
            (root / "app.txt").write_text("owner current\n")
            target = materialize_candidate(
                root,
                root / "candidate",
                [ProposedChange(
                    "app.txt", "ADOPT", ["f"], sha256_file(root / "app.txt")
                )],
            )[0]
            record = WorkspaceOrchestrator._target_review_record(root, root / "candidate", target)
            self.assertIn("-head", record["unified_diff"])
            self.assertIn("+owner current", record["unified_diff"])


if __name__ == "__main__":
    unittest.main()
