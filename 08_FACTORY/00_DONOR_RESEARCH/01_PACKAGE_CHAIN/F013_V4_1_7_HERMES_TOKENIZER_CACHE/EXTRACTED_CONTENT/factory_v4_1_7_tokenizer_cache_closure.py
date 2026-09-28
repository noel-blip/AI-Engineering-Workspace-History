from __future__ import annotations

import ast
import ctypes
import datetime as dt
import difflib
import hashlib
import json
import os
import queue
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import uuid
import zipfile
from pathlib import Path
from typing import Any, Iterable

SCHEMA = "echo-factory-v4.1.7-hermes-offline-tokenizer-cache-closure"
MODEL = "qwen3.5:9b-q4_K_M"
ROOT = Path.home() / "Documents" / "PI_FACTORY_TEST"
WORKSPACE = Path.home() / "Documents" / "Evidence Collection on Agent" / "Agent"
WORKSPACE_SEARCH_ROOTS = [
    WORKSPACE,
    Path.home() / "Documents" / "Evidence Collection on Agent" / "WorkspaceV7",
]
WORKSPACE_SEARCH_PARENT = Path.home() / "Documents" / "Evidence Collection on Agent"
ECHO = Path(r"C:\Users\91939\Downloads\Echo-Music-main\Echo-Music-main")
V41_RETURN_NAME = "RETURN_TO_CHATGPT_FACTORY_V4_1.zip"
V412_RETURN_NAME = "RETURN_TO_CHATGPT_FACTORY_V4_1_2.zip"
V414_RETURN_NAME = "RETURN_TO_CHATGPT_FACTORY_V4_1_4.zip"
V415_RETURN_NAME = "RETURN_TO_CHATGPT_FACTORY_V4_1_5.zip"
V416_RETURN_NAME = "RETURN_TO_CHATGPT_FACTORY_V4_1_6.zip"
V417_RETURN_NAME = "RETURN_TO_CHATGPT_FACTORY_V4_1_7.zip"
CLINE_NPM_VERSION = "0.0.83"

# Exact tiktoken o200k_base asset referenced by the pinned tiktoken source.
# The official Hermes probe monkeypatches socket.connect before get_encoding();
# therefore a clean offline run must seed tiktoken's cache before that boundary.
TIKTOKEN_VERSION = "0.14.0"
TIKTOKEN_O200K_URL = "https://openaipublic.blob.core.windows.net/encodings/o200k_base.tiktoken"
TIKTOKEN_O200K_SHA256 = "446a9538cb6c348e3516120d7c08b09f57c36495e2acfffe59a5bf8b0cfb1a2d"
TIKTOKEN_O200K_CACHE_KEY = "fb374d419588a4632f3f557e76b4b70aebbca790"

# Closed acceptance-only dependency overlay. These packages are never installed
# into the owner Python or Workspace tree. Only missing imports proven by the
# preserved V4.1.2 failure/preflight may be installed under the run directory.
WORKSPACE_VISUAL_DEPENDENCIES = {
    "PIL": "Pillow==12.3.0",
    "numpy": "numpy==2.5.3",
    "cv2": "opencv-python-headless==5.0.0.93",
}

PINS = {
    "cline": (
        "https://github.com/cline/cline.git",
        "f3281953f801f4c904c6fd321aec23c30c58b5e5",
    ),
    "hermes": (
        "https://github.com/NousResearch/hermes-agent.git",
        "1e4952ddba1bc585416ad43438d60183380035cd",
    ),
}

CLINE_REQUIRED_PATHS = [
    "sdk/examples/plugins/agents-squad/index.ts",
    "sdk/packages/shared/src/agent.ts",
    "sdk/packages/core/src/extensions/tools/team/spawn-agent-tool.ts",
    "sdk/packages/core/src/extensions/tools/team/delegated-agent.ts",
]

# Dedicated Hermes probe checkout. This is intentionally broader than the V4 sparse
# source-audit checkout but still excludes huge website/skills/assets trees.
HERMES_SPARSE_PATTERNS = [
    "/*.py",
    "/agent/**",
    "/hermes_cli/**",
    "/tools/**",
    "/plugins/**",
    "/providers/**",
    "/gateway/**",
    "/cron/**",
    "/native/**",
    "/hermes/**",
    "/acp_adapter/**",
    "/tui_gateway/**",
    "/locales/**",
    "/evals/delegation_group_schema/**",
    "/pyproject.toml",
]

HERMES_REQUIRED_PATHS = [
    "model_tools.py",
    "toolsets.py",
    "utils.py",
    "tools/registry.py",
    "tools/delegate_tool.py",
    "tools/delegate_tool_toolsets.py",
    "agent/delegation_context.py",
    "hermes_cli/config.py",
    "evals/delegation_group_schema/probe.py",
]

# Only these import errors are eligible for isolated dependency repair. We never pip
# install an arbitrary name parsed from an exception.
HERMES_DEPENDENCY_ALLOWLIST = {
    "tiktoken": "tiktoken==0.14.0",
    "yaml": "pyyaml==6.0.3",
    "psutil": "psutil==7.2.2",
    "dotenv": "python-dotenv==1.2.2",
    "requests": "requests==2.33.0",
    "httpx": "httpx[socks]==0.28.1",
    "rich": "rich==14.3.3",
    "tenacity": "tenacity==9.1.4",
    "jinja2": "jinja2==3.1.6",
    "pydantic": "pydantic==2.13.4",
    "packaging": "packaging==26.0",
    "croniter": "croniter==6.0.0",
    "snowballstemmer": "snowballstemmer==3.1.1",
    "ruamel": "ruamel.yaml==0.18.17",
    "fire": "fire==0.7.1",
    "openai": "openai==2.24.0",
    "pathspec": "pathspec==1.1.1",
    "websockets": "websockets==15.0.1",
}


def now() -> str:
    return dt.datetime.now().strftime("%H:%M:%S")


def log(msg: str) -> None:
    print(f"[{now()}] {msg}", flush=True)


def write_json(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, sort_keys=True), encoding="utf-8")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class MemoryStatusEx(ctypes.Structure):
    _fields_ = [
        ("dwLength", ctypes.c_ulong),
        ("dwMemoryLoad", ctypes.c_ulong),
        ("ullTotalPhys", ctypes.c_ulonglong),
        ("ullAvailPhys", ctypes.c_ulonglong),
        ("ullTotalPageFile", ctypes.c_ulonglong),
        ("ullAvailPageFile", ctypes.c_ulonglong),
        ("ullTotalVirtual", ctypes.c_ulonglong),
        ("ullAvailVirtual", ctypes.c_ulonglong),
        ("sullAvailExtendedVirtual", ctypes.c_ulonglong),
    ]


def memory_snapshot() -> dict[str, Any]:
    if os.name != "nt":
        return {}
    stat = MemoryStatusEx()
    stat.dwLength = ctypes.sizeof(MemoryStatusEx)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat)):
        return {}
    gib = 1024**3
    return {
        "load_percent": int(stat.dwMemoryLoad),
        "total_gib": round(stat.ullTotalPhys / gib, 2),
        "available_gib": round(stat.ullAvailPhys / gib, 2),
        "used_gib": round((stat.ullTotalPhys - stat.ullAvailPhys) / gib, 2),
    }


class _WindowsKillOnCloseJob:
    """Contain a subprocess and every descendant in a Windows Job Object.

    This is intentionally copied from the Workspace's proven isolated test runner
    pattern: a timeout must not leave child Node/Python/model helper processes alive.
    """

    JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x00002000
    JOB_OBJECT_EXTENDED_LIMIT_INFORMATION_CLASS = 9

    def __init__(self, process: subprocess.Popen[Any]):
        if os.name != "nt":
            raise RuntimeError("Windows Job Objects are only available on Windows")
        import ctypes as _ctypes
        from ctypes import wintypes

        ULONG_PTR = wintypes.WPARAM

        class JOBOBJECT_BASIC_LIMIT_INFORMATION(_ctypes.Structure):
            _fields_ = [
                ("PerProcessUserTimeLimit", _ctypes.c_longlong),
                ("PerJobUserTimeLimit", _ctypes.c_longlong),
                ("LimitFlags", wintypes.DWORD),
                ("MinimumWorkingSetSize", _ctypes.c_size_t),
                ("MaximumWorkingSetSize", _ctypes.c_size_t),
                ("ActiveProcessLimit", wintypes.DWORD),
                ("Affinity", ULONG_PTR),
                ("PriorityClass", wintypes.DWORD),
                ("SchedulingClass", wintypes.DWORD),
            ]

        class IO_COUNTERS(_ctypes.Structure):
            _fields_ = [
                ("ReadOperationCount", _ctypes.c_ulonglong),
                ("WriteOperationCount", _ctypes.c_ulonglong),
                ("OtherOperationCount", _ctypes.c_ulonglong),
                ("ReadTransferCount", _ctypes.c_ulonglong),
                ("WriteTransferCount", _ctypes.c_ulonglong),
                ("OtherTransferCount", _ctypes.c_ulonglong),
            ]

        class JOBOBJECT_EXTENDED_LIMIT_INFORMATION(_ctypes.Structure):
            _fields_ = [
                ("BasicLimitInformation", JOBOBJECT_BASIC_LIMIT_INFORMATION),
                ("IoInfo", IO_COUNTERS),
                ("ProcessMemoryLimit", _ctypes.c_size_t),
                ("JobMemoryLimit", _ctypes.c_size_t),
                ("PeakProcessMemoryUsed", _ctypes.c_size_t),
                ("PeakJobMemoryUsed", _ctypes.c_size_t),
            ]

        kernel32 = _ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateJobObjectW.argtypes = [_ctypes.c_void_p, wintypes.LPCWSTR]
        kernel32.CreateJobObjectW.restype = wintypes.HANDLE
        kernel32.SetInformationJobObject.argtypes = [
            wintypes.HANDLE,
            _ctypes.c_int,
            _ctypes.c_void_p,
            wintypes.DWORD,
        ]
        kernel32.SetInformationJobObject.restype = wintypes.BOOL
        kernel32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
        kernel32.AssignProcessToJobObject.restype = wintypes.BOOL
        kernel32.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
        kernel32.TerminateJobObject.restype = wintypes.BOOL
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.CloseHandle.restype = wintypes.BOOL

        handle = kernel32.CreateJobObjectW(None, None)
        if not handle:
            raise _ctypes.WinError(_ctypes.get_last_error())
        self._ctypes = _ctypes
        self._kernel32 = kernel32
        self._handle = handle
        try:
            info = JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
            info.BasicLimitInformation.LimitFlags = self.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
            if not kernel32.SetInformationJobObject(
                handle,
                self.JOB_OBJECT_EXTENDED_LIMIT_INFORMATION_CLASS,
                _ctypes.byref(info),
                _ctypes.sizeof(info),
            ):
                raise _ctypes.WinError(_ctypes.get_last_error())
            process_handle = wintypes.HANDLE(int(process._handle))  # type: ignore[attr-defined]
            if not kernel32.AssignProcessToJobObject(handle, process_handle):
                raise _ctypes.WinError(_ctypes.get_last_error())
        except BaseException:
            kernel32.CloseHandle(handle)
            self._handle = None
            raise

    def terminate_and_close(self) -> str:
        if self._handle is None:
            return "job_already_closed"
        handle = self._handle
        self._handle = None
        try:
            terminated = bool(self._kernel32.TerminateJobObject(handle, 1))
            return f"windows_job:terminated={str(terminated).lower()}"
        finally:
            self._kernel32.CloseHandle(handle)

    def close(self) -> str:
        if self._handle is None:
            return "job_already_closed"
        handle = self._handle
        self._handle = None
        self._kernel32.CloseHandle(handle)
        return "windows_job:closed"


