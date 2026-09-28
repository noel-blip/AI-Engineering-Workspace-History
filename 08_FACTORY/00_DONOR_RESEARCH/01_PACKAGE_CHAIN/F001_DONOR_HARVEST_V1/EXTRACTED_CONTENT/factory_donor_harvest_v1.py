#!/usr/bin/env python3
# ASCII-only Windows runner for Echo Engineering Factory donor capability harvest V1.

from __future__ import annotations

import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import time
import traceback
import urllib.error
import urllib.request
import uuid
import zipfile
from pathlib import Path

SCHEMA = "echo-factory-donor-harvest-v1"
FACTORY_ROOT = Path.home() / "Documents" / "PI_FACTORY_TEST"
OLLAMA_API = "http://127.0.0.1:11434"
OLLAMA_OPENAI = "http://127.0.0.1:11434/v1"
MODELS_WANTED = ["qwen3.5:9b-q4_K_M", "qwen2.5-coder:14b"]
PI_PACKAGE = "@earendil-works/pi-coding-agent"

DONORS = {
    "pi": {
        "url": "https://github.com/earendil-works/pi.git",
        "sha": "e4ce7b449f4d91589c8760d6fbfa6eaaf82b05fe",
    },
    "superpowers": {
        "url": "https://github.com/obra/superpowers.git",
        "sha": "b36e0829c6d0140e93cfef2ca599b1b07d4a7797",
    },
    "ecc": {
        "url": "https://github.com/affaan-m/ECC.git",
        "sha": "dd6ee538aee0f548d4a6b520118f875431fd749e",
    },
    "clawd": {
        "url": "https://github.com/GPT-AGI/Clawd-Code.git",
        "sha": "9cde4754bacbc071dae6895a9503adc6fa3a7251",
    },
    "claude_source": {
        "url": "https://github.com/777genius/claude-code-source-code-full.git",
        "sha": "611aee9d37e4d068bf798aaef46e2f80301ac592",
    },
}

HARVEST_PLAN = {
    "pi": [
        ".pi/skills",
        "packages/agent/docs/harness.md",
        "packages/agent/docs/tool-durability.md",
        "packages/agent/docs/assistant-durability.md",
        "packages/agent/docs/runtime-simplification.md",
        "packages/agent/docs/plugins.md",
        "README.md",
    ],
    "superpowers": [
        "skills/systematic-debugging",
        "skills/test-driven-development",
        "skills/verification-before-completion",
        "skills/using-git-worktrees",
        "skills/subagent-driven-development",
        "skills/dispatching-parallel-agents",
        "skills/executing-plans",
        "skills/requesting-code-review",
        "skills/receiving-code-review",
        "docs/porting-to-a-new-harness.md",
        "README.md",
    ],
    "ecc": [
        "skills/agent-introspection-debugging",
        "skills/benchmark-methodology",
        "skills/eval-harness",
        "skills/strategic-compact",
        "skills/tdd-workflow",
        "skills/unified-memory",
        "skills/verification-loop",
        "skills/security-review",
        "skills/deep-research",
        "skills/documentation-lookup",
        "scripts/eval-harness.js",
        "scripts/lib/eval-harness",
        "examples/eval-harness",
        "docs/architecture/eval-harness-frameworks.md",
        "README.md",
    ],
    "clawd": [
        "src/tool_system",
        "src/providers/base.py",
        "src/providers/openai_compatible.py",
        "src/providers/openai_provider.py",
        "src/context_system",
        "src/skills",
        "src/compact_service",
        "src/agent/conversation.py",
        "README.md",
        "FEATURE_LIST.md",
    ],
    "claude_source": [
        "src/services/tools/toolExecution.ts",
        "src/Tool.ts",
        "src/utils/toolSearch.ts",
        "src/utils/worktree.ts",
        "src/utils/permissions",
        "src/utils/hooks",
        "src/services/compact",
        "src/commands/compact",
        "src/tools/ToolSearchTool",
        "src/tools/AgentTool",
        "src/tools/EnterWorktreeTool",
        "src/tools/ExitWorktreeTool",
        "src/tools/SkillTool",
        "src/tools/BashTool",
        "src/tools/FileReadTool",
        "src/tools/ReadTool",
        "src/tools/FileEditTool",
        "src/tools/EditTool",
        "src/tools/GlobTool",
        "src/tools/GrepTool",
        "docs/architecture.md",
        "docs/tools.md",
        "docs/subsystems.md",
        "README.md",
    ],
}

CAPABILITIES = {
    "tool_loop": ["agent_loop", "toolexecution", "tool call", "tool_use", "tool registry", "toolregistry"],
    "permissions": ["permission", "allowlist", "denylist", "approval"],
    "skills": ["skill.md", "/skills/", "skill loader", "skilltool"],
    "context": ["context", "workspace snapshot", "claude.md", "context builder"],
    "compaction": ["compact", "compaction", "microcompact", "summarized message"],
    "hooks": ["hook", "pretool", "posttool", "sessionstart"],
    "plugins": ["plugin", "extension"],
    "mcp": ["mcp", "model context protocol"],
    "subagents": ["subagent", "agenttool", "team", "swarm", "parallel agents"],
    "worktrees": ["worktree", "git worktree"],
    "sessions_resume": ["resume", "session persistence", "session store", "restore session"],
    "memory": ["memory", "sessionmemory", "unified-memory"],
    "tool_search": ["toolsearch", "tool search", "deferred tool", "tool discovery"],
    "verification_eval": ["verification", "verify", "eval harness", "evaluation", "acceptance"],
    "rollback_recovery": ["rollback", "revert", "recovery", "restore", "transaction"],
    "security": ["security review", "sandbox", "dangerous", "path allowed"],
    "adb_device": ["adb", "android", "apk", "device verify"],
    "vision": ["vision", "screenshot", "ui hierarchy", "image"],
}

