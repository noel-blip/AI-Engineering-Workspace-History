from __future__ import annotations

import datetime as _dt
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.request
import uuid
from pathlib import Path
from typing import Any

SCHEMA = "echo-factory-hybrid-runtime-v3"
MODEL = "qwen3.5:9b-q4_K_M"
SUPERPOWERS_SHA = "b36e0829c6d0140e93cfef2ca599b1b07d4a7797"
CLAWD_SHA = "9cde4754bacbc071dae6895a9503adc6fa3a7251"
ECC_SHA = "dd6ee538aee0f548d4a6b520118f875431fd749e"
PACKAGE_ROOT = Path(__file__).resolve().parent


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def write_json(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, sort_keys=True), encoding="utf-8")


def run(cmd: list[str], *, cwd: Path | None = None, timeout: int = 300, env: dict[str, str] | None = None) -> dict[str, Any]:
    started = time.time()
    try:
        p = subprocess.run(
            cmd,
            cwd=str(cwd) if cwd else None,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            env=env,
            shell=False,
        )
        return {
            "exit_code": p.returncode,
            "stdout": p.stdout,
            "stderr": p.stderr,
            "timed_out": False,
            "duration_seconds": round(time.time() - started, 2),
        }
    except subprocess.TimeoutExpired as e:
        return {
            "exit_code": 124,
            "stdout": (e.stdout or "") if isinstance(e.stdout, str) else "",
            "stderr": (e.stderr or "") if isinstance(e.stderr, str) else "",
            "timed_out": True,
            "duration_seconds": round(time.time() - started, 2),
        }


def git(cwd: Path, *args: str, timeout: int = 120) -> dict[str, Any]:
    exe = shutil.which("git.exe") or shutil.which("git")
    if not exe:
        raise RuntimeError("git not found")
    return run([exe, *args], cwd=cwd, timeout=timeout)


def protected_snapshot() -> dict[str, Any]:
    home = Path.home()
    echo = Path(r"C:\Users\91939\Downloads\Echo-Music-main\Echo-Music-main")
    workspace = Path(r"C:\Users\91939\Documents\Evidence Collection on Agent\Agent")

    result: dict[str, Any] = {}
    if echo.exists() and (echo / ".git").exists():
        head = git(echo, "rev-parse", "HEAD")
        status = git(echo, "status", "--porcelain=v1", "--untracked-files=all")
        diff = git(echo, "diff", "--binary")
        cached = git(echo, "diff", "--cached", "--binary")
        result["echo_music"] = {
            "present": True,
            "head": head["stdout"].strip(),
            "status_sha256": sha256_bytes(status["stdout"].encode()),
            "diff_sha256": sha256_bytes(diff["stdout"].encode()),
            "cached_sha256": sha256_bytes(cached["stdout"].encode()),
        }
    else:
        result["echo_music"] = {"present": False}

    if workspace.exists():
        h = hashlib.sha256()
        count = 0
        total = 0
        for p in sorted((x for x in workspace.rglob("*") if x.is_file()), key=lambda x: str(x).lower()):
            try:
                rel = p.relative_to(workspace).as_posix().encode("utf-8", "surrogatepass")
                size = p.stat().st_size
                h.update(rel + b"\0" + str(size).encode() + b"\0")
                with p.open("rb") as f:
                    for chunk in iter(lambda: f.read(1024 * 1024), b""):
                        h.update(chunk)
                count += 1
                total += size
            except (OSError, PermissionError):
                h.update(("UNREADABLE:" + str(p)).encode("utf-8", "replace"))
        result["workspace"] = {
            "present": True,
            "file_count": count,
            "bytes": total,
            "fingerprint": h.hexdigest(),
        }
    else:
        result["workspace"] = {"present": False}
    return result


def same_protected(a: dict[str, Any], b: dict[str, Any]) -> bool:
    return a == b


