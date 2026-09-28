#!/usr/bin/env python3
from __future__ import annotations

import hashlib
import json
from pathlib import Path


def fail(msg: str) -> None:
    print(f"SELF_CHECK_FAIL: {msg}")
    raise SystemExit(1)


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    required = [
        root / "run_r1_2.py",
        root / "RUN_R1_2.cmd",
        root / "RESUME_R1_2.cmd",
        root / "qualifier" / "engine.py",
        root / "qualifier" / "ollama.py",
        root / "qualifier" / "protocol.py",
        root / "qualifier" / "report.py",
        root / "qualifier" / "sandbox.py",
        root / "config" / "profiles.json",
        root / "config" / "candidates.json",
        root / "assets" / "vision_sync_failed.png",
        root / "docs" / "R1_1_AUDIT_AND_R1_2_CLOSURE.md",
        root / "docs" / "DONOR_MECHANISMS_APPLIED.md",
    ]
    missing = [str(p.relative_to(root)) for p in required if not p.exists()]
    if missing:
        fail("missing required files: " + ", ".join(missing))

    version = (root / "VERSION").read_text(encoding="utf-8").strip()
    engine_text = (root / "qualifier" / "engine.py").read_text(encoding="utf-8")
    protocol_text = (root / "qualifier" / "protocol.py").read_text(encoding="utf-8")
    report_text = (root / "qualifier" / "report.py").read_text(encoding="utf-8")
    if f'VERSION = "{version}"' not in engine_text:
        fail("VERSION file and qualifier.engine VERSION constant disagree")

    profiles = json.loads((root / "config" / "profiles.json").read_text(encoding="utf-8"))
    for name in ["FAST_TINY", "FAST_STRUCTURED", "TOOL_QUICK", "INVESTIGATE", "BOUNDED_EDIT", "REVIEW", "VISION", "CONTEXT", "COEXIST"]:
        if name not in profiles:
            fail(f"missing profile {name}")
        if profiles[name].get("think") is not False:
            fail(f"fast/production profile {name} must explicitly disable thinking")
        if int(profiles[name].get("num_ctx", 0)) <= 0 or int(profiles[name].get("num_predict", 0)) <= 0:
            fail(f"profile {name} has invalid context/output budget")
        hard = float(profiles[name].get("hard_timeout_seconds", 0))
        soft = float(profiles[name].get("soft_limit_seconds", 0))
        overall = float(profiles[name].get("overall_call_budget_seconds", 0))
        if hard <= soft:
            fail(f"profile {name} hard timeout must be later than soft diagnostic limit")
        if overall <= 0 or overall > hard:
            fail(f"profile {name} overall call budget must be positive and no larger than hard breaker")
        if float(profiles[name].get("memory_abort_percent", 100)) > 95:
            fail(f"profile {name} memory pressure gate is too permissive for 16 GB production operation")
        if int(profiles[name].get("memory_abort_min_available_bytes", 0)) < 512 * 1024**2:
            fail(f"profile {name} must protect at least 512 MiB physical headroom")

    for name in ["INVESTIGATE", "BOUNDED_EDIT", "REVIEW"]:
        if profiles[name].get("deep_think") is not True:
            fail(f"{name} must preserve bounded deep-thinking escalation")
        if float(profiles[name].get("deep_hard_timeout_seconds", 0)) <= 0:
            fail(f"{name} missing deep hard breaker")
        if int(profiles[name].get("deep_num_ctx", 0)) < int(profiles[name].get("num_ctx", 0)):
            fail(f"{name} deep path must not shrink reasoning context below the fast path")
        if int(profiles[name].get("deep_num_predict", 0)) < int(profiles[name].get("num_predict", 0)):
            fail(f"{name} deep path must not shrink output capacity below the fast path")
    for name in ["TOOL_QUICK", "INVESTIGATE", "BOUNDED_EDIT"]:
        if float(profiles[name].get("task_wall_budget_seconds", 0)) <= 0:
            fail(f"agent profile {name} is missing a task wall budget")

    candidates = json.loads((root / "config" / "candidates.json").read_text(encoding="utf-8"))
    primary = candidates.get("primary_candidates") or []
    if len(primary) != 5:
        fail(f"expected 5 primary candidates, found {len(primary)}")
    if any("cloud" in str(c.get("selector", "")).lower() for c in primary):
        fail("cloud candidate in local-only roster")

    source_text = "\n".join(p.read_text(encoding="utf-8", errors="replace") for p in (root / "qualifier").glob("*.py"))
    if "http://127.0.0.1:11434" not in source_text:
        fail("local Ollama endpoint seal missing")
    for value in [
        r"C:\\Users\\91939\\Downloads\\Echo-Music-main",
        r"C:\\Users\\91939\\Documents\\Evidence Collection on Agent\\Agent",
    ]:
        if value in source_text:
            fail("qualifier source contains protected project path: " + value)

    if "fenced_json" not in protocol_text:
        fail("strict fenced-JSON tool adapter closure missing")
    if "ROUND1_PRODUCTION_GRADE_PASSED" not in report_text:
        fail("production-grade Round-1 goal seal missing")
    if "unload_all_verified" not in engine_text:
        fail("verified final model residency cleanup missing")
    if "adaptive_reasoning" not in engine_text:
        fail("adaptive reasoning capability escalation missing")
    if "DISABLED_BY_DEFAULT_FOR_R1_1" in engine_text:
        fail("operational R1.1 heavy-gate label survived into R1.2")
    util_text = (root / "qualifier" / "util.py").read_text(encoding="utf-8")
    if "LATEST_R1_1_RESULT" in util_text:
        fail("R1.2 provenance/package filtering still hard-codes R1.1 result names")
    if "post-repeat rerank surfaced" not in engine_text:
        fail("adaptive finalist repeatability closure is missing")
    if "unload_all_verified(retries=4" not in engine_text:
        fail("verified residency normalization/final cleanup seal missing")
    if (root / "assets" / "vision_sync_failed.png").stat().st_size < 1000:
        fail("vision fixture appears invalid or too small")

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
