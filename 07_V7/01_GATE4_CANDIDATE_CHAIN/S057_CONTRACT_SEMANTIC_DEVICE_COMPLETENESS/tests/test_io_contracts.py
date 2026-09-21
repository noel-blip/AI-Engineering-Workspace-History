from __future__ import annotations

import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from workspace.contracts import (
    apply_line_edits,
    approval_phrase,
    materialize_candidate,
    save_contract,
    validate_contract,
    verify_approval,
    write_approval,
)
from workspace.errors import ContractError, ScopeViolation
from workspace.io_utils import normalize_relative_path, safe_join, sha256_bytes, sha256_file
from workspace.models import ContractTarget, LineEdit, ProposedChange

from helpers import make_contract


class PathSafetyTests(unittest.TestCase):
    def test_absolute_windows_path_rejected_on_any_platform(self):
        with self.assertRaises(ScopeViolation):
            normalize_relative_path(r"C:\\Users\\owner\\file.txt")

    def test_parent_escape_rejected(self):
        with self.assertRaises(ScopeViolation):
            normalize_relative_path("../outside.txt")

    def test_safe_join_stays_inside_root(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            self.assertEqual(safe_join(root, "a/b.txt"), root.resolve() / "a" / "b.txt")


class ContractTests(unittest.TestCase):
    def test_unsealed_contract_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            contract = make_contract(Path(temp))
            contract.contract_sha256 = ""
            with self.assertRaises(ContractError):
                validate_contract(contract)

    def test_invalid_action_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            target = ContractTarget("app.txt", "RUN", None, None, None, ["fact"])
            contract = make_contract(Path(temp), targets=[target])
            # Reseal after mutation so action validation, not seal mismatch, is exercised.
            from workspace.contracts import seal_contract
            seal_contract(contract)
            with self.assertRaises(ContractError):
                validate_contract(contract)

    def test_exact_approval_required(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            contract = make_contract(root)
            path = root / "approval.json"
            with self.assertRaises(ContractError):
                write_approval(path, contract, "APPROVE SOMETHING ELSE")
            write_approval(path, contract, approval_phrase(contract))
            verify_approval(path, contract)

    def test_line_edit_preserves_crlf(self):
        original = b"one\r\ntwo\r\n"
        region = b"two\r\n"
        result = apply_line_edits(original, [LineEdit(2, 2, sha256_bytes(region), "changed\n")])
        self.assertEqual(result, b"one\r\nchanged\r\n")

    def test_materialize_replacement_writes_exact_bytes(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            baseline = root / "baseline"
            candidate = root / "candidate"
            baseline.mkdir()
            (baseline / "app.txt").write_bytes(b"before\n")
            changes = [ProposedChange(
                path="app.txt",
                action="MODIFY",
                rationale_fact_ids=["fact"],
                before_sha256=sha256_file(baseline / "app.txt"),
                replacement_text="after\n",
            )]
            targets = materialize_candidate(baseline, candidate, changes)
            self.assertEqual((candidate / "files" / "app.txt").read_bytes(), b"after\n")
            self.assertEqual(targets[0].after_sha256, sha256_bytes(b"after\n"))

    def test_before_hash_mismatch_blocks_materialization(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            baseline = root / "baseline"
            baseline.mkdir()
            (baseline / "app.txt").write_text("before\n")
            change = ProposedChange("app.txt", "MODIFY", ["fact"], "bad", replacement_text="after\n")
            with self.assertRaises(ContractError):
                materialize_candidate(baseline, root / "candidate", [change])

    def test_create_and_delete_content_rules(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            baseline = root / "baseline"
            baseline.mkdir()
            (baseline / "old.txt").write_text("old")
            changes = [
                ProposedChange("new.txt", "CREATE", ["f"], None, create_text="new"),
                ProposedChange("old.txt", "DELETE", ["f"], sha256_file(baseline / "old.txt")),
            ]
            targets = materialize_candidate(baseline, root / "candidate", changes)
            self.assertEqual([item.action for item in targets], ["CREATE", "DELETE"])

    def test_documentation_target_requires_explicit_approval(self):
        with tempfile.TemporaryDirectory() as temp:
            target = ContractTarget("README.md", "CREATE", None, "files/README.md", sha256_bytes(b"x"), ["f"])
            contract = make_contract(Path(temp), targets=[target], approved_paths=["README.md"])
            from workspace.contracts import seal_contract
            seal_contract(contract)
            with self.assertRaises(ContractError):
                validate_contract(contract)


if __name__ == "__main__":
    unittest.main()
