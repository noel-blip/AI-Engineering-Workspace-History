"""Deadlock-safe subprocess execution with wall/idle timeouts and process-tree termination."""

from __future__ import annotations

import os
import queue
import signal
import subprocess
import threading
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Dict, List, Optional, Sequence

from .io_utils import atomic_write_json, utc_now


@dataclass
class CommandResult:
    argv: List[str]
    cwd: str
    returncode: int
    stdout: str
    stderr: str
    duration_seconds: float
    timed_out: bool
    timeout_kind: Optional[str]
    termination_reason: str
    started_utc: str
    ended_utc: str
    log_path: Optional[str] = None

    @property
    def success(self) -> bool:
        return self.returncode == 0 and not self.timed_out


class ProcessRunner:
    def __init__(self, wall_timeout: float = 1200.0, idle_timeout: float = 400.0):
        self.wall_timeout = float(wall_timeout)
        self.idle_timeout = float(idle_timeout)

    @staticmethod
    def _terminate_tree(process: subprocess.Popen) -> str:
        if process.poll() is not None:
            return "already_exited"
        if os.name == "nt":
            result = subprocess.run(
                ["taskkill", "/PID", str(process.pid), "/T", "/F"],
                capture_output=True,
                text=True,
                check=False,
            )
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=10)
            return f"taskkill:{result.returncode}"
        try:
            os.killpg(process.pid, signal.SIGTERM)
            process.wait(timeout=5)
            return "sigterm_process_group"
        except (ProcessLookupError, subprocess.TimeoutExpired):
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
            return "sigkill_process_group"

    def run(
        self,
        argv: Sequence[str],
        *,
        cwd: Path | str,
        env: Optional[Dict[str, str]] = None,
        wall_timeout: Optional[float] = None,
        idle_timeout: Optional[float] = None,
        log_path: Optional[Path | str] = None,
        stdin_text: Optional[str] = None,
    ) -> CommandResult:
        if not argv or any(not isinstance(item, str) or not item for item in argv):
            raise ValueError("argv must be a non-empty sequence of non-empty strings")
        cwd_path = Path(cwd).resolve()
        if not cwd_path.is_dir():
            raise FileNotFoundError(f"Working directory does not exist: {cwd_path}")

        wall_limit = self.wall_timeout if wall_timeout is None else float(wall_timeout)
        idle_limit = self.idle_timeout if idle_timeout is None else float(idle_timeout)
        process_env = os.environ.copy()
        if env:
            process_env.update({str(k): str(v) for k, v in env.items()})

        creationflags = 0
        popen_kwargs = {}
        if os.name == "nt":
            creationflags = subprocess.CREATE_NEW_PROCESS_GROUP
        else:
            popen_kwargs["start_new_session"] = True

        started_utc = utc_now()
        start = time.monotonic()
        last_output = start
        events: queue.Queue[tuple[str, Optional[str]]] = queue.Queue()
        stdout_parts: list[str] = []
        stderr_parts: list[str] = []
        timed_out = False
        timeout_kind: Optional[str] = None
        termination_reason = "normal_exit"
        log_file = Path(log_path).resolve() if log_path else None
        if log_file:
            log_file.parent.mkdir(parents=True, exist_ok=True)

        process = subprocess.Popen(
            list(argv),
            cwd=str(cwd_path),
            env=process_env,
            stdin=subprocess.PIPE if stdin_text is not None else subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            creationflags=creationflags,
            **popen_kwargs,
        )

        def pump(name: str, stream) -> None:
            try:
                for line in iter(stream.readline, ""):
                    events.put((name, line))
            finally:
                events.put((name, None))

        threads = [
            threading.Thread(target=pump, args=("stdout", process.stdout), daemon=True),
            threading.Thread(target=pump, args=("stderr", process.stderr), daemon=True),
        ]
        for thread in threads:
            thread.start()
        if stdin_text is not None and process.stdin is not None:
            process.stdin.write(stdin_text)
            process.stdin.close()

        closed_streams: set[str] = set()
        handle = log_file.open("w", encoding="utf-8", errors="replace") if log_file else None
        try:
            if handle:
                handle.write(f"STARTED_UTC: {started_utc}\n")
                handle.write(f"CWD: {cwd_path}\n")
                handle.write("ARGV: " + repr(list(argv)) + "\n")
                handle.write(f"WALL_TIMEOUT_SECONDS: {wall_limit}\n")
                handle.write(f"IDLE_TIMEOUT_SECONDS: {idle_limit}\n\n")
                handle.flush()

            while len(closed_streams) < 2:
                now = time.monotonic()
                if wall_limit > 0 and now - start > wall_limit:
                    timed_out = True
                    timeout_kind = "wall"
                    termination_reason = self._terminate_tree(process)
                    break
                if idle_limit > 0 and now - last_output > idle_limit:
                    timed_out = True
                    timeout_kind = "idle"
                    termination_reason = self._terminate_tree(process)
                    break
                try:
                    stream_name, line = events.get(timeout=0.05)
                except queue.Empty:
                    if process.poll() is not None and all(not t.is_alive() for t in threads):
                        break
                    continue
                if line is None:
                    closed_streams.add(stream_name)
                    continue
                last_output = time.monotonic()
                if stream_name == "stdout":
                    stdout_parts.append(line)
                else:
                    stderr_parts.append(line)
                if handle:
                    handle.write(f"[{stream_name}] {line}")
                    handle.flush()

            if timed_out:
                # Drain output produced immediately before/during termination.
                # Do not stop on the first temporarily empty queue: reader threads
                # may still be flushing pipe buffers after the process tree exits.
                deadline = time.monotonic() + 2
                while time.monotonic() < deadline and len(closed_streams) < 2:
                    try:
                        stream_name, line = events.get(timeout=0.05)
                    except queue.Empty:
                        if all(not thread.is_alive() for thread in threads):
                            break
                        continue
                    if line is None:
                        closed_streams.add(stream_name)
                        continue
                    (stdout_parts if stream_name == "stdout" else stderr_parts).append(line)
                    if handle:
                        handle.write(f"[{stream_name}] {line}")
            elif process.poll() is None:
                process.wait(timeout=30)
        finally:
            if process.poll() is None:
                termination_reason = self._terminate_tree(process)
            for thread in threads:
                thread.join(timeout=5)
            if process.stdout:
                process.stdout.close()
            if process.stderr:
                process.stderr.close()
            if handle:
                handle.write(f"\nTERMINATION_REASON: {termination_reason}\n")
                handle.flush()
                handle.close()

        result = CommandResult(
            argv=list(argv),
            cwd=str(cwd_path),
            returncode=process.returncode if process.returncode is not None else -1,
            stdout="".join(stdout_parts),
            stderr="".join(stderr_parts),
            duration_seconds=time.monotonic() - start,
            timed_out=timed_out,
            timeout_kind=timeout_kind,
            termination_reason=termination_reason,
            started_utc=started_utc,
            ended_utc=utc_now(),
            log_path=str(log_file) if log_file else None,
        )
        if log_file:
            atomic_write_json(log_file.with_suffix(log_file.suffix + ".json"), asdict(result))
        return result