TEXT_EXTS = {
    ".py", ".ts", ".tsx", ".js", ".mjs", ".cjs", ".json", ".md", ".toml",
    ".yaml", ".yml", ".txt", ".sh", ".cmd", ".ps1", ".html", ".css",
}


class Blocked(RuntimeError):
    pass


def now_stamp():
    return time.strftime("%Y%m%d_%H%M%S")


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(value, f, indent=2, sort_keys=True)
        f.write("\n")


def write_ascii(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="ascii", errors="strict", newline="\n") as f:
        f.write(text)


def decode(data):
    return data.decode("utf-8", errors="replace")


def run_capture(args, cwd=None, env=None, timeout=120):
    cp = subprocess.run(
        [str(x) for x in args],
        cwd=str(cwd) if cwd else None,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        shell=False,
        timeout=timeout,
    )
    return cp.returncode, cp.stdout, cp.stderr


def run_logged(args, cwd, stdout_path, stderr_path, env=None, timeout=600):
    stdout_path = Path(stdout_path)
    stderr_path = Path(stderr_path)
    stdout_path.parent.mkdir(parents=True, exist_ok=True)
    stderr_path.parent.mkdir(parents=True, exist_ok=True)
    creationflags = 0
    if os.name == "nt":
        creationflags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    with open(stdout_path, "wb") as out, open(stderr_path, "wb") as err:
        proc = subprocess.Popen(
            [str(x) for x in args],
            cwd=str(cwd),
            env=env,
            stdout=out,
            stderr=err,
            shell=False,
            creationflags=creationflags,
        )
        timed_out = False
        try:
            rc = proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
            if os.name == "nt":
                subprocess.run(
                    ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    shell=False,
                )
            else:
                proc.kill()
            try:
                rc = proc.wait(timeout=15)
            except Exception:
                rc = 124
            if rc == 0:
                rc = 124
        return rc, timed_out


def require_program(names, label):
    for name in names:
        value = shutil.which(name)
        if value:
            return Path(value).resolve()
    raise Blocked(label + " was not found on PATH.")


def parse_major(text):
    raw = text.strip()
    if raw.startswith("v"):
        raw = raw[1:]
    try:
        return int(raw.split(".", 1)[0])
    except Exception:
        return -1


def local_env():
    env = os.environ.copy()
    for key in ("NO_PROXY", "no_proxy"):
        values = [x.strip() for x in env.get(key, "").split(",") if x.strip()]
        for required in ("127.0.0.1", "localhost"):
            if required not in values:
                values.append(required)
        env[key] = ",".join(values)
    return env


def http_json(url, payload=None, timeout=60):
    data = None
    headers = {"Accept": "application/json"}
    method = "GET"
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
        method = "POST"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read()
    return json.loads(raw.decode("utf-8"))


def ollama_models():
    data = http_json(OLLAMA_API + "/api/tags", timeout=10)
    names = []
    for item in data.get("models", []):
        name = item.get("name") or item.get("model")
        if isinstance(name, str):
            names.append(name)
    return names


def resolve_model_name(wanted, installed):
    for name in installed:
        if name == wanted:
            return name
    wl = wanted.lower()
    for name in installed:
        if name.lower() == wl:
            return name
    return None


def raw_ollama_tool_probe(model, evidence_dir):
    payload = {
        "model": model,
        "stream": False,
        "messages": [
            {
                "role": "user",
                "content": (
                    "Protocol test. You must call the ReadProbe tool exactly once with "
                    "path equal to probe.txt. Do not answer with guessed file contents."
                ),
            }
        ],
        "tools": [
            {
                "type": "function",
                "function": {
                    "name": "ReadProbe",
                    "description": "Read the controlled protocol probe file.",
                    "parameters": {
                        "type": "object",
                        "properties": {"path": {"type": "string"}},
                        "required": ["path"],
                    },
                },
            }
        ],
    }
    started = time.time()
    try:
        result = http_json(OLLAMA_API + "/api/chat", payload=payload, timeout=300)
        duration = round(time.time() - started, 2)
        write_json(Path(evidence_dir) / (safe_name(model) + "_raw_ollama.json"), result)
        message = result.get("message") or {}
        calls = message.get("tool_calls") or []
        normalized = []
        for call in calls:
            fn = call.get("function") if isinstance(call, dict) else None
            normalized.append(fn if isinstance(fn, dict) else call)
        ok = any(
            isinstance(c, dict)
            and str(c.get("name", "")).lower() == "readprobe"
            and isinstance(c.get("arguments"), dict)
            and c.get("arguments", {}).get("path") == "probe.txt"
            for c in normalized
        )
        return {
            "status": "PASS" if ok else "FAIL",
            "duration_seconds": duration,
            "structured_tool_calls": normalized,
            "content": message.get("content"),
        }
    except Exception as exc:
        return {
            "status": "ERROR",
            "duration_seconds": round(time.time() - started, 2),
            "error": type(exc).__name__ + ": " + str(exc),
        }