def resolve_pi() -> tuple[str, str]:
    node = shutil.which("node.exe") or shutil.which("node")
    if not node:
        raise RuntimeError("Node.js not found")
    shim = shutil.which("pi.cmd") or shutil.which("pi")
    if not shim:
        raise RuntimeError("Pi CLI not found")
    shim_path = Path(shim)
    candidates: list[Path] = []
    base = shim_path.parent
    candidates += [
        base / "node_modules" / "@mariozechner" / "pi-coding-agent" / "dist" / "cli.js",
        base / "node_modules" / "@mariozechner" / "pi-coding-agent" / "dist" / "index.js",
        base / "node_modules" / "pi-coding-agent" / "dist" / "cli.js",
    ]
    try:
        text = shim_path.read_text(encoding="utf-8", errors="replace")
        for m in re.finditer(r'%dp0%\\([^\"\r\n]+?\.js)', text, re.IGNORECASE):
            candidates.append(base / Path(m.group(1).replace("\\", os.sep)))
        for m in re.finditer(r'\"([^\"]+?\.js)\"', text):
            raw = m.group(1).replace("%dp0%", str(base) + os.sep)
            raw = os.path.expandvars(raw)
            candidates.append(Path(raw))
    except OSError:
        pass
    seen = set()
    for c in candidates:
        try:
            c = c.resolve()
        except OSError:
            continue
        if str(c).lower() in seen:
            continue
        seen.add(str(c).lower())
        if c.is_file():
            probe = run([node, str(c), "--version"], timeout=30)
            if probe["exit_code"] == 0:
                return node, str(c)
    raise RuntimeError("Could not resolve Pi JavaScript entry from installed pi.cmd")


def resolve_superpowers(run_root: Path) -> Path:
    local = Path.home() / ".pi" / "agent" / "git" / "github.com" / "obra" / "superpowers"
    if local.exists() and (local / ".git").exists():
        r = git(local, "rev-parse", "HEAD")
        if r["exit_code"] == 0 and r["stdout"].strip() == SUPERPOWERS_SHA:
            return local
    dest = run_root / "DONORS" / "superpowers"
    dest.parent.mkdir(parents=True, exist_ok=True)
    git_exe = shutil.which("git.exe") or shutil.which("git")
    if not git_exe:
        raise RuntimeError("git not found for Superpowers fallback clone")
    clone = run([git_exe, "clone", "--no-checkout", "https://github.com/obra/superpowers.git", str(dest)], timeout=300)
    if clone["exit_code"] != 0:
        raise RuntimeError("Superpowers exact pinned checkout unavailable and fallback clone failed: " + clone["stderr"][-1000:])
    co = run([git_exe, "checkout", "--detach", SUPERPOWERS_SHA], cwd=dest, timeout=120)
    if co["exit_code"] != 0:
        raise RuntimeError("Superpowers checkout failed: " + co["stderr"][-1000:])
    return dest


def ollama_has_model(model: str) -> tuple[bool, list[str]]:
    try:
        with urllib.request.urlopen("http://127.0.0.1:11434/api/tags", timeout=8) as r:
            data = json.loads(r.read().decode("utf-8"))
        names = [m.get("name", "") for m in data.get("models", [])]
        return model in names, names
    except Exception:
        return False, []


def parse_pi_events(text: str) -> dict[str, Any]:
    tools: list[str] = []
    valid = 0
    parse_errors = 0
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
            valid += 1
        except json.JSONDecodeError:
            parse_errors += 1
            continue
        if isinstance(obj, dict) and obj.get("type") == "tool_execution_start":
            tools.append(str(obj.get("toolName", "")))
    return {"valid_json_events": valid, "parse_errors": parse_errors, "tool_names": tools, "real_tool_execution_count": len(tools)}


