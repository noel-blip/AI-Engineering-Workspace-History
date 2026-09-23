from __future__ import annotations

import os
import shlex
import subprocess
import sys
import zipfile
from dataclasses import replace
from pathlib import Path
from typing import Iterable, Optional

from workspace.contracts import seal_contract
from workspace.io_utils import sha256_bytes, sha256_file
from workspace.models import ArtifactSpec, ContractTarget, DeviceStep, SealedContract
from workspace.repository import GitRepository


DEFAULT_BUILD_WRAPPER = "gradlew.bat" if os.name == "nt" else "gradlew"


def run_git(root: Path, *args: str) -> str:
    result = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, check=True)
    return result.stdout.strip()


def init_repo(root: Path, files: dict[str, bytes | str]) -> GitRepository:
    root.mkdir(parents=True, exist_ok=True)
    for relative, content in files.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content.encode("utf-8") if isinstance(content, str) else content)
    run_git(root, "init", "-q")
    run_git(root, "config", "user.name", "Test User")
    run_git(root, "config", "user.email", "test@example.invalid")
    run_git(root, "add", "-A")
    run_git(root, "commit", "-q", "-m", "baseline")
    return GitRepository(root)


def make_zip(path: Path, files: Optional[dict[str, bytes | str]] = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as archive:
        for name, data in (files or {"payload.txt": "ok"}).items():
            archive.writestr(name, data)


def make_apk(path: Path) -> None:
    make_zip(path, {"AndroidManifest.xml": b"binary-manifest", "classes.dex": b"dex"})


def write_python_build_wrapper(root: Path, python_source: str) -> Path:
    """Create a real wrapper fixture that is executable on the current platform.

    The wrapper accepts and ignores Gradle task arguments while executing deterministic
    Python fixture code. This avoids POSIX shell scripts being launched as Win32 binaries.
    """
    path = root / DEFAULT_BUILD_WRAPPER
    if os.name == "nt":
        command = subprocess.list2cmdline([sys.executable, "-c", python_source])
        path.write_bytes(
            ("@echo off\r\n" + command + " %*\r\nexit /b %ERRORLEVEL%\r\n").encode("utf-8")
        )
    else:
        command = shlex.join([sys.executable, "-c", python_source])
        path.write_bytes(("#!/bin/sh\nset -eu\nexec " + command + ' "$@"\n').encode("utf-8"))
        path.chmod(path.stat().st_mode | 0o100)
    return path


def make_contract(
    root: Path,
    *,
    targets: Optional[list[ContractTarget]] = None,
    artifacts: Optional[list[ArtifactSpec]] = None,
    build_wrapper: Optional[str] = DEFAULT_BUILD_WRAPPER,
    build_tasks: Optional[list[str]] = None,
    require_device: bool = False,
    device_steps: Optional[list[DeviceStep]] = None,
    baseline_head: str = "a" * 40,
    baseline_branch: str = "master",
    baseline_status_sha256: str = "b" * 64,
    baseline_index_sha256: Optional[str] = "c" * 64,
    approved_paths: Optional[list[str]] = None,
    documentation_targets: Optional[list[str]] = None,
) -> SealedContract:
    targets = targets or [ContractTarget(
        path="app.txt",
        action="MODIFY",
        before_sha256=sha256_bytes(b"before\n"),
        candidate_relpath="files/app.txt",
        after_sha256=sha256_bytes(b"after\n"),
        rationale_fact_ids=["fact-1"],
    )]
    contract = SealedContract(
        protocol_version="7",
        contract_id="contract-1",
        task_id="task-1",
        project_id="project-1",
        project_root=str(root),
        baseline_head=baseline_head,
        baseline_branch=baseline_branch,
        baseline_status_sha256=baseline_status_sha256,
        baseline_index_sha256=baseline_index_sha256,
        evidence_manifest_sha256="e" * 64,
        facts_sha256="f" * 64,
        decision_sha256="d" * 64,
        targets=targets,
        approved_paths=approved_paths or [target.path for target in targets],
        build_wrapper=build_wrapper,
        build_tasks=build_tasks if build_tasks is not None else ["assembleTest"],
        artifacts=artifacts or [],
        desktop_checks=["build passes"],
        device_steps=device_steps or [],
        require_device=require_device,
        documentation_targets=documentation_targets or [],
        rollback_policy="Rollback exact target bytes on failure.",
        goal_achieved_condition=["All deterministic gates pass."],
    )
    return seal_contract(contract)
