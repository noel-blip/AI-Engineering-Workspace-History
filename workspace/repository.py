"""Repository inspection, exact isolated snapshots, scope validation, closure, and rollback."""

from __future__ import annotations

import fnmatch
import os
import shutil
import stat
import subprocess
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence

from .errors import ContractError, ScopeViolation, VerificationError
from .io_utils import (
    atomic_write_bytes,
    atomic_write_json,
    canonical_json_bytes,
    load_json,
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
        # Hash semantic index entries and flags, not the raw index file. Git is allowed to
        # refresh stat-cache bytes during ordinary read commands, so a raw file hash is not a
        # stable integrity boundary. ``--stage -v`` still captures staged blobs, modes, paths,
        # merge stages, assume-unchanged and skip-worktree flags.
        index_semantic = self._run(["ls-files", "--stage", "-v", "-z"], text=False).stdout
        return GitState(
            root=str(self.root),
            head=head,
            branch=branch,
            status_porcelain=status_text,
            status_sha256=sha256_bytes(status),
            index_sha256=sha256_bytes(index_semantic),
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

    def has_mode_change(self, relative_path: str) -> bool:
        path = normalize_relative_path(relative_path)
        result = self._run(["diff", "--summary", "HEAD", "--", path], check=False)
        return any(line.lstrip().startswith("mode change ") for line in result.stdout.splitlines())

    def initialize_baseline(self, message: str = "Workspace isolated baseline") -> str:
        if (self.root / ".git").exists():
            shutil.rmtree(self.root / ".git")
        # Git for Windows must receive core.longpaths before `git init` starts.
        # Setting it only in the new repository after init is too late because init itself
        # creates and stats template files below `.git/hooks`. Use command-scoped config for
        # the bootstrap command, then persist the same setting locally for later index work.
        self._run(["-c", "core.longpaths=true", "init", "-q"])
        self._run(["config", "user.name", "AI Engineering Workspace V7"])
        self._run(["config", "user.email", "workspace-v7@localhost"])
        # The isolated snapshot can be rooted below a long runtime/task path on Windows.
        # Enable Git for Windows long-path handling in this temporary repository before
        # the first index operation. This is local to the disposable snapshot and does
        # not change the owner repository or the user's global Git configuration.
        self._run(["config", "core.longpaths", "true"])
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
    max_files: int = 200_000,
    max_bytes: int = 20 * 1024 * 1024 * 1024,
) -> SnapshotResult:
    source = Path(source_root).resolve()
    destination = Path(sandbox_root).resolve()
    if not source.is_dir():
        raise FileNotFoundError(f"Project root does not exist: {source}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    temp_destination = Path(tempfile.mkdtemp(prefix=f".{destination.name}.", dir=str(destination.parent)))

    copied_files = 0
    copied_bytes = 0
    excluded: List[str] = []
    try:
        for current_root, dir_names, file_names in os.walk(source, topdown=True, followlinks=False):
            current = Path(current_root)
            rel_dir = current.relative_to(source).as_posix()
            kept_dirs = []
            for name in dir_names:
                child = current / name
                rel = (Path(rel_dir) / name).as_posix() if rel_dir != "." else name
                if name == ".git":
                    if rel_dir != ".":
                        raise ScopeViolation(f"Nested Git repository is not permitted in isolated snapshot: {child}")
                    excluded.append(rel)
                    continue
                if _matches_any(rel, exclude_globs):
                    excluded.append(rel)
                    continue
                if child.is_symlink():
                    raise ScopeViolation(f"Symlinked directory is not permitted in isolated snapshot: {child}")
                kept_dirs.append(name)
            dir_names[:] = kept_dirs

            for name in file_names:
                source_file = current / name
                rel = (Path(rel_dir) / name).as_posix() if rel_dir != "." else name
                if name == ".git":
                    raise ScopeViolation(f"Nested Git worktree marker is not permitted in isolated snapshot: {source_file}")
                if _matches_any(rel, exclude_globs):
                    excluded.append(rel)
                    continue
                if source_file.is_symlink():
                    raise ScopeViolation(f"Symlinked file is not permitted in isolated snapshot: {source_file}")
                target = safe_join(temp_destination, rel)
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source_file, target)
                copied_files += 1
                copied_bytes += target.stat().st_size
                if copied_files > max_files:
                    raise ScopeViolation(
                        "Isolated snapshot exceeds the configured file-count boundary.",
                        details={"copied_files": copied_files, "max_files": max_files, "path": rel},
                    )
                if copied_bytes > max_bytes:
                    raise ScopeViolation(
                        "Isolated snapshot exceeds the configured byte boundary.",
                        details={"copied_bytes": copied_bytes, "max_bytes": max_bytes, "path": rel},
                    )

        repo = GitRepository(temp_destination)
        baseline = repo.initialize_baseline()
        if destination.exists():
            shutil.rmtree(destination)
        os.replace(temp_destination, destination)
    except BaseException:
        shutil.rmtree(temp_destination, ignore_errors=True)
        raise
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
    if contract.baseline_branch != owner_state.branch:
        raise ContractError(
            f"Project branch changed after contract creation: expected {contract.baseline_branch}, got {owner_state.branch}"
        )
    if contract.baseline_status_sha256 != owner_state.status_sha256:
        raise ContractError("Project working-tree/index state changed after contract creation.")
    if contract.baseline_index_sha256 != owner_state.index_sha256:
        raise ContractError("Project Git index bytes changed after contract creation.")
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


_CLOSURE_JOURNAL_SCHEMA = "workspace-v7-closure-rollback-journal-1"


def _file_mode(path: Path) -> Optional[int]:
    if not path.exists() or path.is_symlink():
        return None
    return stat.S_IMODE(path.stat().st_mode)


def _journal_payload(record: Dict[str, Any]) -> Dict[str, Any]:
    payload = dict(record)
    payload["journal_sha256"] = ""
    return payload


def _seal_journal_record(record: Dict[str, Any]) -> Dict[str, Any]:
    record = dict(record)
    record["journal_sha256"] = ""
    record["journal_sha256"] = sha256_bytes(canonical_json_bytes(record))
    return record


def _load_closure_journal(journal_root: Path | str) -> Dict[str, Any]:
    root = Path(journal_root).resolve()
    record_path = root / "journal.json"
    if not record_path.is_file():
        raise VerificationError(f"Closure rollback journal is missing: {record_path}")
    record = load_json(record_path)
    if not isinstance(record, dict) or record.get("schema") != _CLOSURE_JOURNAL_SCHEMA:
        raise VerificationError("Closure rollback journal schema is invalid.")
    claimed = str(record.get("journal_sha256", ""))
    calculated = sha256_bytes(canonical_json_bytes(_journal_payload(record)))
    if not claimed or claimed != calculated:
        raise VerificationError("Closure rollback journal integrity hash mismatch.")
    index_record = record.get("original_index") or {}
    if index_record.get("exists"):
        index_path = safe_join(root, str(index_record.get("backup_relpath")))
        if not index_path.is_file() or sha256_file(index_path) != index_record.get("sha256"):
            raise VerificationError("Closure rollback journal index backup is missing or changed.")
    for item in record.get("targets", []):
        if item.get("existed"):
            backup = safe_join(root, str(item.get("backup_relpath")))
            if not backup.is_file() or sha256_file(backup) != item.get("sha256"):
                raise VerificationError(f"Closure rollback target backup is missing or changed: {item.get('path')}")
    return record


def _current_worktree_record(root: Path, relative: str) -> Dict[str, Any]:
    path = safe_join(root, relative)
    if path.is_symlink():
        raise ScopeViolation(f"Symlinked owner path is not permitted during closure: {relative}")
    if not path.exists():
        return {"path": relative, "exists": False, "sha256": None, "mode": None}
    if not path.is_file():
        raise ScopeViolation(f"Non-file owner path is not permitted during closure: {relative}")
    return {
        "path": relative,
        "exists": True,
        "sha256": sha256_file(path),
        "mode": _file_mode(path),
    }


def _verify_unrelated_owner_state(owner: Path, record: Dict[str, Any]) -> None:
    failures = []
    for expected in record.get("unrelated_worktree", []):
        actual = _current_worktree_record(owner, str(expected["path"]))
        if actual != expected:
            failures.append({"expected": expected, "actual": actual})
    if failures:
        raise ContractError(
            "Unrelated owner working-tree state changed after closure began; rollback is blocked.",
            details={"paths": failures},
        )


def create_closure_rollback_journal(
    owner_root: Path | str,
    contract: SealedContract,
    baseline_state: GitState,
    journal_root: Path | str,
) -> Dict[str, Any]:
    owner = Path(owner_root).resolve()
    root = Path(journal_root).resolve()
    if root.exists():
        record = _load_closure_journal(root)
        if (
            record.get("owner_root") != str(owner)
            or record.get("contract_sha256") != contract.contract_sha256
            or (record.get("baseline") or {}).get("head") != baseline_state.head
        ):
            raise ContractError("Existing closure rollback journal belongs to a different transaction.")
        return record

    owner_repo = GitRepository(owner)
    current = owner_repo.inspect()
    if asdict(current) != asdict(baseline_state):
        raise ContractError("Owner repository no longer matches the sealed baseline before closure journaling.")

    git_dir_text = owner_repo._run(["rev-parse", "--git-dir"]).stdout.strip()
    git_dir = Path(git_dir_text)
    if not git_dir.is_absolute():
        git_dir = (owner / git_dir).resolve()
    index_path = git_dir / "index"

    temp_root = Path(tempfile.mkdtemp(prefix=f".{root.name}.", dir=str(root.parent)))
    try:
        target_records: List[Dict[str, Any]] = []
        target_paths = {target.path for target in contract.targets}
        for index, target in enumerate(contract.targets, start=1):
            current_file = _current_worktree_record(owner, target.path)
            record = {
                "path": current_file["path"],
                "existed": current_file["exists"],
                "sha256": current_file["sha256"],
                "mode": current_file["mode"],
                "action": target.action,
                "backup_relpath": None,
                "parent_chain": [],
            }
            parent = safe_join(owner, target.path).parent
            chain = []
            while parent != owner and owner in parent.parents:
                chain.append({"path": parent.relative_to(owner).as_posix(), "existed": parent.exists()})
                parent = parent.parent
            record["parent_chain"] = chain
            if record["existed"]:
                backup_rel = f"targets/{index:04d}.bin"
                backup = safe_join(temp_root, backup_rel)
                backup.parent.mkdir(parents=True, exist_ok=True)
                atomic_write_bytes(backup, safe_join(owner, target.path).read_bytes())
                record["backup_relpath"] = backup_rel
            target_records.append(record)

        unrelated_paths = sorted(
            set(current.dirty_paths + current.untracked_paths + current.staged_paths).difference(target_paths),
            key=str.casefold,
        )
        unrelated = [_current_worktree_record(owner, path) for path in unrelated_paths]

        index_record = {"exists": index_path.is_file(), "sha256": None, "backup_relpath": None}
        if index_path.is_file():
            backup_rel = "git/index.bin"
            backup = safe_join(temp_root, backup_rel)
            backup.parent.mkdir(parents=True, exist_ok=True)
            atomic_write_bytes(backup, index_path.read_bytes())
            index_record.update({"sha256": sha256_file(backup), "backup_relpath": backup_rel})

        record = _seal_journal_record({
            "schema": _CLOSURE_JOURNAL_SCHEMA,
            "owner_root": str(owner),
            "contract_sha256": contract.contract_sha256,
            "baseline": asdict(baseline_state),
            "targets": target_records,
            "unrelated_worktree": unrelated,
            "original_index": index_record,
            "post_closure": None,
            "rollback": None,
            "created_utc": utc_now(),
            "journal_sha256": "",
        })
        atomic_write_json(temp_root / "journal.json", record)
        os.replace(temp_root, root)
    except BaseException:
        shutil.rmtree(temp_root, ignore_errors=True)
        raise
    return _load_closure_journal(root)


def record_closure_post_state(
    journal_root: Path | str,
    *,
    commit: Optional[str],
    state: GitState,
) -> Dict[str, Any]:
    root = Path(journal_root).resolve()
    record = _load_closure_journal(root)
    record["post_closure"] = {
        "commit": commit,
        "git_state": asdict(state),
        "recorded_utc": utc_now(),
    }
    record = _seal_journal_record(record)
    atomic_write_json(root / "journal.json", record)
    return record


def rollback_owner_closure(
    owner_root: Path | str,
    contract: SealedContract,
    baseline_state: GitState,
    journal_root: Path | str,
) -> Dict[str, Any]:
    owner = Path(owner_root).resolve()
    root = Path(journal_root).resolve()
    record = _load_closure_journal(root)
    if (
        record.get("owner_root") != str(owner)
        or record.get("contract_sha256") != contract.contract_sha256
        or (record.get("baseline") or {}).get("head") != baseline_state.head
    ):
        raise ContractError("Closure rollback journal does not match the current transaction.")
    _verify_unrelated_owner_state(owner, record)

    repo = GitRepository(owner)
    current = repo.inspect()
    target_paths = {target.path for target in contract.targets}
    if current.head != baseline_state.head:
        parent = repo._run(["rev-parse", f"{current.head}^"], check=False).stdout.strip()
        changed_raw = repo._run(
            ["diff-tree", "--no-commit-id", "--name-only", "-r", "-z", current.head],
            check=False,
            text=False,
        ).stdout
        if parent != baseline_state.head or set(GitRepository._decode_z_paths(changed_raw)) != target_paths:
            raise ContractError("Owner HEAD cannot be safely reconciled with the rollback journal.")

    git_dir_text = repo._run(["rev-parse", "--git-dir"]).stdout.strip()
    git_dir = Path(git_dir_text)
    if not git_dir.is_absolute():
        git_dir = (owner / git_dir).resolve()
    index_path = git_dir / "index"

    if current.head != baseline_state.head:
        if baseline_state.branch == "DETACHED":
            raise ContractError("Cannot roll back a committed closure to a detached baseline.")
        repo._run(["update-ref", f"refs/heads/{baseline_state.branch}", baseline_state.head, current.head])

    index_record = record.get("original_index") or {}
    if index_record.get("exists"):
        atomic_write_bytes(index_path, safe_join(root, str(index_record["backup_relpath"])).read_bytes())
    else:
        try:
            index_path.unlink()
        except FileNotFoundError:
            pass

    for item in record.get("targets", []):
        path = safe_join(owner, str(item["path"]))
        if item.get("existed"):
            backup = safe_join(root, str(item["backup_relpath"]))
            path.parent.mkdir(parents=True, exist_ok=True)
            atomic_write_bytes(path, backup.read_bytes())
            mode = item.get("mode")
            if mode is not None:
                try:
                    path.chmod(int(mode))
                except OSError:
                    pass
        else:
            if path.exists():
                if not path.is_file() or path.is_symlink():
                    raise ContractError(f"Created target cannot be safely removed during rollback: {item['path']}")
                path.unlink()
            for parent_item in item.get("parent_chain", []):
                if parent_item.get("existed"):
                    continue
                directory = safe_join(owner, str(parent_item["path"]))
                try:
                    directory.rmdir()
                except OSError:
                    pass

    final = repo.inspect()
    expected = asdict(baseline_state)
    actual = asdict(final)
    if actual != expected:
        raise VerificationError(
            "Owner repository rollback did not restore the exact sealed baseline.",
            details={"expected": expected, "actual": actual},
        )
    record["rollback"] = {
        "success": True,
        "restored_state": actual,
        "created_utc": utc_now(),
    }
    record = _seal_journal_record(record)
    atomic_write_json(root / "journal.json", record)
    return record["rollback"]


def apply_verified_targets_to_owner(
    owner_root: Path | str,
    execution_root: Path | str,
    contract: SealedContract,
    baseline_state: GitState,
    *,
    commit_message: Optional[str] = None,
    rollback_journal_root: Path | str | None = None,
    fault_injector: Optional[Callable[[str, Dict[str, Any]], None]] = None,
) -> Optional[str]:
    """Close verified target bytes into the owner repository transactionally.

    Unrelated staged/unstaged/untracked state is preserved. A durable rollback journal is
    written before the first owner side effect. Any ``BaseException`` (including an injected
    interruption) restores target bytes, branch ref, file modes, and the exact original index.
    """
    owner = Path(owner_root).resolve()
    execution = Path(execution_root).resolve()
    owner_repo = GitRepository(owner)
    current = owner_repo.inspect()
    if asdict(current) != asdict(baseline_state):
        raise ContractError("Owner repository changed during verification; closure is blocked.")

    journal_root = Path(rollback_journal_root).resolve() if rollback_journal_root else None
    if journal_root is None:
        journal_root = Path(tempfile.mkdtemp(prefix="workspace-v7-closure-journal-"))
        shutil.rmtree(journal_root)
    journal_root.parent.mkdir(parents=True, exist_ok=True)
    create_closure_rollback_journal(owner, contract, baseline_state, journal_root)

    def checkpoint(name: str, **details: Any) -> None:
        if fault_injector is not None:
            fault_injector(name, details)

    for target in contract.targets:
        owner_path = safe_join(owner, target.path)
        if target.action == "DELETE":
            if not owner_path.is_file() or owner_path.is_symlink() or sha256_file(owner_path) != target.before_sha256:
                raise ContractError(f"Owner delete target drifted: {target.path}")
        elif target.action in {"MODIFY", "ADOPT"}:
            if not owner_path.is_file() or owner_path.is_symlink() or sha256_file(owner_path) != target.before_sha256:
                raise ContractError(f"Owner {target.action.lower()} target drifted: {target.path}")
        elif target.action == "CREATE":
            if owner_path.exists():
                raise ContractError(f"Owner create target now exists: {target.path}")

    ref_updated = False
    new_commit: Optional[str] = None
    try:
        for index, target in enumerate(contract.targets, start=1):
            owner_path = safe_join(owner, target.path)
            execution_path = safe_join(execution, target.path)
            if target.action == "DELETE":
                owner_path.unlink()
            else:
                if not execution_path.is_file() or execution_path.is_symlink() or sha256_file(execution_path) != target.after_sha256:
                    raise VerificationError(f"Verified execution target is missing or changed: {target.path}")
                if target.action != "ADOPT":
                    owner_path.parent.mkdir(parents=True, exist_ok=True)
                    atomic_write_bytes(owner_path, execution_path.read_bytes())
            checkpoint("after_owner_target_write", index=index, path=target.path, action=target.action)

        if not commit_message:
            final = owner_repo.inspect()
            record_closure_post_state(journal_root, commit=None, state=final)
            checkpoint("after_closure_post_state", commit=None)
            return None
        if current.branch == "DETACHED":
            raise ContractError("Cannot create target-only commit on detached HEAD.")

        with tempfile.TemporaryDirectory(prefix="workspace-v7-index-") as temp_dir:
            temp_index = Path(temp_dir) / "index"
            env = {"GIT_INDEX_FILE": str(temp_index)}
            owner_repo._run(["read-tree", current.head], env=env)
            for index, target in enumerate(contract.targets, start=1):
                if target.action == "DELETE":
                    owner_repo._run(["update-index", "--force-remove", "--", target.path], env=env)
                else:
                    owner_repo._run(["add", "--", target.path], env=env)
                checkpoint("after_temp_index_target", index=index, path=target.path, action=target.action)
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
            checkpoint("after_commit_object", commit=new_commit)
            owner_repo._run(["update-ref", f"refs/heads/{current.branch}", new_commit, current.head])
            ref_updated = True
            checkpoint("after_ref_update", commit=new_commit)

        owner_repo._run(["reset", "-q", new_commit, "--", *[target.path for target in contract.targets]])
        checkpoint("after_real_index_reset", commit=new_commit)
        final = owner_repo.inspect()
        if final.head != new_commit:
            raise VerificationError("Target-only commit did not become repository HEAD.")
        changed_after = set(owner_repo.changed_paths())
        target_set = {target.path for target in contract.targets}
        if changed_after.intersection(target_set):
            raise VerificationError(
                "Target-only closure left approved targets dirty.",
                details={"dirty_targets": sorted(changed_after.intersection(target_set))},
            )
        record_closure_post_state(journal_root, commit=new_commit, state=final)
        checkpoint("after_closure_post_state", commit=new_commit)
        return new_commit
    except BaseException as original_error:
        try:
            rollback_owner_closure(owner, contract, baseline_state, journal_root)
        except BaseException as rollback_error:
            raise VerificationError(
                "Owner closure failed and exact rollback also failed.",
                details={
                    "original_error_type": type(original_error).__name__,
                    "original_error": str(original_error),
                    "rollback_error_type": type(rollback_error).__name__,
                    "rollback_error": str(rollback_error),
                    "ref_updated": ref_updated,
                    "new_commit": new_commit,
                },
            ) from original_error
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
