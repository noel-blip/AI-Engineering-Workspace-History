from __future__ import annotations

import ctypes
import csv
import io
import json
import os
import platform
import shutil
import subprocess
import threading
import time
from pathlib import Path
from typing import Any, Callable

from .util import append_jsonl, now_iso, run_cmd


class MEMORYSTATUSEX(ctypes.Structure):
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


class FILETIME(ctypes.Structure):
    _fields_ = [("dwLowDateTime", ctypes.c_uint32), ("dwHighDateTime", ctypes.c_uint32)]


def _filetime_int(value: FILETIME) -> int:
    return (value.dwHighDateTime << 32) | value.dwLowDateTime


_cpu_prev: tuple[int, int, int] | None = None


def cpu_percent() -> float | None:
    global _cpu_prev
    if os.name != "nt":
        try:
            load = os.getloadavg()[0]
            cpus = os.cpu_count() or 1
            return max(0.0, min(100.0, load * 100.0 / cpus))
        except Exception:
            return None
    idle = FILETIME(); kernel = FILETIME(); user = FILETIME()
    if not ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user)):
        return None
    cur = (_filetime_int(idle), _filetime_int(kernel), _filetime_int(user))
    if _cpu_prev is None:
        _cpu_prev = cur
        return None
    pi, pk, pu = _cpu_prev
    _cpu_prev = cur
    idle_delta = cur[0] - pi
    total_delta = (cur[1] - pk) + (cur[2] - pu)
    if total_delta <= 0:
        return None
    busy = max(0.0, min(1.0, 1.0 - idle_delta / total_delta))
    return round(busy * 100.0, 2)


def memory_snapshot() -> dict[str, Any]:
    if os.name == "nt":
        s = MEMORYSTATUSEX(); s.dwLength = ctypes.sizeof(s)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(s)):
            return {
                "total_phys": int(s.ullTotalPhys),
                "avail_phys": int(s.ullAvailPhys),
                "used_phys": int(s.ullTotalPhys - s.ullAvailPhys),
                "load_percent": int(s.dwMemoryLoad),
                "total_pagefile": int(s.ullTotalPageFile),
                "avail_pagefile": int(s.ullAvailPageFile),
                "used_pagefile": int(s.ullTotalPageFile - s.ullAvailPageFile),
            }
    try:
        pages = os.sysconf("SC_PHYS_PAGES")
        psize = os.sysconf("SC_PAGE_SIZE")
        avail = os.sysconf("SC_AVPHYS_PAGES") * psize
        total = pages * psize
        return {
            "total_phys": int(total),
            "avail_phys": int(avail),
            "used_phys": int(total - avail),
            "load_percent": round((total - avail) * 100 / total, 1),
        }
    except Exception:
        return {}


def disk_snapshot(path: Path) -> dict[str, Any]:
    try:
        d = shutil.disk_usage(path)
        return {"total": d.total, "used": d.used, "free": d.free}
    except Exception:
        return {}


def powershell_json(script: str, timeout: float = 20) -> Any:
    if os.name != "nt" or not shutil.which("powershell"):
        return None
    try:
        p = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", script],
            capture_output=True,
            text=True,
            errors="replace",
            timeout=timeout,
        )
        if p.returncode != 0 or not p.stdout.strip():
            return None
        return json.loads(p.stdout)
    except Exception:
        return None


def static_hardware_inventory() -> dict[str, Any]:
    out: dict[str, Any] = {
        "captured_utc": now_iso(),
        "platform": platform.platform(),
        "processor": platform.processor(),
        "cpu_count": os.cpu_count(),
        "memory": memory_snapshot(),
    }
    if os.name == "nt":
        out["cpu_cim"] = powershell_json(
            "Get-CimInstance Win32_Processor | Select-Object Name,NumberOfCores,NumberOfLogicalProcessors,MaxClockSpeed | ConvertTo-Json -Compress"
        )
        out["gpu_cim"] = powershell_json(
            "Get-CimInstance Win32_VideoController | Select-Object Name,AdapterRAM,DriverVersion,VideoProcessor | ConvertTo-Json -Compress"
        )
        out["os_cim"] = powershell_json(
            "Get-CimInstance Win32_OperatingSystem | Select-Object Caption,Version,BuildNumber,TotalVisibleMemorySize,FreePhysicalMemory | ConvertTo-Json -Compress"
        )
    try:
        out["ollama_version"] = run_cmd(["ollama", "--version"], timeout=20)
    except Exception as exc:
        out["ollama_version_error"] = f"{type(exc).__name__}: {exc}"
    return out