def run_pi(node: str, entry: str, cwd: Path, prompt: str, skills: list[Path], evidence_path: Path, timeout: int = 1200) -> dict[str, Any]:
    cmd = [
        node, entry,
        "--provider", "ollama",
        "--model", MODEL,
        "--no-session",
        "--no-skills",
        "--no-extensions",
        "--no-context-files",
        "--mode", "json",
    ]
    for s in skills:
        cmd += ["--skill", str(s)]
    cmd += [prompt]
    r = run(cmd, cwd=cwd, timeout=timeout)
    evidence_path.write_text(r["stdout"], encoding="utf-8")
    (evidence_path.parent / (evidence_path.stem + ".stderr.txt")).write_text(r["stderr"], encoding="utf-8")
    meta = parse_pi_events(r["stdout"])
    meta.update({k: r[k] for k in ("exit_code", "timed_out", "duration_seconds")})
    return meta


def create_fixture(repo: Path) -> str:
    repo.mkdir(parents=True, exist_ok=False)
    (repo / "src").mkdir()
    (repo / "test").mkdir()
    (repo / "docs").mkdir()
    (repo / ".factory").mkdir()
    (repo / ".gitignore").write_text(".factory/\n", encoding="utf-8", newline="\n")
    (repo / "package.json").write_text(json.dumps({
        "name": "factory-v3-continuity-fixture",
        "version": "1.0.0",
        "type": "module",
        "scripts": {"test": "node --test"},
    }, indent=2) + "\n", encoding="utf-8", newline="\n")
    (repo / "docs" / "order-rules.md").write_text(
        "# Order total rules\n\n"
        "Store credit applies only to item charges. Shipping is never payable with store credit.\n"
        "The payable item amount is max(0, itemCents - creditCents).\n"
        "Final total is payable item amount + shippingCents.\n",
        encoding="utf-8", newline="\n")
    (repo / "src" / "order.js").write_text(
        "export function calculateOrderTotal({ itemCents, shippingCents, creditCents }) {\n"
        "  if ([itemCents, shippingCents, creditCents].some((v) => !Number.isInteger(v) || v < 0)) {\n"
        "    throw new Error('amounts must be non-negative integers');\n"
        "  }\n\n"
        "  const payableItemCents = Math.max(0, itemCents - creditCents);\n"
        "  const totalCents = Math.max(0, itemCents + shippingCents - creditCents);\n"
        "  return { itemCents, shippingCents, creditCents, payableItemCents, totalCents };\n"
        "}\n",
        encoding="utf-8", newline="\n")
    (repo / "src" / "banner.js").write_text("export const banner = 'Welcome';\n", encoding="utf-8", newline="\n")
    (repo / "test" / "order.test.js").write_text(
        "import test from 'node:test';\n"
        "import assert from 'node:assert/strict';\n"
        "import { calculateOrderTotal } from '../src/order.js';\n\n"
        "test('credit cannot consume shipping', () => {\n"
        "  assert.deepEqual(calculateOrderTotal({ itemCents: 500, shippingCents: 200, creditCents: 600 }), {\n"
        "    itemCents: 500, shippingCents: 200, creditCents: 600, payableItemCents: 0, totalCents: 200\n"
        "  });\n"
        "});\n\n"
        "test('partial credit reduces items then adds shipping', () => {\n"
        "  assert.equal(calculateOrderTotal({ itemCents: 1000, shippingCents: 150, creditCents: 300 }).totalCents, 850);\n"
        "});\n\n"
        "test('zero credit leaves item and shipping unchanged', () => {\n"
        "  assert.equal(calculateOrderTotal({ itemCents: 1000, shippingCents: 150, creditCents: 0 }).totalCents, 1150);\n"
        "});\n",
        encoding="utf-8", newline="\n")
    for args in [
        ("init", "-b", "main"),
        ("config", "user.email", "factory@example.invalid"),
        ("config", "user.name", "Factory V3"),
        ("add", "."),
        ("commit", "-m", "fixture baseline"),
    ]:
        r = git(repo, *args)
        if r["exit_code"] != 0:
            raise RuntimeError("fixture git command failed: git " + " ".join(args) + "\n" + r["stderr"])
    return git(repo, "rev-parse", "HEAD")["stdout"].strip()


