from __future__ import annotations

import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from workspace.contracts import materialize_candidate
from workspace.errors import ContractError, ScopeViolation, VerificationError
from workspace.io_utils import sha256_file
from workspace.models import ProposedChange
from workspace.process_runner import ProcessRunner
from workspace.repository import (
    GitRepository,
    apply_candidate_targets,
    apply_verified_targets_to_owner,
    create_isolated_snapshot,
    recognize_completed_closure,
    validate_changed_scope,
)

from helpers import init_repo, make_contract, run_git


class ProcessRunnerTests(unittest.TestCase):
    def test_success_captures_both_streams(self):
        with tempfile.TemporaryDirectory() as temp:
            result = ProcessRunner().run(
                [sys.executable, "-c", "import sys; print('out'); print('err', file=sys.stderr)"],
                cwd=temp,
            )
            self.assertTrue(result.success)
            self.assertIn("out", result.stdout)
            self.assertIn("err", result.stderr)

    def test_wall_timeout_terminates_silent_process(self):
        with tempfile.TemporaryDirectory() as temp:
            result = ProcessRunner(wall_timeout=0.25, idle_timeout=10).run(
                [sys.executable, "-c", "import time; time.sleep(10)"], cwd=temp
            )
            self.assertTrue(result.timed_out)
            self.assertEqual(result.timeout_kind, "wall")

    def test_idle_timeout_terminates_after_output_stops(self):
        with tempfile.TemporaryDirectory() as temp:
            code = "import time; print('started', flush=True); time.sleep(10)"
            result = ProcessRunner(wall_timeout=5, idle_timeout=1.0).run([sys.executable, "-c", code], cwd=temp)
            self.assertTrue(result.timed_out)
            self.assertEqual(result.timeout_kind, "idle")
            self.assertIn("started", result.stdout)

    def test_stderr_flood_does_not_deadlock(self):
        with tempfile.TemporaryDirectory() as temp:
            code = "import sys; [sys.stderr.write('x'*1000+'\\n') for _ in range(2000)]; print('done')"
            result = ProcessRunner(wall_timeout=10, idle_timeout=2).run([sys.executable, "-c", code], cwd=temp)
            self.assertTrue(result.success)
            self.assertIn("done", result.stdout)
            self.assertGreater(len(result.stderr), 1_000_000)

    def test_invalid_argv_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaises(ValueError):
                ProcessRunner().run([], cwd=temp)