def ollama_process_snapshot() -> list[dict[str, Any]]:
    if os.name != "nt":
        return []
    try:
        p = subprocess.run(
            ["tasklist", "/FI", "IMAGENAME eq ollama.exe", "/FO", "CSV", "/NH"],
            capture_output=True,
            text=True,
            errors="replace",
            timeout=10,
        )
        rows: list[dict[str, Any]] = []
        for row in csv.reader(io.StringIO(p.stdout)):
            if len(row) < 5 or row[0].startswith("INFO:"):
                continue
            mem_text = row[4].replace(",", "").replace(" K", "").strip()
            try:
                mem_kib = int(mem_text)
            except Exception:
                mem_kib = None
            rows.append({"image": row[0], "pid": row[1], "session": row[2], "session_num": row[3], "mem_kib": mem_kib})
        return rows
    except Exception:
        return []


def resource_snapshot(root: Path, ollama_ps: Callable[[], Any] | None = None, include_expensive: bool = False) -> dict[str, Any]:
    row: dict[str, Any] = {
        "utc": now_iso(),
        "monotonic": time.monotonic(),
        "memory": memory_snapshot(),
        "cpu_percent": cpu_percent(),
        "disk": disk_snapshot(root),
    }
    if include_expensive:
        row["ollama_processes"] = ollama_process_snapshot()
    if ollama_ps is not None:
        try:
            row["ollama_ps"] = ollama_ps()
        except Exception as exc:
            row["ollama_ps_error"] = f"{type(exc).__name__}: {exc}"
    return row


class ResourceSampler:
    def __init__(
        self,
        output_path: Path,
        root: Path,
        ollama_ps: Callable[[], Any] | None = None,
        interval_s: float = 1.0,
    ) -> None:
        self.output_path = output_path
        self.root = root
        self.ollama_ps = ollama_ps
        self.interval_s = interval_s
        self.stop_event = threading.Event()
        self.thread: threading.Thread | None = None
        self.samples: list[dict[str, Any]] = []

    def start(self) -> None:
        self.thread = threading.Thread(target=self._run, name="resource-sampler", daemon=True)
        self.thread.start()

    def _run(self) -> None:
        i = 0
        while not self.stop_event.is_set():
            expensive = (i % 5 == 0)
            row = resource_snapshot(self.root, self.ollama_ps if expensive else None, include_expensive=expensive)
            self.samples.append(row)
            append_jsonl(self.output_path, row)
            i += 1
            self.stop_event.wait(self.interval_s)

    def stop(self) -> dict[str, Any]:
        self.stop_event.set()
        if self.thread:
            self.thread.join(timeout=3)
        mems = [s.get("memory", {}) for s in self.samples if s.get("memory")]
        loads = [float(m.get("load_percent", 0)) for m in mems if m.get("load_percent") is not None]
        avail = [int(m.get("avail_phys", 0)) for m in mems if m.get("avail_phys") is not None]
        cpus = [float(s["cpu_percent"]) for s in self.samples if s.get("cpu_percent") is not None]
        vram=[]
        for sample in self.samples:
            ps=sample.get("ollama_ps") or {}
            if not isinstance(ps,dict): continue
            for model in ps.get("models",[]) or []:
                try: vram.append(int(model.get("size_vram") or 0))
                except Exception: pass
        return {
            "sample_count": len(self.samples),
            "max_memory_load_percent": max(loads) if loads else None,
            "min_available_phys_bytes": min(avail) if avail else None,
            "max_cpu_percent": max(cpus) if cpus else None,
            "avg_cpu_percent": round(sum(cpus) / len(cpus), 2) if cpus else None,
            "max_ollama_size_vram_bytes": max(vram) if vram else 0,
            "ollama_gpu_allocation_observed": bool(vram and max(vram)>0),
        }
