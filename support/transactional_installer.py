"""Transactional installer for the AI Engineering Workspace.

The active Agent is never changed until all candidate gates pass. Installation is
performed through a same-volume staging directory and a reversible directory
swap. A failed post-install gate restores the previous Agent automatically.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Iterable, Sequence


class InstallFailure(RuntimeError):
    pass


@dataclass(frozen=True)
class ValidationCommand:
    name: str
    argv: tuple[str, ...]
    timeout_seconds: int


def _stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-UTC")


def _copy_candidate(candidate: Path, staging: Path) -> None:
    ignored = shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo")
    shutil.copytree(candidate, staging, ignore=ignored)


def _merge_preserved_state(active: Path, staging: Path) -> None:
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
    header = f"===== {command.name} ====="
    print(f"[INSTALL] {command.name} started (timeout {command.timeout_seconds}s)", flush=True)
    log_handle.write("\n" + header + "\n")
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
        return_code = process.wait(timeout=command.timeout_seconds)
    except subprocess.TimeoutExpired as exc:
        process.kill()
        process.wait(timeout=30)
        reader.join(timeout=30)
        raise InstallFailure(
            f"{command.name} timed out after {command.timeout_seconds} seconds"
        ) from exc
    reader.join(timeout=30)
    if return_code != 0:
        raise InstallFailure(
            f"{command.name} failed with exit code {return_code}"
        )
    print(f"[INSTALL] {command.name}: PASS", flush=True)


def _default_prevalidators(candidate: Path) -> list[ValidationCommand]:
    python = sys.executable
    return [
        ValidationCommand(
            "compileall",
            (python, "-m", "compileall", "-q", "."),
            180,
        ),
        ValidationCommand(
            "strict acceptance suite",
            (python, "workspace_acceptance_test.py"),
            1800,
        ),
        ValidationCommand(
            "DAISY34 production preflight",
            (python, "machine_preflight.py"),
            900,
        ),
    ]


def _default_postvalidators(active: Path) -> list[ValidationCommand]:
    return [
        ValidationCommand(
            "post-install DAISY34 production preflight",
            (sys.executable, "machine_preflight.py"),
            900,
        )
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
    staging = base / f"Agent-staging-v4.0.0-{stamp}"
    backup = base / f"Agent-before-v4.0.0-{stamp}"
    failed = base / f"Agent-failed-v4.0.0-{stamp}"
    logs = base / "install-logs"
    log_path = logs / f"v4.0.0-strict-install-{stamp}.log"
    lock = base / ".v4.0.0-install.lock"

    if not candidate.is_dir():
        raise InstallFailure(f"candidate root is missing: {candidate}")
    if candidate == active:
        raise InstallFailure("candidate root cannot be the active Agent directory")
    if not (candidate / "release_manifest.json").is_file():
        raise InstallFailure("candidate release_manifest.json is missing")

    base.mkdir(parents=True, exist_ok=True)
    logs.mkdir(parents=True, exist_ok=True)
    if lock.exists():
        raise InstallFailure(f"another installer appears active: {lock}")
    lock.write_text(
        json.dumps({"pid": os.getpid(), "created_utc": stamp}, indent=2) + "\n",
        encoding="utf-8",
    )

    pre = list(prevalidators) if prevalidators is not None else _default_prevalidators(candidate)
    post = list(postvalidators) if postvalidators is not None else _default_postvalidators(active)
    active_moved = False
    installed = False

    try:
        with log_path.open("w", encoding="utf-8", newline="") as log:
            log.write(f"Candidate: {candidate}\nActive: {active}\n")
            log.write("Policy: active Agent remains unchanged until every pre-install gate passes.\n")
            for command in pre:
                _run_command(command, candidate, log)

            if staging.exists():
                shutil.rmtree(staging)
            _copy_candidate(candidate, staging)
            _merge_preserved_state(active, staging)

            # The active directory is touched only after all prevalidation and
            # staging work has completed successfully.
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
            "log": str(log_path),
            "status": "INSTALLED",
        }
    except Exception:
        if not installed and staging.exists():
            shutil.rmtree(staging, ignore_errors=True)
        # A failure before directory swap leaves active untouched. A post-gate
        # failure is restored in the inner exception handler above.
        raise
    finally:
        try:
            lock.unlink(missing_ok=True)
        except OSError:
            pass


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--candidate-root", required=True)
    parser.add_argument("--workspace-base", required=True)
    args = parser.parse_args()
    try:
        result = transactional_install(
            Path(args.candidate_root),
            Path(args.workspace_base),
        )
    except Exception as exc:  # noqa: BLE001 - installer must report exact failure
        print("INSTALLATION BLOCKED")
        print(f"{type(exc).__name__}: {exc}")
        return 1
    print("INSTALLATION SUCCESSFUL")
    print(f"Active Agent: {result['active']}")
    if result["backup"]:
        print(f"Rollback backup: {result['backup']}")
    print(f"Install log: {result['log']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