class RepositoryTests(unittest.TestCase):
    def test_isolated_snapshot_excludes_git_and_build(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            owner = root / "owner"
            init_repo(owner, {"app.txt": "before\n", "build/cache.bin": b"x"})
            snapshot = create_isolated_snapshot(owner, root / "sandbox", exclude_globs=["**/build/**", "build/**"])
            self.assertTrue((root / "sandbox" / "app.txt").is_file())
            self.assertFalse((root / "sandbox" / "build" / "cache.bin").exists())
            self.assertTrue((root / "sandbox" / ".git").is_dir())
            self.assertGreaterEqual(snapshot.copied_files, 1)

    def test_isolated_snapshot_enables_git_longpaths_before_first_index_write(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            owner = root / "owner"
            relative = (
                "app/src/main/kotlin/com/music/echo/echomusic/updater/downloadmanager/"
                "downloadnotificationmanager.kt"
            )
            init_repo(owner, {relative: "exact bytes\n"})

            # Keep the owner path ordinary, but make the disposable snapshot path exceed
            # the traditional Windows MAX_PATH boundary. The real Echo failure occurred
            # only after the copy, when Git attempted its first `add -A` in this location.
            long_parent = root / ("snapshot-parent-" + "a" * 72) / ("nested-" + "b" * 72)
            destination = long_parent / "project"
            projected = long_parent / ".project.12345678" / relative
            self.assertGreater(len(str(projected)), 260)

            git_calls: list[list[str]] = []
            original_run = GitRepository._run

            def recording_run(repository, args, **kwargs):
                git_calls.append(list(args))
                return original_run(repository, args, **kwargs)

            with patch.object(GitRepository, "_run", recording_run):
                snapshot = create_isolated_snapshot(owner, destination, exclude_globs=[])

            init_calls = [args for args in git_calls if "init" in args]
            self.assertEqual(init_calls, [["-c", "core.longpaths=true", "init", "-q"]])
            self.assertEqual((destination / relative).read_bytes(), b"exact bytes\n")
            self.assertEqual(run_git(destination, "config", "--bool", "core.longpaths"), "true")
            self.assertEqual(GitRepository(destination).changed_paths(), [])
            self.assertEqual(snapshot.sandbox_root, str(destination.resolve()))

    def test_scope_validation_detects_unapproved_untracked_file(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            repo = init_repo(root, {"app.txt": "before\n"})
            (root / "app.txt").write_text("after\n")
            (root / "extra.txt").write_text("bad\n")
            contract = make_contract(root)
            with self.assertRaises(ScopeViolation):
                validate_changed_scope(root, contract.targets)

    def test_apply_candidate_after_hash_mismatch_blocks(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            execution = root / "execution"
            candidate = root / "candidate"
            init_repo(execution, {"app.txt": "before\n"})
            (candidate / "files").mkdir(parents=True)
            (candidate / "files" / "app.txt").write_text("tampered\n")
            contract = make_contract(execution)
            with self.assertRaises(ContractError):
                apply_candidate_targets(execution, candidate, contract.targets)

    def test_target_only_commit_preserves_unrelated_owner_state(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            owner = root / "owner"
            repo = init_repo(owner, {
                "app.txt": "before\n",
                "staged.txt": "base staged\n",
                "unstaged.txt": "base unstaged\n",
            })
            # Owner state that must survive closure.
            (owner / "staged.txt").write_text("owner staged\n")
            run_git(owner, "add", "staged.txt")
            (owner / "unstaged.txt").write_text("owner unstaged\n")
            (owner / "untracked.txt").write_text("owner untracked\n")
            baseline = repo.inspect()

            execution = root / "execution"
            create_isolated_snapshot(owner, execution, exclude_globs=[])
            (execution / "app.txt").write_bytes(b"after\n")
            contract = make_contract(
                owner,
                baseline_head=baseline.head,
                baseline_status_sha256=baseline.status_sha256,
            )
            commit = apply_verified_targets_to_owner(
                owner, execution, contract, baseline, commit_message="verified target"
            )
            self.assertEqual(run_git(owner, "rev-parse", "HEAD"), commit)
            self.assertEqual((owner / "app.txt").read_text(), "after\n")
            self.assertEqual((owner / "staged.txt").read_text(), "owner staged\n")
            self.assertEqual((owner / "unstaged.txt").read_text(), "owner unstaged\n")
            self.assertEqual((owner / "untracked.txt").read_text(), "owner untracked\n")
            staged = set(run_git(owner, "diff", "--cached", "--name-only").splitlines())
            self.assertIn("staged.txt", staged)
            self.assertNotIn("app.txt", staged)
            self.assertIn("unstaged.txt", set(run_git(owner, "diff", "--name-only").splitlines()))
            self.assertIn("untracked.txt", repo.inspect().untracked_paths)


    def test_completed_target_only_closure_is_resumably_recognized(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            owner = root / "owner"
            repo = init_repo(owner, {"app.txt": "before\n"})
            baseline = repo.inspect()
            execution = root / "execution"
            create_isolated_snapshot(owner, execution, exclude_globs=[])
            (execution / "app.txt").write_bytes(b"after\n")
            contract = make_contract(owner, baseline_head=baseline.head, baseline_status_sha256=baseline.status_sha256)
            commit = apply_verified_targets_to_owner(owner, execution, contract, baseline, commit_message="verified target")
            recognized = recognize_completed_closure(
                owner, contract, baseline, commit_message="verified target"
            )
            self.assertEqual(recognized, commit)

    def test_closure_blocks_when_owner_drifts(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            owner = root / "owner"
            repo = init_repo(owner, {"app.txt": "before\n"})
            baseline = repo.inspect()
            execution = root / "execution"
            create_isolated_snapshot(owner, execution, exclude_globs=[])
            (execution / "app.txt").write_bytes(b"after\n")
            (owner / "other.txt").write_text("drift\n")
            contract = make_contract(owner, baseline_head=baseline.head, baseline_status_sha256=baseline.status_sha256)
            with self.assertRaises(ContractError):
                apply_verified_targets_to_owner(owner, execution, contract, baseline)
            self.assertEqual((owner / "app.txt").read_text(), "before\n")


if __name__ == "__main__":
    unittest.main()