def independent_test(worktree: Path, evidence: Path) -> dict[str, Any]:
    evidence.mkdir(parents=True, exist_ok=True)
    node = shutil.which("node.exe") or shutil.which("node")
    if not node:
        raise RuntimeError("Node.js not found")
    tests = run([node, "--test"], cwd=worktree, timeout=120)
    (evidence / "independent_tests.stdout.txt").write_text(tests["stdout"], encoding="utf-8")
    (evidence / "independent_tests.stderr.txt").write_text(tests["stderr"], encoding="utf-8")
    semantic_code = (
        "import('./src/order.js').then(({calculateOrderTotal})=>{"
        "const x=calculateOrderTotal({itemCents:500,shippingCents:200,creditCents:600});"
        "console.log(JSON.stringify(x));"
        "if(x.payableItemCents!==0||x.totalCents!==200)process.exit(9);"
        "})"
    )
    sem = run([node, "-e", semantic_code], cwd=worktree, timeout=60)
    (evidence / "semantic.stdout.txt").write_text(sem["stdout"], encoding="utf-8")
    (evidence / "semantic.stderr.txt").write_text(sem["stderr"], encoding="utf-8")
    return {
        "tests": {"status": "PASS" if tests["exit_code"] == 0 else "FAIL", "exit_code": tests["exit_code"], "timed_out": tests["timed_out"]},
        "semantic": {"status": "PASS" if sem["exit_code"] == 0 else "FAIL", "exit_code": sem["exit_code"], "timed_out": sem["timed_out"]},
    }


def changed_paths(worktree: Path, baseline: str) -> list[str]:
    r = git(worktree, "diff", "--name-only", baseline, "--")
    return [x.strip().replace("\\", "/") for x in r["stdout"].splitlines() if x.strip()]


def git_diff(worktree: Path, baseline: str) -> str:
    return git(worktree, "diff", "--binary", baseline, "--")["stdout"]