def safe_name(text):
    return re.sub(r"[^A-Za-z0-9._-]+", "_", text)


def clone_exact(git_exe, name, spec, dest, evidence_dir):
    if dest.exists():
        raise Blocked("Unexpected donor destination already exists: " + str(dest))
    dest.mkdir(parents=True, exist_ok=False)
    log_out = Path(evidence_dir) / (name + "_clone.stdout.txt")
    log_err = Path(evidence_dir) / (name + "_clone.stderr.txt")
    commands = [
        [git_exe, "-C", dest, "init", "-q"],
        [git_exe, "-C", dest, "remote", "add", "origin", spec["url"]],
        [git_exe, "-C", dest, "fetch", "--depth", "1", "--no-tags", "origin", spec["sha"]],
        [git_exe, "-C", dest, "checkout", "--detach", "-q", "FETCH_HEAD"],
    ]
    all_out = []
    all_err = []
    for cmd in commands:
        rc, out, err = run_capture(cmd, timeout=600)
        all_out.append(out)
        all_err.append(err)
        if rc != 0:
            log_out.write_bytes(b"\n".join(all_out))
            log_err.write_bytes(b"\n".join(all_err))
            raise Blocked("Exact donor checkout failed for " + name + ". See clone logs.")
    log_out.write_bytes(b"\n".join(all_out))
    log_err.write_bytes(b"\n".join(all_err))
    rc, out, err = run_capture([git_exe, "-C", dest, "rev-parse", "HEAD"], timeout=60)
    if rc != 0:
        raise Blocked("Could not read donor HEAD for " + name)
    head = decode(out).strip()
    if head.lower() != spec["sha"].lower():
        raise Blocked("Pinned donor HEAD mismatch for " + name + ": " + head)
    return head


def repo_stats(root):
    count = 0
    total = 0
    by_ext = {}
    for p in root.rglob("*"):
        if not p.is_file() or ".git" in p.parts:
            continue
        try:
            size = p.stat().st_size
        except OSError:
            continue
        count += 1
        total += size
        ext = p.suffix.lower() or "<none>"
        by_ext[ext] = by_ext.get(ext, 0) + 1
    return {
        "files": count,
        "bytes": total,
        "top_extensions": sorted(by_ext.items(), key=lambda kv: (-kv[1], kv[0]))[:20],
    }


def scan_capabilities(root):
    scores = {cap: [] for cap in CAPABILITIES}
    placeholder_files = []
    for p in root.rglob("*"):
        if not p.is_file() or ".git" in p.parts:
            continue
        if p.suffix.lower() not in TEXT_EXTS and p.name not in {"LICENSE", "README", "AGENTS", "CLAUDE"}:
            continue
        try:
            if p.stat().st_size > 2 * 1024 * 1024:
                continue
            text = p.read_text(encoding="utf-8", errors="replace")
        except Exception:
            continue
        rel = str(p.relative_to(root)).replace("\\", "/")
        hay = (rel + "\n" + text[:250000]).lower()
        if "placeholder for the archived" in hay:
            placeholder_files.append(rel)
        for cap, terms in CAPABILITIES.items():
            score = 0
            for term in terms:
                tl = term.lower()
                if tl in rel.lower():
                    score += 6
                cnt = hay.count(tl)
                score += min(cnt, 8)
            if score > 0:
                scores[cap].append((score, rel))
    result = {}
    for cap, rows in scores.items():
        rows.sort(key=lambda t: (-t[0], t[1].lower()))
        result[cap] = {
            "matched_files": len(rows),
            "top_files": [{"score": s, "path": p} for s, p in rows[:12]],
        }
    return result, sorted(placeholder_files)


def copy_candidate(src, dst_root, donor, rel, manifest):
    source = src / rel
    if not source.exists():
        manifest.append({"donor": donor, "source": rel, "status": "MISSING"})
        return
    target_base = dst_root / donor / rel
    if source.is_file():
        target_base.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target_base)
        manifest.append({
            "donor": donor,
            "source": rel,
            "status": "COPIED",
            "bytes": target_base.stat().st_size,
            "sha256": sha256_file(target_base),
        })
        return
    for p in source.rglob("*"):
        if not p.is_file() or ".git" in p.parts:
            continue
        rel_child = p.relative_to(src)
        target = dst_root / donor / rel_child
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, target)
        manifest.append({
            "donor": donor,
            "source": str(rel_child).replace("\\", "/"),
            "status": "COPIED",
            "bytes": target.stat().st_size,
            "sha256": sha256_file(target),
        })


def harvest_candidates(donor_roots, harvest_root):
    manifest = []
    for donor, items in HARVEST_PLAN.items():
        src = donor_roots[donor]
        for rel in items:
            copy_candidate(src, harvest_root, donor, rel, manifest)
    return manifest


def clawd_quality_checks(root):
    result = {}
    wt = root / "src" / "tool_system" / "tools" / "worktree.py"
    if wt.is_file():
        text = wt.read_text(encoding="utf-8", errors="replace").lower()
        result["worktree_file_present"] = True
        result["worktree_invokes_git"] = ("git worktree" in text or "subprocess" in text or "gitpython" in text)
        result["worktree_uses_directory_only_signals"] = ("mkdir" in text and ".clawd" in text and "worktrees" in text)
    else:
        result["worktree_file_present"] = False
    for rel in (
        "src/tool_system/agent_loop.py",
        "src/tool_system/registry.py",
        "src/providers/openai_compatible.py",
        "src/context_system/builder.py",
    ):
        result[rel] = (root / rel).is_file()
    return result


