from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
import os
import tempfile
import re
import subprocess
from typing import List, Optional


@dataclass
class GitRepositoryState:
    repo_root: str
    branch: str
    head: str
    clean: bool
    status_lines: List[str] = field(default_factory=list)


@dataclass
class GitCheckpoint:
    name: str
    ref: str
    commit: str
    repo_root: str
    included_dirty_state: bool = False


class GitEngine:
    """Safe Git discovery and checkpoint engine.

    v6:
    - discovers a nested repository below a selected outer project folder
    - creates normal checkpoints for clean repositories
    - snapshots dirty tracked and untracked work through a temporary index
    - never alters the real index or working tree
    - never checks out, resets, rebases, merges, or deletes branches
    """

    def __init__(self, command_timeout: int = 60):
        self.command_timeout = command_timeout

    def _run(
        self,
        repo_path: str,
        args: List[str],
        *,
        check: bool = True,
        environment: Optional[dict] = None,
    ) -> subprocess.CompletedProcess:
        command = ["git", "-C", repo_path, *args]

        try:
            result = subprocess.run(
                command,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=self.command_timeout,
                shell=False,
                env=environment,
            )
        except FileNotFoundError as error:
            raise RuntimeError(
                "Git executable was not found on PATH."
            ) from error
        except subprocess.TimeoutExpired as error:
            raise RuntimeError(
                f"Git command timed out after {self.command_timeout}s."
            ) from error

        if check and result.returncode != 0:
            detail = (result.stderr or result.stdout).strip()
            raise RuntimeError(
                "Git command failed: "
                + " ".join(args)
                + (f"\n{detail}" if detail else "")
            )

        return result

    def find_repo_root(self, project_path: str) -> str:
        selected_root = Path(project_path).resolve()

        if not selected_root.is_dir():
            raise RuntimeError(
                f"Project directory does not exist: {selected_root}"
            )

        direct = self._run(
            str(selected_root),
            ["rev-parse", "--show-toplevel"],
            check=False,
        )
        if direct.returncode == 0 and direct.stdout.strip():
            return str(Path(direct.stdout.strip()).resolve())

        ignored = {
            ".gradle",
            ".idea",
            "build",
            "node_modules",
            ".cxx",
        }
        candidates = []

        for current_root, directories, filenames in os.walk(selected_root):
            current = Path(current_root)
            depth = len(current.relative_to(selected_root).parts)

            directories[:] = [
                directory
                for directory in directories
                if directory not in ignored
            ]

            if depth >= 4:
                directories[:] = []

            if ".git" in directories or ".git" in filenames:
                result = self._run(
                    str(current),
                    ["rev-parse", "--show-toplevel"],
                    check=False,
                )
                if result.returncode == 0 and result.stdout.strip():
                    repo_root = Path(result.stdout.strip()).resolve()
                    candidates.append(repo_root)

                if ".git" in directories:
                    directories.remove(".git")

        unique = []
        seen = set()

        for candidate in candidates:
            key = str(candidate).lower()
            if key not in seen:
                seen.add(key)
                unique.append(candidate)

        if not unique:
            raise RuntimeError(
                "No Git repository was found in the selected project "
                f"or within four nested levels: {selected_root}"
            )

        def ranking(path: Path) -> tuple:
            has_gradle_root = (
                (path / "gradlew.bat").is_file()
                or (path / "gradlew").is_file()
                or (path / "settings.gradle").is_file()
                or (path / "settings.gradle.kts").is_file()
            )
            return (
                0 if has_gradle_root else 1,
                len(path.relative_to(selected_root).parts),
                str(path).lower(),
            )

        return str(sorted(unique, key=ranking)[0])

    def inspect(self, project_path: str) -> GitRepositoryState:
        repo_root = self.find_repo_root(project_path)

        branch_result = self._run(
            repo_root,
            ["branch", "--show-current"],
        )
        branch = branch_result.stdout.strip() or "(detached HEAD)"

        head_result = self._run(
            repo_root,
            ["rev-parse", "HEAD"],
        )
        head = head_result.stdout.strip()

        status_result = self._run(
            repo_root,
            ["status", "--porcelain=v1", "--untracked-files=all"],
        )
        status_lines = [
            line
            for line in status_result.stdout.splitlines()
            if line.strip()
        ]

        return GitRepositoryState(
            repo_root=repo_root,
            branch=branch,
            head=head,
            clean=not status_lines,
            status_lines=status_lines,
        )

    @staticmethod
    def _safe_label(label: str) -> str:
        cleaned = re.sub(
            r"[^a-zA-Z0-9._-]+",
            "-",
            label.strip(),
        ).strip("-._")
        return cleaned[:48] or "checkpoint"

    def _snapshot_dirty_worktree(
        self,
        state: GitRepositoryState,
        checkpoint_name: str,
    ) -> str:
        descriptor, temp_index_name = tempfile.mkstemp(
            prefix="ai-workspace-git-index-",
        )
        os.close(descriptor)
        temp_index = Path(temp_index_name)

        try:
            # Git expects a missing index path, not an empty existing file.
            temp_index.unlink(missing_ok=True)

            environment = os.environ.copy()
            environment["GIT_INDEX_FILE"] = str(temp_index)
            environment.setdefault(
                "GIT_AUTHOR_NAME",
                "AI Engineering Workspace",
            )
            environment.setdefault(
                "GIT_AUTHOR_EMAIL",
                "workspace@local.invalid",
            )
            environment.setdefault(
                "GIT_COMMITTER_NAME",
                "AI Engineering Workspace",
            )
            environment.setdefault(
                "GIT_COMMITTER_EMAIL",
                "workspace@local.invalid",
            )

            self._run(
                state.repo_root,
                ["read-tree", state.head],
                environment=environment,
            )
            self._run(
                state.repo_root,
                ["add", "-A", "--", "."],
                environment=environment,
            )
            tree = self._run(
                state.repo_root,
                ["write-tree"],
                environment=environment,
            ).stdout.strip()

            commit = self._run(
                state.repo_root,
                [
                    "commit-tree",
                    tree,
                    "-p",
                    state.head,
                    "-m",
                    (
                        "AI Engineering Workspace checkpoint "
                        "(working tree snapshot)"
                    ),
                ],
                environment=environment,
            ).stdout.strip()

            self._run(
                state.repo_root,
                [
                    "update-ref",
                    f"refs/heads/{checkpoint_name}",
                    commit,
                ],
            )

            return commit
        finally:
            temp_index.unlink(missing_ok=True)

    def create_checkpoint(
        self,
        project_path: str,
        label: str = "before-execution",
    ) -> GitCheckpoint:
        state = self.inspect(project_path)

        timestamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        safe_label = self._safe_label(label)
        checkpoint_name = (
            f"ai-workspace/checkpoint/{timestamp}-{safe_label}"
        )

        if state.clean:
            checkpoint_commit = state.head
            self._run(
                state.repo_root,
                ["branch", checkpoint_name, checkpoint_commit],
            )
        else:
            checkpoint_commit = self._snapshot_dirty_worktree(
                state,
                checkpoint_name,
            )

        verify = self._run(
            state.repo_root,
            ["rev-parse", checkpoint_name],
        ).stdout.strip()

        if verify != checkpoint_commit:
            raise RuntimeError(
                "Git checkpoint verification failed."
            )

        return GitCheckpoint(
            name=checkpoint_name,
            ref=f"refs/heads/{checkpoint_name}",
            commit=checkpoint_commit,
            repo_root=state.repo_root,
            included_dirty_state=not state.clean,
        )

    def checkpoint_exists(
        self,
        project_path: str,
        checkpoint_name: str,
    ) -> bool:
        repo_root = self.find_repo_root(project_path)
        result = self._run(
            repo_root,
            ["show-ref", "--verify", "--quiet",
             f"refs/heads/{checkpoint_name}"],
            check=False,
        )
        return result.returncode == 0

    def _worktree_tree(
        self,
        repo_root: str,
        baseline_commit: str,
    ) -> str:
        """Write the current working tree to a temporary Git tree.

        The real index and working tree remain unchanged. Starting from the
        checkpoint tree preserves files that were already dirty or untracked
        when the checkpoint was created, so later scope checks compare only
        changes introduced by the workspace cycle.
        """

        descriptor, temp_index_name = tempfile.mkstemp(
            prefix="ai-workspace-verify-index-",
        )
        os.close(descriptor)
        temp_index = Path(temp_index_name)

        try:
            temp_index.unlink(missing_ok=True)
            environment = os.environ.copy()
            environment["GIT_INDEX_FILE"] = str(temp_index)

            self._run(
                repo_root,
                ["read-tree", baseline_commit],
                environment=environment,
            )
            self._run(
                repo_root,
                ["add", "-A", "--", "."],
                environment=environment,
            )
            return self._run(
                repo_root,
                ["write-tree"],
                environment=environment,
            ).stdout.strip()
        finally:
            temp_index.unlink(missing_ok=True)

    def changed_paths_since_checkpoint(
        self,
        project_path: str,
        checkpoint_commit: str,
    ) -> List[str]:
        """Return paths changed after the exact checkpoint snapshot."""

        repo_root = self.find_repo_root(project_path)
        verify = self._run(
            repo_root,
            ["cat-file", "-e", f"{checkpoint_commit}^{{commit}}"],
            check=False,
        )
        if verify.returncode != 0:
            raise RuntimeError(
                f"Git checkpoint commit does not exist: {checkpoint_commit}"
            )

        current_tree = self._worktree_tree(
            repo_root,
            checkpoint_commit,
        )
        result = self._run(
            repo_root,
            [
                "diff",
                "--name-only",
                "--no-renames",
                checkpoint_commit,
                current_tree,
                "--",
            ],
        )
        return [
            line.strip().replace("\\", "/")
            for line in result.stdout.splitlines()
            if line.strip()
        ]

    def generate_report(
        self,
        state: GitRepositoryState,
    ) -> str:
        report = [
            "=" * 70,
            "GIT REPOSITORY STATE",
            "=" * 70,
            f"Root   : {state.repo_root}",
            f"Branch : {state.branch}",
            f"HEAD   : {state.head}",
            f"Clean  : {state.clean}",
            "",
            "WORKTREE STATUS",
            "-" * 70,
        ]

        if state.status_lines:
            report.extend(f"- {line}" for line in state.status_lines)
        else:
            report.append("- Clean")

        return "\n".join(report)


    def staged_paths(
        self,
        project_path: str,
        paths: Optional[List[str]] = None,
    ) -> List[str]:
        """Return staged paths, optionally limited to an exact path set."""
        repo_root = self.find_repo_root(project_path)
        args = ["diff", "--cached", "--name-only"]
        if paths:
            args.extend(["--", *paths])
        result = self._run(repo_root, args)
        return [
            line.strip().replace("\\", "/")
            for line in result.stdout.splitlines()
            if line.strip()
        ]

    def unstage_paths(self, project_path: str, paths: List[str]) -> None:
        """Restore approved paths in the real index to HEAD without touching files."""
        if not paths:
            return
        repo_root = self.find_repo_root(project_path)
        self._run(repo_root, ["reset", "--quiet", "HEAD", "--", *paths])

    def commit_verified_state(
        self,
        project_path: str,
        *,
        message: str,
        paths: List[str],
    ) -> dict:
        """Commit only explicitly approved source/documentation paths.

        Unrelated dirty files remain untouched and un-staged. If the approved
        paths contain no changes, the current HEAD is returned without creating
        an empty commit.
        """
        state = self.inspect(project_path)
        repo_root = Path(state.repo_root).resolve()
        normalized: List[str] = []

        for value in paths:
            raw = Path(str(value))
            absolute = raw.resolve() if raw.is_absolute() else (repo_root / raw).resolve()
            try:
                relative = absolute.relative_to(repo_root)
            except ValueError as error:
                raise RuntimeError(
                    f"Git closure path escapes repository: {value}"
                ) from error
            relative_text = str(relative).replace("\\", "/")
            if relative_text and relative_text not in normalized:
                normalized.append(relative_text)

        if not normalized:
            raise RuntimeError("Git closure has no approved paths to stage.")

        self._run(state.repo_root, ["add", "--", *normalized])
        staged = self._run(
            state.repo_root,
            ["diff", "--cached", "--name-only", "--", *normalized],
        )
        staged_paths = [line.strip() for line in staged.stdout.splitlines() if line.strip()]

        if not staged_paths:
            head = self._run(state.repo_root, ["rev-parse", "HEAD"]).stdout.strip()
            return {
                "repo_root": state.repo_root,
                "commit": head,
                "committed": False,
                "paths": [],
            }

        environment = os.environ.copy()
        environment.setdefault("GIT_AUTHOR_NAME", "AI Engineering Workspace")
        environment.setdefault("GIT_AUTHOR_EMAIL", "workspace@local.invalid")
        environment.setdefault("GIT_COMMITTER_NAME", "AI Engineering Workspace")
        environment.setdefault("GIT_COMMITTER_EMAIL", "workspace@local.invalid")

        # --only with an explicit pathspec prevents unrelated pre-staged owner
        # work from entering the Workspace closing commit. Those staged entries
        # remain staged exactly as the owner left them.
        self._run(
            state.repo_root,
            [
                "commit",
                "--only",
                "-m",
                str(message).strip() or "Verified engineering cycle",
                "--",
                *normalized,
            ],
            environment=environment,
        )
        commit = self._run(state.repo_root, ["rev-parse", "HEAD"]).stdout.strip()
        return {
            "repo_root": state.repo_root,
            "commit": commit,
            "committed": True,
            "paths": staged_paths,
        }