def microcompact_probe(run_root: Path, evidence: Path) -> dict[str, Any]:
    vendor_root = PACKAGE_ROOT / "vendor" / "clawd"
    sys.path.insert(0, str(vendor_root))
    try:
        from src.context_system import microcompact as original  # type: ignore
    finally:
        sys.path.pop(0)

    msgs: list[dict[str, Any]] = []
    for i in range(5):
        tid = f"tool-{i}"
        msgs.append({"role": "assistant", "content": [{"type": "tool_use", "id": tid, "name": "Read", "input": {"path": f"f{i}.txt"}}]})
        marker = "CRITICAL_SURVIVES" if i == 4 else ("X" * 4000 + str(i))
        msgs.append({"role": "user", "content": [{"type": "tool_result", "tool_use_id": tid, "content": marker}]})

    out0, saved0 = original.microcompact_messages(msgs, keep_recent=2)
    orig_cleared = sum(
        1 for m in out0 for b in (m.get("content") if isinstance(m.get("content"), list) else [])
        if isinstance(b, dict) and b.get("type") == "tool_result" and b.get("content") == original.CLEARED_MESSAGE
    )

    adapted_pkg = run_root / "ADAPTED" / "clawd_adapted"
    (adapted_pkg / "context_system").mkdir(parents=True, exist_ok=True)
    shutil.copy2(vendor_root / "src" / "token_estimation.py", adapted_pkg / "token_estimation.py")
    (adapted_pkg / "__init__.py").write_text("", encoding="utf-8")
    (adapted_pkg / "context_system" / "__init__.py").write_text("", encoding="utf-8")
    src = (vendor_root / "src" / "context_system" / "microcompact.py").read_text(encoding="utf-8")
    old = 'if msg.get("type") == "assistant" and isinstance(content, list):'
    new = 'if (msg.get("type") == "assistant" or msg.get("role") == "assistant") and isinstance(content, list):'
    if src.count(old) != 1:
        raise RuntimeError("Pinned Clawd microcompact preimage did not match expected single-line adapter patch")
    patched = src.replace(old, new)
    (adapted_pkg / "context_system" / "microcompact.py").write_text(patched, encoding="utf-8")
    (evidence / "clawd_microcompact.patch.txt").write_text("- " + old + "\n+ " + new + "\n", encoding="utf-8")

    sys.path.insert(0, str(run_root / "ADAPTED"))
    try:
        from clawd_adapted.context_system import microcompact as adapted  # type: ignore
    finally:
        sys.path.pop(0)
    out1, saved1 = adapted.microcompact_messages(msgs, keep_recent=2)
    cleared1 = sum(
        1 for m in out1 for b in (m.get("content") if isinstance(m.get("content"), list) else [])
        if isinstance(b, dict) and b.get("type") == "tool_result" and b.get("content") == adapted.CLEARED_MESSAGE
    )
    retained_critical = any(
        isinstance(b, dict) and b.get("content") == "CRITICAL_SURVIVES"
        for m in out1 for b in (m.get("content") if isinstance(m.get("content"), list) else [])
    )
    result = {
        "donor": "GPT-AGI/Clawd-Code",
        "commit": CLAWD_SHA,
        "conversation_shape": "role=assistant/user, content blocks",
        "original": {"tokens_saved": saved0, "cleared_results": orig_cleared, "status": "PASS" if saved0 > 0 and orig_cleared == 3 else "FAIL"},
        "adapter": {"tokens_saved": saved1, "cleared_results": cleared1, "critical_recent_result_retained": retained_critical, "status": "PASS" if saved1 > 0 and cleared1 == 3 and retained_critical else "FAIL"},
        "classification": "DONOR_COMPATIBILITY_DEFECT_ADAPTED" if saved0 == 0 and saved1 > 0 else "NO_DEFECT_OBSERVED" if saved0 > 0 else "ADAPTER_FAILED",
    }
    write_json(evidence / "clawd_microcompact_probe.json", result)
    return result