def superpowers_checks(root):
    names = [
        "systematic-debugging",
        "test-driven-development",
        "verification-before-completion",
        "using-git-worktrees",
        "subagent-driven-development",
        "dispatching-parallel-agents",
        "executing-plans",
    ]
    return {name: (root / "skills" / name / "SKILL.md").is_file() for name in names}


def ecc_checks(root):
    names = [
        "agent-introspection-debugging",
        "benchmark-methodology",
        "eval-harness",
        "strategic-compact",
        "tdd-workflow",
        "unified-memory",
        "verification-loop",
        "security-review",
        "deep-research",
        "documentation-lookup",
    ]
    return {name: (root / "skills" / name / "SKILL.md").is_file() for name in names}


def claude_source_checks(root):
    items = [
        "src/services/tools/toolExecution.ts",
        "src/utils/worktree.ts",
        "src/utils/toolSearch.ts",
        "src/utils/permissions",
        "src/services/compact",
        "src/tools/AgentTool",
        "src/tools/ToolSearchTool",
    ]
    result = {rel: (root / rel).exists() for rel in items}
    wt = root / "src" / "utils" / "worktree.ts"
    if wt.is_file():
        text = wt.read_text(encoding="utf-8", errors="replace").lower()
        result["worktree_git_signals"] = ("git" in text and "worktree" in text)
    return result


def find_npm_cli(node_exe):
    candidates = []
    node_dir = Path(node_exe).parent
    candidates.append(node_dir / "node_modules" / "npm" / "bin" / "npm-cli.js")
    wrapper = shutil.which("npm.cmd") or shutil.which("npm")
    if wrapper:
        candidates.append(Path(wrapper).resolve().parent / "node_modules" / "npm" / "bin" / "npm-cli.js")
    pf = os.environ.get("ProgramFiles")
    if pf:
        candidates.append(Path(pf) / "nodejs" / "node_modules" / "npm" / "bin" / "npm-cli.js")
    seen = set()
    for p in candidates:
        key = str(p).lower()
        if key in seen:
            continue
        seen.add(key)
        if p.is_file():
            return p.resolve()
    return None


def npm_global_root(node_exe, npm_cli):
    if not npm_cli:
        return None
    rc, out, err = run_capture([node_exe, npm_cli, "root", "-g"], timeout=120)
    if rc != 0:
        return None
    p = Path(decode(out).strip().splitlines()[-1]).resolve()
    return p if p.is_dir() else None


def resolve_pi_entry(node_exe):
    npm_cli = find_npm_cli(node_exe)
    root = npm_global_root(node_exe, npm_cli)
    if not root:
        return None, None
    package_dir = root / "@earendil-works" / "pi-coding-agent"
    package_json = package_dir / "package.json"
    if not package_json.is_file():
        return None, None
    meta = json.loads(package_json.read_text(encoding="utf-8"))
    bin_value = meta.get("bin")
    rel = None
    if isinstance(bin_value, str):
        rel = bin_value
    elif isinstance(bin_value, dict):
        rel = bin_value.get("pi") or (next(iter(bin_value.values())) if len(bin_value) == 1 else None)
    if not rel:
        return None, str(meta.get("version", "unknown"))
    entry = (package_dir / rel).resolve()
    return (entry if entry.is_file() else None), str(meta.get("version", "unknown"))


def pi_metadata_probe(node_exe, evidence_dir):
    entry, version = resolve_pi_entry(node_exe)
    result = {"installed": bool(entry), "version": version, "entry": str(entry) if entry else None}
    if entry:
        rc, out, err = run_capture([node_exe, entry, "--help"], timeout=120)
        (Path(evidence_dir) / "pi_help.stdout.txt").write_bytes(out)
        (Path(evidence_dir) / "pi_help.stderr.txt").write_bytes(err)
        text = decode(out) + "\n" + decode(err)
        flags = ["--skill", "--no-skills", "--no-extensions", "--no-context-files", "--mode", "--no-session"]
        result["help_exit"] = rc
        result["required_flags"] = {flag: (flag in text) for flag in flags}
    return result


def run_ecc_eval(node_exe, ecc_root, evidence_dir):
    script = ecc_root / "scripts" / "eval-harness.js"
    if not script.is_file():
        return {"status": "MISSING", "script": str(script)}
    started = time.time()
    out = Path(evidence_dir) / "ecc_eval_harness.stdout.txt"
    err = Path(evidence_dir) / "ecc_eval_harness.stderr.txt"
    rc, timed_out = run_logged([node_exe, script, "example"], ecc_root, out, err, timeout=300)
    return {
        "status": "PASS" if rc == 0 and not timed_out else "FAIL",
        "exit_code": rc,
        "timed_out": timed_out,
        "duration_seconds": round(time.time() - started, 2),
    }


