#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import json
import os
import py_compile
import subprocess
import sys
import tempfile
import time
from pathlib import Path


def build_fixture(root: Path, files: int) -> list[Path]:
    src = root / "src"
    tests = root / "tests"
    src.mkdir(parents=True, exist_ok=True)
    tests.mkdir(parents=True, exist_ok=True)
    paths: list[Path] = []
    for i in range(files):
        p = src / f"module_{i:04d}.py"
        p.write_text(
            f"VALUE_{i} = {i}\n"
            f"def compute_{i}(x):\n"
            f"    return (x * {i + 3} + {i * 7}) % 1000003\n",
            encoding="utf-8",
        )
        paths.append(p)
    # A small production-shaped test file gives each cycle compilation + import/test +
    # hashing work rather than a pure synthetic memory loop.
    (tests / "test_smoke.py").write_text(
        "import importlib.util, pathlib, unittest\n"
        "ROOT = pathlib.Path(__file__).resolve().parents[1] / 'src'\n"
        "class Smoke(unittest.TestCase):\n"
        "    def test_selected_modules(self):\n"
        "        for idx in (0, 1, 2, 7):\n"
        "            p = ROOT / f'module_{idx:04d}.py'\n"
        "            spec = importlib.util.spec_from_file_location(f'm{idx}', p)\n"
        "            m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)\n"
        "            self.assertIsInstance(getattr(m, f'compute_{idx}')(11), int)\n",
        encoding="utf-8",
    )
    return paths


def cycle(paths: list[Path], pyc_root: Path, root: Path) -> str:
    h = hashlib.sha256()
    for p in paths:
        data = p.read_bytes(); h.update(data)
        cfile = pyc_root / (p.stem + ".pyc")
        py_compile.compile(str(p), cfile=str(cfile), doraise=True)
    env = dict(os.environ); env["PYTHONDONTWRITEBYTECODE"] = "1"
    test = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-q"],
        cwd=root, capture_output=True, text=True, timeout=20, env=env,
    )
    if test.returncode != 0:
        raise RuntimeError("fixture tests failed: " + test.stderr[-500:])
    for i in range(3000):
        h.update(str((i * 7919) % 104729).encode())
    return h.hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seconds", type=float, default=30)
    ap.add_argument("--files", type=int, default=80)
    ap.add_argument("--stop-file", default=None)
    args = ap.parse_args()
    started = time.monotonic()
    stop_path = Path(args.stop_file) if args.stop_file else None
    with tempfile.TemporaryDirectory(prefix="echo-r12-workload-") as td:
        root = Path(td)
        paths = build_fixture(root, args.files)
        pyc_root = root / "pyc"; pyc_root.mkdir()
        cycles = 0; last_hash = None
        while time.monotonic() - started < args.seconds:
            if stop_path is not None and stop_path.exists() and cycles > 0:
                break
            last_hash = cycle(paths, pyc_root, root)
            cycles += 1
        elapsed = time.monotonic() - started
    print(json.dumps({
        "status": "WORKLOAD_OK", "cycles": cycles, "elapsed_s": elapsed,
        "cycles_per_s": (cycles / elapsed) if elapsed > 0 else 0,
        "last_hash": last_hash, "files": args.files,
    }))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
