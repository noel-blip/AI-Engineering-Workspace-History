"""Repository inspection, exact isolated snapshots, scope validation, closure, and rollback."""

from __future__ import annotations

import fnmatch
import os
import shutil
import stat
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence

from .errors import ContractError, ScopeViolation, VerificationError
from .io_utils import (
    atomic_write_bytes,
    canonical_json_bytes,
    normalize_relative_path,
    safe_join,
    sha256_bytes,
    sha256_file,
    utc_now,
)
from .models import ContractTarget, SealedContract


@dataclass(frozen=True)
class GitState:
    root: str
    head: str
    branch: str
    status_porcelain: str
    status_sha256: str
    index_sha256: Optional[str]
    staged_paths: List[str]
    dirty_paths: List[str]
    untracked_paths: List[str]


@dataclass(frozen=True)
class SnapshotResult:
    source_root: str
    sandbox_root: str
    baseline_commit: str
    copied_files: int
    copied_bytes: int
    excluded_paths: List[str]
    created_utc: str


class GitRepository:
    def __init__(self, root: Path | str):
        self.root = Path(root).resolve()

    def _run(
        self,
        args: Sequence[str],
        *,
        check: bool = True,
        env: Optional[dict[str, str]] = None,
        text: bool = True,
        input_text: Optional[str] = None,
    ) -> subprocess.CompletedProcess:
        process_env = os.environ.copy()
        if env:
            process_env.update(env)
        result = subprocess.run(
            ["git", *args],
            cwd=str(self.root),
            env=process_env,
            input=input_text,
            capture_output=True,
            text=text,
            encoding="utf-8" if text else None,
            errors="replace" if text else None,
            timeout=60,
            check=False,
        )
        if check and result.returncode != 0:
            stderr = result.stderr if text else result.stderr.decode("utf-8", "replace")
            raise VerificationError(f"Git command failed: git {' '.join(args)}\n{stderr}")
        return result

    def require_repo(self) -> None:
        result = self._run(["rev-parse", "--show-toplevel"], check=False)
        if result.returncode != 0 or Path(result.stdout.strip()).resolve() != self.root:
            raise EvidenceErrorCompat(f"Not a canonical Git repository root: {self.root}")

    @staticmethod
    def _decode_z_paths(raw: bytes) -> List[str]:
        return sorted({
            item.decode("utf-8", "surrogateescape").replace("\\", "/")
            for item in raw.split(b"\0") if item
        }, key=str.casefold)

    def inspect(self) -> GitState:
        self.require_repo()
        head = self._run(["rev-parse", "HEAD"]).stdout.strip()
        branch = self._run(["symbolic-ref", "--short", "-q", "HEAD"], check=False).stdout.strip()
        if not branch:
            branch = "DETACHED"
        status = self._run(["status", "--porcelain=v1", "-z", "--untracked-files=all"], text=False).stdout
        staged_raw = self._run(["diff", "--cached", "--name-only", "-z", "HEAD"], text=False).stdout
        dirty_raw = self._run(["diff", "--name-only", "-z", "HEAD"], text=False).stdout
        untracked_raw = self._run(["ls-files", "--others", "--exclude-standard", "-z"], text=False).stdout
        status_text = status.decode("utf-8", "surrogateescape")
        index_text = self._run(["rev-parse", "--git-path", "index"]).stdout.strip()
        index_path = Path(index_text)
        if not index_path.is_absolute():
            index_path = (self.root / index_path).resolve()
        return GitState(
            root=str(self.root),
            head=head,
            branch=branch,
            status_porcelain=status_text,
            status_sha256=sha256_bytes(status),
            index_sha256=sha256_file(index_path) if index_path.is_file() else None,
            staged_paths=self._decode_z_paths(staged_raw),
            dirty_paths=self._decode_z_paths(dirty_raw),
            untracked_paths=self._decode_z_paths(untracked_raw),
        )

    def changed_paths(self) -> List[str]:
        modified_raw = self._run(["diff", "--name-only", "-z", "HEAD"], text=False).stdout
        untracked_raw = self._run(["ls-files", "--others", "--exclude-standard", "-z"], text=False).stdout
        paths = []
        for raw in (modified_raw, untracked_raw):
            for item in raw.split(b"\0"):
                if item:
                    paths.append(item.decode("utf-8", "surrogateescape").replace("\\", "/"))
        return sorted(set(paths), key=str.casefold)

    def read_head_file(self, relative_path: str) -> Optional[bytes]:
        path = normalize_relative_path(relative_path)
        result = self._run(["show", f"HEAD:{path}"], check=False, text=False)
        if result.returncode != 0:
            return None
        return bytes(result.stdout)

    def initialize_baseline(self, message: str = "Workspace isolated baseline") -> str:
        if (self.root / ".git").exists():
            shutil.rmtree(self.root / ".git")
        self._run(["init", "-q"])
        self._run(["config", "user.name", "AI Engineering Workspace V7"])
        self._run(["config", "user.email", "workspace-v7@localhost"])
        self._run(["add", "-A"])
        self._run(["commit", "-q", "-m", message, "--no-gpg-sign"])
        return self._run(["rev-parse", "HEAD"]).stdout.strip()