def ensure_openai_target(python_exe, deps_dir, evidence_dir):
    marker = deps_dir / "openai"
    if marker.is_dir():
        return {"status": "PRESENT"}
    deps_dir.mkdir(parents=True, exist_ok=True)
    out = Path(evidence_dir) / "pip_openai.stdout.txt"
    err = Path(evidence_dir) / "pip_openai.stderr.txt"
    rc, timed_out = run_logged(
        [python_exe, "-m", "pip", "install", "--disable-pip-version-check", "--no-input", "--target", deps_dir, "openai>=1.0.0"],
        Path.home(), out, err, timeout=600,
    )
    if rc != 0 or timed_out or not marker.is_dir():
        return {"status": "FAIL", "exit_code": rc, "timed_out": timed_out}
    return {"status": "INSTALLED", "exit_code": rc, "timed_out": timed_out}


def make_clawd_probe_script(path):
    code = r'''from __future__ import annotations
import json
import sys
from pathlib import Path

clawd_root = Path(sys.argv[1]).resolve()
workspace = Path(sys.argv[2]).resolve()
model = sys.argv[3]
expected = sys.argv[4]
sys.path.insert(0, str(clawd_root))

from src.agent.conversation import Conversation
from src.providers.openai_provider import OpenAIProvider
from src.tool_system.agent_loop import run_agent_loop
from src.tool_system.context import ToolContext
from src.tool_system.protocol import ToolResult
from src.tool_system.registry import ToolRegistry, ToolSpec

class ReadProbeTool:
    def spec(self):
        return ToolSpec(
            name="ReadProbe",
            description="Read the controlled probe file and return its exact first line.",
            input_schema={
                "type": "object",
                "additionalProperties": False,
                "properties": {"path": {"type": "string"}},
                "required": ["path"],
            },
            is_read_only=True,
            strict=True,
        )

    def check_permissions(self, tool_input, context):
        from src.tool_system.permission_handler import PermissionResult
        return PermissionResult.allow()

    def run(self, tool_input, context):
        p = context.ensure_allowed_path(tool_input["path"])
        value = p.read_text(encoding="utf-8").splitlines()[0]
        return ToolResult(name="ReadProbe", output={"value": value})

conv = Conversation()
conv.add_user_message(
    "Use the ReadProbe tool to read probe.txt. Do not guess. After receiving the tool result, "
    "answer exactly PROBE_VALUE=<the exact first line returned by the tool>."
)
provider = OpenAIProvider(api_key="ollama", base_url="http://127.0.0.1:11434/v1", model=model)
registry = ToolRegistry([ReadProbeTool()])
ctx = ToolContext(workspace_root=workspace, cwd=workspace)
events = []

def on_event(event):
    events.append({
        "kind": event.kind,
        "tool_name": event.tool_name,
        "tool_input": event.tool_input,
        "tool_output": event.tool_output,
        "is_error": event.is_error,
        "error": event.error,
    })

result = run_agent_loop(
    conversation=conv,
    provider=provider,
    tool_registry=registry,
    tool_context=ctx,
    max_turns=4,
    stream=False,
    verbose=False,
    on_event=on_event,
)
called = any(str(e.get("tool_name", "")).lower() == "readprobe" for e in events)
passed = called and ("PROBE_VALUE=" + expected) in result.response_text
print(json.dumps({
    "model": model,
    "passed": passed,
    "tool_called": called,
    "response_text": result.response_text,
    "num_turns": result.num_turns,
    "events": events,
}, ensure_ascii=False))
sys.exit(0 if passed else 7)
'''
    write_ascii(path, code)


def run_clawd_probe(python_exe, deps_dir, clawd_root, model, run_root, evidence_dir):
    probe_workspace = Path(run_root) / "MODEL_PROBES" / ("clawd_" + safe_name(model))
    probe_workspace.mkdir(parents=True, exist_ok=False)
    expected = "FACTORY_DONOR_PROBE_" + uuid.uuid4().hex[:12]
    write_ascii(probe_workspace / "probe.txt", expected + "\n")
    script = Path(run_root) / "clawd_protocol_probe.py"
    if not script.is_file():
        make_clawd_probe_script(script)
    env = local_env()
    old_pp = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = str(deps_dir) + (os.pathsep + old_pp if old_pp else "")
    out = Path(evidence_dir) / (safe_name(model) + "_clawd_probe.stdout.txt")
    err = Path(evidence_dir) / (safe_name(model) + "_clawd_probe.stderr.txt")
    started = time.time()
    rc, timed_out = run_logged(
        [python_exe, script, clawd_root, probe_workspace, model, expected],
        run_root, out, err, env=env, timeout=600,
    )
    parsed = None
    if out.is_file():
        lines = out.read_text(encoding="utf-8", errors="replace").strip().splitlines()
        for line in reversed(lines):
            try:
                parsed = json.loads(line)
                break
            except Exception:
                continue
    return {
        "status": "PASS" if rc == 0 and parsed and parsed.get("passed") else "FAIL",
        "exit_code": rc,
        "timed_out": timed_out,
        "duration_seconds": round(time.time() - started, 2),
        "parsed": parsed,
    }


def git_state_fingerprint(git_exe, repo):
    repo = Path(repo)
    if not repo.is_dir() or not (repo / ".git").exists():
        return {"present": False}
    pieces = []
    result = {"present": True}
    for name, args in (
        ("head", ["rev-parse", "HEAD"]),
        ("status", ["status", "--porcelain=v1", "--untracked-files=all"]),
        ("diff", ["diff", "--binary"]),
        ("cached", ["diff", "--cached", "--binary"]),
    ):
        rc, out, err = run_capture([git_exe, "-C", repo] + args, timeout=180)
        if rc != 0:
            raise Blocked("Could not fingerprint protected Git repo: " + str(repo))
        pieces.append(name.encode("ascii") + b"\0" + out)
        if name == "head":
            result["head"] = decode(out).strip()
        result[name + "_sha256"] = sha256_bytes(out)
    result["fingerprint"] = sha256_bytes(b"\n".join(pieces))
    return result


