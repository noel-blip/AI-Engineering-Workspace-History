#!/usr/bin/env python3
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path


def fail(msg: str) -> None:
    print(f"SELF_CHECK_FAIL: {msg}")
    raise SystemExit(1)


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    required = [
        root / "run_r1_1.py",
        root / "qualifier" / "engine.py",
        root / "qualifier" / "ollama.py",
        root / "qualifier" / "protocol.py",
        root / "qualifier" / "sandbox.py",
        root / "config" / "profiles.json",
        root / "config" / "candidates.json",
        root / "assets" / "vision_sync_failed.png",
        root / "docs" / "R1_BASELINE_AUDIT.md",
    ]
    missing = [str(p.relative_to(root)) for p in required if not p.exists()]
    if missing:
        fail("missing required files: " + ", ".join(missing))

    version = (root / "VERSION").read_text(encoding="utf-8").strip()
    engine_text = (root / "qualifier" / "engine.py").read_text(encoding="utf-8")
    if f'VERSION = "{version}"' not in engine_text:
        fail("VERSION file and qualifier.engine VERSION constant disagree")

    profiles = json.loads((root / "config" / "profiles.json").read_text(encoding="utf-8"))
    for name in ["FAST_TINY", "FAST_STRUCTURED", "TOOL_QUICK", "REVIEW", "VISION", "CONTEXT", "COEXIST"]:
        if name not in profiles:
            fail(f"missing profile {name}")
        if profiles[name].get("think") is not False:
            fail(f"simple/production profile {name} must explicitly disable thinking")
        if int(profiles[name].get("num_ctx", 0)) <= 0:
            fail(f"profile {name} has invalid context")
        if int(profiles[name].get("num_predict", 0)) <= 0:
            fail(f"profile {name} has invalid output budget")
        hard = float(profiles[name].get("hard_timeout_seconds", 0))
        soft = float(profiles[name].get("soft_limit_seconds", 0))
        overall = float(profiles[name].get("overall_call_budget_seconds", 0))
        if hard <= soft:
            fail(f"profile {name} hard timeout must be later than soft diagnostic limit")
        if overall <= 0 or overall > hard:
            fail(f"profile {name} overall call budget must be positive and no larger than its hard breaker")

    for name in ["TOOL_QUICK", "INVESTIGATE", "BOUNDED_EDIT"]:
        if float(profiles[name].get("task_wall_budget_seconds", 0)) <= 0:
            fail(f"agent profile {name} is missing a production task wall budget")

    candidates = json.loads((root / "config" / "candidates.json").read_text(encoding="utf-8"))
    primary = candidates.get("primary_candidates") or []
    if len(primary) != 5:
        fail(f"expected 5 primary candidates, found {len(primary)}")
    for c in primary:
        if "cloud" in str(c.get("selector", "")).lower():
            fail("cloud candidate in primary local-only roster")

    source_text = "\n".join(
        p.read_text(encoding="utf-8", errors="replace")
        for p in (root / "qualifier").glob("*.py")
    )
    if "http://127.0.0.1:11434" not in source_text:
        fail("local Ollama endpoint seal missing")
    forbidden = [
        r"C:\\Users\\91939\\Downloads\\Echo-Music-main",
        r"C:\\Users\\91939\\Documents\\Evidence Collection on Agent\\Agent",
    ]
    for value in forbidden:
        if value in source_text:
            fail("qualifier source contains protected project path: " + value)

    if (root / "assets" / "vision_sync_failed.png").stat().st_size < 1000:
        fail("vision fixture appears invalid or too small")

    # Release packages carry a manifest that excludes itself. During development the
    # manifest may not exist yet; once present, the Windows launcher verifies every
    # sealed byte before the real model campaign can start.
    manifest_path = root / "PACKAGE_MANIFEST.json"
    if manifest_path.exists():
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            rows = manifest.get("files") or []
        except Exception as exc:
            fail(f"PACKAGE_MANIFEST.json is unreadable: {exc}")
        if not rows:
            fail("PACKAGE_MANIFEST.json contains no files")
        for row in rows:
            rel = row.get("path")
            if not isinstance(rel, str) or not rel:
                fail("PACKAGE_MANIFEST.json contains an invalid path")
            target = root / rel
            if not target.is_file():
                fail(f"manifest file missing: {rel}")
            if target.stat().st_size != int(row.get("bytes", -1)):
                fail(f"manifest size mismatch: {rel}")
            h = hashlib.sha256()
            with target.open("rb") as fh:
                for chunk in iter(lambda: fh.read(1024 * 1024), b""):
                    h.update(chunk)
            if h.hexdigest().lower() != str(row.get("sha256", "")).lower():
                fail(f"manifest SHA-256 mismatch: {rel}")

    print("PACKAGE_SELF_CHECK: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
