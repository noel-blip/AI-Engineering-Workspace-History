#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import json
import os
import py_compile
import shutil
import tempfile
import time
from pathlib import Path


def build_fixture(root: Path, files: int) -> list[Path]:
    src = root / "src"
    src.mkdir(parents=True, exist_ok=True)
    paths = []
    for i in range(files):
        p = src / f"module_{i:04d}.py"
        p.write_text(
            f"VALUE_{i} = {i}\n"
            f"def compute_{i}(x):\n"
            f"    return (x * {i + 3} + {i * 7}) % 1000003\n",
            encoding="utf-8",
        )
        paths.append(p)
    return paths


def cycle(paths: list[Path], pyc_root: Path) -> str:
    h = hashlib.sha256()
    for p in paths:
        data = p.read_bytes()
        h.update(data)
        cfile = pyc_root / (p.stem + ".pyc")
        py_compile.compile(str(p), cfile=str(cfile), doraise=True)
    for i in range(5000):
        h.update(str((i * 7919) % 104729).encode())
    return h.hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seconds", type=float, default=30)
    ap.add_argument("--files", type=int, default=120)
    args = ap.parse_args()
    started = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="echo-r11-workload-") as td:
        root = Path(td)
        paths = build_fixture(root, args.files)
        pyc_root = root / "pyc"; pyc_root.mkdir()
        cycles = 0; last_hash = None
        while time.monotonic() - started < args.seconds:
            last_hash = cycle(paths, pyc_root)
            cycles += 1
        elapsed = time.monotonic() - started
    print(json.dumps({"status": "WORKLOAD_OK", "cycles": cycles, "elapsed_s": elapsed, "last_hash": last_hash, "files": args.files}))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