def generic_tree_fingerprint(root):
    root = Path(root)
    if not root.is_dir():
        return {"present": False}
    include = [root / "main.py", root / "workspace", root / "tests", root / "docs", root / "examples", root / "installer"]
    files = []
    for item in include:
        if item.is_file():
            files.append(item)
        elif item.is_dir():
            files.extend(p for p in item.rglob("*") if p.is_file())
    h = hashlib.sha256()
    count = 0
    total = 0
    for p in sorted(set(files), key=lambda x: str(x).lower()):
        rel = str(p.relative_to(root)).replace("\\", "/")
        size = p.stat().st_size
        h.update(rel.encode("utf-8"))
        h.update(b"\0")
        h.update(sha256_file(p).encode("ascii"))
        h.update(b"\0")
        h.update(str(size).encode("ascii"))
        h.update(b"\n")
        count += 1
        total += size
    return {"present": True, "fingerprint": h.hexdigest(), "file_count": count, "bytes": total}


def protected_snapshot(git_exe):
    echo_root = Path(r"C:\Users\91939\Downloads\Echo-Music-main\Echo-Music-main")
    workspace_root = Path(r"C:\Users\91939\Documents\Evidence Collection on Agent\Agent")
    result = {
        "echo_music": git_state_fingerprint(git_exe, echo_root) if echo_root.is_dir() else {"present": False},
    }
    if workspace_root.is_dir():
        result["workspace"] = git_state_fingerprint(git_exe, workspace_root) if (workspace_root / ".git").exists() else generic_tree_fingerprint(workspace_root)
    else:
        result["workspace"] = {"present": False}
    return result


def matrix_mark(scan, cap):
    n = scan.get(cap, {}).get("matched_files", 0)
    if n >= 8:
        return "HIGH"
    if n >= 3:
        return "MED"
    if n >= 1:
        return "LOW"
    return "NONE"


def build_matrix(scans):
    matrix = {}
    for cap in CAPABILITIES:
        matrix[cap] = {donor: matrix_mark(scan, cap) for donor, scan in scans.items()}
    return matrix


def matrix_markdown(matrix):
    donors = list(DONORS.keys())
    lines = ["# Donor Capability Harvest V1", "", "Static source-signal matrix. HIGH/MED/LOW means source evidence density, not automatic quality.", ""]
    lines.append("| Capability | " + " | ".join(donors) + " |")
    lines.append("| --- | " + " | ".join(["---"] * len(donors)) + " |")
    for cap, row in matrix.items():
        lines.append("| " + cap + " | " + " | ".join(row[d] for d in donors) + " |")
    lines.append("")
    return "\n".join(lines)


def package_result(run_root):
    zip_path = Path(run_root) / "RETURN_TO_CHATGPT_DONOR_HARVEST.zip"
    latest = FACTORY_ROOT / "RETURN_TO_CHATGPT_DONOR_HARVEST.zip"
    include_roots = [
        Path(run_root) / "RESULT.json",
        Path(run_root) / "SUMMARY.txt",
        Path(run_root) / "CAPABILITY_MATRIX.md",
        Path(run_root) / "EVIDENCE",
        Path(run_root) / "HARVEST",
        Path(run_root) / "BLOCKER.json",
    ]
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for item in include_roots:
            if not item.exists():
                continue
            if item.is_file():
                z.write(item, arcname=item.name)
            else:
                for p in item.rglob("*"):
                    if p.is_file():
                        z.write(p, arcname=str(p.relative_to(run_root)).replace("\\", "/"))
    shutil.copy2(zip_path, latest)
    return zip_path, latest


def package_self_test():
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        donor = root / "donor"
        donor.mkdir()
        (donor / "skills").mkdir()
        write_ascii(donor / "skills" / "SKILL.md", "tool call permission worktree verification\n")
        (donor / "src").mkdir()
        write_ascii(donor / "src" / "agent_loop.py", "# agent_loop tool call context compact\n")
        scan, placeholders = scan_capabilities(donor)
        assert scan["tool_loop"]["matched_files"] >= 1
        assert scan["permissions"]["matched_files"] >= 1
        assert scan["worktrees"]["matched_files"] >= 1
        assert placeholders == []
        harvest = root / "harvest"
        manifest = []
        copy_candidate(donor, harvest, "synthetic", "skills", manifest)
        assert any(x.get("status") == "COPIED" for x in manifest)
        assert (harvest / "synthetic" / "skills" / "SKILL.md").is_file()
        for name, spec in DONORS.items():
            assert re.fullmatch(r"[0-9a-f]{40}", spec["sha"])
            assert spec["url"].startswith("https://github.com/")
    print("PACKAGE_SELF_TEST: PASS")
    return 0