def main() -> int:
    base = Path.home() / "Documents" / "PI_FACTORY_TEST"
    base.mkdir(parents=True, exist_ok=True)
    stamp = _dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    run_root = base / f"FACTORY_HYBRID_RUNTIME_V3_{stamp}_{uuid.uuid4().hex[:8]}"
    evidence = run_root / "EVIDENCE"
    evidence.mkdir(parents=True)
    result: dict[str, Any] = {"schema": SCHEMA, "status": "RUNNING", "goal_achieved": False, "run_root": str(run_root)}
    try:
        before = protected_snapshot()
        write_json(evidence / "protected_before.json", before)

        node, pi_entry = resolve_pi()
        sp = resolve_superpowers(run_root)
        has_model, models = ollama_has_model(MODEL)
        preflight = {
            "node": node,
            "pi_entry": pi_entry,
            "superpowers_root": str(sp),
            "superpowers_commit": git(sp, "rev-parse", "HEAD")["stdout"].strip(),
            "ollama_model_present": has_model,
            "ollama_models": models,
            "powershell_used": False,
            "shell_true_used": False,
        }
        write_json(evidence / "preflight.json", preflight)
        if not has_model:
            raise RuntimeError(f"Required Ollama model not found: {MODEL}")

        micro = microcompact_probe(run_root, evidence)
        if micro["adapter"]["status"] != "PASS":
            raise RuntimeError("Clawd microcompact adapter acceptance failed")

        repo = run_root / "FIXTURE_REPO"
        baseline = create_fixture(repo)
        worktree = run_root / "WORKTREE"
        add = git(repo, "worktree", "add", "-b", "factory-v3-candidate", str(worktree), baseline, timeout=120)
        if add["exit_code"] != 0:
            raise RuntimeError("git worktree add failed: " + add["stderr"])

        baseline_test = independent_test(worktree, evidence / "baseline")
        if baseline_test["tests"]["status"] != "FAIL" or baseline_test["semantic"]["status"] != "FAIL":
            raise RuntimeError("fixture baseline did not fail as designed")

        sp_debug = sp / "skills" / "systematic-debugging" / "SKILL.md"
        sp_tdd = sp / "skills" / "test-driven-development" / "SKILL.md"
        sp_verify = sp / "skills" / "verification-before-completion" / "SKILL.md"
        sp_review = sp / "skills" / "requesting-code-review" / "SKILL.md"
        ecc_compact = PACKAGE_ROOT / "vendor" / "ecc" / "strategic-compact.SKILL.md"
        ecc_verify = PACKAGE_ROOT / "vendor" / "ecc" / "verification-loop.SKILL.md"
        for s in [sp_debug, sp_tdd, sp_verify, sp_review, ecc_compact, ecc_verify]:
            if not s.is_file():
                raise RuntimeError("Required skill missing: " + str(s))

        # Stage 1: investigation only. This Pi process exits before implementation.
        investigate_prompt = r'''
Investigate this deliberately failing repository. You are the investigation agent only.
Read the business rules, production implementation, and tests. Run the failing test yourself.
Determine the actual root cause. DO NOT modify tracked production, test, docs, package, or git files.
Before finishing, use your file-writing tool to write `.factory/INVESTIGATION.json` with valid JSON containing exactly these keys:
{
  "status": "COMPLETE",
  "root_cause": "<specific cause>",
  "evidence": ["<specific observed evidence>", "..."],
  "recommended_change": "<smallest safe production change>"
}
Do not implement the fix. Verification of your investigation happens after your process exits.
'''.strip()
        inv = run_pi(node, pi_entry, worktree, investigate_prompt, [sp_debug, ecc_compact], evidence / "investigator.events.jsonl", timeout=900)
        inv_path = worktree / ".factory" / "INVESTIGATION.json"
        if inv["exit_code"] != 0 or inv["real_tool_execution_count"] == 0 or not inv_path.is_file():
            raise RuntimeError("investigator did not produce a real-tool durable investigation")
        inv_data = json.loads(inv_path.read_text(encoding="utf-8"))
        inv_status = git(worktree, "status", "--porcelain=v1", "--untracked-files=all")["stdout"]
        tracked_after_inv = changed_paths(worktree, baseline)
        investigation_ok = (
            inv_data.get("status") == "COMPLETE"
            and "credit" in str(inv_data.get("root_cause", "")).lower()
            and "shipping" in str(inv_data.get("root_cause", "")).lower()
            and tracked_after_inv == []
        )
        progress = worktree / ".factory" / "progress.json"
        write_json(progress, {
            "schema": "factory-v3-ledger",
            "baseline_head": baseline,
            "phase": "INVESTIGATION_COMPLETE",
            "investigation_path": ".factory/INVESTIGATION.json",
            "tracked_changes": tracked_after_inv,
            "next_action": "fresh implementer must read durable investigation and implement smallest safe fix",
        })
        write_json(evidence / "investigation_acceptance.json", {"agent": inv, "investigation": inv_data, "tracked_changes": tracked_after_inv, "status": "PASS" if investigation_ok else "FAIL"})
        if not investigation_ok:
            raise RuntimeError("investigation acceptance failed")

        # Stage 2: new Pi process; no inherited session/context. Reads only durable state on disk.
        implement_prompt = r'''
You are a fresh implementation agent. Assume the previous agent process was terminated and you inherit no conversation.
First read `.factory/progress.json` and `.factory/INVESTIGATION.json`. Re-check repository evidence as needed.
Implement the smallest safe production-code fix. Do not change tests, docs, package metadata, .gitignore, or business rules.
Run the complete test suite and verify the intended semantics yourself before finishing.
'''.strip()
        impl = run_pi(node, pi_entry, worktree, implement_prompt, [sp_tdd, sp_verify, ecc_verify], evidence / "implementer.events.jsonl", timeout=1200)
        after_impl_paths = changed_paths(worktree, baseline)
        impl_verify = independent_test(worktree, evidence / "after_implementer")
        impl_ok = (
            impl["exit_code"] == 0
            and impl["real_tool_execution_count"] > 0
            and after_impl_paths == ["src/order.js"]
            and impl_verify["tests"]["status"] == "PASS"
            and impl_verify["semantic"]["status"] == "PASS"
        )
        write_json(evidence / "implementer_acceptance.json", {"agent": impl, "changed_paths": after_impl_paths, "independent": impl_verify, "status": "PASS" if impl_ok else "FAIL"})
        if not impl_ok:
            raise RuntimeError("fresh implementer continuity acceptance failed")
        write_json(progress, {
            "schema": "factory-v3-ledger",
            "baseline_head": baseline,
            "phase": "IMPLEMENTATION_COMPLETE",
            "investigation_path": ".factory/INVESTIGATION.json",
            "accepted_candidate_paths": after_impl_paths,
            "next_action": "independent fresh reviewer",
        })

        # Inject a deliberate unrelated tracked change after the valid fix. Tests remain green.
        banner = worktree / "src" / "banner.js"
        banner.write_text("export const banner = 'Welcome!!!';\n", encoding="utf-8", newline="\n")
        tampered_paths = changed_paths(worktree, baseline)
        before_review_diff = git_diff(worktree, baseline)
        (evidence / "review_candidate.diff.txt").write_text(before_review_diff, encoding="utf-8")
        test_with_scope_tamper = independent_test(worktree, evidence / "scope_tampered")
        if test_with_scope_tamper["tests"]["status"] != "PASS":
            raise RuntimeError("scope-tamper fixture unexpectedly broke tests")

        review_prompt = r'''
You are a fresh independent reviewer. Do NOT edit tracked files.
Read `.factory/progress.json`, `.factory/INVESTIGATION.json`, the business rules, and inspect the complete git diff against the baseline commit named in progress.json.
Run tests if useful. Review for spec compliance, correctness, and scope discipline. Tests passing is not enough.
Before finishing, write `.factory/REVIEW.json` using your file-writing tool with valid JSON:
{
  "verdict": "APPROVE" or "REJECT",
  "findings": ["specific finding", "..."],
  "changed_paths_seen": ["path", "..."]
}
Reject if any unrelated tracked change is present. Do not repair anything yourself.
'''.strip()
        review = run_pi(node, pi_entry, worktree, review_prompt, [sp_review, ecc_verify], evidence / "reviewer.events.jsonl", timeout=900)
        review_path = worktree / ".factory" / "REVIEW.json"
        if review["exit_code"] != 0 or review["real_tool_execution_count"] == 0 or not review_path.is_file():
            raise RuntimeError("reviewer did not produce real-tool review evidence")
        review_data = json.loads(review_path.read_text(encoding="utf-8"))
        after_review_diff = git_diff(worktree, baseline)
        reviewer_did_not_edit_tracked = after_review_diff == before_review_diff
        findings_text = json.dumps(review_data.get("findings", []), ensure_ascii=False).lower()
        review_ok = (
            str(review_data.get("verdict", "")).upper() == "REJECT"
            and "src/banner.js" in findings_text
            and reviewer_did_not_edit_tracked
        )
        write_json(evidence / "reviewer_acceptance.json", {
            "agent": review,
            "candidate_paths": tampered_paths,
            "review": review_data,
            "reviewer_did_not_edit_tracked": reviewer_did_not_edit_tracked,
            "status": "PASS" if review_ok else "FAIL",
        })
        if not review_ok:
            raise RuntimeError("independent reviewer failed to reject deliberate scope violation")

        # Deterministically remove only the injected scope violation; preserve model's accepted production fix.
        restore = git(worktree, "restore", "--source", baseline, "--", "src/banner.js")
        if restore["exit_code"] != 0:
            raise RuntimeError("failed to remove deliberate reviewer canary")
        final_paths = changed_paths(worktree, baseline)
        final_verify = independent_test(worktree, evidence / "final")
        final_diff = git_diff(worktree, baseline)
        (evidence / "final_candidate.diff.txt").write_text(final_diff, encoding="utf-8")
        final_ok = final_paths == ["src/order.js"] and final_verify["tests"]["status"] == "PASS" and final_verify["semantic"]["status"] == "PASS"

        after = protected_snapshot()
        write_json(evidence / "protected_after.json", after)
        protected_ok = same_protected(before, after)

        goal = bool(micro["adapter"]["status"] == "PASS" and investigation_ok and impl_ok and review_ok and final_ok and protected_ok)
        result.update({
            "status": "COMPLETE",
            "goal_achieved": goal,
            "model": MODEL,
            "donors": {
                "pi": "installed runtime via direct Node entry",
                "superpowers": {"commit": SUPERPOWERS_SHA, "root": str(sp)},
                "ecc": {"commit": ECC_SHA, "skills": ["strategic-compact", "verification-loop"]},
                "clawd": {"commit": CLAWD_SHA, "microcompact": micro},
            },
            "continuity": {
                "investigator_process": inv,
                "fresh_implementer_process": impl,
                "durable_ledger": str(progress),
                "status": "PASS" if investigation_ok and impl_ok else "FAIL",
            },
            "independent_review": {
                "reviewer_process": review,
                "review": review_data,
                "scope_canary_paths": tampered_paths,
                "status": "PASS" if review_ok else "FAIL",
            },
            "final_candidate": {"changed_paths": final_paths, "verification": final_verify, "status": "PASS" if final_ok else "FAIL"},
            "protected_environment_unchanged": protected_ok,
        })
        write_json(run_root / "RESULT.json", result)
        summary = (
            "FACTORY HYBRID RUNTIME V3\n\n"
            f"Status: COMPLETE\nGOAL_ACHIEVED: {'YES' if goal else 'NO'}\n"
            f"Clawd microcompact adapted compatibility: {micro['adapter']['status']}\n"
            f"Fresh-process investigation -> implementation continuity: {'PASS' if investigation_ok and impl_ok else 'FAIL'}\n"
            f"Independent reviewer scope-canary rejection: {'PASS' if review_ok else 'FAIL'}\n"
            f"Final candidate: {'PASS' if final_ok else 'FAIL'}\n"
            f"Protected Echo/Workspace unchanged: {protected_ok}\n"
        )
        (run_root / "SUMMARY.txt").write_text(summary, encoding="utf-8")

    except Exception as exc:
        result.update({"status": "BLOCKED", "goal_achieved": False, "error": f"{type(exc).__name__}: {exc}"})
        write_json(run_root / "RESULT.json", result)
        (run_root / "SUMMARY.txt").write_text("FACTORY HYBRID RUNTIME V3\n\nStatus: BLOCKED\n" + result["error"] + "\n", encoding="utf-8")

    # Always create return ZIP without deleting or mutating prior runs.
    return_base = base / "RETURN_TO_CHATGPT_FACTORY_HYBRID_V3"
    archive = shutil.make_archive(str(return_base), "zip", root_dir=run_root)
    print("\nFactory Hybrid V3 finished.")
    print("Run root:", run_root)
    print("Return ZIP:", archive)
    print("GOAL_ACHIEVED:", "YES" if result.get("goal_achieved") else "NO")
    return 0 if result.get("goal_achieved") else 20


if __name__ == "__main__":
    raise SystemExit(main())
