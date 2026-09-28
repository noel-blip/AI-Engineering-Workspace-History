"""Transactional installer for AI Engineering Workspace v6.1.0.

The active Agent directory is not touched until the candidate compiles, passes
all offline acceptance tests, and matches its release manifest. The installer
then performs a same-volume directory swap. If any post-install gate fails, the
old Agent directory is restored automatically.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import threading
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Sequence


RELEASE_VERSION = "6.1.0"


class InstallFailure(RuntimeError):
    pass


@dataclass(frozen=True)
class ValidationCommand:
    name: str
    argv: tuple[str, ...]
    timeout_seconds: int


def _stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-%f-UTC")


def _copy_candidate(candidate: Path, staging: Path) -> None:
    ignored = shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo", ".pytest_cache")
    shutil.copytree(candidate, staging, ignore=ignored)


def _merge_preserved_state(active: Path, staging: Path) -> None:
    """Preserve user configuration and historical evidence; never preserve old code."""
    if not active.is_dir():
        return
    config = active / "config.json"
    if config.is_file():
        shutil.copy2(config, staging / "config.json")
    for relative in (Path("runtime/state"), Path("workspace_logs")):
        source = active / relative
        if source.is_dir():
            shutil.copytree(source, staging / relative, dirs_exist_ok=True)


def _run_command(command: ValidationCommand, cwd: Path, log_handle) -> None:
    print(f"[INSTALL] {command.name} started (timeout {command.timeout_seconds}s)", flush=True)
    log_handle.write(f"\n===== {command.name} =====\n")
    log_handle.flush()
    env = os.environ.copy()
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    process = subprocess.Popen(
        list(command.argv),
        cwd=cwd,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        bufsize=1,
    )

    def pump() -> None:
        assert process.stdout is not None
        for line in process.stdout:
            print(line, end="", flush=True)
            log_handle.write(line)
            log_handle.flush()

    reader = threading.Thread(target=pump, daemon=True)
    reader.start()
    try:
        code = process.wait(timeout=command.timeout_seconds)
    except subprocess.TimeoutExpired as error:
        process.kill()
        process.wait(timeout=30)
        reader.join(timeout=30)
        raise InstallFailure(
            f"{command.name} timed out after {command.timeout_seconds} seconds"
        ) from error
    reader.join(timeout=30)
    if code != 0:
        raise InstallFailure(f"{command.name} failed with exit code {code}")
    print(f"[INSTALL] {command.name}: PASS", flush=True)


def _validation_commands() -> list[ValidationCommand]:
    python = sys.executable
    return [
        ValidationCommand("compile all Python", (python, "-m", "compileall", "-q", "."), 300),
        ValidationCommand("v6 offline acceptance suite", (python, "workspace_v6_acceptance_test.py"), 1800),
        ValidationCommand("v6 release manifest", (python, "verify_release.py"), 300),
    ]


def transactional_install(
    candidate_root: Path,
    workspace_base: Path,
    *,
    prevalidators: Sequence[ValidationCommand] | None = None,
    postvalidators: Sequence[ValidationCommand] | None = None,
) -> dict[str, str]:
    candidate = candidate_root.resolve()
    base = workspace_base.resolve()
    active = base / "Agent"
    stamp = _stamp()
    staging = base / f"Agent-staging-v{RELEASE_VERSION}-{stamp}"
    backup = base / f"Agent-before-v{RELEASE_VERSION}-{stamp}"
    failed = base / f"Agent-failed-v{RELEASE_VERSION}-{stamp}"
    logs = base / "install-logs"
    log_path = logs / f"v{RELEASE_VERSION}-install-{stamp}.log"
    lock = base / f".v{RELEASE_VERSION}-install.lock"

    if not candidate.is_dir():
        raise InstallFailure(f"Candidate root is missing: {candidate}")
    if candidate == active:
        raise InstallFailure("Candidate root cannot be the active Agent directory.")
    if not (candidate / "release_manifest.json").is_file():
        raise InstallFailure("Candidate release_manifest.json is missing.")

    base.mkdir(parents=True, exist_ok=True)
    logs.mkdir(parents=True, exist_ok=True)
    if lock.exists():
        raise InstallFailure(f"Another installer appears active: {lock}")
    lock.write_text(
        json.dumps({"pid": os.getpid(), "created_utc": stamp}, indent=2) + "\n",
        encoding="utf-8",
    )

    pre = list(prevalidators) if prevalidators is not None else _validation_commands()
    post = list(postvalidators) if postvalidators is not None else _validation_commands()
    active_moved = False
    installed = False

    try:
        with log_path.open("w", encoding="utf-8", newline="") as log:
            log.write(f"Release: {RELEASE_VERSION}\nCandidate: {candidate}\nActive: {active}\n")
            log.write("Policy: active Agent remains untouched until all candidate gates pass.\n")
            for command in pre:
                _run_command(command, candidate, log)

            if staging.exists():
                shutil.rmtree(staging)
            _copy_candidate(candidate, staging)
            _merge_preserved_state(active, staging)

            if active.exists():
                active.rename(backup)
                active_moved = True
            try:
                staging.rename(active)
            except Exception:
                if active_moved and backup.exists() and not active.exists():
                    backup.rename(active)
                raise
            installed = True

            try:
                for command in post:
                    _run_command(command, active, log)
            except Exception:
                if active.exists():
                    active.rename(failed)
                if active_moved and backup.exists():
                    backup.rename(active)
                installed = False
                raise

            log.write("\nINSTALLATION COMMITTED\n")

        return {
            "active": str(active),
            "backup": str(backup) if active_moved else "",
            "failed_candidate": "",
            "log": str(log_path),
            "status": "INSTALLED",
            "release_version": RELEASE_VERSION,
        }
    except Exception:
        if not installed and staging.exists():
            shutil.rmtree(staging, ignore_errors=True)
        raise
    finally:
        lock.unlink(missing_ok=True)


def main() -> int:
    parser = argparse.ArgumentParser(description="Install AI Engineering Workspace v6 transactionally.")
    parser.add_argument("--candidate-root", required=True)
    parser.add_argument("--workspace-base", required=True)
    args = parser.parse_args()
    try:
        result = transactional_install(Path(args.candidate_root), Path(args.workspace_base))
    except Exception as error:
        print("INSTALLATION BLOCKED — ACTIVE WORKSPACE PRESERVED OR RESTORED")
        print(f"{type(error).__name__}: {error}")
        return 1
    print("INSTALLATION SUCCESSFUL")
    print(f"Release: {result['release_version']}")
    print(f"Active Agent: {result['active']}")
    if result["backup"]:
        print(f"Rollback backup: {result['backup']}")
    print(f"Install log: {result['log']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