def main():
    if "--self-test" in sys.argv:
        return package_self_test()

    if os.name != "nt" or platform.system().lower() != "windows":
        print("FACTORY_DONOR_HARVEST_BLOCKED")
        print("This runner is intentionally Windows-only.")
        return 20

    FACTORY_ROOT.mkdir(parents=True, exist_ok=True)
    run_root = FACTORY_ROOT / ("FACTORY_DONOR_HARVEST_V1_" + now_stamp() + "_" + uuid.uuid4().hex[:8])
    if run_root.exists():
        print("FACTORY_DONOR_HARVEST_BLOCKED")
        print("Unexpected unique run root already exists: " + str(run_root))
        return 20
    run_root.mkdir(parents=True, exist_ok=False)
    evidence = run_root / "EVIDENCE"
    evidence.mkdir()
    donor_root = run_root / "DONORS"
    donor_root.mkdir()
    harvest_root = run_root / "HARVEST"
    harvest_root.mkdir()

    state = {"schema": SCHEMA, "status": "STARTED", "run_root": str(run_root)}
    try:
        print("=" * 72)
        print("FACTORY DONOR CAPABILITY HARVEST V1")
        print("Windows-safe runner: CMD launcher + Python only; no PowerShell.")
        print("=" * 72)
        print("PREFLIGHT")

        python_exe = Path(sys.executable).resolve()
        git_exe = require_program(["git.exe", "git"], "Git")
        node_exe = require_program(["node.exe", "node"], "Node.js")

        py_ver = platform.python_version()
        if parse_major(py_ver) < 3:
            raise Blocked("Python 3 is required.")
        rc, out, err = run_capture([git_exe, "--version"], timeout=30)
        if rc != 0:
            raise Blocked("Git version check failed.")
        git_ver = decode(out).strip()
        rc, out, err = run_capture([node_exe, "--version"], timeout=30)
        if rc != 0:
            raise Blocked("Node.js version check failed.")
        node_ver = decode(out).strip()
        if parse_major(node_ver) < 18:
            raise Blocked("Node.js 18+ is required for donor mechanical tests.")

        installed_models = ollama_models()
        resolved_models = {wanted: resolve_model_name(wanted, installed_models) for wanted in MODELS_WANTED}
        if not any(resolved_models.values()):
            raise Blocked("Neither expected local model is visible from the Ollama API.")

        protected_before = protected_snapshot(git_exe)
        write_json(evidence / "protected-before.json", protected_before)

        pi_meta = pi_metadata_probe(node_exe, evidence)

        preflight = {
            "python": str(python_exe),
            "python_version": py_ver,
            "git": str(git_exe),
            "git_version": git_ver,
            "node": str(node_exe),
            "node_version": node_ver,
            "ollama_api": OLLAMA_API,
            "installed_models": installed_models,
            "resolved_models": resolved_models,
            "installed_pi": pi_meta,
            "powershell_used": False,
            "shell_false_subprocess_policy": True,
        }
        write_json(evidence / "preflight.json", preflight)
        print("Environment preflight: PASS")
        print("Python:", py_ver)
        print("Node:", node_ver)
        print("Models:", ", ".join(x for x in resolved_models.values() if x))
        print("")

        print("PINNED DONOR CHECKOUTS")
        donor_roots = {}
        donor_evidence = {}
        for name, spec in DONORS.items():
            print("  cloning", name)
            dest = donor_root / name
            head = clone_exact(git_exe, name, spec, dest, evidence)
            stats = repo_stats(dest)
            donor_roots[name] = dest
            donor_evidence[name] = {"url": spec["url"], "pinned_sha": spec["sha"], "head": head, "stats": stats}
            print("   PASS", head[:12], stats["files"], "files")
        write_json(evidence / "donors.json", donor_evidence)

        print("")
        print("STATIC CAPABILITY HARVEST")
        scans = {}
        placeholders = {}
        for name, root in donor_roots.items():
            scan, ph = scan_capabilities(root)
            scans[name] = scan
            placeholders[name] = ph
            write_json(evidence / (name + "_capability_scan.json"), scan)
            write_json(evidence / (name + "_placeholder_files.json"), ph)
            print("  scanned", name)
        matrix = build_matrix(scans)
        write_json(evidence / "capability_matrix.json", matrix)
        write_ascii(run_root / "CAPABILITY_MATRIX.md", matrix_markdown(matrix))

        quality = {
            "clawd": clawd_quality_checks(donor_roots["clawd"]),
            "superpowers": superpowers_checks(donor_roots["superpowers"]),
            "ecc": ecc_checks(donor_roots["ecc"]),
            "claude_source": claude_source_checks(donor_roots["claude_source"]),
            "placeholder_counts": {name: len(items) for name, items in placeholders.items()},
        }
        write_json(evidence / "quality_checks.json", quality)

        print("")
        print("EXTRACTING TARGETED REUSABLE CANDIDATES")
        manifest = harvest_candidates(donor_roots, harvest_root)
        write_json(harvest_root / "HARVEST_MANIFEST.json", manifest)
        copied = [x for x in manifest if x.get("status") == "COPIED"]
        missing = [x for x in manifest if x.get("status") == "MISSING"]
        print("  copied files:", len(copied))
        print("  planned paths missing:", len(missing))

        print("")
        print("ECC MECHANICAL EVAL-HARNESS TEST")
        ecc_eval = run_ecc_eval(node_exe, donor_roots["ecc"], evidence)
        print("  ECC eval harness:", ecc_eval["status"])

        print("")
        print("RAW OLLAMA STRUCTURED TOOL PROTOCOL TESTS")
        raw_protocol = {}
        for wanted, model in resolved_models.items():
            if not model:
                raw_protocol[wanted] = {"status": "MISSING_MODEL"}
                print("  ", wanted, ": MISSING_MODEL")
                continue
            result = raw_ollama_tool_probe(model, evidence)
            raw_protocol[wanted] = result
            print("  ", model, ":", result["status"])

        print("")
        print("CLAWD-CODE ACTUAL AGENT-LOOP PROTOCOL TESTS")
        deps_dir = run_root / "PYDEPS"
        pip_state = ensure_openai_target(python_exe, deps_dir, evidence)
        clawd_protocol = {}
        if pip_state["status"] == "FAIL":
            for wanted in MODELS_WANTED:
                clawd_protocol[wanted] = {"status": "BLOCKED_DEPENDENCY", "pip": pip_state}
            print("  Clawd probe blocked: isolated OpenAI SDK dependency install failed.")
        else:
            for wanted, model in resolved_models.items():
                if not model:
                    clawd_protocol[wanted] = {"status": "MISSING_MODEL"}
                    print("  ", wanted, ": MISSING_MODEL")
                    continue
                result = run_clawd_probe(python_exe, deps_dir, donor_roots["clawd"], model, run_root, evidence)
                clawd_protocol[wanted] = result
                print("  ", model, ":", result["status"])

        protected_after = protected_snapshot(git_exe)
        write_json(evidence / "protected-after.json", protected_after)
        protected_unchanged = (protected_before == protected_after)

        result = {
            "schema": SCHEMA,
            "status": "COMPLETE",
            "preflight": preflight,
            "donors": donor_evidence,
            "capability_matrix": matrix,
            "quality_checks": quality,
            "harvest": {
                "copied_file_records": len(copied),
                "missing_planned_paths": missing,
                "manifest": "HARVEST/HARVEST_MANIFEST.json",
            },
            "mechanical_tests": {
                "ecc_eval_harness": ecc_eval,
                "raw_ollama_tool_protocol": raw_protocol,
                "clawd_agent_loop_protocol": clawd_protocol,
            },
            "protected_environment_unchanged": protected_unchanged,
            "automatic_factory_integration_performed": False,
            "echo_music_modified": False,
            "workspace_modified": False,
        }
        write_json(run_root / "RESULT.json", result)

        summary_lines = [
            "FACTORY DONOR CAPABILITY HARVEST V1",
            "",
            "Environment preflight: PASS",
            "PowerShell used: NO",
            "Pinned donors checked out: " + str(len(donor_evidence)),
            "Harvested file records: " + str(len(copied)),
            "Missing planned paths: " + str(len(missing)),
            "ECC eval harness: " + str(ecc_eval.get("status")),
            "",
            "Raw Ollama structured tool protocol:",
        ]
        for model, r in raw_protocol.items():
            summary_lines.append("  " + model + ": " + str(r.get("status")))
        summary_lines.append("")
        summary_lines.append("Clawd-Code actual agent loop:")
        for model, r in clawd_protocol.items():
            summary_lines.append("  " + model + ": " + str(r.get("status")))
        summary_lines.extend([
            "",
            "Protected Echo Music / Workspace unchanged: " + str(protected_unchanged),
            "Factory integration performed: NO",
            "",
            "See RESULT.json, CAPABILITY_MATRIX.md, EVIDENCE/, and HARVEST/.",
            "",
        ])
        write_ascii(run_root / "SUMMARY.txt", "\n".join(summary_lines))

        zip_path, latest = package_result(run_root)
        print("")
        print("=" * 72)
        print("DONOR HARVEST COMPLETE")
        print("=" * 72)
        print("Protected Echo Music / Workspace unchanged:", protected_unchanged)
        print("Upload this ZIP to ChatGPT:")
        print(str(latest))
        return 0

    except Blocked as exc:
        write_json(run_root / "BLOCKER.json", {"schema": SCHEMA, "status": "BLOCKED", "message": str(exc)})
        write_ascii(run_root / "SUMMARY.txt", "FACTORY DONOR HARVEST BLOCKED\n\n" + str(exc) + "\n")
        try:
            package_result(run_root)
        except Exception:
            pass
        print("")
        print("FACTORY_DONOR_HARVEST_BLOCKED")
        print(str(exc))
        print("Diagnostic ZIP:")
        print(str(FACTORY_ROOT / "RETURN_TO_CHATGPT_DONOR_HARVEST.zip"))
        return 20

    except Exception as exc:
        (evidence / "internal_exception.txt").write_text(traceback.format_exc(), encoding="utf-8", errors="replace")
        write_json(run_root / "BLOCKER.json", {"schema": SCHEMA, "status": "INTERNAL_FAILURE", "message": type(exc).__name__ + ": " + str(exc)})
        write_ascii(run_root / "SUMMARY.txt", "FACTORY DONOR HARVEST INTERNAL FAILURE\n\n" + type(exc).__name__ + ": " + str(exc) + "\n")
        try:
            package_result(run_root)
        except Exception:
            pass
        print("")
        print("FACTORY_DONOR_HARVEST_INTERNAL_FAILURE")
        print(type(exc).__name__ + ": " + str(exc))
        print("Diagnostic ZIP:")
        print(str(FACTORY_ROOT / "RETURN_TO_CHATGPT_DONOR_HARVEST.zip"))
        return 30


if __name__ == "__main__":
    raise SystemExit(main())