class EvidenceErrorCompat(VerificationError):
    """Internal compatibility error mapped to a desktop blocker by callers."""


def _matches_any(relative: str, patterns: Iterable[str]) -> bool:
    normalized = relative.replace("\\", "/")
    return any(fnmatch.fnmatch(normalized, pattern) or fnmatch.fnmatch(Path(normalized).name, pattern) for pattern in patterns)


def create_isolated_snapshot(
    source_root: Path | str,
    sandbox_root: Path | str,
    *,
    exclude_globs: Sequence[str],
) -> SnapshotResult:
    source = Path(source_root).resolve()
    destination = Path(sandbox_root).resolve()
    if not source.is_dir():
        raise FileNotFoundError(f"Project root does not exist: {source}")
    if destination.exists():
        shutil.rmtree(destination)
    destination.mkdir(parents=True, exist_ok=True)

    copied_files = 0
    copied_bytes = 0
    excluded: List[str] = []

    for current_root, dir_names, file_names in os.walk(source, topdown=True, followlinks=False):
        current = Path(current_root)
        rel_dir = current.relative_to(source).as_posix()
        kept_dirs = []
        for name in dir_names:
            child = current / name
            rel = (Path(rel_dir) / name).as_posix() if rel_dir != "." else name
            if name == ".git" or _matches_any(rel, exclude_globs):
                excluded.append(rel)
                continue
            if child.is_symlink():
                raise ScopeViolation(f"Symlinked directory is not permitted in isolated snapshot: {child}")
            kept_dirs.append(name)
        dir_names[:] = kept_dirs

        for name in file_names:
            source_file = current / name
            rel = (Path(rel_dir) / name).as_posix() if rel_dir != "." else name
            if _matches_any(rel, exclude_globs):
                excluded.append(rel)
                continue
            if source_file.is_symlink():
                raise ScopeViolation(f"Symlinked file is not permitted in isolated snapshot: {source_file}")
            target = safe_join(destination, rel)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source_file, target)
            copied_files += 1
            copied_bytes += target.stat().st_size

    repo = GitRepository(destination)
    baseline = repo.initialize_baseline()
    return SnapshotResult(
        source_root=str(source),
        sandbox_root=str(destination),
        baseline_commit=baseline,
        copied_files=copied_files,
        copied_bytes=copied_bytes,
        excluded_paths=sorted(set(excluded), key=str.casefold),
        created_utc=utc_now(),
    )


def verify_contract_baseline(contract: SealedContract, owner_state: GitState) -> None:
    if contract.baseline_head != owner_state.head:
        raise ContractError(
            f"Project HEAD changed after contract creation: expected {contract.baseline_head}, got {owner_state.head}"
        )
    if contract.baseline_status_sha256 != owner_state.status_sha256:
        raise ContractError("Project working-tree/index state changed after contract creation.")
    target_paths = {target.path for target in contract.targets}
    staged_intersection = sorted(target_paths.intersection(owner_state.staged_paths))
    if staged_intersection:
        raise ContractError(f"Contract targets are already staged by the owner: {staged_intersection}")


