"""Isolated offline test-suite execution.

Each test module runs in a fresh Python process so socket, signal, environment,
working-directory, logging, and other interpreter-global state cannot leak into
later modules. A bounded per-module timeout prevents one faulty module from
hanging owner acceptance indefinitely.
"""

from __future__ import annotations

import os
import re
import signal
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Sequence

_RAN_RE = re.compile(r"Ran\s+(\d+)\s+tests?\s+in\s+([0-9.]+)s")


@dataclass(frozen=True)
class ModuleResult:
    path: str
    tests_run: int
    returncode: int
    duration_seconds: float
    timed_out: bool
    output: str


class _WindowsKillOnCloseJob:
    """Contain a test module and every descendant in a kill-on-close Windows Job Object."""

    JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x00002000
    JOB_OBJECT_EXTENDED_LIMIT_INFORMATION_CLASS = 9
    WAIT_OBJECT_0 = 0x00000000
    WAIT_TIMEOUT = 0x00000102

    def __init__(self, process: subprocess.Popen[bytes] | subprocess.Popen[str]):
        if os.name != "nt":
            raise RuntimeError("Windows Job Objects are only available on Windows.")
        import ctypes
        from ctypes import wintypes

        ULONG_PTR = wintypes.WPARAM

        class JOBOBJECT_BASIC_LIMIT_INFORMATION(ctypes.Structure):
            _fields_ = [
                ("PerProcessUserTimeLimit", ctypes.c_longlong),
                ("PerJobUserTimeLimit", ctypes.c_longlong),
                ("LimitFlags", wintypes.DWORD),
                ("MinimumWorkingSetSize", ctypes.c_size_t),
                ("MaximumWorkingSetSize", ctypes.c_size_t),
                ("ActiveProcessLimit", wintypes.DWORD),
                ("Affinity", ULONG_PTR),
                ("PriorityClass", wintypes.DWORD),
                ("SchedulingClass", wintypes.DWORD),
            ]

        class IO_COUNTERS(ctypes.Structure):
            _fields_ = [
                ("ReadOperationCount", ctypes.c_ulonglong),
                ("WriteOperationCount", ctypes.c_ulonglong),
                ("OtherOperationCount", ctypes.c_ulonglong),
                ("ReadTransferCount", ctypes.c_ulonglong),
                ("WriteTransferCount", ctypes.c_ulonglong),
                ("OtherTransferCount", ctypes.c_ulonglong),
            ]

        class JOBOBJECT_EXTENDED_LIMIT_INFORMATION(ctypes.Structure):
            _fields_ = [
                ("BasicLimitInformation", JOBOBJECT_BASIC_LIMIT_INFORMATION),
                ("IoInfo", IO_COUNTERS),
                ("ProcessMemoryLimit", ctypes.c_size_t),
                ("JobMemoryLimit", ctypes.c_size_t),
                ("PeakProcessMemoryUsed", ctypes.c_size_t),
                ("PeakJobMemoryUsed", ctypes.c_size_t),
            ]

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
        kernel32.CreateJobObjectW.restype = wintypes.HANDLE
        kernel32.SetInformationJobObject.argtypes = [
            wintypes.HANDLE,
            ctypes.c_int,
            ctypes.c_void_p,
            wintypes.DWORD,
        ]
        kernel32.SetInformationJobObject.restype = wintypes.BOOL
        kernel32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
        kernel32.AssignProcessToJobObject.restype = wintypes.BOOL
        kernel32.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
        kernel32.TerminateJobObject.restype = wintypes.BOOL
        kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        kernel32.WaitForSingleObject.restype = wintypes.DWORD
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.CloseHandle.restype = wintypes.BOOL

        handle = kernel32.CreateJobObjectW(None, None)
        if not handle:
            raise ctypes.WinError(ctypes.get_last_error())
        self._ctypes = ctypes
        self._kernel32 = kernel32
        self._handle = handle
        try:
            info = JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
            info.BasicLimitInformation.LimitFlags = self.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
            if not kernel32.SetInformationJobObject(
                handle,
                self.JOB_OBJECT_EXTENDED_LIMIT_INFORMATION_CLASS,
                ctypes.byref(info),
                ctypes.sizeof(info),
            ):
                raise ctypes.WinError(ctypes.get_last_error())
            process_handle = wintypes.HANDLE(int(process._handle))  # type: ignore[attr-defined]
            if not kernel32.AssignProcessToJobObject(handle, process_handle):
                raise ctypes.WinError(ctypes.get_last_error())
        except BaseException:
            kernel32.CloseHandle(handle)
            self._handle = None
            raise

    def terminate_and_close(self, timeout_ms: int = 5000) -> str:
        if self._handle is None:
            return "job_already_closed"
        handle = self._handle
        self._handle = None
        try:
            terminated = bool(self._kernel32.TerminateJobObject(handle, 1))
            wait_result = int(self._kernel32.WaitForSingleObject(handle, max(0, int(timeout_ms))))
            if wait_result not in (self.WAIT_OBJECT_0, self.WAIT_TIMEOUT):
                raise self._ctypes.WinError(self._ctypes.get_last_error())
            return (
                f"windows_job:terminated={str(terminated).lower()}:"
                f"wait={'complete' if wait_result == self.WAIT_OBJECT_0 else 'timeout'}"
            )
        finally:
            self._kernel32.CloseHandle(handle)


