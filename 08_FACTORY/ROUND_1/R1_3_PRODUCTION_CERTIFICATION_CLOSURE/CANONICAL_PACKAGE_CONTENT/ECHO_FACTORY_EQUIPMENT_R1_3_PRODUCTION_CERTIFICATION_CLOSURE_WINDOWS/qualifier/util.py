from __future__ import annotations

import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def local_stamp() -> str:
    return datetime.now().strftime("%Y%m%d_%H%M%S")


def safe_name(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", value).strip("_") or "item"


def human_bytes(value: int | float | None) -> str:
    if value is None:
        return "n/a"
    n = float(value)
    units = ["B", "KiB", "MiB", "GiB", "TiB"]
    for unit in units:
        if abs(n) < 1024 or unit == units[-1]:
            return f"{n:.1f} {unit}" if unit != "B" else f"{int(n)} B"
        n /= 1024
    return f"{n:.1f} TiB"


def human_seconds(value: float | int | None) -> str:
    if value is None:
        return "n/a"
    value = max(0, int(round(float(value))))
    h, rem = divmod(value, 3600)
    m, s = divmod(rem, 60)
    if h:
        return f"{h:02d}:{m:02d}:{s:02d}"
    return f"{m:02d}:{s:02d}"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def atomic_write_text(path: Path, text: str, encoding: str = "utf-8") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding=encoding)
    os.replace(tmp, path)


def atomic_write_json(path: Path, obj: Any) -> None:
    atomic_write_text(path, json.dumps(obj, indent=2, ensure_ascii=False), encoding="utf-8")


def append_jsonl(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(obj, ensure_ascii=False) + "\n")
        f.flush()


def read_json(path: Path, default: Any = None) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def run_cmd(
    cmd: list[str] | str,
    cwd: Path | str | None = None,
    timeout: float | None = None,
    env: dict[str, str] | None = None,
) -> dict[str, Any]:
    started = time.monotonic()
    p = subprocess.run(
        cmd,
        cwd=str(cwd) if cwd is not None else None,
        capture_output=True,
        text=True,
        errors="replace",
        timeout=timeout,
        shell=isinstance(cmd, str),
        env=env,
    )
    return {
        "cmd": cmd if isinstance(cmd, str) else list(cmd),
        "returncode": p.returncode,
        "stdout": p.stdout,
        "stderr": p.stderr,
        "duration_s": round(time.monotonic() - started, 3),
    }


def copy_tree_filtered(src: Path, dst: Path, excludes: Iterable[str] = ()) -> None:
    excludes = set(excludes)
    for p in src.rglob("*"):
        rel = p.relative_to(src)
        if any(part in excludes for part in rel.parts):
            continue
        if p.name.startswith("LATEST_R1_") and "RESULT" in p.name:
            continue
        out = dst / rel
        if p.is_dir():
            out.mkdir(parents=True, exist_ok=True)
        elif p.is_file():
            out.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, out)


def build_file_manifest(root: Path, exclude_dirs: set[str] | None = None) -> list[dict[str, Any]]:
    exclude_dirs = exclude_dirs or set()
    rows: list[dict[str, Any]] = []
    for p in sorted(root.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(root)
        if any(part in exclude_dirs for part in rel.parts):
            continue
        rows.append({
            "path": str(rel).replace("\\", "/"),
            "bytes": p.stat().st_size,
            "sha256": sha256_file(p),
        })
    return rows


def package_identity(package_root: Path) -> dict[str, Any]:
    return {
        "captured_utc": now_iso(),
        "package_root_name": package_root.name,
        "python": sys.version,
        "platform": platform.platform(),
        "files": [x for x in build_file_manifest(package_root, exclude_dirs={"runs", "__pycache__"}) if not (x["path"].startswith("LATEST_R1_") and "RESULT" in x["path"])],
    }


def free_disk_bytes(path: Path) -> int:
    return int(shutil.disk_usage(path).free)


def ensure_localhost_url(url: str) -> None:
    value = url.lower().strip()
    if not (
        value.startswith("http://127.0.0.1:")
        or value.startswith("http://localhost:")
        or value.startswith("http://[::1]:")
    ):
        raise ValueError(f"Refusing non-local inference endpoint: {url}")