def apply_candidate_targets(
    execution_root: Path | str,
    candidate_root: Path | str,
    targets: Sequence[ContractTarget],
) -> None:
    execution = Path(execution_root).resolve()
    candidate = Path(candidate_root).resolve()
    for target in targets:
        destination = safe_join(execution, target.path)
        if target.action == "DELETE":
            if not destination.is_file():
                raise ContractError(f"Delete target is missing in execution snapshot: {target.path}")
            if sha256_file(destination) != target.before_sha256:
                raise ContractError(f"Before hash mismatch for delete target: {target.path}")
            destination.unlink()
            continue
        if target.action == "ADOPT":
            if (
                not destination.is_file()
                or target.after_sha256 is None
                or sha256_file(destination) != target.before_sha256
                or target.before_sha256 != target.after_sha256
            ):
                raise ContractError(f"ADOPT target does not match the sealed working-tree bytes: {target.path}")
            continue
        if target.candidate_relpath is None or target.after_sha256 is None:
            raise ContractError(f"Candidate bytes are missing for target: {target.path}")
        source = safe_join(candidate, target.candidate_relpath)
        if not source.is_file():
            raise ContractError(f"Candidate file is missing: {target.candidate_relpath}")
        if sha256_file(source) != target.after_sha256:
            raise ContractError(f"Candidate hash mismatch: {target.path}")
        if target.action == "MODIFY":
            if not destination.is_file() or sha256_file(destination) != target.before_sha256:
                raise ContractError(f"Before hash mismatch for modify target: {target.path}")
        elif target.action == "CREATE":
            if destination.exists():
                raise ContractError(f"Create target already exists: {target.path}")
        else:
            raise ContractError(f"Unsupported target action: {target.action}")
        destination.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_bytes(destination, source.read_bytes())
        if sha256_file(destination) != target.after_sha256:
            raise VerificationError(f"Applied target hash mismatch: {target.path}")


def validate_changed_scope(execution_root: Path | str, targets: Sequence[ContractTarget]) -> List[str]:
    repo = GitRepository(execution_root)
    changed = repo.changed_paths()
    expected_changed = sorted(
        {target.path for target in targets if target.action != "ADOPT"},
        key=str.casefold,
    )
    unexpected = sorted(set(changed).difference(expected_changed), key=str.casefold)
    missing = sorted(set(expected_changed).difference(changed), key=str.casefold)
    adopt_errors = []
    execution = Path(execution_root).resolve()
    for target in targets:
        if target.action != "ADOPT":
            continue
        path = safe_join(execution, target.path)
        if (
            not path.is_file()
            or target.after_sha256 is None
            or target.before_sha256 != target.after_sha256
            or sha256_file(path) != target.after_sha256
        ):
            adopt_errors.append(target.path)
    if unexpected or missing or adopt_errors:
        raise ScopeViolation(
            "Execution diff does not match the sealed target set.",
            details={
                "changed": changed,
                "expected_changed": expected_changed,
                "unexpected": unexpected,
                "missing": missing,
                "invalid_adopt_targets": sorted(adopt_errors, key=str.casefold),
            },
        )
    return changed