def _terminate_tree(process: subprocess.Popen[str]) -> None:
    """Terminate the complete subprocess tree best-effort on Windows and POSIX."""

    if process.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run(
            ["taskkill", "/PID", str(process.pid), "/T", "/F"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
        return
    try:
        os.killpg(process.pid, signal.SIGTERM)
    except ProcessLookupError:
        return
    try:
        process.wait(timeout=2)
        return
    except subprocess.TimeoutExpired:
        pass
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass


def _test_files(start_dir: Path, pattern: str) -> list[Path]:
    if not start_dir.is_dir():
        raise ValueError(f"Test start directory does not exist: {start_dir}")
    files = sorted(
        (path.resolve() for path in start_dir.glob(pattern) if path.is_file()),
        key=lambda path: path.name.casefold(),
    )
    if not files:
        raise ValueError(f"No test modules matched {pattern!r} in {start_dir}")
    folded: set[str] = set()
    for path in files:
        key = path.name.casefold()
        if key in folded:
            raise ValueError(f"Case-colliding test module name: {path.name}")
        folded.add(key)
    return files


def _run_module(
    *,
    root: Path,
    start_dir: Path,
    test_file: Path,
    timeout_seconds: float,
) -> ModuleResult:
    command = [
        sys.executable,
        "-m",
        "unittest",
        "discover",
        "-s",
        str(start_dir),
        "-p",
        test_file.name,
        "-v",
    ]
    kwargs: dict[str, object] = {
        "cwd": str(root),
        "stderr": subprocess.STDOUT,
    }
    if os.name == "nt":
        kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        kwargs["start_new_session"] = True
    started = time.monotonic()
    timed_out = False
    with tempfile.TemporaryFile(mode="w+b") as output_file:
        kwargs["stdout"] = output_file
        process = subprocess.Popen(command, **kwargs)  # type: ignore[arg-type]
        windows_job = None
        if os.name == "nt":
            try:
                windows_job = _WindowsKillOnCloseJob(process)
            except BaseException:
                _terminate_tree(process)
                process.wait(timeout=5)
                raise
        try:
            process.wait(timeout=timeout_seconds)
        except subprocess.TimeoutExpired:
            timed_out = True
            _terminate_tree(process)
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
        finally:
            # A test-created descendant must never survive the module boundary or
            # keep the acceptance runner's output file / temporary directory open.
            # Windows uses a kill-on-close Job Object; POSIX uses a process group.
            if windows_job is not None:
                windows_job.terminate_and_close()
            elif os.name != "nt":
                try:
                    os.killpg(process.pid, signal.SIGTERM)
                    time.sleep(0.05)
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            output_file.flush()
            output_file.seek(0)
            output = output_file.read().decode("utf-8", errors="replace")
    duration = time.monotonic() - started
    matches = list(_RAN_RE.finditer(output))
    tests_run = int(matches[-1].group(1)) if matches else 0
    return ModuleResult(
        path=test_file.name,
        tests_run=tests_run,
        returncode=process.returncode if process.returncode is not None else 1,
        duration_seconds=duration,
        timed_out=timed_out,
        output=output,
    )


def run_isolated_suite(
    *,
    root: Path | str,
    start_dir: Path | str,
    pattern: str = "test_*.py",
    module_timeout_seconds: float = 300,
) -> int:
    root_path = Path(root).resolve()
    start_path = Path(start_dir).resolve()
    if module_timeout_seconds <= 0:
        raise ValueError("Module timeout must be positive.")
    files = _test_files(start_path, pattern)
    started = time.monotonic()
    total = 0
    failed_modules: list[str] = []
    timed_out_modules: list[str] = []

    for test_file in files:
        print(f"===== {test_file.name} =====", flush=True)
        result = _run_module(
            root=root_path,
            start_dir=start_path,
            test_file=test_file,
            timeout_seconds=module_timeout_seconds,
        )
        print(result.output, end="" if result.output.endswith("\n") else "\n", flush=True)
        print(
            f"MODULE RESULT: {result.path} tests={result.tests_run} "
            f"returncode={result.returncode} duration={result.duration_seconds:.3f}s "
            f"timed_out={str(result.timed_out).lower()}",
            flush=True,
        )
        total += result.tests_run
        if result.timed_out:
            timed_out_modules.append(result.path)
            print(
                f"MODULE TIMEOUT: {result.path} exceeded {module_timeout_seconds:.3f}s",
                flush=True,
            )
        if result.returncode != 0 or result.tests_run == 0:
            failed_modules.append(result.path)

    duration = time.monotonic() - started
    print("\n----------------------------------------------------------------------", flush=True)
    print(f"Ran {total} tests in {duration:.3f}s", flush=True)
    if failed_modules:
        details = [f"modules={len(failed_modules)}"]
        if timed_out_modules:
            details.append(f"timeouts={len(timed_out_modules)}")
        print(f"FAILED ({', '.join(details)})", flush=True)
        print("Failed modules: " + ", ".join(failed_modules), flush=True)
        return 1
    print("\nOK", flush=True)
    return 0