def _terminate_tree(process: subprocess.Popen[Any]) -> str:
    if process.poll() is not None:
        return "already_exited"
    if os.name == "nt":
        r = subprocess.run(
            ["taskkill", "/PID", str(process.pid), "/T", "/F"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=10)
        return f"taskkill:{r.returncode}"
    try:
        os.killpg(process.pid, signal.SIGTERM)
        process.wait(timeout=5)
        return "sigterm_process_group"
    except (ProcessLookupError, subprocess.TimeoutExpired):
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        return "sigkill_process_group"


def run_capture(
    cmd: list[str],
    *,
    cwd: Path | None = None,
    timeout: int = 300,
    env: dict[str, str] | None = None,
) -> dict[str, Any]:
    started = time.time()
    creationflags = subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0
    kwargs: dict[str, Any] = {}
    if os.name != "nt":
        kwargs["start_new_session"] = True
    p = subprocess.Popen(
        cmd,
        cwd=str(cwd) if cwd else None,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        shell=False,
        creationflags=creationflags,
        **kwargs,
    )
    job = None
    if os.name == "nt":
        try:
            job = _WindowsKillOnCloseJob(p)
        except Exception:
            _terminate_tree(p)
            raise
    timed_out = False
    termination = "normal_exit"
    try:
        out, err = p.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        timed_out = True
        termination = job.terminate_and_close() if job else _terminate_tree(p)
        try:
            out, err = p.communicate(timeout=10)
        except subprocess.TimeoutExpired:
            p.kill()
            out, err = p.communicate()
    finally:
        if job and job._handle is not None:
            # Mirror the Workspace test runner: kill any descendant that outlived
            # the nominal parent even on an otherwise successful command.
            job.terminate_and_close()
    return {
        "exit_code": p.returncode if p.returncode is not None else 124,
        "stdout": out,
        "stderr": err,
        "timed_out": timed_out,
        "termination_reason": termination,
        "duration_seconds": round(time.time() - started, 2),
    }


def run_streamed(
    cmd: list[str],
    *,
    cwd: Path,
    out_path: Path,
    err_path: Path,
    timeout: int,
    label: str,
    env: dict[str, str] | None = None,
    interesting_prefixes: tuple[str, ...] = (),
) -> dict[str, Any]:
    started = time.time()
    q: queue.Queue[tuple[str, str] | None] = queue.Queue()
    out: list[str] = []
    err: list[str] = []
    creationflags = subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0
    kwargs: dict[str, Any] = {}
    if os.name != "nt":
        kwargs["start_new_session"] = True
    p = subprocess.Popen(
        cmd,
        cwd=str(cwd),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        shell=False,
        bufsize=1,
        creationflags=creationflags,
        **kwargs,
    )
    job = None
    if os.name == "nt":
        try:
            job = _WindowsKillOnCloseJob(p)
        except Exception:
            _terminate_tree(p)
            raise

    def reader(stream: Any, tag: str) -> None:
        try:
            for line in iter(stream.readline, ""):
                q.put((tag, line))
        finally:
            q.put(None)

    for stream, tag in [(p.stdout, "out"), (p.stderr, "err")]:
        threading.Thread(target=reader, args=(stream, tag), daemon=True).start()

    done = 0
    last_hb = -30.0
    timed_out = False
    termination = "normal_exit"
    while True:
        elapsed = time.time() - started
        if elapsed > timeout:
            timed_out = True
            termination = job.terminate_and_close() if job else _terminate_tree(p)
            log(f"{label}: timeout after {int(elapsed)}s; process tree terminated")
            break
        try:
            item = q.get(timeout=0.5)
        except queue.Empty:
            item = "EMPTY"
        if item is None:
            done += 1
        elif item != "EMPTY":
            tag, line = item
            (out if tag == "out" else err).append(line)
            s = line.strip()
            if interesting_prefixes and s.startswith(interesting_prefixes):
                log(f"{label}: {s[:260]}")
        if elapsed - last_hb >= 30:
            mem = memory_snapshot()
            if mem:
                log(
                    f"{label}: working {int(elapsed)}s | RAM "
                    f"{mem['used_gib']}/{mem['total_gib']} GiB | free {mem['available_gib']} GiB"
                )
            else:
                log(f"{label}: working {int(elapsed)}s")
            last_hb = elapsed
        if p.poll() is not None and done >= 2:
            break

    if p.poll() is None:
        try:
            p.wait(timeout=10)
        except subprocess.TimeoutExpired:
            termination = job.terminate_and_close() if job else _terminate_tree(p)
    if job and job._handle is not None:
        # Kill-on-close prevents a successful parent from leaking descendants.
        termination = job.terminate_and_close()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("".join(out), encoding="utf-8")
    err_path.write_text("".join(err), encoding="utf-8")
    return {
        "exit_code": p.returncode if p.returncode is not None else 124,
        "timed_out": timed_out,
        "termination_reason": termination,
        "duration_seconds": round(time.time() - started, 2),
        "stdout": "".join(out),
        "stderr": "".join(err),
    }


def git_exe() -> str:
    x = shutil.which("git.exe") or shutil.which("git")
    if not x:
        raise RuntimeError("Git not found")
    return x


def git(cwd: Path, *args: str, timeout: int = 180) -> dict[str, Any]:
    return run_capture([git_exe(), *args], cwd=cwd, timeout=timeout)


def verify_repo(path: Path, sha: str) -> bool:
    if not path.is_dir() or not (path / ".git").exists():
        return False
    r = git(path, "rev-parse", "HEAD", timeout=30)
    return r["exit_code"] == 0 and r["stdout"].strip() == sha


def paths_present(root: Path, relpaths: Iterable[str]) -> bool:
    return all((root / p).is_file() for p in relpaths)


def sparse_checkout(
    name: str,
    repo: str,
    sha: str,
    patterns: list[str],
    root: Path,
) -> Path:
    dest = root / name
    if dest.exists():
        raise RuntimeError(f"checkout destination collision: {dest}")
    dest.mkdir(parents=True)
    for args in [
        ["init"],
        ["remote", "add", "origin", repo],
        ["config", "core.sparseCheckout", "true"],
        ["config", "core.sparseCheckoutCone", "false"],
    ]:
        r = git(dest, *args)
        if r["exit_code"] != 0:
            raise RuntimeError(f"git {' '.join(args)} failed: {r['stderr'][-800:]}")
    info = dest / ".git" / "info"
    info.mkdir(parents=True, exist_ok=True)
    (info / "sparse-checkout").write_text("\n".join(patterns) + "\n", encoding="utf-8")
    r = git(dest, "fetch", "--depth", "1", "--filter=blob:none", "origin", sha, timeout=1200)
    if r["exit_code"] != 0:
        raise RuntimeError(f"git fetch failed: {r['stderr'][-1200:]}")
    r = git(dest, "checkout", "--detach", "FETCH_HEAD", timeout=600)
    if r["exit_code"] != 0:
        raise RuntimeError(f"git checkout failed: {r['stderr'][-1200:]}")
    if not verify_repo(dest, sha):
        raise RuntimeError("exact donor SHA verification failed")
    return dest


def ollama_running_models() -> list[str]:
    try:
        with urllib.request.urlopen("http://127.0.0.1:11434/api/ps", timeout=5) as r:
            data = json.loads(r.read().decode("utf-8"))
        return [str(m.get("name") or m.get("model") or "") for m in data.get("models", [])]
    except Exception:
        return []


def ollama_installed_models() -> list[str]:
    try:
        with urllib.request.urlopen("http://127.0.0.1:11434/api/tags", timeout=5) as r:
            data = json.loads(r.read().decode("utf-8"))
        return [str(m.get("name") or "") for m in data.get("models", [])]
    except Exception:
        return []


def _same_model(name: str) -> bool:
    return name == MODEL or name.startswith(MODEL + ":") or MODEL.startswith(name + ":")


def stop_and_wait_for_ollama_release(
    label: str,
    *,
    min_free_gib: float = 3.0,
    timeout: int = 240,
) -> dict[str, Any]:
    before = memory_snapshot()
    running_before = ollama_running_models()
    ollama = shutil.which("ollama.exe") or shutil.which("ollama")
    stop: dict[str, Any] = {"attempted": False}
    if ollama:
        r = run_capture([ollama, "stop", MODEL], timeout=30)
        stop = {
            "attempted": True,
            "exit_code": r["exit_code"],
            "stderr_tail": r["stderr"][-500:],
        }
    started = time.time()
    samples: list[dict[str, Any]] = []
    while True:
        snap = memory_snapshot()
        running = ollama_running_models()
        samples.append(
            {
                "t": round(time.time() - started, 1),
                "memory": snap,
                "running_models": running,
            }
        )
        absent = not any(_same_model(n) for n in running)
        free_ok = not snap or float(snap.get("available_gib", 999)) >= min_free_gib
        if absent and free_ok:
            break
        if time.time() - started >= timeout:
            break
        if len(samples) == 1 or int(samples[-1]["t"]) % 15 < 2:
            if snap:
                log(
                    f"{label}: waiting for model/RAM release | "
                    f"free {snap['available_gib']} GiB | running={running}"
                )
        time.sleep(2)
    after = memory_snapshot()
    running_after = ollama_running_models()
    absent = not any(_same_model(n) for n in running_after)
    free_ok = not after or float(after.get("available_gib", 999)) >= min_free_gib
    delta = None
    if before and after:
        delta = round(float(after["available_gib"]) - float(before["available_gib"]), 2)
    return {
        "classification": "RAM_LIFECYCLE_PASS" if absent and free_ok else "RAM_LIFECYCLE_INCOMPLETE",
        "stop": stop,
        "before": before,
        "after": after,
        "running_before": running_before,
        "running_after": running_after,
        "model_absent": absent,
        "free_memory_threshold_gib": min_free_gib,
        "free_memory_threshold_met": free_ok,
        "available_gib_delta": delta,
        "wait_seconds": round(time.time() - started, 2),
        "samples": samples,
    }


def protected_snapshot() -> dict[str, Any]:
    out: dict[str, Any] = {}
    if ECHO.exists() and (ECHO / ".git").exists():
        status = git(ECHO, "status", "--porcelain=v1", "--untracked-files=all")
        diff = git(ECHO, "diff", "--binary")
        cached = git(ECHO, "diff", "--cached", "--binary")
        head = git(ECHO, "rev-parse", "HEAD")
        out["echo_music"] = {
            "present": True,
            "head": head["stdout"].strip(),
            "status_sha256": sha256_bytes(status["stdout"].encode()),
            "diff_sha256": sha256_bytes(diff["stdout"].encode()),
            "cached_sha256": sha256_bytes(cached["stdout"].encode()),
        }
    else:
        out["echo_music"] = {"present": False}

    if WORKSPACE.exists():
        h = hashlib.sha256()
        count = 0
        total = 0
        for p in sorted((x for x in WORKSPACE.rglob("*") if x.is_file()), key=lambda x: str(x).lower()):
            try:
                rel = p.relative_to(WORKSPACE).as_posix().encode("utf-8", "surrogatepass")
                size = p.stat().st_size
                h.update(rel + b"\0" + str(size).encode() + b"\0")
                with p.open("rb") as f:
                    for chunk in iter(lambda: f.read(1024 * 1024), b""):
                        h.update(chunk)
                count += 1
                total += size
            except (OSError, PermissionError):
                h.update(("UNREADABLE:" + str(p)).encode("utf-8", "replace"))
        out["workspace"] = {
            "present": True,
            "file_count": count,
            "bytes": total,
            "fingerprint": h.hexdigest(),
        }
    else:
        out["workspace"] = {"present": False}
    return out


def verify_sidecar(zip_path: Path, sidecar: Path) -> dict[str, Any]:
    if not sidecar.is_file():
        return {"verified": False, "reason": "sidecar missing"}
    text = sidecar.read_text(encoding="ascii", errors="replace").strip()
    m = re.match(r"^([0-9a-fA-F]{64})\s+(.+)$", text)
    if not m:
        return {"verified": False, "reason": "sidecar syntax invalid"}
    expected = m.group(1).lower()
    actual = sha256_file(zip_path)
    return {
        "verified": expected == actual,
        "expected": expected,
        "actual": actual,
        "name_in_sidecar": m.group(2),
    }


def verify_zip_member_manifest(zip_path: Path) -> dict[str, Any]:
    with zipfile.ZipFile(zip_path) as z:
        if "EVIDENCE_MANIFEST.json" not in z.namelist():
            return {"verified": False, "reason": "EVIDENCE_MANIFEST.json missing"}
        manifest = json.loads(z.read("EVIDENCE_MANIFEST.json").decode("utf-8"))
        mismatches = []
        missing = []
        for name, expected in manifest.items():
            if name not in z.namelist():
                missing.append(name)
                continue
            actual = hashlib.sha256(z.read(name)).hexdigest()
            if actual != expected:
                mismatches.append({"path": name, "expected": expected, "actual": actual})
        return {
            "verified": not missing and not mismatches,
            "entries": len(manifest),
            "missing": missing,
            "mismatches": mismatches,
        }


def locate_v41_return() -> tuple[Path, Path]:
    z = ROOT / V41_RETURN_NAME
    s = ROOT / (V41_RETURN_NAME + ".sha256")
    if not z.is_file():
        raise FileNotFoundError(f"Missing preserved V4.1 return: {z}")
    if not s.is_file():
        raise FileNotFoundError(f"Missing V4.1 sidecar: {s}")
    return z, s


def load_v41_baseline(zip_path: Path) -> tuple[dict[str, Any], str, dict[str, Any]]:
    with zipfile.ZipFile(zip_path) as z:
        result = json.loads(z.read("RESULT.json").decode("utf-8"))
        canary_stdout = z.read("EVIDENCE/cline-canary.stdout.txt").decode("utf-8", errors="replace")
        donor_sources = json.loads(z.read("DONOR_SOURCES.json").decode("utf-8"))
    return result, canary_stdout, donor_sources


def certify_preserved_v41(zip_path: Path, sidecar: Path) -> dict[str, Any]:
    side = verify_sidecar(zip_path, sidecar)
    manifest = verify_zip_member_manifest(zip_path)
    if not side["verified"] or not manifest["verified"]:
        return {
            "classification": "PRESERVED_EVIDENCE_FAIL",
            "sidecar": side,
            "manifest": manifest,
        }
    result, stdout, _ = load_v41_baseline(zip_path)
    stages = result.get("stages", {})
    prior_required = {
        "pi_preserved_evidence": "RUNTIME_PASS_PRESERVED_EVIDENCE",
        "claude_corrected_audit": "SOURCE_MECHANISM_PASS",
        "clawd_corrected_audit": "SOURCE_MECHANISM_PASS",
        "ram_pre_cline": "RAM_LIFECYCLE_PASS",
        "ram_post_cline": "RAM_LIFECYCLE_PASS",
    }
    baseline_checks = {
        name: stages.get(name, {}).get("classification") == expected
        for name, expected in prior_required.items()
    }
    protected_ok = result.get("protected_unchanged") is True
    canary = stages.get("cline_canary", {})
    secret = str(canary.get("secret") or "")
    real_tool = bool(
        canary.get("runtime_executed") is True
        and canary.get("exit_code") == 0
        and secret
        and f"TOOL_EXEC:probe.txt:{secret}" in stdout
    )
    wrong_field_signature = "RESULT:undefined" in stdout
    passed = all(baseline_checks.values()) and protected_ok and real_tool and wrong_field_signature
    return {
        "classification": "V41_BASELINE_AND_CLINE_CANARY_CERTIFIED" if passed else "PRESERVED_EVIDENCE_FAIL",
        "sidecar": side,
        "manifest": manifest,
        "prior_stage_checks": baseline_checks,
        "prior_protected_unchanged": protected_ok,
        "cline_canary": {
            "runtime_rerun": False,
            "secret": secret,
            "real_tool_execution": real_tool,
            "old_evaluator_result_was_undefined": wrong_field_signature,
            "old_classification": canary.get("classification"),
            "corrected_classification": "RUNTIME_PASS_PRESERVED_EVIDENCE" if real_tool else "PRESERVED_EVIDENCE_FAIL",
        },
    }


def source_path_from_v41(zip_path: Path, donor: str) -> Path | None:
    _, _, sources = load_v41_baseline(zip_path)
    raw = sources.get(donor, {}).get("path")
    return Path(raw) if raw else None


def ensure_cline_checkout(v41_zip: Path, donor_root: Path) -> tuple[Path, str]:
    _, sha = PINS["cline"]
    old = source_path_from_v41(v41_zip, "cline")
    if old and verify_repo(old, sha) and paths_present(old, CLINE_REQUIRED_PATHS):
        return old, "PRESERVED_V4_1_COMPLETE_CHECKOUT"
    patterns = [
        "/sdk/examples/plugins/agents-squad/",
        "/sdk/packages/shared/src/agent.ts",
        "/sdk/packages/core/src/extensions/tools/team/spawn-agent-tool.ts",
        "/sdk/packages/core/src/extensions/tools/team/delegated-agent.ts",
        "/sdk/packages/sdk/package.json",
    ]
    p = sparse_checkout("cline", PINS["cline"][0], sha, patterns, donor_root)
    if not paths_present(p, CLINE_REQUIRED_PATHS):
        raise RuntimeError("fresh Cline checkout is incomplete for required capability paths")
    return p, "V4_1_1_FRESH_CAPABILITY_CHECKOUT"



def cline_result_shape_audit(cline: Path) -> dict[str, Any]:
    p = cline / "sdk/packages/shared/src/agent.ts"
    spawn_p = cline / "sdk/packages/core/src/extensions/tools/team/spawn-agent-tool.ts"
    delegated_p = cline / "sdk/packages/core/src/extensions/tools/team/delegated-agent.ts"

    text = p.read_text(encoding="utf-8", errors="replace")
    start = text.find("export interface AgentRunResult")
    block = text[start : start + 1800] if start >= 0 else ""
    has_output_text = "outputText: string" in block
    has_text_field = re.search(r"\n\s*text\s*:\s*string", block) is not None

    spawn_text = spawn_p.read_text(encoding="utf-8", errors="replace") if spawn_p.is_file() else ""
    delegated_text = delegated_p.read_text(encoding="utf-8", errors="replace") if delegated_p.is_file() else ""
    spawn_contract = all(token in spawn_text for token in (
        "export function createSpawnAgentTool",
        "createDelegatedAgent",
        "subAgentTools",
        "await subAgent.run(input.task)",
    ))
    delegated_contract = all(token in delegated_text for token in (
        "export function createDelegatedAgentConfigProvider",
        "export function createDelegatedAgent",
        "providerId",
        "modelId",
        "baseUrl",
    ))
    passed = start >= 0 and has_output_text and not has_text_field and spawn_contract and delegated_contract
    return {
        "classification": "SOURCE_CONTRACT_PASS" if passed else "SOURCE_CONTRACT_FAIL",
        "agent_run_result_found": start >= 0,
        "outputText_field": has_output_text,
        "text_field_in_agent_run_result": has_text_field,
        "spawn_agent_source_contract": spawn_contract,
        "delegated_agent_provider_contract": delegated_contract,
        "source_sha256": sha256_file(p),
        "spawn_agent_sha256": sha256_file(spawn_p) if spawn_p.is_file() else None,
        "delegated_agent_sha256": sha256_file(delegated_p) if delegated_p.is_file() else None,
        "defect_explanation": "V4.1 used result.text for standalone Agent.run(); exact Cline source defines AgentRunResult.outputText. V4.1.5 also seals the built-in createSpawnAgentTool/delegated-agent contracts before runtime.",
    }


def resolve_npm_cli() -> tuple[str, str]:
    node = shutil.which("node.exe") or shutil.which("node")
    if not node:
        raise RuntimeError("Node.js not found")
    npm = shutil.which("npm.cmd") or shutil.which("npm")
    candidates: list[Path] = []
    if npm:
        b = Path(npm).parent
        candidates += [
            b / "node_modules" / "npm" / "bin" / "npm-cli.js",
            b.parent / "node_modules" / "npm" / "bin" / "npm-cli.js",
        ]
        try:
            txt = Path(npm).read_text(encoding="utf-8", errors="replace")
            for m in re.finditer(r'([^"\r\n]+npm-cli\.js)', txt, re.I):
                raw = m.group(1).replace("%~dp0", str(b) + os.sep).replace("%dp0%", str(b) + os.sep)
                candidates.append(Path(os.path.expandvars(raw.strip(' "'))))
        except OSError:
            pass
    candidates += [
        Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "nodejs" / "node_modules" / "npm" / "bin" / "npm-cli.js",
        Path(os.environ.get("APPDATA", "")) / "npm" / "node_modules" / "npm" / "bin" / "npm-cli.js",
    ]
    for c in candidates:
        try:
            c = c.resolve()
        except OSError:
            continue
        if c.is_file() and run_capture([node, str(c), "--version"], timeout=30)["exit_code"] == 0:
            return node, str(c)
    raise RuntimeError("Could not resolve npm-cli.js without shell shim execution")


def patch_cline_plugin(src: Path, dst: Path, evidence_path: Path) -> dict[str, Any]:
    if dst.exists():
        raise RuntimeError("plugin destination collision")
    shutil.copytree(src, dst)
    original = src / "index.ts"
    patched_file = dst / "index.ts"
    before = original.read_text(encoding="utf-8")
    original_hash = sha256_file(original)
    needle = """\t\t\t\t\t\t\t\tproviderId,\n\t\t\t\t\t\t\t\tmodelId,\n\t\t\t\t\t\t\t\tcwd,"""
    replacement = """\t\t\t\t\t\t\t\tproviderId,\n\t\t\t\t\t\t\t\tmodelId,\n\t\t\t\t\t\t\t\tapiKey: process.env.CLINE_SUBAGENT_API_KEY,\n\t\t\t\t\t\t\t\tbaseUrl: process.env.CLINE_SUBAGENT_BASE_URL,\n\t\t\t\t\t\t\t\tcwd,"""
    count = before.count(needle)
    if count != 1:
        raise RuntimeError(f"exact Cline adapter patch anchor count was {count}, expected 1")
    after = before.replace(needle, replacement, 1)
    patched_file.write_text(after, encoding="utf-8")
    diff = "".join(
        difflib.unified_diff(
            before.splitlines(True),
            after.splitlines(True),
            fromfile="donor/index.ts",
            tofile="adapter/index.ts",
        )
    )
    evidence_path.write_text(diff, encoding="utf-8")
    added_non_header = [
        line[1:].strip()
        for line in diff.splitlines()
        if line.startswith("+") and not line.startswith("+++")
    ]
    allowed_added = {
        "apiKey: process.env.CLINE_SUBAGENT_API_KEY,",
        "baseUrl: process.env.CLINE_SUBAGENT_BASE_URL,",
    }
    exact_patch = set(added_non_header) == allowed_added and len(added_non_header) == 2
    donor_unchanged = sha256_file(original) == original_hash
    return {
        "source_sha256": original_hash,
        "patched_sha256": sha256_file(patched_file),
        "donor_unchanged": donor_unchanged,
        "exact_two_line_adapter": exact_patch,
        "added_lines": added_non_header,
        "diff_path": str(evidence_path),
    }


def prepare_cline_runtime(run_root: Path) -> tuple[Path, str, str]:
    node, npm_cli = resolve_npm_cli()
    root = run_root / "LIVE" / "cline"
    root.mkdir(parents=True, exist_ok=True)
    (root / "package.json").write_text(json.dumps({"type": "module", "private": True}, indent=2), encoding="utf-8")
    log(f"Cline: isolated npm install @cline/sdk@{CLINE_NPM_VERSION}")
    install = run_capture(
        [
            node,
            npm_cli,
            "install",
            f"@cline/sdk@{CLINE_NPM_VERSION}",
            "yaml@2.8.1",
            "zod@4.1.5",
            "--ignore-scripts",
            "--no-audit",
            "--no-fund",
            "--save-exact",
        ],
        cwd=root,
        timeout=1200,
    )
    (run_root / "EVIDENCE" / "cline-npm-install.stdout.txt").write_text(install["stdout"], encoding="utf-8")
    (run_root / "EVIDENCE" / "cline-npm-install.stderr.txt").write_text(install["stderr"], encoding="utf-8")
    if install["exit_code"] != 0:
        raise RuntimeError(f"Cline npm install failed: {install['stderr'][-1200:]}")
    pkg = json.loads((root / "node_modules/@cline/sdk/package.json").read_text(encoding="utf-8"))
    if pkg.get("version") != CLINE_NPM_VERSION:
        raise RuntimeError(f"unexpected @cline/sdk version {pkg.get('version')}")
    return root, node, npm_cli



def cline_subagent_probe(run_root: Path, cline_root: Path) -> dict[str, Any]:
    mem = memory_snapshot()
    if mem and float(mem.get("available_gib", 999)) < 3.0:
        return {
            "classification": "RESOURCE_GUARD_SKIP",
            "memory": mem,
            "reason": "less than 3.0 GiB available before loading qwen for Cline built-in spawn",
        }

    runtime_root, node, _ = prepare_cline_runtime(run_root)
    secret = "CLINE-SPAWN415-" + uuid.uuid4().hex[:14]
    (runtime_root / "spawn_probe.txt").write_text(secret + "\n", encoding="utf-8")

    js = r'''import fs from "node:fs";
import {
  createTool,
  createDelegatedAgentConfigProvider,
  createSpawnAgentTool
} from "@cline/core";

const readProbe = createTool({
  name: "read_probe",
  description: "Read the exact contents of spawn_probe.txt. You must use this tool before answering.",
  inputSchema: {
    type: "object",
    properties: { path: { type: "string" } },
    required: ["path"]
  },
  execute: async (input) => {
    const p = input.path || "spawn_probe.txt";
    const text = fs.readFileSync(p, "utf8").trim();
    console.log("TOOL_EXEC:" + p + ":" + text);
    return { text };
  }
});

const configProvider = createDelegatedAgentConfigProvider({
  providerId: "openai-compatible",
  modelId: "qwen3.5:9b-q4_K_M",
  apiKey: "ollama-local",
  baseUrl: "http://127.0.0.1:11434/v1",
  cwd: process.cwd(),
  maxIterations: 4
});

const spawn = createSpawnAgentTool({
  configProvider,
  defaultMaxIterations: 4,
  subAgentTools: [readProbe],
  onSubAgentEvent: (event) => {
    if (event?.type === "content_start" && event?.contentType === "tool") {
      console.log("SUBEVENT:tool_start:" + (event.toolName || ""));
    } else if (event?.type === "iteration_start") {
      console.log("SUBEVENT:iteration:" + event.iteration);
    } else if (event?.type === "done") {
      console.log("SUBEVENT:done:" + event.reason);
    } else if (event?.type === "error") {
      console.log("SUBEVENT:error:" + String(event.error || ""));
    }
  },
  onSubAgentStart: (ctx) => console.log("SUBAGENT_STARTED:" + ctx.subAgentId),
  onSubAgentEnd: (ctx) => console.log(
    "SUBAGENT_ENDED:" + (ctx.result?.finishReason || (ctx.error ? "error" : "unknown"))
  )
});

const controller = new AbortController();
const context = {
  sessionId: "factory-v415",
  agentId: "factory-parent-v415",
  conversationId: "factory-conversation-v415",
  runId: "factory-run-v415",
  iteration: 1,
  toolCallId: "spawn-call-v415",
  signal: controller.signal
};

try {
  const result = await spawn.execute(
    {
      systemPrompt: "You are a bounded read-only verification sub-agent. Use read_probe exactly once. Never guess file contents and do not use any unavailable tool.",
      task: "Call read_probe with path spawn_probe.txt. Then reply exactly CLINE_SPAWN_OK:<contents>."
    },
    context
  );
  console.log("SPAWN_RESULT:" + JSON.stringify(result));
  if (!String(result?.text || "").includes("CLINE_SPAWN_OK:")) process.exit(6);
} catch (e) {
  console.error("CLINE_SPAWN_ERROR:" + (e?.stack || e));
  process.exit(5);
}
'''
    script = runtime_root / "cline_builtin_spawn_probe.mjs"
    script.write_text(js, encoding="utf-8")
    log("Cline: running built-in createSpawnAgentTool with focused custom child tool")
    r = run_streamed(
        [node, str(script)],
        cwd=runtime_root,
        out_path=run_root / "EVIDENCE" / "cline-builtin-spawn.stdout.txt",
        err_path=run_root / "EVIDENCE" / "cline-builtin-spawn.stderr.txt",
        timeout=480,
        label="CLINE-SPAWN",
        interesting_prefixes=("TOOL_EXEC:", "SUBEVENT:", "SUBAGENT_", "SPAWN_RESULT:"),
    )

    tool_exec = f"TOOL_EXEC:spawn_probe.txt:{secret}" in r["stdout"]
    child_started = "SUBAGENT_STARTED:" in r["stdout"]
    child_ended = "SUBAGENT_ENDED:" in r["stdout"]
    result_secret = f"CLINE_SPAWN_OK:{secret}" in r["stdout"]
    read_event = "SUBEVENT:tool_start:read_probe" in r["stdout"]
    finished = "SUBAGENT_ENDED:completed" in r["stdout"] or '"finishReason":"completed"' in r["stdout"]
    passed = (
        r["exit_code"] == 0
        and not r["timed_out"]
        and child_started
        and child_ended
        and tool_exec
        and result_secret
        and finished
    )
    return {
        "classification": "RUNTIME_PASS_BUILTIN_SPAWN" if passed else "RUNTIME_FAIL_BUILTIN_SPAWN",
        "runtime_executed": True,
        "mechanism": "createSpawnAgentTool",
        "exit_code": r["exit_code"],
        "timed_out": r["timed_out"],
        "termination_reason": r["termination_reason"],
        "duration_seconds": r["duration_seconds"],
        "child_session_started": child_started,
        "child_session_ended": child_ended,
        "real_child_tool_execution": tool_exec,
        "child_secret_verified": result_secret,
        "child_read_event_seen": read_event,
        "child_completed": finished,
        "secret": secret,
        "tool_surface": ["read_probe"],
        "max_iterations": 4,
        "note": "Built-in Cline delegated-agent runtime tested with one focused custom read tool. No parent LLM and no agents-squad background-plugin rerun.",
    }


def ensure_hermes_probe_checkout(donor_root: Path) -> tuple[Path, dict[str, Any]]:
    # Never reuse the known-incomplete V4/V4.1 sparse checkout. Build a dedicated
    # capability-shaped checkout so exact SHA and required-file completeness are both true.
    repo, sha = PINS["hermes"]
    p = sparse_checkout("hermes-probe", repo, sha, HERMES_SPARSE_PATTERNS, donor_root)
    missing = [rel for rel in HERMES_REQUIRED_PATHS if not (p / rel).is_file()]
    info = {
        "origin": "V4_1_1_FRESH_PROBE_CHECKOUT",
        "sha": sha,
        "required_paths": HERMES_REQUIRED_PATHS,
        "missing_required_paths": missing,
        "sparse_patterns": HERMES_SPARSE_PATTERNS,
    }
    if missing:
        raise RuntimeError("Hermes capability checkout incomplete: " + ", ".join(missing))
    return p, info


def _module_not_found(text: str) -> str | None:
    matches = re.findall(r"ModuleNotFoundError:\s*No module named ['\"]([^'\"]+)['\"]", text)
    if not matches:
        return None
    return matches[-1].split(".")[0]


def _pip_install_target(package: str, target: Path, evidence_dir: Path, index: int) -> dict[str, Any]:
    r = run_capture(
        [
            sys.executable,
            "-m",
            "pip",
            "install",
            "--disable-pip-version-check",
            "--no-input",
            "--target",
            str(target),
            package,
        ],
        timeout=900,
    )
    (evidence_dir / f"hermes-pip-{index}.stdout.txt").write_text(r["stdout"], encoding="utf-8")
    (evidence_dir / f"hermes-pip-{index}.stderr.txt").write_text(r["stderr"], encoding="utf-8")
    return {"package": package, "exit_code": r["exit_code"], "duration_seconds": r["duration_seconds"]}



def patch_hermes_probe_for_windows(official_probe: Path, adapted_probe: Path, diff_path: Path) -> dict[str, Any]:
    """Apply the one approved Windows environment patch and prove the generated file is valid Python.

    V4.1.5's generator accidentally embedded literal backslash-n text inside the replacement block.
    This function builds the replacement from physical lines, checks its AST, records an exact diff,
    and leaves the pinned donor probe byte-for-byte unchanged.
    """
    before = official_probe.read_text(encoding="utf-8")
    original_sha = sha256_file(official_probe)
    needle = (
        '    os.environ.clear()\n'
        '    os.environ.update(HOME=home, HERMES_HOME=home, PATH="/usr/bin:/bin", HERMES_PLATFORM="cli")\n'
    )
    replacement = "\n".join([
        '    if os.name == "nt":',
        '        # CPython on Windows requires SystemRoot/windir for Winsock/_overlapped',
        '        # initialization. Preserve only OS bootstrap variables; HOME/HERMES_HOME',
        '        # remain redirected to the fresh temporary profile.',
        '        preserved = {',
        '            key: os.environ[key]',
        '            for key in (',
        '                "SystemRoot", "SYSTEMROOT", "windir", "WINDIR",',
        '                "ComSpec", "COMSPEC", "TEMP", "TMP", "PATH", "PATHEXT"',
        '            )',
        '            if os.environ.get(key)',
        '        }',
        '        os.environ.clear()',
        '        os.environ.update(preserved)',
        '        profile = Path(home)',
        '        roaming = profile / "AppData" / "Roaming"',
        '        local = profile / "AppData" / "Local"',
        '        roaming.mkdir(parents=True, exist_ok=True)',
        '        local.mkdir(parents=True, exist_ok=True)',
        '        os.environ.update(',
        '            HOME=home, HERMES_HOME=home, USERPROFILE=home,',
        '            APPDATA=str(roaming), LOCALAPPDATA=str(local), HERMES_PLATFORM="cli"',
        '        )',
        '    else:',
        '        os.environ.clear()',
        '        os.environ.update(HOME=home, HERMES_HOME=home, PATH="/usr/bin:/bin", HERMES_PLATFORM="cli")',
        '',
    ])
    anchor_count = before.count(needle)
    if anchor_count != 1:
        raise RuntimeError(f"Hermes Windows probe adapter anchor count={anchor_count}, expected 1")
    if "\\n" in replacement:
        raise RuntimeError("Hermes adapter replacement contains a literal backslash-n sequence")
    after = before.replace(needle, replacement, 1)

    ast_error = None
    try:
        ast.parse(after, filename=str(adapted_probe))
        ast_ok = True
    except SyntaxError as exc:
        ast_ok = False
        ast_error = f"{exc.__class__.__name__}: {exc}"

    adapted_probe.parent.mkdir(parents=True, exist_ok=True)
    adapted_probe.write_text(after, encoding="utf-8", newline="\n")
    diff = "".join(difflib.unified_diff(
        before.splitlines(True),
        after.splitlines(True),
        fromfile="donor/probe.py",
        tofile="adapter/probe.windows.py",
    ))
    diff_path.write_text(diff, encoding="utf-8", newline="\n")
    donor_unchanged = sha256_file(official_probe) == original_sha
    inserted = replacement
    return {
        "official_sha256": original_sha,
        "adapted_sha256": sha256_file(adapted_probe),
        "donor_unchanged": donor_unchanged,
        "exact_anchor_replacements": 1,
        "preserves_windows_bootstrap_environment": all(
            token in after for token in ("SystemRoot", "windir", "ComSpec", "PATHEXT")
        ),
        "fresh_home_preserved": all(
            token in inserted
            for token in ("HOME=home", "HERMES_HOME=home", "USERPROFILE=home", "APPDATA=str(roaming)", "LOCALAPPDATA=str(local)")
        ),
        "literal_backslash_n_in_inserted_block": "\\n" in inserted,
        "ast_parse_pass": ast_ok,
        "ast_error": ast_error,
        "diff_path": str(diff_path),
    }


def _compile_python_file(path: Path, evidence_dir: Path) -> dict[str, Any]:
    """Compile the generated adapter in a separate interpreter before it can execute."""
    out = evidence_dir / "hermes-adapter-pycompile.stdout.txt"
    err = evidence_dir / "hermes-adapter-pycompile.stderr.txt"
    r = run_capture(
        [sys.executable, "-m", "py_compile", str(path)],
        cwd=path.parent,
        timeout=60,
        env={**os.environ, "PYTHONDONTWRITEBYTECODE": "0"},
    )
    out.write_text(r["stdout"], encoding="utf-8")
    err.write_text(r["stderr"], encoding="utf-8")
    return {
        "classification": "PY_COMPILE_PASS" if r["exit_code"] == 0 and not r["timed_out"] else "PY_COMPILE_FAIL",
        "exit_code": r["exit_code"],
        "timed_out": r["timed_out"],
        "stderr_tail": r["stderr"][-1800:],
    }



def _download_exact_asset(url: str, destination: Path, expected_sha256: str, evidence: Path) -> dict[str, Any]:
    """Fetch one exact public fixture before the offline boundary and seal its bytes."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    attempts: list[dict[str, Any]] = []
    for attempt in range(1, 4):
        started = time.time()
        tmp = destination.with_name(destination.name + f".attempt-{attempt}.tmp")
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Echo-Factory-V4.1.7"})
            with urllib.request.urlopen(req, timeout=90) as response, tmp.open("wb") as out:
                while True:
                    chunk = response.read(1024 * 1024)
                    if not chunk:
                        break
                    out.write(chunk)
            actual = sha256_file(tmp)
            size = tmp.stat().st_size
            attempts.append({
                "attempt": attempt,
                "status": "downloaded",
                "sha256": actual,
                "size_bytes": size,
                "duration_seconds": round(time.time() - started, 2),
            })
            if actual != expected_sha256:
                tmp.unlink(missing_ok=True)
                write_json(evidence / "hermes-tiktoken-fixture-fetch.json", {
                    "classification": "TOKENIZER_FIXTURE_HASH_MISMATCH",
                    "url": url,
                    "expected_sha256": expected_sha256,
                    "attempts": attempts,
                })
                return {
                    "classification": "TOKENIZER_FIXTURE_HASH_MISMATCH",
                    "url": url,
                    "expected_sha256": expected_sha256,
                    "actual_sha256": actual,
                    "attempts": attempts,
                }
            os.replace(tmp, destination)
            receipt = {
                "classification": "TOKENIZER_FIXTURE_FETCH_PASS",
                "url": url,
                "expected_sha256": expected_sha256,
                "actual_sha256": actual,
                "size_bytes": size,
                "attempts": attempts,
            }
            write_json(evidence / "hermes-tiktoken-fixture-fetch.json", receipt)
            return receipt
        except Exception as exc:
            try:
                tmp.unlink(missing_ok=True)
            except Exception:
                pass
            attempts.append({
                "attempt": attempt,
                "status": "error",
                "error": f"{exc.__class__.__name__}: {exc}",
                "duration_seconds": round(time.time() - started, 2),
            })
            time.sleep(min(attempt * 1.5, 4.0))
    receipt = {
        "classification": "TOKENIZER_FIXTURE_FETCH_FAIL",
        "url": url,
        "expected_sha256": expected_sha256,
        "attempts": attempts,
    }
    write_json(evidence / "hermes-tiktoken-fixture-fetch.json", receipt)
    return receipt


def prepare_tiktoken_offline_cache(run_root: Path, deps: Path, hermes: Path) -> dict[str, Any]:
    """Seed tiktoken's exact default cache under a run-local TEMP and prove offline load.

    tiktoken 0.14.0's read_file_cached() uses:
      tempfile.gettempdir()/data-gym-cache/<sha1(blob-url)>
    when no TIKTOKEN_CACHE_DIR is supplied. The official Hermes probe clears env,
    so V4.1.7 uses the same default-cache path rather than modifying the donor probe
    for tokenizer behavior.
    """
    evidence = run_root / "EVIDENCE"
    temp_root = run_root / "HERMES_TEMP"
    cache_dir = temp_root / "data-gym-cache"
    cache_path = cache_dir / TIKTOKEN_O200K_CACHE_KEY
    temp_root.mkdir(parents=True, exist_ok=True)
    fetch = _download_exact_asset(
        TIKTOKEN_O200K_URL,
        cache_path,
        TIKTOKEN_O200K_SHA256,
        evidence,
    )
    if fetch.get("classification") != "TOKENIZER_FIXTURE_FETCH_PASS":
        return {
            "classification": "TOKENIZER_CACHE_PREP_FAIL",
            "fetch": fetch,
            "cache_path": str(cache_path),
        }

    # Verify our cache-key contract, not merely the hardcoded filename.
    derived_key = hashlib.sha1(TIKTOKEN_O200K_URL.encode("utf-8")).hexdigest()
    key_ok = derived_key == TIKTOKEN_O200K_CACHE_KEY
    cache_hash = sha256_file(cache_path) if cache_path.is_file() else None
    cache_ok = key_ok and cache_hash == TIKTOKEN_O200K_SHA256

    env = os.environ.copy()
    env["PYTHONPATH"] = os.pathsep.join(
        [str(deps), str(hermes)] + ([env["PYTHONPATH"]] if env.get("PYTHONPATH") else [])
    )
    env["TEMP"] = str(temp_root)
    env["TMP"] = str(temp_root)
    env["FACTORY_EXPECTED_TEMP"] = str(temp_root)
    env.pop("TIKTOKEN_CACHE_DIR", None)
    env.pop("DATA_GYM_CACHE_DIR", None)

    code = r"""
import os
import socket
import tempfile
from pathlib import Path
expected_temp = Path(os.environ["FACTORY_EXPECTED_TEMP"]).resolve()
actual_temp = Path(tempfile.gettempdir()).resolve()
assert actual_temp == expected_temp, (actual_temp, expected_temp)
def deny_network(*args, **kwargs):
    raise RuntimeError("TOKENIZER_OFFLINE_PREFLIGHT_NETWORK_FORBIDDEN")
socket.socket.connect = deny_network
import tiktoken
enc = tiktoken.get_encoding("o200k_base")
sample = enc.encode("Echo Factory offline tokenizer cache")
assert sample
print("TIKTOKEN_OFFLINE_CACHE_OK", len(sample))
print("TIKTOKEN_CACHE_TEMP_OK", actual_temp)
"""
    probe = run_capture([sys.executable, "-c", code], cwd=hermes, timeout=120, env=env)
    (evidence / "hermes-tiktoken-offline-preflight.stdout.txt").write_text(probe["stdout"], encoding="utf-8")
    (evidence / "hermes-tiktoken-offline-preflight.stderr.txt").write_text(probe["stderr"], encoding="utf-8")
    offline_ok = (
        probe["exit_code"] == 0
        and not probe["timed_out"]
        and "TIKTOKEN_OFFLINE_CACHE_OK" in probe["stdout"]
        and "TIKTOKEN_CACHE_TEMP_OK" in probe["stdout"]
        and "TOKENIZER_OFFLINE_PREFLIGHT_NETWORK_FORBIDDEN" not in probe["stderr"]
    )
    receipt = {
        "classification": "TOKENIZER_OFFLINE_CACHE_PASS" if cache_ok and offline_ok else "TOKENIZER_OFFLINE_CACHE_FAIL",
        "source_url": TIKTOKEN_O200K_URL,
        "expected_sha256": TIKTOKEN_O200K_SHA256,
        "cache_key_expected": TIKTOKEN_O200K_CACHE_KEY,
        "cache_key_derived": derived_key,
        "cache_path": str(cache_path),
        "cache_sha256": cache_hash,
        "cache_key_valid": key_ok,
        "cache_bytes_valid": cache_ok,
        "run_local_temp": str(temp_root),
        "network_forbidden_during_preflight": True,
        "offline_preflight_exit": probe["exit_code"],
        "offline_preflight_timed_out": probe["timed_out"],
        "offline_preflight_pass": offline_ok,
        "fetch": fetch,
    }
    write_json(evidence / "hermes-tiktoken-cache.json", receipt)
    return receipt


def _windows_asyncio_minimized_env_probe(hermes: Path, deps: Path, temp_root: Path) -> dict[str, Any]:
    env = os.environ.copy()
    env["PYTHONPATH"] = os.pathsep.join(
        [str(deps), str(hermes)] + ([env["PYTHONPATH"]] if env.get("PYTHONPATH") else [])
    )
    env["TEMP"] = str(temp_root)
    env["TMP"] = str(temp_root)
    code = r"""
import os
from pathlib import Path
if os.name != "nt":
    print("WINDOWS_ENV_NOT_APPLICABLE")
else:
    preserved = {
        key: os.environ[key]
        for key in (
            "SystemRoot", "SYSTEMROOT", "windir", "WINDIR",
            "ComSpec", "COMSPEC", "TEMP", "TMP", "PATH", "PATHEXT"
        )
        if os.environ.get(key)
    }
    profile = Path(os.environ["TEMP"]) / "hermes-profile-preflight"
    roaming = profile / "AppData" / "Roaming"
    local = profile / "AppData" / "Local"
    roaming.mkdir(parents=True, exist_ok=True)
    local.mkdir(parents=True, exist_ok=True)
    os.environ.clear()
    os.environ.update(preserved)
    os.environ.update(
        HOME=str(profile), HERMES_HOME=str(profile), USERPROFILE=str(profile),
        APPDATA=str(roaming), LOCALAPPDATA=str(local), HERMES_PLATFORM="cli"
    )
    import asyncio
    import _overlapped
    assert Path.home().resolve() == profile.resolve(), (Path.home(), profile)
    print("WINDOWS_ASYNCIO_ENV_OK")
    print("WINDOWS_FRESH_HOME_OK", Path.home())
"""
    return run_capture([sys.executable, "-c", code], cwd=hermes, timeout=60, env=env)



def hermes_probe(hermes: Path, run_root: Path) -> dict[str, Any]:
    official_probe = hermes / "evals/delegation_group_schema/probe.py"
    adapted_probe = run_root / "ADAPTERS" / "hermes" / "probe.windows.py"
    receipt = run_root / "EVIDENCE" / "hermes-delegation-schema-receipt.json"
    deps = run_root / "PYDEPS"
    deps.mkdir(exist_ok=True)
    evidence = run_root / "EVIDENCE"
    installs: list[dict[str, Any]] = []
    env = os.environ.copy()
    env["PYTHONPATH"] = os.pathsep.join(
        [str(deps), str(hermes)] + ([env["PYTHONPATH"]] if env.get("PYTHONPATH") else [])
    )

    import_cmd = [
        sys.executable,
        "-c",
        "import sys; sys.path.insert(0, r'%s'); import tools.delegate_tool; print('DELEGATE_IMPORT_OK')" % str(hermes),
    ]
    for attempt in range(1, 8):
        r = run_capture(import_cmd, cwd=hermes, timeout=180, env=env)
        (evidence / f"hermes-delegate-import-{attempt}.stdout.txt").write_text(r["stdout"], encoding="utf-8")
        (evidence / f"hermes-delegate-import-{attempt}.stderr.txt").write_text(r["stderr"], encoding="utf-8")
        if r["exit_code"] == 0 and "DELEGATE_IMPORT_OK" in r["stdout"]:
            break
        missing = _module_not_found(r["stderr"] + "\n" + r["stdout"])
        if not missing or missing not in HERMES_DEPENDENCY_ALLOWLIST:
            return {
                "classification": "ENV_BLOCKED_DEPENDENCY",
                "phase": "delegate_import",
                "missing_module": missing,
                "stderr_tail": r["stderr"][-1800:],
                "isolated_installs": installs,
            }
        pkg = HERMES_DEPENDENCY_ALLOWLIST[missing]
        if any(x["package"] == pkg for x in installs):
            return {
                "classification": "ENV_BLOCKED_DEPENDENCY",
                "phase": "delegate_import_repeat",
                "missing_module": missing,
                "isolated_installs": installs,
            }
        log(f"Hermes: isolated dependency repair for probe import: {missing} -> {pkg}")
        ins = _pip_install_target(pkg, deps, evidence, len(installs) + 1)
        installs.append(ins)
        if ins["exit_code"] != 0:
            return {
                "classification": "ENV_BLOCKED_DEPENDENCY",
                "phase": "pip_install",
                "isolated_installs": installs,
            }
    else:
        return {
            "classification": "ENV_BLOCKED_DEPENDENCY",
            "phase": "delegate_import_attempt_limit",
            "isolated_installs": installs,
        }

    tick = run_capture([sys.executable, "-c", "import tiktoken; print('ok')"], timeout=30, env=env)
    if tick["exit_code"] != 0 and not any(x["package"] == f"tiktoken=={TIKTOKEN_VERSION}" for x in installs):
        log(f"Hermes: installing isolated tiktoken=={TIKTOKEN_VERSION} for official schema probe")
        ins = _pip_install_target(f"tiktoken=={TIKTOKEN_VERSION}", deps, evidence, len(installs) + 1)
        installs.append(ins)
        if ins["exit_code"] != 0:
            return {
                "classification": "ENV_BLOCKED_DEPENDENCY",
                "phase": "tiktoken",
                "isolated_installs": installs,
            }

    # V4.1.6 showed model_tools discovery degraded on missing httpx even though delegate_tool
    # itself imported. Install the exact Hermes core version in isolation before assembly.
    httpx_probe = run_capture([sys.executable, "-c", "import httpx; print('ok')"], timeout=30, env=env)
    if httpx_probe["exit_code"] != 0:
        log("Hermes: installing isolated httpx[socks]==0.28.1 for complete tool discovery")
        ins = _pip_install_target("httpx[socks]==0.28.1", deps, evidence, len(installs) + 1)
        installs.append(ins)
        if ins["exit_code"] != 0:
            return {
                "classification": "ENV_BLOCKED_DEPENDENCY",
                "phase": "httpx",
                "isolated_installs": installs,
            }

    tokenizer_cache = prepare_tiktoken_offline_cache(run_root, deps, hermes)
    if tokenizer_cache.get("classification") != "TOKENIZER_OFFLINE_CACHE_PASS":
        return {
            "classification": "TOKENIZER_OFFLINE_CACHE_FAIL",
            "tokenizer_cache": tokenizer_cache,
            "isolated_installs": installs,
            "model_calls": 0,
            "runtime_delegation_claim": False,
        }
    hermes_temp = Path(tokenizer_cache["run_local_temp"])
    env["TEMP"] = str(hermes_temp)
    env["TMP"] = str(hermes_temp)
    env.pop("TIKTOKEN_CACHE_DIR", None)
    env.pop("DATA_GYM_CACHE_DIR", None)

    adapter = patch_hermes_probe_for_windows(
        official_probe,
        adapted_probe,
        evidence / "hermes-windows-probe-adapter.diff",
    )
    write_json(evidence / "hermes-windows-probe-adapter.json", adapter)
    if not (
        adapter.get("donor_unchanged")
        and adapter.get("exact_anchor_replacements") == 1
        and adapter.get("preserves_windows_bootstrap_environment")
        and adapter.get("fresh_home_preserved")
        and adapter.get("ast_parse_pass")
        and adapter.get("literal_backslash_n_in_inserted_block") is False
    ):
        return {
            "classification": "WINDOWS_ADAPTER_VALIDATION_FAIL",
            "adapter": adapter,
            "isolated_installs": installs,
            "tokenizer_cache": tokenizer_cache,
        }

    compile_receipt = _compile_python_file(adapted_probe, evidence)
    write_json(evidence / "hermes-adapter-pycompile.json", compile_receipt)
    if compile_receipt.get("classification") != "PY_COMPILE_PASS":
        return {
            "classification": "WINDOWS_ADAPTER_COMPILE_FAIL",
            "adapter": adapter,
            "adapter_compile": compile_receipt,
            "isolated_installs": installs,
            "tokenizer_cache": tokenizer_cache,
        }

    env_preflight = _windows_asyncio_minimized_env_probe(hermes, deps, hermes_temp)
    (evidence / "hermes-windows-env-preflight.stdout.txt").write_text(
        env_preflight["stdout"], encoding="utf-8"
    )
    (evidence / "hermes-windows-env-preflight.stderr.txt").write_text(
        env_preflight["stderr"], encoding="utf-8"
    )
    preflight_ok = (
        env_preflight["exit_code"] == 0
        and not env_preflight["timed_out"]
        and "WINDOWS_ASYNCIO_ENV_OK" in env_preflight["stdout"]
        and "WINDOWS_FRESH_HOME_OK" in env_preflight["stdout"]
    )
    if not preflight_ok:
        return {
            "classification": "WINDOWS_ENV_PREFLIGHT_FAIL",
            "adapter": adapter,
            "env_preflight": {
                "exit_code": env_preflight["exit_code"],
                "stderr_tail": env_preflight["stderr"][-1800:],
            },
            "isolated_installs": installs,
            "tokenizer_cache": tokenizer_cache,
        }

    r = run_capture(
        [sys.executable, str(adapted_probe), str(hermes), str(receipt)],
        cwd=hermes,
        timeout=420,
        env=env,
    )
    (evidence / "hermes-probe.stdout.txt").write_text(r["stdout"], encoding="utf-8")
    (evidence / "hermes-probe.stderr.txt").write_text(r["stderr"], encoding="utf-8")
    rec = None
    valid = False
    if r["exit_code"] == 0 and receipt.is_file():
        try:
            rec = json.loads(receipt.read_text(encoding="utf-8"))
            d = rec.get("delegate") or {}
            fn = d.get("function", {}) if isinstance(d, dict) else {}
            valid = bool(
                rec.get("model_calls") == 0
                and rec.get("repeated_assembly_byte_stable") is True
                and fn.get("name") == "delegate_task"
                and isinstance(fn.get("parameters"), dict)
            )
        except Exception:
            valid = False

    return {
        "classification": "OFFLINE_PROBE_PASS_WINDOWS_ADAPTER" if valid else "OFFLINE_PROBE_FAIL",
        "exit_code": r["exit_code"],
        "timed_out": r["timed_out"],
        "duration_seconds": r["duration_seconds"],
        "receipt_valid": valid,
        "receipt": rec,
        "stderr_tail": r["stderr"][-1800:],
        "isolated_installs": installs,
        "tokenizer_cache": tokenizer_cache,
        "windows_adapter": adapter,
        "windows_env_preflight": {
            "passed": preflight_ok,
            "exit_code": env_preflight["exit_code"],
        },
        "adapter_compile": compile_receipt,
        "model_calls": 0,
        "runtime_delegation_claim": False,
    }



WORKSPACE_REQUIRED_MARKERS = (
    "main.py",
    "RELEASE_MANIFEST.json",
    "WORKSPACE_STATUS.json",
    "workspace/self_test.py",
    "workspace/release_verify.py",
)
WORKSPACE_SCAN_PRUNE = {
    ".git", "__pycache__", "runtime", "acceptance-logs", "node_modules",
    "build", ".gradle", "dist", "DONORS", "EVIDENCE", "archives", "archive",
    "backups", "backup",
}


def _has_workspace_shape(root: Path) -> bool:
    return (
        root.is_dir()
        and all((root / rel).is_file() for rel in WORKSPACE_REQUIRED_MARKERS)
        and (root / "tests").is_dir()
    )


def _path_depth_from(base: Path, path: Path) -> int:
    try:
        return len(path.resolve().relative_to(base.resolve()).parts)
    except Exception:
        return 999


def _scan_workspace_roots(base: Path, max_depth: int) -> list[Path]:
    if not base.is_dir():
        return []
    found: list[Path] = []
    seen: set[str] = set()
    base_resolved = base.resolve()
    for current, dirs, _files in os.walk(base_resolved):
        cur = Path(current)
        depth = _path_depth_from(base_resolved, cur)
        dirs[:] = [
            d for d in dirs
            if d not in WORKSPACE_SCAN_PRUNE
            and not d.startswith("FACTORY_")
            and not d.startswith("RETURN_TO_CHATGPT")
        ]
        if depth >= max_depth:
            dirs[:] = []
        if _has_workspace_shape(cur):
            key = os.path.normcase(str(cur.resolve()))
            if key not in seen:
                seen.add(key)
                found.append(cur.resolve())
            # A release root may contain generated/runtime material, but it should not
            # contain another active release. Stop descent here to avoid selecting
            # archived copies hidden under an otherwise valid installation.
            dirs[:] = []
    return found


def discover_workspace_candidates() -> list[Path]:
    candidates: list[Path] = []
    seen: set[str] = set()

    # First search the two historically used installation containers only.
    for base in WORKSPACE_SEARCH_ROOTS:
        for candidate in _scan_workspace_roots(base, max_depth=5):
            key = os.path.normcase(str(candidate))
            if key not in seen:
                seen.add(key)
                candidates.append(candidate)

    # Fallback only when those known containers contain no executable release.
    if not candidates:
        for candidate in _scan_workspace_roots(WORKSPACE_SEARCH_PARENT, max_depth=4):
            key = os.path.normcase(str(candidate))
            if key not in seen:
                seen.add(key)
                candidates.append(candidate)

    return sorted(candidates, key=lambda p: str(p).casefold())


def _tree_activity(root: Path, limit: int = 4000) -> dict[str, Any]:
    count = 0
    latest = 0.0
    for sub_name in ("runtime", "acceptance-logs"):
        sub = root / sub_name
        if not sub.is_dir():
            continue
        for current, dirs, files in os.walk(sub):
            dirs[:] = [d for d in dirs if d != "__pycache__"]
            for name in files:
                p = Path(current) / name
                try:
                    latest = max(latest, p.stat().st_mtime)
                    count += 1
                except OSError:
                    pass
                if count >= limit:
                    return {"file_count_capped": count, "latest_mtime": latest}
    return {"file_count_capped": count, "latest_mtime": latest}


def _candidate_metadata(root: Path) -> dict[str, Any]:
    rec: dict[str, Any] = {
        "path": str(root),
        "shape_ok": _has_workspace_shape(root),
        "release_id": None,
        "status_schema": None,
        "manifest_schema": None,
    }
    try:
        status = json.loads((root / "WORKSPACE_STATUS.json").read_text(encoding="utf-8"))
        rec["status_schema"] = status.get("schema")
        rec["release_id"] = status.get("release_id")
        rec["offline_test_count_declared"] = status.get("offline_test_count")
        rec["status_mtime"] = (root / "WORKSPACE_STATUS.json").stat().st_mtime
    except Exception as e:
        rec["status_error"] = repr(e)
        rec["status_mtime"] = 0.0
    try:
        manifest = json.loads((root / "RELEASE_MANIFEST.json").read_text(encoding="utf-8"))
        rec["manifest_schema"] = manifest.get("schema")
        rec["manifest_release_id"] = manifest.get("release_id")
    except Exception as e:
        rec["manifest_error"] = repr(e)
    rec["activity"] = _tree_activity(root)
    try:
        rec["under_agent_container"] = root.resolve().is_relative_to(WORKSPACE.resolve())
    except Exception:
        rec["under_agent_container"] = False
    rec["depth_from_search_parent"] = _path_depth_from(WORKSPACE_SEARCH_PARENT, root)
    return rec


def _candidate_rank(rec: dict[str, Any]) -> tuple:
    activity = rec.get("activity") or {}
    count = int(activity.get("file_count_capped") or 0)
    latest = float(activity.get("latest_mtime") or 0.0)
    return (
        1 if count > 0 else 0,
        latest,
        1 if rec.get("under_agent_container") else 0,
        float(rec.get("status_mtime") or 0.0),
        -int(rec.get("depth_from_search_parent") or 999),
    )


def resolve_workspace_root(run_root: Path) -> tuple[Path | None, dict[str, Any]]:
    candidates = discover_workspace_candidates()
    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONHASHSEED"] = "0"

    records: list[dict[str, Any]] = []
    verified: list[tuple[Path, dict[str, Any]]] = []
    for candidate in candidates:
        rec = _candidate_metadata(candidate)
        schema_ok = (
            rec.get("manifest_schema") == "workspace-v7-release-manifest-1"
            and str(rec.get("status_schema") or "").startswith("workspace-v7-status-")
        )
        rec["schema_ok"] = schema_ok
        if schema_ok:
            verify = run_capture(
                [sys.executable, "main.py", "verify-release", "--root", str(candidate)],
                cwd=candidate,
                timeout=300,
                env=env,
            )
            rec["verify_release_exit"] = verify["exit_code"]
            rec["verify_release_stdout_tail"] = verify["stdout"][-1400:]
            rec["verify_release_stderr_tail"] = verify["stderr"][-1400:]
            rec["verify_release_pass"] = verify["exit_code"] == 0 and not verify["timed_out"]
        else:
            rec["verify_release_pass"] = False
        rec["rank"] = list(_candidate_rank(rec))
        records.append(rec)
        if rec["verify_release_pass"]:
            verified.append((candidate, rec))

    receipt: dict[str, Any] = {
        "classification": "WORKSPACE_ROOT_RESOLUTION_BLOCKED",
        "search_roots": [str(p) for p in WORKSPACE_SEARCH_ROOTS],
        "fallback_parent": str(WORKSPACE_SEARCH_PARENT),
        "candidates": records,
        "candidate_count": len(records),
        "verified_candidate_count": len(verified),
    }

    if not verified:
        receipt["reason"] = "No candidate passed exact Workspace release verification."
        write_json(run_root / "WORKSPACE_ROOT_RESOLUTION.json", receipt)
        return None, receipt

    ranked = sorted(verified, key=lambda item: _candidate_rank(item[1]), reverse=True)
    chosen, chosen_rec = ranked[0]
    if len(ranked) > 1 and _candidate_rank(ranked[0][1]) == _candidate_rank(ranked[1][1]):
        receipt["reason"] = "Multiple verified Workspace candidates have an identical active-installation rank."
        receipt["ambiguous"] = [str(ranked[0][0]), str(ranked[1][0])]
        write_json(run_root / "WORKSPACE_ROOT_RESOLUTION.json", receipt)
        return None, receipt

    receipt.update({
        "classification": "WORKSPACE_ROOT_RESOLVED",
        "reason": "Selected exact release-verified candidate using generated-runtime/activity tie-breakers.",
        "selected": str(chosen),
        "selected_release_id": chosen_rec.get("release_id"),
        "selected_rank": list(_candidate_rank(chosen_rec)),
    })
    write_json(run_root / "WORKSPACE_ROOT_RESOLUTION.json", receipt)
    return chosen, receipt




def _python_import_probe(
    python_exe: str,
    modules: Iterable[str],
    *,
    cwd: Path,
    env: dict[str, str] | None = None,
) -> dict[str, Any]:
    names = [str(x) for x in modules]
    code = (
        "import importlib, json\n"
        f"mods={names!r}\n"
        "out={}\n"
        "for name in mods:\n"
        "  try:\n"
        "    m=importlib.import_module(name)\n"
        "    out[name]={'available':True,'version':str(getattr(m,'__version__','')),'file':str(getattr(m,'__file__',''))}\n"
        "  except Exception as e:\n"
        "    out[name]={'available':False,'error':type(e).__name__+': '+str(e)}\n"
        "print(json.dumps(out, sort_keys=True))\n"
    )
    r = run_capture([python_exe, "-c", code], cwd=cwd, timeout=120, env=env)
    try:
        payload = json.loads((r["stdout"] or "").strip().splitlines()[-1])
    except Exception:
        payload = {}
    return {
        "exit_code": r["exit_code"],
        "timed_out": r["timed_out"],
        "modules": payload,
        "stderr_tail": r["stderr"][-1200:],
    }


def _overlay_env(deps_dir: Path) -> dict[str, str]:
    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONHASHSEED"] = "0"
    prior = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = str(deps_dir) + (os.pathsep + prior if prior else "")
    return env


def _tree_fingerprint(root: Path) -> dict[str, Any]:
    rows: list[tuple[str, int, str]] = []
    total = 0
    if root.is_dir():
        for p in sorted((x for x in root.rglob("*") if x.is_file()), key=lambda x: x.as_posix().casefold()):
            rel = p.relative_to(root).as_posix()
            size = p.stat().st_size
            total += size
            rows.append((rel, size, sha256_file(p)))
    payload = json.dumps(rows, ensure_ascii=True, separators=(",", ":")).encode("utf-8")
    return {
        "file_count": len(rows),
        "bytes": total,
        "fingerprint": sha256_bytes(payload),
    }


def _module_results(output: str) -> list[dict[str, Any]]:
    """Parse Workspace MODULE RESULT records independent of LF/CRLF.

    The V4.1.3 parser matched the entire raw Windows blob with a `$`-anchored
    MULTILINE regex. On CRLF evidence, the carriage return remained before
    the newline and the matcher recovered zero module receipts. Normalize
    line boundaries first and validate each record with fullmatch.
    """
    out: list[dict[str, Any]] = []
    rx = re.compile(
        r"MODULE RESULT:\s+(?P<name>\S+)\s+tests=(?P<tests>\d+)\s+"
        r"returncode=(?P<rc>-?\d+)\s+duration=(?P<duration>[0-9.]+)s\s+"
        r"timed_out=(?P<timeout>true|false)"
    )
    for raw_line in output.splitlines():
        line = raw_line.strip()
        if not line.startswith("MODULE RESULT:"):
            continue
        m = rx.fullmatch(line)
        if m is None:
            continue
        out.append({
            "name": m.group("name"),
            "tests": int(m.group("tests")),
            "returncode": int(m.group("rc")),
            "timed_out": m.group("timeout") == "true",
        })
    return out


def _static_test_function_count(path: Path) -> int:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    return sum(
        1
        for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name.startswith("test_")
    )



def locate_v415_return() -> tuple[Path, Path]:
    z = ROOT / V415_RETURN_NAME
    side = ROOT / (V415_RETURN_NAME + ".sha256")
    if not z.is_file():
        raise FileNotFoundError(f"Missing preserved V4.1.5 return: {z}")
    if not side.is_file():
        raise FileNotFoundError(f"Missing V4.1.5 sidecar: {side}")
    return z, side


def certify_preserved_v415(zip_path: Path, sidecar: Path) -> dict[str, Any]:
    """Certify V4.1.5 without rerunning Cline or any model.

    The preserved evidence must prove: 439/439 Workspace acceptance, exact protected state,
    Cline built-in createSpawnAgentTool runtime PASS with real hidden-file tool execution,
    and that Hermes stopped only at our generated-adapter syntax defect after its Windows
    environment preflight had already passed.
    """
    side = verify_sidecar(zip_path, sidecar)
    manifest = verify_zip_member_manifest(zip_path)
    receipt: dict[str, Any] = {"sidecar": side, "manifest": manifest, "runtime_rerun": False}
    if not side.get("verified") or not manifest.get("verified"):
        receipt["classification"] = "V415_EVIDENCE_FAIL"
        return receipt
    try:
        with zipfile.ZipFile(zip_path) as z:
            result = json.loads(z.read("RESULT.json"))
            before = json.loads(z.read("PROTECTED_BEFORE.json"))
            after = json.loads(z.read("PROTECTED_AFTER.json"))
            cline_out = z.read("EVIDENCE/cline-builtin-spawn.stdout.txt").decode("utf-8", errors="replace")
            hermes_err = z.read("EVIDENCE/hermes-probe.stderr.txt").decode("utf-8", errors="replace")
            hermes_adapter = json.loads(z.read("EVIDENCE/hermes-windows-probe-adapter.json"))
    except Exception as exc:
        receipt.update({"classification": "V415_EVIDENCE_FAIL", "error": repr(exc)})
        return receipt

    stages = result.get("stages") or {}
    workspace = stages.get("workspace_full_regression") or {}
    cline = stages.get("cline_builtin_spawn") or {}
    hermes = stages.get("hermes_offline_probe") or {}
    secret = str(cline.get("secret") or "")
    cline_runtime = bool(
        cline.get("classification") == "RUNTIME_PASS_BUILTIN_SPAWN"
        and cline.get("runtime_executed") is True
        and cline.get("mechanism") == "createSpawnAgentTool"
        and cline.get("exit_code") == 0
        and cline.get("timed_out") is False
        and cline.get("child_session_started") is True
        and cline.get("child_session_ended") is True
        and cline.get("real_child_tool_execution") is True
        and cline.get("child_secret_verified") is True
        and cline.get("child_completed") is True
        and cline.get("tool_surface") == ["read_probe"]
        and secret
        and f"TOOL_EXEC:spawn_probe.txt:{secret}" in cline_out
        and f"CLINE_SPAWN_OK:{secret}" in cline_out
        and "SUBAGENT_ENDED:completed" in cline_out
    )
    hermes_adapter_bug = bool(
        hermes.get("classification") == "OFFLINE_PROBE_FAIL"
        and hermes.get("exit_code") == 1
        and hermes.get("timed_out") is False
        and hermes.get("model_calls") == 0
        and hermes.get("runtime_delegation_claim") is False
        and (hermes.get("windows_env_preflight") or {}).get("passed") is True
        and "IndentationError" in hermes_err
        and "expected an indented block" in hermes_err
        and hermes_adapter.get("donor_unchanged") is True
        and hermes_adapter.get("exact_anchor_replacements") == 1
    )
    checks = {
        "schema": result.get("schema") == "echo-factory-v4.1.5-hermes-windows-cline-spawn-closure",
        "status_incomplete": result.get("status") == "INCOMPLETE",
        "goal_false": result.get("GOAL_ACHIEVED") is False,
        "protected_exact": before == after and result.get("protected_unchanged") is True,
        "workspace_439_pass": (
            workspace.get("classification") == "WORKSPACE_FULL_REGRESSION_PASS_ISOLATED_DEPS"
            and workspace.get("tests_run") == 439
            and workspace.get("expected_tests") == 439
            and workspace.get("suite_exit") == 0
            and workspace.get("failed_modules") == []
        ),
        "cline_builtin_spawn_runtime_pass": cline_runtime,
        "hermes_only_adapter_syntax_blocker": hermes_adapter_bug,
        "ram_pre_pass": (stages.get("ram_pre_cline") or {}).get("classification") == "RAM_LIFECYCLE_PASS",
        "ram_post_pass": (stages.get("ram_post_cline") or {}).get("classification") == "RAM_LIFECYCLE_PASS",
    }
    receipt.update({
        "classification": "V415_CLINE_RUNTIME_AND_HERMES_ADAPTER_BLOCKER_CERTIFIED" if all(checks.values()) else "V415_EVIDENCE_FAIL",
        "checks": checks,
        "workspace_regression": workspace,
        "cline_builtin_spawn": {
            "classification": "RUNTIME_PASS_PRESERVED_EVIDENCE" if cline_runtime else "PRESERVED_EVIDENCE_FAIL",
            "runtime_rerun": False,
            "mechanism": cline.get("mechanism"),
            "secret": secret,
            "tool_surface": cline.get("tool_surface"),
        },
        "hermes_preserved": {
            "classification": hermes.get("classification"),
            "windows_env_preflight_pass": (hermes.get("windows_env_preflight") or {}).get("passed"),
            "adapter_syntax_defect": hermes_adapter_bug,
            "model_calls": hermes.get("model_calls"),
        },
    })
    return receipt



def locate_v416_return() -> tuple[Path, Path]:
    z = ROOT / V416_RETURN_NAME
    s = ROOT / (V416_RETURN_NAME + ".sha256")
    if not z.is_file():
        raise FileNotFoundError(f"Missing preserved V4.1.6 return: {z}")
    if not s.is_file():
        raise FileNotFoundError(f"Missing V4.1.6 sidecar: {s}")
    return z, s


def certify_preserved_v416(zip_path: Path, sidecar: Path) -> dict[str, Any]:
    """Certify V4.1.6's exact remaining blocker without rerunning any donor runtime."""
    side = verify_sidecar(zip_path, sidecar)
    manifest = verify_zip_member_manifest(zip_path)
    receipt: dict[str, Any] = {"sidecar": side, "manifest": manifest, "runtime_rerun": False}
    if not side.get("verified") or not manifest.get("verified"):
        receipt["classification"] = "V416_EVIDENCE_FAIL"
        return receipt
    try:
        with zipfile.ZipFile(zip_path) as z:
            result = json.loads(z.read("RESULT.json"))
            before = json.loads(z.read("PROTECTED_BEFORE.json"))
            after = json.loads(z.read("PROTECTED_AFTER.json"))
            hermes_err = z.read("EVIDENCE/hermes-probe.stderr.txt").decode("utf-8", errors="replace")
            adapter = json.loads(z.read("EVIDENCE/hermes-windows-probe-adapter.json"))
    except Exception as exc:
        receipt.update({"classification": "V416_EVIDENCE_FAIL", "error": repr(exc)})
        return receipt

    stages = result.get("stages") or {}
    workspace = stages.get("workspace_full_regression") or {}
    hermes = stages.get("hermes_offline_probe") or {}
    v415 = stages.get("v415_baseline_certification") or {}
    tokenizer_block = bool(
        hermes.get("classification") == "OFFLINE_PROBE_FAIL"
        and hermes.get("exit_code") == 1
        and hermes.get("timed_out") is False
        and hermes.get("model_calls") == 0
        and hermes.get("runtime_delegation_claim") is False
        and hermes.get("receipt_valid") is False
        and (hermes.get("adapter_compile") or {}).get("classification") == "PY_COMPILE_PASS"
        and (hermes.get("windows_env_preflight") or {}).get("passed") is True
        and 'tiktoken.get_encoding("o200k_base")' in hermes_err
        and TIKTOKEN_O200K_URL in hermes_err
        and "Offline schema probe forbids network access" in hermes_err
    )
    checks = {
        "schema": result.get("schema") == "echo-factory-v4.1.6-hermes-adapter-syntax-closure",
        "status_incomplete": result.get("status") == "INCOMPLETE",
        "goal_false": result.get("GOAL_ACHIEVED") is False,
        "protected_exact": before == after and result.get("protected_unchanged") is True,
        "package_133_pass": (
            (stages.get("package_selftest") or {}).get("classification") == "PACKAGE_SELFTEST_PASS"
            and (stages.get("package_selftest") or {}).get("tests_run") == 133
        ),
        "workspace_439_pass": (
            workspace.get("classification") == "WORKSPACE_FULL_REGRESSION_PASS_ISOLATED_DEPS"
            and workspace.get("tests_run") == 439
            and workspace.get("expected_tests") == 439
            and workspace.get("suite_exit") == 0
            and workspace.get("failed_modules") == []
        ),
        "v415_certified": v415.get("classification") == "V415_CLINE_RUNTIME_AND_HERMES_ADAPTER_BLOCKER_CERTIFIED",
        "cline_runtime_preserved": (v415.get("cline_builtin_spawn") or {}).get("classification") == "RUNTIME_PASS_PRESERVED_EVIDENCE",
        "adapter_valid": (
            adapter.get("donor_unchanged") is True
            and adapter.get("exact_anchor_replacements") == 1
            and adapter.get("ast_parse_pass") is True
            and adapter.get("literal_backslash_n_in_inserted_block") is False
        ),
        "only_remaining_blocker_is_tokenizer_cache_network": tokenizer_block,
    }
    receipt.update({
        "classification": "V416_TOKENIZER_CACHE_BLOCKER_CERTIFIED" if all(checks.values()) else "V416_EVIDENCE_FAIL",
        "checks": checks,
        "workspace_regression": workspace,
        "cline_builtin_spawn": {
            "classification": "RUNTIME_PASS_PRESERVED_EVIDENCE"
            if (v415.get("cline_builtin_spawn") or {}).get("classification") == "RUNTIME_PASS_PRESERVED_EVIDENCE"
            else "PRESERVED_EVIDENCE_FAIL",
            "runtime_rerun": False,
            "mechanism": (v415.get("cline_builtin_spawn") or {}).get("mechanism"),
        },
        "hermes_preserved": {
            "classification": hermes.get("classification"),
            "adapter_compile": (hermes.get("adapter_compile") or {}).get("classification"),
            "windows_env_preflight_pass": (hermes.get("windows_env_preflight") or {}).get("passed"),
            "tokenizer_offline_cache_missing": tokenizer_block,
            "model_calls": hermes.get("model_calls"),
        },
    })
    return receipt


def locate_v414_return() -> tuple[Path, Path]:
    z = ROOT / V414_RETURN_NAME
    s = ROOT / (V414_RETURN_NAME + ".sha256")
    if not z.is_file():
        raise FileNotFoundError(f"Missing preserved V4.1.4 return: {z}")
    if not s.is_file():
        raise FileNotFoundError(f"Missing V4.1.4 sidecar: {s}")
    return z, s


def certify_preserved_v414_runtime_blockers(zip_path: Path, sidecar: Path) -> dict[str, Any]:
    side = verify_sidecar(zip_path, sidecar)
    manifest = verify_zip_member_manifest(zip_path)
    receipt: dict[str, Any] = {
        "sidecar": side,
        "manifest": manifest,
        "runtime_rerun": False,
    }
    if not side.get("verified") or not manifest.get("verified"):
        receipt["classification"] = "V414_EVIDENCE_FAIL"
        return receipt
    try:
        with zipfile.ZipFile(zip_path) as z:
            result = json.loads(z.read("RESULT.json"))
            summary = z.read("SUMMARY.txt").decode("utf-8", errors="replace")
            cline_out = z.read("EVIDENCE/cline-subagent.stdout.txt").decode("utf-8", errors="replace")
            cline_err = z.read("EVIDENCE/cline-subagent.stderr.txt").decode("utf-8", errors="replace")
            hermes_err = z.read("EVIDENCE/hermes-probe.stderr.txt").decode("utf-8", errors="replace")
            before = json.loads(z.read("PROTECTED_BEFORE.json"))
            after = json.loads(z.read("PROTECTED_AFTER.json"))
    except Exception as exc:
        receipt.update({"classification": "V414_EVIDENCE_FAIL", "error": repr(exc)})
        return receipt

    stages = result.get("stages") or {}
    workspace = stages.get("workspace_full_regression") or {}
    hermes = stages.get("hermes_offline_probe") or {}
    cline = stages.get("cline_agents_squad") or {}
    checks = {
        "schema": result.get("schema") == "echo-factory-v4.1.4-crlf-evidence-parser-resume",
        "status_incomplete": result.get("status") == "INCOMPLETE",
        "goal_false": result.get("GOAL_ACHIEVED") is False,
        "protected_exact": before == after and result.get("protected_unchanged") is True,
        "workspace_439_pass": (
            workspace.get("classification") == "WORKSPACE_FULL_REGRESSION_PASS_ISOLATED_DEPS"
            and workspace.get("tests_run") == 439
            and workspace.get("expected_tests") == 439
            and workspace.get("suite_exit") == 0
            and workspace.get("failed_modules") == []
        ),
        "hermes_expected_windows_failure": (
            hermes.get("classification") == "OFFLINE_PROBE_FAIL"
            and hermes.get("exit_code") == 1
            and "WinError 10106" in hermes_err
            and "asyncio" in hermes_err
            and "_overlapped" in hermes_err
        ),
        "cline_partial_runtime": (
            cline.get("classification") == "RUNTIME_FAIL"
            and cline.get("runtime_executed") is True
            and cline.get("child_session_started") is True
            and cline.get("handoff_roundtrip") is True
            and cline.get("handoff_traversal_rejected") is True
            and cline.get("child_secret_verified") is False
            and "SUBAGENT_STARTED:" in cline_out
            and "SUBAGENT_STATUS:running" in cline_out
            and "SUBAGENT_TIMEOUT" in cline_err
        ),
        "ram_pre_pass": (stages.get("ram_pre_cline") or {}).get("classification") == "RAM_LIFECYCLE_PASS",
        "ram_post_pass": (stages.get("ram_post_cline") or {}).get("classification") == "RAM_LIFECYCLE_PASS",
        "summary_consistent": "Installed Workspace regression: WORKSPACE_FULL_REGRESSION_PASS_ISOLATED_DEPS (439 tests)" in summary,
    }
    receipt.update({
        "classification": "V414_TWO_RUNTIME_BLOCKERS_CERTIFIED" if all(checks.values()) else "V414_EVIDENCE_FAIL",
        "checks": checks,
        "workspace_regression": workspace,
        "hermes_preserved": {
            "classification": hermes.get("classification"),
            "exit_code": hermes.get("exit_code"),
            "windows_error_10106": "WinError 10106" in hermes_err,
        },
        "cline_agents_squad_preserved": {
            "classification": "PARTIAL_RUNTIME_PRESERVED",
            "child_session_started": cline.get("child_session_started"),
            "handoff_roundtrip": cline.get("handoff_roundtrip"),
            "handoff_traversal_rejected": cline.get("handoff_traversal_rejected"),
            "child_secret_verified": cline.get("child_secret_verified"),
            "background_child_completion": "UNRESOLVED",
        },
    })
    return receipt


def locate_v412_return() -> tuple[Path, Path]:
    z = ROOT / V412_RETURN_NAME
    s = ROOT / (V412_RETURN_NAME + ".sha256")
    if not z.is_file():
        raise FileNotFoundError(f"Missing preserved V4.1.2 return: {z}")
    if not s.is_file():
        raise FileNotFoundError(f"Missing V4.1.2 sidecar: {s}")
    return z, s


def certify_preserved_v412_workspace_failure(
    zip_path: Path,
    sidecar: Path,
) -> dict[str, Any]:
    side = verify_sidecar(zip_path, sidecar)
    manifest = verify_zip_member_manifest(zip_path)
    receipt: dict[str, Any] = {
        "sidecar": side,
        "manifest": manifest,
        "runtime_rerun": False,
    }
    if not side.get("verified") or not manifest.get("verified"):
        receipt["classification"] = "V412_EVIDENCE_FAIL"
        return receipt
    try:
        with zipfile.ZipFile(zip_path) as z:
            result = json.loads(z.read("RESULT.json"))
            regression = json.loads(z.read("WORKSPACE_REGRESSION.json"))
            before = json.loads(z.read("PROTECTED_BEFORE.json"))
            after = json.loads(z.read("PROTECTED_AFTER.json"))
            suite_text = z.read("EVIDENCE/workspace-full-regression.stdout.txt").decode("utf-8", errors="replace")
            verify_text = z.read("EVIDENCE/workspace-release-verify.stdout.txt").decode("utf-8", errors="replace")
    except Exception as e:
        receipt.update({"classification": "V412_EVIDENCE_FAIL", "error": repr(e)})
        return receipt

    try:
        verify_payload = json.loads(verify_text)
    except Exception:
        verify_payload = {}
    modules = _module_results(suite_text)
    failed = [x for x in modules if x["returncode"] != 0 or x["timed_out"]]
    stage = (result.get("stages") or {}).get("workspace_full_regression") or {}
    root_stage = (result.get("stages") or {}).get("workspace_root_resolution") or {}
    checks = {
        "schema": result.get("schema") == "echo-factory-v4.1.2-workspace-root-resume",
        "status": result.get("status") == "BLOCKED_WORKSPACE_REGRESSION",
        "goal_false": result.get("GOAL_ACHIEVED") is False,
        "root_resolved": root_stage.get("classification") == "WORKSPACE_ROOT_RESOLVED",
        "release_verified": verify_payload.get("verified") is True,
        "regression_failed": stage.get("classification") == "WORKSPACE_REGRESSION_FAIL",
        "suite_exit_one": stage.get("suite_exit") == 1,
        "tests_378": stage.get("tests_run") == 378,
        "workspace_unchanged": stage.get("workspace_unchanged_during_suite") is True,
        "one_failed_module": len(failed) == 1 and failed[0]["name"] == "test_echo_autonomous_device.py",
        "pil_missing": "ModuleNotFoundError: No module named 'PIL'" in suite_text,
        "no_timeout": not any(x["timed_out"] for x in modules),
        "protected_exact": before == after,
    }
    receipt.update({
        "classification": "V412_WORKSPACE_DEPENDENCY_GAP_CERTIFIED" if all(checks.values()) else "V412_EVIDENCE_FAIL",
        "checks": checks,
        "workspace_root": root_stage.get("selected"),
        "release_manifest_sha256": verify_payload.get("manifest_sha256"),
        "release_id": verify_payload.get("release_id"),
        "prior_tests_run": stage.get("tests_run"),
        "failed_modules": failed,
        "missing_import": "PIL" if checks["pil_missing"] else None,
    })
    return receipt


def prepare_workspace_dependency_overlay(
    run_root: Path,
    workspace_root: Path,
    prior: dict[str, Any],
) -> dict[str, Any]:
    if prior.get("classification") != "V412_WORKSPACE_DEPENDENCY_GAP_CERTIFIED":
        return {"classification": "WORKSPACE_DEPENDENCY_OVERLAY_BLOCKED", "reason": "preserved V4.1.2 dependency-gap evidence not certified"}

    modules = tuple(WORKSPACE_VISUAL_DEPENDENCIES)
    host_before = _python_import_probe(sys.executable, modules, cwd=workspace_root)
    missing = [
        name for name in modules
        if not (host_before.get("modules") or {}).get(name, {}).get("available", False)
    ]
    # The preserved failure specifically proves PIL missing. Refuse to paper over a
    # changed environment where the original blocker is no longer reproducible.
    if "PIL" not in missing:
        return {
            "classification": "WORKSPACE_DEPENDENCY_OVERLAY_BLOCKED",
            "reason": "Preserved failure was missing PIL but current base Python no longer reproduces it; re-baseline required.",
            "host_before": host_before,
        }
    unknown = sorted(set(missing).difference(WORKSPACE_VISUAL_DEPENDENCIES))
    if unknown:
        return {
            "classification": "WORKSPACE_DEPENDENCY_OVERLAY_BLOCKED",
            "reason": f"unallowlisted missing imports: {unknown}",
            "host_before": host_before,
        }

    deps_dir = run_root / "WORKSPACE_TEST_DEPS"
    wheels_dir = run_root / "WORKSPACE_TEST_WHEELS"
    deps_dir.mkdir()
    wheels_dir.mkdir()
    specs = [WORKSPACE_VISUAL_DEPENDENCIES[name] for name in missing]
    report_path = run_root / "EVIDENCE" / "workspace-dependency-pip-report.json"
    cmd = [
        sys.executable, "-m", "pip", "install",
        "--disable-pip-version-check", "--no-input",
        "--only-binary=:all:", "--no-deps",
        "--target", str(deps_dir),
        "--report", str(report_path),
        *specs,
    ]
    install = run_streamed(
        cmd,
        cwd=run_root,
        out_path=run_root / "EVIDENCE" / "workspace-dependency-install.stdout.txt",
        err_path=run_root / "EVIDENCE" / "workspace-dependency-install.stderr.txt",
        timeout=1200,
        label="WORKSPACE-DEPS",
        interesting_prefixes=("Collecting ", "Downloading ", "Installing ", "Successfully installed"),
    )
    if install["exit_code"] != 0 or install["timed_out"]:
        return {
            "classification": "WORKSPACE_DEPENDENCY_OVERLAY_BLOCKED",
            "reason": "isolated exact-pinned dependency install failed",
            "missing_imports": missing,
            "requested_specs": specs,
            "install_exit": install["exit_code"],
            "install_timed_out": install["timed_out"],
            "host_before": host_before,
        }

    env = _overlay_env(deps_dir)
    overlay_probe = _python_import_probe(sys.executable, modules, cwd=workspace_root, env=env)
    host_after = _python_import_probe(sys.executable, modules, cwd=workspace_root)
    all_overlay_available = all(
        (overlay_probe.get("modules") or {}).get(name, {}).get("available", False)
        for name in modules
    )
    host_unchanged = host_before == host_after
    fingerprint = _tree_fingerprint(deps_dir)

    pip_report = None
    if report_path.is_file():
        try:
            pip_report = json.loads(report_path.read_text(encoding="utf-8"))
        except Exception:
            pip_report = None
    download_records = []
    if isinstance(pip_report, dict):
        for item in pip_report.get("install", []):
            meta = item.get("metadata") or {}
            info = item.get("download_info") or {}
            download_records.append({
                "name": meta.get("name"),
                "version": meta.get("version"),
                "url": info.get("url"),
                "archive_info": info.get("archive_info"),
            })

    passed = all_overlay_available and host_unchanged and fingerprint["file_count"] > 0
    return {
        "classification": "WORKSPACE_DEPENDENCY_OVERLAY_PASS" if passed else "WORKSPACE_DEPENDENCY_OVERLAY_BLOCKED",
        "acceptance_only": True,
        "global_install": False,
        "workspace_mutation": False,
        "dependency_dir": str(deps_dir),
        "missing_imports": missing,
        "requested_specs": specs,
        "host_before": host_before,
        "overlay_probe": overlay_probe,
        "host_after": host_after,
        "host_unchanged": host_unchanged,
        "overlay_tree": fingerprint,
        "pip_download_records": download_records,
    }


def derive_expected_workspace_test_count(
    workspace_root: Path,
    prior: dict[str, Any],
) -> dict[str, Any]:
    failed_file = workspace_root / "tests" / "test_echo_autonomous_device.py"
    if not failed_file.is_file():
        return {"classification": "TEST_COUNT_DERIVATION_BLOCKED", "reason": "failed module source missing"}
    source_tests = _static_test_function_count(failed_file)
    prior_tests = int(prior.get("prior_tests_run") or 0)
    # unittest represented the import failure as one synthetic _FailedTest.
    expected = prior_tests - 1 + source_tests
    return {
        "classification": "TEST_COUNT_DERIVED",
        "prior_reported_tests": prior_tests,
        "synthetic_import_failure_tests": 1,
        "failed_module_static_tests": source_tests,
        "expected_full_suite_tests": expected,
        "failed_module_sha256": sha256_file(failed_file),
    }


def run_workspace_regression_with_overlay(
    run_root: Path,
    workspace_root: Path,
    overlay: dict[str, Any],
    count_receipt: dict[str, Any],
    prior: dict[str, Any],
) -> dict[str, Any]:
    if overlay.get("classification") != "WORKSPACE_DEPENDENCY_OVERLAY_PASS":
        return {"classification": "WORKSPACE_REGRESSION_BLOCKED", "reason": "dependency overlay not ready"}
    expected = int(count_receipt.get("expected_full_suite_tests") or 0)
    if count_receipt.get("classification") != "TEST_COUNT_DERIVED" or expected <= 0:
        return {"classification": "WORKSPACE_REGRESSION_BLOCKED", "reason": "expected current test count could not be derived"}

    before = protected_snapshot().get("workspace")
    deps_dir = Path(str(overlay["dependency_dir"]))
    env = _overlay_env(deps_dir)
    log("Workspace regression gate: exact release verification under acceptance overlay environment")
    verify = run_capture(
        [sys.executable, "main.py", "verify-release", "--root", str(workspace_root)],
        cwd=workspace_root, timeout=300, env=env,
    )
    (run_root / "EVIDENCE" / "workspace-release-verify-overlay.stdout.txt").write_text(verify["stdout"], encoding="utf-8")
    (run_root / "EVIDENCE" / "workspace-release-verify-overlay.stderr.txt").write_text(verify["stderr"], encoding="utf-8")
    if verify["exit_code"] != 0:
        return {
            "classification": "WORKSPACE_REGRESSION_FAIL",
            "phase": "verify-release-overlay",
            "exit_code": verify["exit_code"],
        }
    try:
        verify_payload = json.loads(verify["stdout"])
    except Exception:
        verify_payload = {}
    if verify_payload.get("manifest_sha256") != prior.get("release_manifest_sha256"):
        return {
            "classification": "WORKSPACE_REGRESSION_FAIL",
            "phase": "release-drift",
            "expected_manifest_sha256": prior.get("release_manifest_sha256"),
            "actual_manifest_sha256": verify_payload.get("manifest_sha256"),
        }

    log(f"Workspace regression gate: running COMPLETE isolated suite; exact expected count from preserved failure + source = {expected}")
    suite = run_streamed(
        [sys.executable, "main.py", "self-test", "--start-dir", str(workspace_root / "tests")],
        cwd=workspace_root,
        out_path=run_root / "EVIDENCE" / "workspace-full-regression-overlay.stdout.txt",
        err_path=run_root / "EVIDENCE" / "workspace-full-regression-overlay.stderr.txt",
        timeout=5400,
        label="WORKSPACE-REGRESSION",
        env=env,
        interesting_prefixes=("MODULE RESULT:", "Ran ", "FAILED", "OK"),
    )
    tests_run = parse_test_count(suite["stdout"])
    modules = _module_results(suite["stdout"])
    failed_modules = [x for x in modules if x["returncode"] != 0 or x["timed_out"]]
    host_after_suite = _python_import_probe(sys.executable, tuple(WORKSPACE_VISUAL_DEPENDENCIES), cwd=workspace_root)
    after = protected_snapshot().get("workspace")
    unchanged = before == after
    host_still_unchanged = host_after_suite == overlay.get("host_before")
    passed = (
        suite["exit_code"] == 0
        and not suite["timed_out"]
        and tests_run == expected
        and not failed_modules
        and unchanged
        and host_still_unchanged
    )
    return {
        "classification": "WORKSPACE_FULL_REGRESSION_PASS_ISOLATED_DEPS" if passed else "WORKSPACE_REGRESSION_FAIL",
        "acceptance_overlay_used": True,
        "host_dependency_gap_remains": True,
        "release_verify_exit": verify["exit_code"],
        "release_manifest_sha256": verify_payload.get("manifest_sha256"),
        "expected_tests": expected,
        "tests_run": tests_run,
        "module_count": len(modules),
        "failed_modules": failed_modules,
        "suite_exit": suite["exit_code"],
        "timed_out": suite["timed_out"],
        "duration_seconds": suite["duration_seconds"],
        "workspace_unchanged_during_suite": unchanged,
        "host_python_unchanged": host_still_unchanged,
        "workspace_root": str(workspace_root),
        "workspace_before": before,
        "workspace_after": after,
    }



def parse_test_count(output: str) -> int:
    matches = re.findall(r"Ran\s+(\d+)\s+tests?\s+in", output)
    return int(matches[-1]) if matches else 0


def run_workspace_regression(run_root: Path, workspace_root: Path) -> dict[str, Any]:
    if not _has_workspace_shape(workspace_root):
        return {"classification": "WORKSPACE_REGRESSION_BLOCKED", "reason": "resolved Workspace root lost required executable shape"}
    before = protected_snapshot().get("workspace")
    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONHASHSEED"] = "0"
    log("Workspace regression gate: release verification")
    verify = run_capture([sys.executable, "main.py", "verify-release", "--root", str(workspace_root)], cwd=workspace_root, timeout=300, env=env)
    (run_root / "EVIDENCE" / "workspace-release-verify.stdout.txt").write_text(verify["stdout"], encoding="utf-8")
    (run_root / "EVIDENCE" / "workspace-release-verify.stderr.txt").write_text(verify["stderr"], encoding="utf-8")
    if verify["exit_code"] != 0:
        return {
            "classification": "WORKSPACE_REGRESSION_FAIL",
            "phase": "verify-release",
            "exit_code": verify["exit_code"],
            "stderr_tail": verify["stderr"][-1600:],
        }
    log("Workspace regression gate: running the installed Workspace's COMPLETE isolated test suite")
    suite = run_streamed(
        [sys.executable, "main.py", "self-test", "--start-dir", str(workspace_root / "tests")],
        cwd=workspace_root,
        out_path=run_root / "EVIDENCE" / "workspace-full-regression.stdout.txt",
        err_path=run_root / "EVIDENCE" / "workspace-full-regression.stderr.txt",
        timeout=5400,
        label="WORKSPACE-REGRESSION",
        env=env,
        interesting_prefixes=("MODULE RESULT:", "Ran ", "FAILED", "OK"),
    )
    tests_run = parse_test_count(suite["stdout"])
    after = protected_snapshot().get("workspace")
    unchanged = before == after
    passed = suite["exit_code"] == 0 and not suite["timed_out"] and tests_run > 0 and unchanged
    return {
        "classification": "WORKSPACE_FULL_REGRESSION_PASS" if passed else "WORKSPACE_REGRESSION_FAIL",
        "release_verify_exit": verify["exit_code"],
        "tests_run": tests_run,
        "suite_exit": suite["exit_code"],
        "timed_out": suite["timed_out"],
        "duration_seconds": suite["duration_seconds"],
        "workspace_unchanged_during_suite": unchanged,
        "workspace_root": str(workspace_root),
        "workspace_before": before,
        "workspace_after": after,
    }


def run_package_selftest(package_root: Path, run_root: Path) -> dict[str, Any]:
    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    r = run_streamed(
        [sys.executable, str(package_root / "SELFTEST.py")],
        cwd=package_root,
        out_path=run_root / "EVIDENCE" / "package-selftest.stdout.txt",
        err_path=run_root / "EVIDENCE" / "package-selftest.stderr.txt",
        timeout=600,
        label="PACKAGE-SELFTEST",
        env=env,
        interesting_prefixes=("MODULE RESULT:", "Ran ", "OK", "FAILED", "PACKAGE MANIFEST"),
    )
    tests_run = parse_test_count(r["stdout"])
    return {
        "classification": "PACKAGE_SELFTEST_PASS" if r["exit_code"] == 0 and tests_run > 0 else "PACKAGE_SELFTEST_FAIL",
        "tests_run": tests_run,
        "exit_code": r["exit_code"],
        "timed_out": r["timed_out"],
        "duration_seconds": r["duration_seconds"],
    }


def make_manifest(run_root: Path, files: list[Path]) -> dict[str, str]:
    return {
        p.relative_to(run_root).as_posix(): sha256_file(p)
        for p in sorted(files, key=lambda p: p.as_posix())
        if p.is_file()
    }


def package_return(run_root: Path) -> tuple[Path, Path]:
    out = ROOT / V417_RETURN_NAME
    side = ROOT / (V417_RETURN_NAME + ".sha256")
    if out.exists():
        out.unlink()
    if side.exists():
        side.unlink()
    evidence_files = [p for p in (run_root / "EVIDENCE").rglob("*") if p.is_file()]
    adapter_files = [
        p for p in (run_root / "ADAPTERS").rglob("*")
        if p.is_file() and "__pycache__" not in p.parts and p.suffix not in {".pyc", ".pyo"}
    ] if (run_root / "ADAPTERS").is_dir() else []
    base_names = [
        "RESULT.json",
        "SUMMARY.txt",
        "PROTECTED_BEFORE.json",
        "PROTECTED_AFTER.json",
        "BASELINE_CERTIFICATION.json",
        "V412_BASELINE_CERTIFICATION.json",
        "V415_BASELINE_CERTIFICATION.json",
        "V416_BASELINE_CERTIFICATION.json",
        "WORKSPACE_ROOT_RESOLUTION.json",
        "WORKSPACE_DEPENDENCY_OVERLAY.json",
        "WORKSPACE_TEST_COUNT_DERIVATION.json",
        "DONOR_SOURCES.json",
        "WORKSPACE_REGRESSION.json",
    ]
    files = [run_root / n for n in base_names if (run_root / n).is_file()] + evidence_files + adapter_files
    manifest = make_manifest(run_root, files)
    write_json(run_root / "EVIDENCE_MANIFEST.json", manifest)
    files.append(run_root / "EVIDENCE_MANIFEST.json")
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as z:
        for p in files:
            z.write(p, p.relative_to(run_root).as_posix())
    digest = sha256_file(out)
    side.write_text(f"{digest}  {out.name}\n", encoding="ascii")
    return out, side


def _write_terminal_result(run_root: Path, result: dict[str, Any], summary_lines: list[str]) -> tuple[Path, Path]:
    write_json(run_root / "RESULT.json", result)
    (run_root / "SUMMARY.txt").write_text("\n".join(summary_lines) + "\n", encoding="utf-8")
    return package_return(run_root)


def main() -> int:
    package_root = Path(__file__).resolve().parent
    ROOT.mkdir(parents=True, exist_ok=True)
    stamp = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    run_root = ROOT / f"FACTORY_V4_1_7_{stamp}_{uuid.uuid4().hex[:8]}"
    (run_root / "EVIDENCE").mkdir(parents=True)
    (run_root / "DONORS").mkdir(parents=True)
    (ROOT / "LATEST_FACTORY_V4_1_7_RUN.txt").write_text(str(run_root), encoding="utf-8")

    result: dict[str, Any] = {
        "schema": SCHEMA,
        "run_root": str(run_root),
        "model": MODEL,
        "GOAL_ACHIEVED": False,
        "stages": {},
    }
    before = protected_snapshot()
    write_json(run_root / "PROTECTED_BEFORE.json", before)
    log("Factory V4.1.7 Hermes offline tokenizer-cache closure started")

    log("Stage 1/9: package offline regression suite")
    pkg_test = run_package_selftest(package_root, run_root)
    result["stages"]["package_selftest"] = pkg_test
    log(f"Package self-tests: {pkg_test.get('classification')} ({pkg_test.get('tests_run', 0)} tests)")
    if pkg_test.get("classification") != "PACKAGE_SELFTEST_PASS":
        result["status"] = "BLOCKED_PACKAGE_SELFTEST"
        result["finished"] = dt.datetime.now().isoformat()
        write_json(run_root / "PROTECTED_AFTER.json", protected_snapshot())
        out, side = _write_terminal_result(run_root, result, ["FACTORY V4.1.7", "", "BLOCKED: package regression suite failed."])
        log(f"Return ZIP: {out}"); log(f"SHA sidecar: {side}")
        return 31

    log("Stage 2/9: resolve exact current Workspace executable root")
    workspace_root, workspace_resolution = resolve_workspace_root(run_root)
    result["stages"]["workspace_root_resolution"] = workspace_resolution
    log(f"Workspace root resolution: {workspace_resolution.get('classification')}")
    if workspace_root is None:
        result["status"] = "BLOCKED_WORKSPACE_ROOT_RESOLUTION"
        result["finished"] = dt.datetime.now().isoformat()
        write_json(run_root / "PROTECTED_AFTER.json", protected_snapshot())
        out, side = _write_terminal_result(run_root, result, ["FACTORY V4.1.7", "", "BLOCKED: exact current Workspace executable root could not be resolved safely."])
        log(f"Return ZIP: {out}"); log(f"SHA sidecar: {side}")
        return 32

    log("Stage 3/9: derive and prepare exact 439-test Workspace acceptance overlay")
    try:
        v412_zip, v412_side = locate_v412_return()
        v412_cert = certify_preserved_v412_workspace_failure(v412_zip, v412_side)
    except Exception as e:
        v412_cert = {"classification": "V412_EVIDENCE_FAIL", "error": repr(e)}
    result["stages"]["v412_baseline_certification"] = v412_cert
    write_json(run_root / "V412_BASELINE_CERTIFICATION.json", v412_cert)
    if v412_cert.get("classification") != "V412_WORKSPACE_DEPENDENCY_GAP_CERTIFIED":
        result["status"] = "BLOCKED_V412_EVIDENCE"
        result["finished"] = dt.datetime.now().isoformat()
        write_json(run_root / "PROTECTED_AFTER.json", protected_snapshot())
        out, side = _write_terminal_result(run_root, result, ["FACTORY V4.1.7", "", "BLOCKED: preserved V4.1.2 dependency-gap evidence failed certification."])
        log(f"Return ZIP: {out}"); log(f"SHA sidecar: {side}")
        return 33

    count_receipt = derive_expected_workspace_test_count(workspace_root, v412_cert)
    result["stages"]["workspace_test_count"] = count_receipt
    write_json(run_root / "WORKSPACE_TEST_COUNT_DERIVATION.json", count_receipt)
    overlay = prepare_workspace_dependency_overlay(run_root, workspace_root, v412_cert)
    result["stages"]["workspace_dependency_overlay"] = overlay
    write_json(run_root / "WORKSPACE_DEPENDENCY_OVERLAY.json", overlay)
    if count_receipt.get("classification") != "TEST_COUNT_DERIVED" or count_receipt.get("expected_full_suite_tests") != 439:
        result["status"] = "BLOCKED_TEST_COUNT_DERIVATION"
        result["finished"] = dt.datetime.now().isoformat()
        write_json(run_root / "PROTECTED_AFTER.json", protected_snapshot())
        out, side = _write_terminal_result(run_root, result, ["FACTORY V4.1.7", "", "BLOCKED: exact 439-test Workspace count could not be derived."])
        log(f"Return ZIP: {out}"); log(f"SHA sidecar: {side}")
        return 34
    if overlay.get("classification") != "WORKSPACE_DEPENDENCY_OVERLAY_PASS":
        result["status"] = "BLOCKED_WORKSPACE_DEPENDENCY_OVERLAY"
        result["finished"] = dt.datetime.now().isoformat()
        write_json(run_root / "PROTECTED_AFTER.json", protected_snapshot())
        out, side = _write_terminal_result(run_root, result, ["FACTORY V4.1.7", "", "BLOCKED: isolated Workspace dependency overlay failed."])
        log(f"Return ZIP: {out}"); log(f"SHA sidecar: {side}")
        return 35

    log("Stage 4/9: run COMPLETE current Workspace regression suite (exactly 439 tests)")
    workspace_reg = run_workspace_regression_with_overlay(run_root, workspace_root, overlay, count_receipt, v412_cert)
    result["stages"]["workspace_full_regression"] = workspace_reg
    write_json(run_root / "WORKSPACE_REGRESSION.json", workspace_reg)
    log(f"Workspace regression: {workspace_reg.get('classification')} ({workspace_reg.get('tests_run', 0)}/439 tests)")
    if not (
        workspace_reg.get("classification") == "WORKSPACE_FULL_REGRESSION_PASS_ISOLATED_DEPS"
        and workspace_reg.get("tests_run") == 439
        and workspace_reg.get("expected_tests") == 439
        and workspace_reg.get("suite_exit") == 0
        and workspace_reg.get("failed_modules") == []
    ):
        result["status"] = "BLOCKED_WORKSPACE_REGRESSION"
        result["finished"] = dt.datetime.now().isoformat()
        write_json(run_root / "PROTECTED_AFTER.json", protected_snapshot())
        out, side = _write_terminal_result(run_root, result, ["FACTORY V4.1.7", "", "BLOCKED: complete 439-test Workspace regression gate failed."])
        log(f"Return ZIP: {out}"); log(f"SHA sidecar: {side}")
        return 36

    log("Stage 5/9: certify sealed V4.1.6 and preserve Cline runtime PASS + exact tokenizer-cache blocker")
    try:
        v416_zip, v416_side = locate_v416_return()
        v416_cert = certify_preserved_v416(v416_zip, v416_side)
    except Exception as e:
        v416_cert = {"classification": "V416_EVIDENCE_FAIL", "error": repr(e)}
    result["stages"]["v416_baseline_certification"] = v416_cert
    write_json(run_root / "V416_BASELINE_CERTIFICATION.json", v416_cert)
    log(f"V4.1.6 certification: {v416_cert.get('classification')}")
    if v416_cert.get("classification") != "V416_TOKENIZER_CACHE_BLOCKER_CERTIFIED":
        result["status"] = "BLOCKED_V416_EVIDENCE"
        result["finished"] = dt.datetime.now().isoformat()
        write_json(run_root / "PROTECTED_AFTER.json", protected_snapshot())
        out, side = _write_terminal_result(run_root, result, ["FACTORY V4.1.7", "", "BLOCKED: sealed V4.1.6 evidence failed certification."])
        log(f"Return ZIP: {out}"); log(f"SHA sidecar: {side}")
        return 37

    log("Stage 6/9: fresh exact-pin Hermes checkout + exact tokenizer fixture + Windows adapter + offline probe")
    sources: dict[str, Any] = {}
    try:
        hermes, hermes_source = ensure_hermes_probe_checkout(run_root / "DONORS")
        sources["hermes"] = {"path": str(hermes), **hermes_source}
        hermes_result = hermes_probe(hermes, run_root)
    except Exception as e:
        hermes_result = {"classification": "OFFLINE_PROBE_FAIL", "error": repr(e), "model_calls": 0, "runtime_delegation_claim": False}
        sources["hermes"] = {"error": repr(e), "sha": PINS["hermes"][1]}
    result["stages"]["hermes_offline_probe"] = hermes_result
    write_json(run_root / "DONOR_SOURCES.json", sources)
    log(f"Hermes probe: {hermes_result.get('classification')}")

    log("Stage 7/9: verify tokenizer offline cache + adapter compile + Windows asyncio/home preflight")
    tokenizer_cache = hermes_result.get("tokenizer_cache") or {}
    adapter_compile = hermes_result.get("adapter_compile") or {}
    env_preflight = hermes_result.get("windows_env_preflight") or {}
    tokenizer_ok = (
        tokenizer_cache.get("classification") == "TOKENIZER_OFFLINE_CACHE_PASS"
        and tokenizer_cache.get("cache_key_valid") is True
        and tokenizer_cache.get("cache_bytes_valid") is True
        and tokenizer_cache.get("offline_preflight_pass") is True
        and tokenizer_cache.get("expected_sha256") == TIKTOKEN_O200K_SHA256
    )
    compile_ok = adapter_compile.get("classification") == "PY_COMPILE_PASS"
    preflight_ok = env_preflight.get("passed") is True and env_preflight.get("exit_code") == 0
    log(
        f"Hermes tokenizer cache: {'PASS' if tokenizer_ok else 'FAIL'} | "
        f"adapter compile: {adapter_compile.get('classification')} | Windows env preflight: {preflight_ok}"
    )

    log("Stage 8/9: require official Hermes delegation-schema offline probe PASS")
    hermes_ok = (
        hermes_result.get("classification") == "OFFLINE_PROBE_PASS_WINDOWS_ADAPTER"
        and hermes_result.get("receipt_valid") is True
        and hermes_result.get("model_calls") == 0
        and hermes_result.get("runtime_delegation_claim") is False
        and tokenizer_ok
        and compile_ok
        and preflight_ok
        and (hermes_result.get("windows_adapter") or {}).get("donor_unchanged") is True
        and (hermes_result.get("windows_adapter") or {}).get("literal_backslash_n_in_inserted_block") is False
        and (hermes_result.get("windows_adapter") or {}).get("ast_parse_pass") is True
    )

    log("Stage 9/9: verify exact protected state and seal result")
    after = protected_snapshot()
    write_json(run_root / "PROTECTED_AFTER.json", after)
    protected = before == after
    result["protected_unchanged"] = protected

    goal = all([
        pkg_test.get("classification") == "PACKAGE_SELFTEST_PASS",
        workspace_resolution.get("classification") == "WORKSPACE_ROOT_RESOLVED",
        count_receipt.get("expected_full_suite_tests") == 439,
        overlay.get("classification") == "WORKSPACE_DEPENDENCY_OVERLAY_PASS",
        workspace_reg.get("classification") == "WORKSPACE_FULL_REGRESSION_PASS_ISOLATED_DEPS",
        workspace_reg.get("tests_run") == 439,
        v416_cert.get("classification") == "V416_TOKENIZER_CACHE_BLOCKER_CERTIFIED",
        (v416_cert.get("cline_builtin_spawn") or {}).get("classification") == "RUNTIME_PASS_PRESERVED_EVIDENCE",
        tokenizer_ok,
        compile_ok,
        preflight_ok,
        hermes_ok,
        protected,
    ])
    result["GOAL_ACHIEVED"] = goal
    result["status"] = "COMPLETE" if goal else "INCOMPLETE"
    result["finished"] = dt.datetime.now().isoformat()
    summary = [
        "FACTORY V4.1.7 HERMES OFFLINE TOKENIZER-CACHE CLOSURE",
        "======================================================",
        f"Status: {result['status']}",
        f"GOAL_ACHIEVED: {goal}",
        f"Package self-tests: {pkg_test.get('classification')} ({pkg_test.get('tests_run', 0)} tests)",
        f"Workspace root: {workspace_resolution.get('selected')}",
        f"Workspace regression: {workspace_reg.get('classification')} ({workspace_reg.get('tests_run', 0)}/439)",
        f"V4.1.6 sealed evidence: {v416_cert.get('classification')}",
        f"Cline createSpawnAgentTool: {(v416_cert.get('cline_builtin_spawn') or {}).get('classification')} (NO RERUN)",
        f"Hermes tokenizer offline cache: {tokenizer_cache.get('classification')}",
        f"Hermes generated adapter py_compile: {adapter_compile.get('classification')}",
        f"Hermes Windows asyncio preflight: {'PASS' if preflight_ok else 'FAIL'}",
        f"Hermes official offline delegation-schema probe: {hermes_result.get('classification')}",
        f"Echo + Workspace exact protected state unchanged: {protected}",
        "",
        "No Pi, Claude, Clawd, Cline canary, Cline agents-squad, or Cline built-in spawn runtime is rerun.",
        "Hermes remains an OFFLINE schema/tool-assembly probe only; this run does not claim live Hermes child inference.",
        "The generated Windows adapter must AST-parse and py_compile before its first execution.",
        "The exact o200k_base tokenizer asset is hash-verified and seeded only under this run before the official no-network probe boundary.",
    ]
    out, side = _write_terminal_result(run_root, result, summary)
    log(f"V4.1.7 finished: {result['status']}")
    log(f"Return ZIP: {out}")
    log(f"SHA sidecar: {side}")
    log(f"GOAL_ACHIEVED: {goal}")
    return 0 if goal else 20


if __name__ == "__main__":
    raise SystemExit(main())