def apply_verified_targets_to_owner(
    owner_root: Path | str,
    execution_root: Path | str,
    contract: SealedContract,
    baseline_state: GitState,
    *,
    commit_message: Optional[str] = None,
) -> Optional[str]:
    """Close verified target bytes into the owner repository transactionally.

    Unrelated staged/unstaged/untracked state is preserved. When a commit is requested,
    a temporary index builds a target-only commit, then only target entries in the real
    index are aligned to the new HEAD. Any exception restores target bytes, the branch
    ref, and the exact original index bytes.
    """
    owner = Path(owner_root).resolve()
    execution = Path(execution_root).resolve()
    owner_repo = GitRepository(owner)
    current = owner_repo.inspect()
    if current.head != baseline_state.head or current.status_sha256 != baseline_state.status_sha256:
        raise ContractError("Owner repository changed during verification; closure is blocked.")
    if current.index_sha256 != baseline_state.index_sha256:
        raise ContractError("Owner Git index changed during verification; closure is blocked.")

    git_dir_text = owner_repo._run(["rev-parse", "--git-dir"]).stdout.strip()
    git_dir = Path(git_dir_text)
    if not git_dir.is_absolute():
        git_dir = (owner / git_dir).resolve()
    index_path = git_dir / "index"
    original_index = index_path.read_bytes() if index_path.is_file() else None

    originals: Dict[str, Optional[bytes]] = {}
    for target in contract.targets:
        owner_path = safe_join(owner, target.path)
        originals[target.path] = owner_path.read_bytes() if owner_path.is_file() else None
        if target.action == "DELETE":
            if not owner_path.is_file() or sha256_file(owner_path) != target.before_sha256:
                raise ContractError(f"Owner delete target drifted: {target.path}")
        elif target.action in {"MODIFY", "ADOPT"}:
            if not owner_path.is_file() or sha256_file(owner_path) != target.before_sha256:
                raise ContractError(f"Owner {target.action.lower()} target drifted: {target.path}")
        elif target.action == "CREATE":
            if owner_path.exists():
                raise ContractError(f"Owner create target now exists: {target.path}")

    ref_updated = False
    new_commit: Optional[str] = None
    try:
        for target in contract.targets:
            owner_path = safe_join(owner, target.path)
            execution_path = safe_join(execution, target.path)
            if target.action == "DELETE":
                owner_path.unlink()
            else:
                if not execution_path.is_file() or sha256_file(execution_path) != target.after_sha256:
                    raise VerificationError(f"Verified execution target is missing or changed: {target.path}")
                if target.action != "ADOPT":
                    owner_path.parent.mkdir(parents=True, exist_ok=True)
                    atomic_write_bytes(owner_path, execution_path.read_bytes())

        if not commit_message:
            return None
        if current.branch == "DETACHED":
            raise ContractError("Cannot create target-only commit on detached HEAD.")

        with tempfile.TemporaryDirectory(prefix="workspace-v7-index-") as temp_dir:
            temp_index = Path(temp_dir) / "index"
            env = {"GIT_INDEX_FILE": str(temp_index)}
            owner_repo._run(["read-tree", current.head], env=env)
            for target in contract.targets:
                if target.action == "DELETE":
                    owner_repo._run(["update-index", "--force-remove", "--", target.path], env=env)
                else:
                    owner_repo._run(["add", "--", target.path], env=env)
            tree = owner_repo._run(["write-tree"], env=env).stdout.strip()
            commit_env = {
                **env,
                "GIT_AUTHOR_NAME": "AI Engineering Workspace V7",
                "GIT_AUTHOR_EMAIL": "workspace-v7@localhost",
                "GIT_COMMITTER_NAME": "AI Engineering Workspace V7",
                "GIT_COMMITTER_EMAIL": "workspace-v7@localhost",
            }
            new_commit = owner_repo._run(
                ["commit-tree", tree, "-p", current.head, "-m", commit_message], env=commit_env
            ).stdout.strip()
            owner_repo._run(["update-ref", f"refs/heads/{current.branch}", new_commit, current.head])
            ref_updated = True

        # Align only contract target entries in the real index to the new commit.
        # Unrelated staged state remains byte-for-byte represented by its existing entries.
        owner_repo._run(["reset", "-q", new_commit, "--", *[target.path for target in contract.targets]])
        final = owner_repo.inspect()
        if final.head != new_commit:
            raise VerificationError("Target-only commit did not become repository HEAD.")
        changed_after = set(owner_repo.changed_paths())
        target_set = {target.path for target in contract.targets}
        # Target files must now be clean relative to the new HEAD; unrelated owner dirt remains allowed.
        if changed_after.intersection(target_set):
            raise VerificationError(
                "Target-only closure left approved targets dirty.",
                details={"dirty_targets": sorted(changed_after.intersection(target_set))},
            )
        return new_commit
    except Exception:
        if ref_updated:
            owner_repo._run(
                ["update-ref", f"refs/heads/{current.branch}", current.head, new_commit or ""],
                check=False,
            )
        if original_index is None:
            try:
                index_path.unlink()
            except FileNotFoundError:
                pass
        else:
            atomic_write_bytes(index_path, original_index)
        for relative, original in originals.items():
            path = safe_join(owner, relative)
            if original is None:
                if path.exists():
                    path.unlink()
            else:
                path.parent.mkdir(parents=True, exist_ok=True)
                atomic_write_bytes(path, original)
        raise



def recognize_completed_closure(
    owner_root: Path | str,
    contract: SealedContract,
    baseline_state: GitState,
    *,
    commit_message: str,
) -> Optional[str]:
    """Recognize a target-only closure completed immediately before a process interruption.

    This is deliberately strict: current HEAD must be a direct child of the sealed baseline,
    its subject and exact committed path set must match the intended closure, and every target
    byte/deletion must match the sealed after-state. Anything ambiguous returns ``None``.
    """
    owner = Path(owner_root).resolve()
    repo = GitRepository(owner)
    current = repo.inspect()
    if current.head == baseline_state.head:
        return None
    parent = repo._run(["rev-parse", f"{current.head}^"], check=False).stdout.strip()
    if parent != baseline_state.head:
        return None
    subject = repo._run(["show", "-s", "--format=%s", current.head], check=False).stdout.rstrip("\r\n")
    if subject != commit_message:
        return None
    changed_raw = repo._run(
        ["diff-tree", "--no-commit-id", "--name-only", "-r", "-z", current.head],
        check=False,
        text=False,
    ).stdout
    committed_paths = set(GitRepository._decode_z_paths(changed_raw))
    target_paths = {target.path for target in contract.targets}
    if committed_paths != target_paths:
        return None
    for target in contract.targets:
        path = safe_join(owner, target.path)
        if target.action == "DELETE":
            if path.exists():
                return None
        elif not path.is_file() or target.after_sha256 is None or sha256_file(path) != target.after_sha256:
            return None
    if set(repo.changed_paths()).intersection(target_paths):
        return None
    return current.head
