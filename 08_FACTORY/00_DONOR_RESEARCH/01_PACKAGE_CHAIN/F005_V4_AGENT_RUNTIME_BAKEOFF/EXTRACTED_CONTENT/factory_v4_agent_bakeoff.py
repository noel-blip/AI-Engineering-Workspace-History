from __future__ import annotations

import ctypes
import datetime as dt
import hashlib
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
import uuid
import zipfile
from pathlib import Path
from typing import Any

SCHEMA = "echo-factory-v4-agent-runtime-harvest-bakeoff"
MODEL = "qwen3.5:9b-q4_K_M"
ROOT = Path.home() / "Documents" / "PI_FACTORY_TEST"
PACKAGE_ROOT = Path(__file__).resolve().parent

DONORS = {
    "pi": {
        "repo": "https://github.com/earendil-works/pi.git",
        "sha": "e4ce7b449f4d91589c8760d6fbfa6eaaf82b05fe",
        "patterns": [
            "/packages/coding-agent/examples/extensions/subagent/",
            "/packages/coding-agent/src/core/skills.ts",
            "/packages/agent/README.md",
            "/packages/durable/",
            "/packages/telemetry/",
        ],
    },
    "superpowers": {
        "repo": "https://github.com/obra/superpowers.git",
        "sha": "b36e0829c6d0140e93cfef2ca599b1b07d4a7797",
        "patterns": [
            "/skills/subagent-driven-development/",
            "/skills/dispatching-parallel-agents/",
            "/skills/requesting-code-review/",
            "/skills/systematic-debugging/",
            "/skills/verification-before-completion/",
            "/skills/using-git-worktrees/",
        ],
    },
    "claude_code": {
        "repo": "https://github.com/777genius/claude-code-source-code-full.git",
        "sha": "611aee9d37e4d068bf798aaef46e2f80301ac592",
        "patterns": [
            "/src/tools/AgentTool/",
            "/src/tools/TeamCreateTool/",
            "/src/tools/TeamDeleteTool/",
            "/src/tools/SendMessageTool/",
            "/src/tools/shared/spawnMultiAgent.ts",
            "/src/utils/teammateMailbox.ts",
            "/src/utils/swarm/teamHelpers.ts",
            "/src/utils/swarm/",
            "/src/tasks/LocalShellTask/killShellTasks.ts",
            "/src/utils/toolResultStorage.ts",
            "/src/utils/sessionStorage.ts",
        ],
    },
    "cline": {
        "repo": "https://github.com/cline/cline.git",
        "sha": "f3281953f801f4c904c6fd321aec23c30c58b5e5",
        "patterns": [
            "/sdk/examples/plugins/agents-squad/",
            "/sdk/packages/sdk/package.json",
            "/sdk/README.md",
            "/docs/sdk/model-providers.mdx",
        ],
    },
    "hermes": {
        "repo": "https://github.com/NousResearch/hermes-agent.git",
        "sha": "1e4952ddba1bc585416ad43438d60183380035cd",
        "patterns": [
            "/tools/delegate_tool.py",
            "/tools/delegate_tool_toolsets.py",
            "/tools/delegate_tool_progress.py",
            "/tools/async_delegation.py",
            "/agent/delegation_context.py",
            "/hermes_cli/config_defaults.py",
            "/tools/session_search_tool.py",
            "/hermes_cli/mem_trim.py",
            "/gateway/agent_cache_pressure.py",
            "/evals/delegation_group_schema/",
            "/skills/software-development/requesting-code-review/",
            "/skills/software-development/systematic-debugging/",
        ],
    },
    "goose": {
        "repo": "https://github.com/aaif-goose/goose.git",
        "sha": "86d6eb99f3d57e89f7c0ca7a1dbb55187d01e52a",
        "patterns": [
            "/crates/goose/src/agents/platform_extensions/summon.rs",
            "/crates/goose/src/agents/platform_extensions/mod.rs",
            "/crates/goose/src/agents/extension_manager/",
            "/crates/goose/src/recipe/",
            "/crates/goose-sdk-types/src/custom_requests/recipe.rs",
            "/documentation/docs/guides/context-engineering/subagents.mdx",
            "/documentation/docs/guides/recipes/recipe-reference.md",
        ],
    },
    "qwen_code": {
        "repo": "https://github.com/QwenLM/qwen-code.git",
        "sha": "537311b8a5d85fd12ab2cff84b418e3a908ca830",
        "patterns": [
            "/packages/core/src/agents/team/",
            "/packages/core/src/tools/team-create.ts",
            "/packages/core/src/tools/agent/",
            "/packages/core/src/memory/",
            "/docs/users/features/sub-agents.md",
            "/docs/users/features/memory.md",
            "/docs/design/2026-07-16-default-background-subagents.md",
            "/docs/design/2026-07-22-background-agent-roster-restore.md",
        ],
    },
    "clawd": {
        "repo": "https://github.com/GPT-AGI/Clawd-Code.git",
        "sha": "9cde4754bacbc071dae6895a9503adc6fa3a7251",
        "patterns": [
            "/src/tool_system/agent_loop.py",
            "/src/tool_system/registry.py",
            "/src/providers/openai_compatible.py",
            "/src/context_system/microcompact.py",
            "/src/agent/conversation.py",
        ],
    },
}

CLINE_NPM_VERSION = "0.0.83"


def now() -> str:
    return dt.datetime.now().strftime("%H:%M:%S")


def log(msg: str) -> None:
    print(f"[{now()}] {msg}", flush=True)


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


def run_capture(cmd: list[str], *, cwd: Path | None = None, timeout: int = 300, env: dict[str, str] | None = None) -> dict[str, Any]:
    started = time.time()
    try:
        p = subprocess.run(
            cmd,
            cwd=str(cwd) if cwd else None,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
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
            "stdout": e.stdout if isinstance(e.stdout, str) else "",
            "stderr": e.stderr if isinstance(e.stderr, str) else "",
            "timed_out": True,
            "duration_seconds": round(time.time() - started, 2),
        }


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
    ok = ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat))
    if not ok:
        return {}
    gib = 1024 ** 3
    return {
        "load_percent": int(stat.dwMemoryLoad),
        "total_gib": round(stat.ullTotalPhys / gib, 2),
        "available_gib": round(stat.ullAvailPhys / gib, 2),
        "used_gib": round((stat.ullTotalPhys - stat.ullAvailPhys) / gib, 2),
    }


def memory_ok(min_available_gib: float = 2.5) -> tuple[bool, dict[str, Any]]:
    snap = memory_snapshot()
    if not snap:
        return True, snap
    return float(snap.get("available_gib", 999.0)) >= min_available_gib, snap


def run_streamed(
    cmd: list[str],
    *,
    cwd: Path,
    evidence_out: Path,
    evidence_err: Path,
    timeout: int,
    label: str,
    env: dict[str, str] | None = None,
    event_parser=None,
) -> dict[str, Any]:
    started = time.time()
    stdout_lines: list[str] = []
    stderr_lines: list[str] = []
    q: queue.Queue[tuple[str, str] | None] = queue.Queue()
    process = subprocess.Popen(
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
    )

    def reader(stream, tag: str) -> None:
        try:
            for line in iter(stream.readline, ""):
                q.put((tag, line))
        finally:
            q.put(None)

    threads = [
        threading.Thread(target=reader, args=(process.stdout, "stdout"), daemon=True),
        threading.Thread(target=reader, args=(process.stderr, "stderr"), daemon=True),
    ]
    for t in threads:
        t.start()

    done_readers = 0
    last_heartbeat = 0.0
    parsed: list[dict[str, Any]] = []
    timed_out = False
    while True:
        elapsed = time.time() - started
        if elapsed > timeout:
            timed_out = True
            process.kill()
            log(f"{label}: timeout after {int(elapsed)}s; process terminated")
            break
        try:
            item = q.get(timeout=0.5)
        except queue.Empty:
            item = "EMPTY"
        if item is None:
            done_readers += 1
        elif item != "EMPTY":
            tag, line = item
            if tag == "stdout":
                stdout_lines.append(line)
                if event_parser:
                    try:
                        event = event_parser(line)
                        if event:
                            parsed.append(event)
                            if event.get("display"):
                                log(f"{label}: {event['display']}")
                    except Exception:
                        pass
            else:
                stderr_lines.append(line)
        if elapsed - last_heartbeat >= 30:
            mem = memory_snapshot()
            if mem:
                log(f"{label}: working {int(elapsed)}s | RAM {mem['used_gib']}/{mem['total_gib']} GiB | free {mem['available_gib']} GiB")
            else:
                log(f"{label}: working {int(elapsed)}s")
            last_heartbeat = elapsed
        if process.poll() is not None and done_readers >= 2:
            break

    try:
        code = process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        process.kill()
        code = 124
    evidence_out.parent.mkdir(parents=True, exist_ok=True)
    evidence_out.write_text("".join(stdout_lines), encoding="utf-8")
    evidence_err.write_text("".join(stderr_lines), encoding="utf-8")
    return {
        "exit_code": code,
        "timed_out": timed_out,
        "duration_seconds": round(time.time() - started, 2),
        "stdout": "".join(stdout_lines),
        "stderr": "".join(stderr_lines),
        "events": parsed,
    }


def git_exe() -> str:
    exe = shutil.which("git.exe") or shutil.which("git")
    if not exe:
        raise RuntimeError("Git not found")
    return exe


def git(cwd: Path, *args: str, timeout: int = 180) -> dict[str, Any]:
    return run_capture([git_exe(), *args], cwd=cwd, timeout=timeout)


def sparse_checkout(name: str, spec: dict[str, Any], donors_root: Path) -> dict[str, Any]:
    dest = donors_root / name
    if dest.exists():
        raise RuntimeError(f"fresh run collision: {dest}")
    dest.mkdir(parents=True)
    steps = []
    for args in [
        ["init"],
        ["remote", "add", "origin", spec["repo"]],
        ["config", "core.sparseCheckout", "true"],
        ["config", "core.sparseCheckoutCone", "false"],
    ]:
        r = git(dest, *args)
        steps.append({"args": args, "exit": r["exit_code"], "stderr": r["stderr"][-500:]})
        if r["exit_code"] != 0:
            return {"status": "FAIL", "path": str(dest), "steps": steps}
    info = dest / ".git" / "info"
    info.mkdir(parents=True, exist_ok=True)
    patterns = "\n".join(spec["patterns"]) + "\n"
    (info / "sparse-checkout").write_text(patterns, encoding="utf-8")
    fetch = git(dest, "fetch", "--depth", "1", "--filter=blob:none", "origin", spec["sha"], timeout=600)
    steps.append({"args": ["fetch", spec["sha"]], "exit": fetch["exit_code"], "stderr": fetch["stderr"][-1000:]})
    if fetch["exit_code"] != 0:
        return {"status": "FAIL", "path": str(dest), "steps": steps}
    co = git(dest, "checkout", "--detach", "FETCH_HEAD", timeout=300)
    steps.append({"args": ["checkout", "FETCH_HEAD"], "exit": co["exit_code"], "stderr": co["stderr"][-1000:]})
    if co["exit_code"] != 0:
        return {"status": "FAIL", "path": str(dest), "steps": steps}
    head = git(dest, "rev-parse", "HEAD")
    actual = head["stdout"].strip()
    return {
        "status": "PASS" if actual == spec["sha"] else "FAIL",
        "path": str(dest),
        "expected_sha": spec["sha"],
        "actual_sha": actual,
        "steps": steps,
    }


def protected_snapshot() -> dict[str, Any]:
    echo = Path(r"C:\Users\91939\Downloads\Echo-Music-main\Echo-Music-main")
    workspace = Path(r"C:\Users\91939\Documents\Evidence Collection on Agent\Agent")
    result: dict[str, Any] = {}
    if echo.exists() and (echo / ".git").exists():
        status = git(echo, "status", "--porcelain=v1", "--untracked-files=all")
        diff = git(echo, "diff", "--binary")
        cached = git(echo, "diff", "--cached", "--binary")
        head = git(echo, "rev-parse", "HEAD")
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
        result["workspace"] = {"present": True, "file_count": count, "bytes": total, "fingerprint": h.hexdigest()}
    else:
        result["workspace"] = {"present": False}
    return result


def read_text(base: Path, rel: str) -> str:
    p = base / rel
    if not p.is_file():
        raise FileNotFoundError(rel)
    return p.read_text(encoding="utf-8", errors="replace")


def contract(name: str, passed: bool, detail: str) -> dict[str, Any]:
    return {"name": name, "pass": bool(passed), "detail": detail}


def audit_claude(base: Path) -> dict[str, Any]:
    run_agent = read_text(base, "src/tools/AgentTool/runAgent.ts")
    utils = read_text(base, "src/tools/AgentTool/agentToolUtils.ts")
    resume = read_text(base, "src/tools/AgentTool/resumeAgent.ts")
    mailbox = read_text(base, "src/utils/teammateMailbox.ts")
    team = read_text(base, "src/utils/swarm/teamHelpers.ts")
    send = read_text(base, "src/tools/SendMessageTool/SendMessageTool.ts")
    create = read_text(base, "src/tools/TeamCreateTool/TeamCreateTool.ts")
    contracts = [
        contract("separate_agent_id", "createAgentId()" in run_agent, "runAgent assigns a child agent id"),
        contract("async_abort_isolation", "isAsync\n      ? new AbortController()" in run_agent or "isAsync ? new AbortController()" in run_agent, "async agents receive an independent AbortController"),
        contract("scoped_allowed_tools", "allowedTools !== undefined" in run_agent and "session: [...allowedTools]" in run_agent, "subagent session permissions can be replaced with explicit allowedTools"),
        contract("preserve_sdk_permissions", "cliArg: state.toolPermissionContext.alwaysAllowRules.cliArg" in run_agent, "SDK-level CLI permissions are preserved while parent session rules are not leaked"),
        contract("worktree_metadata", "worktreePath" in run_agent and "writeAgentMetadata" in run_agent, "worktree path is part of agent metadata flow"),
        contract("agent_shell_cleanup", "killShellTasksForAgent" in run_agent, "agent-owned shell tasks are cleaned up"),
        contract("subagent_start_hooks", "executeSubagentStartHooks" in run_agent, "subagent lifecycle hooks execute"),
        contract("liveness_callback", "onQueryProgress" in run_agent, "runAgent exposes per-message progress callback for liveness"),
        contract("resume_transcript", "getAgentTranscript" in resume and "readAgentMetadata" in resume, "resume reconstructs from persisted transcript and metadata"),
        contract("resume_tool_replacement_state", "reconstructForSubagentResume" in resume, "tool-result replacement state is rebuilt on resume"),
        contract("resume_worktree_validation", "fsp.stat(meta.worktreePath)" in resume and "fsp.utimes" in resume, "resumed worktree is existence-checked and mtime-refreshed"),
        contract("resume_missing_worktree_fallback", "falling back to parent cwd" in resume, "missing worktree does not crash resume"),
        contract("background_completion_unblocks_first", (lambda life: life.find("completeAsyncAgent(agentResult") != -1 and life.find("classifyHandoffIfNeeded") != -1 and life.find("completeAsyncAgent(agentResult") < life.find("classifyHandoffIfNeeded"))(utils[utils.find("export async function runAsyncAgentLifecycle"):]), "task completion is marked before slower handoff classification"),
        contract("partial_result_on_kill", "extractPartialResult" in utils, "killed async agents preserve partial text result"),
        contract("mailbox_file_lock", "lockfile.lock" in mailbox and "LOCK_OPTIONS" in mailbox, "team mailbox serializes concurrent writers with a lock"),
        contract("mailbox_unread_state", "readUnreadMessages" in mailbox and "markMessagesAsRead" in mailbox, "mailbox has explicit unread/read state"),
        contract("team_persistent_fields", all(x in team for x in ["worktreePath?: string", "sessionId?: string", "subscriptions: string[]", "isActive?: boolean", "mode?: PermissionMode"]), "team config persists runtime coordination fields"),
        contract("team_create_tool", "TeamCreateTool" in create and "writeTeamFileAsync" in create, "team creation is a first-class tool backed by team state"),
        contract("send_message_resume", "writeToMailbox" in send and "resumeAgentBackground" in send, "message delivery can wake/resume agents"),
        contract("agent_usage_accounting", all(x in utils for x in ["totalToolUseCount", "totalDurationMs", "totalTokens"]), "agent result carries tool/time/token accounting"),
        contract("agent_tool_filtering", "filterToolsForAgent" in utils and "ASYNC_AGENT_ALLOWED_TOOLS" in utils, "child tool surface is filtered by role/runtime"),
    ]
    files = [
        "src/tools/AgentTool/runAgent.ts",
        "src/tools/AgentTool/agentToolUtils.ts",
        "src/tools/AgentTool/resumeAgent.ts",
        "src/utils/teammateMailbox.ts",
        "src/utils/swarm/teamHelpers.ts",
        "src/tools/SendMessageTool/SendMessageTool.ts",
        "src/tools/TeamCreateTool/TeamCreateTool.ts",
    ]
    return {
        "classification": "SOURCE_MECHANISM_PASS" if all(c["pass"] for c in contracts) else "SOURCE_MECHANISM_FAIL",
        "contracts": contracts,
        "file_hashes": {f: sha256_file(base / f) for f in files},
        "runtime_executed": False,
        "note": "Deep source-contract audit of exact pinned Claude Code snapshot. This does not claim the full recovered Claude runtime executed against Ollama.",
    }


def audit_pi(base: Path) -> dict[str, Any]:
    idx = read_text(base, "packages/coding-agent/examples/extensions/subagent/index.ts")
    readme = read_text(base, "packages/coding-agent/examples/extensions/subagent/README.md")
    checks = [
        contract("separate_process", "spawn(invocation.command" in idx, "each child is a separate process"),
        contract("shell_false", "shell: false" in idx, "child launch avoids shell interpretation"),
        contract("three_modes", all(x in idx for x in ["single", "parallel", "chain"]), "single, parallel, and chain delegation modes exist"),
        contract("bounded_parallelism", "MAX_CONCURRENCY = 4" in idx and "MAX_PARALLEL_TASKS = 8" in idx, "parallel fan-out is bounded"),
        contract("model_inheritance", "agent.model ?? dispatchDefaults.model" in idx, "child can inherit parent model"),
        contract("abort_propagation", "signal.addEventListener(\"abort\"" in idx, "parent abort propagates to child"),
        contract("project_agent_trust", "Run project-local agents?" in idx, "repo-controlled agents have a trust gate in interactive mode"),
        contract("isolated_context_documented", "Isolated context" in readme, "design explicitly uses isolated child contexts"),
    ]
    return {"classification": "SOURCE_MECHANISM_PASS" if all(x["pass"] for x in checks) else "SOURCE_MECHANISM_FAIL", "contracts": checks, "runtime_executed": False}


def audit_superpowers(base: Path) -> dict[str, Any]:
    sdd = read_text(base, "skills/subagent-driven-development/SKILL.md")
    checks = [
        contract("fresh_agent_per_task", "fresh implementer subagent per task" in sdd.lower(), "fresh child per implementation task"),
        contract("durable_ledger", "progress.md" in sdd and "ledger" in sdd.lower(), "plan-scoped progress ledger"),
        contract("task_brief_files", "task-brief" in sdd, "requirements handed through files"),
        contract("independent_review", "task reviewer" in sdd.lower() and "final code reviewer" in sdd.lower(), "task and whole-branch review"),
        contract("fix_rounds", "round R of 5" in sdd or "rounds 4-5" in sdd, "bounded fix loop with escalation"),
        contract("worktree_requirement", "using-git-worktrees" in sdd, "isolated worktree required"),
        contract("context_pollution_control", "isolated context" in sdd.lower() and "never inherit" in sdd.lower(), "child receives constructed context rather than session dump"),
    ]
    return {"classification": "SOURCE_MECHANISM_PASS" if all(x["pass"] for x in checks) else "SOURCE_MECHANISM_FAIL", "contracts": checks, "runtime_executed": False}


def audit_cline(base: Path) -> dict[str, Any]:
    r = read_text(base, "sdk/examples/plugins/agents-squad/README.md")
    pkg = json.loads(read_text(base, "sdk/packages/sdk/package.json"))
    checks = [
        contract("published_sdk_version", pkg.get("version") == CLINE_NPM_VERSION, f"repo SDK version={pkg.get('version')}"),
        contract("background_subagents", "start_subagent" in r and "background" in r.lower(), "background child sessions are first-class"),
        contract("followup_message", "message_subagent" in r, "parent can steer running child"),
        contract("status_poll", "get_subagent" in r, "child status/output can be queried"),
        contract("handoff_store", "save_handoff" in r and "read_handoff" in r, "conversation-scoped file handoffs"),
        contract("path_validation", "Paths are validated to prevent traversal" in r, "handoff paths are bounded"),
        contract("own_session", "own session" in r.lower(), "each child is a full isolated SDK session"),
        contract("parent_notification", "pushed back to the parent session" in r, "child completion can notify parent"),
        contract("observability", "telemetry" in r.lower() and "logger" in r.lower(), "subagent starts/completions have observability"),
    ]
    return {"classification": "SOURCE_MECHANISM_PASS" if all(x["pass"] for x in checks) else "SOURCE_MECHANISM_FAIL", "contracts": checks, "runtime_executed": False, "npm_version": pkg.get("version")}


def audit_hermes(base: Path) -> dict[str, Any]:
    d = read_text(base, "tools/delegate_tool.py")
    ts = read_text(base, "tools/delegate_tool_toolsets.py")
    cfg = read_text(base, "hermes_cli/config_defaults.py")
    prog = read_text(base, "tools/delegate_tool_progress.py")
    checks = [
        contract("batch_delegation", "tasks: Optional[List[Dict[str, Any]]]" in d, "one call can submit multiple child tasks"),
        contract("background_children", "background: Optional[bool]" in d, "background delegation exists"),
        contract("structured_output", "output_schema" in d, "child can be asked for structured output"),
        contract("leaf_orchestrator_roles", "role" in d and 'role == "orchestrator"' in ts, "leaf/orchestrator role distinction"),
        contract("nested_delegation_gate", 'blocked_names.discard("delegate_task")' in ts, "only orchestrator children retain delegate_task"),
        contract("concurrency_config", "max_concurrent_children" in cfg, "child concurrency is configurable"),
        contract("spawn_depth", "max_spawn_depth" in cfg, "nested depth is bounded"),
        contract("child_timeout", "child_timeout_seconds" in cfg, "child timeout is configurable"),
        contract("progress_relay", "_NESTED_CHILDREN_NOTE" in prog, "delegation progress carries nested-child semantics"),
        contract("memory_release", (base / "hermes_cli/mem_trim.py").is_file(), "runtime includes process memory trimming support"),
    ]
    return {"classification": "SOURCE_MECHANISM_PASS" if all(x["pass"] for x in checks) else "SOURCE_MECHANISM_FAIL", "contracts": checks, "runtime_executed": False}


def audit_goose(base: Path) -> dict[str, Any]:
    summon = read_text(base, "crates/goose/src/agents/platform_extensions/summon.rs")
    recipe = read_text(base, "crates/goose/src/recipe/mod.rs")
    docs = read_text(base, "documentation/docs/guides/context-engineering/subagents.mdx")
    checks = [
        contract("delegate_tool", "delegate" in summon, "Summon exposes delegation"),
        contract("isolated_child", "isolated subagent" in summon.lower() or "isolated subagent" in docs.lower(), "delegated work uses isolated child context"),
        contract("tool_restriction", "restrict" in docs.lower() and "tools" in docs.lower(), "child capabilities can be narrowed"),
        contract("subrecipes", "sub_recipes" in recipe, "recipes compose sub-recipes"),
        contract("retry_config", "retry" in recipe.lower(), "recipe has retry configuration"),
        contract("extension_manager", (base / "crates/goose/src/agents/extension_manager/mod.rs").is_file(), "MCP/extension lifecycle manager present"),
    ]
    return {"classification": "SOURCE_MECHANISM_PASS" if all(x["pass"] for x in checks) else "SOURCE_MECHANISM_FAIL", "contracts": checks, "runtime_executed": False, "note": "Rust runtime build intentionally not attempted in V4 to avoid turning the laptop bake-off into a large compile job."}


def audit_qwen(base: Path) -> dict[str, Any]:
    tm = read_text(base, "packages/core/src/agents/team/TeamManager.ts")
    tc = read_text(base, "packages/core/src/tools/team-create.ts")
    docs = read_text(base, "docs/users/features/sub-agents.md")
    checks = [
        contract("central_team_manager", "TeamManager" in tm and "central orchestrator" in tm.lower(), "central team lifecycle manager"),
        contract("message_routing", "message routing" in tm.lower(), "team messages are routed centrally"),
        contract("idle_detection", "idle detection" in tm.lower(), "idle teammates are tracked"),
        contract("auto_task_claiming", "task claiming" in tm.lower(), "teammates can auto-claim work"),
        contract("persistent_team_config", "~/.qwen/teams" in read_text(base, "packages/core/src/agents/team/types.ts"), "team state is persisted"),
        contract("team_create_tool", "Create a new team" in tc, "team creation is model-accessible"),
        contract("worktree_isolation", "Worktree launches" in docs, "subagents can launch in worktrees"),
        contract("external_executor", "external subagent executor" in docs.lower() or "external executor" in docs.lower(), "subagents can use external executors"),
        contract("managed_memory", (base / "packages/core/src/memory/store.ts").is_file(), "managed auto-memory subsystem present"),
    ]
    return {"classification": "SOURCE_MECHANISM_PASS" if all(x["pass"] for x in checks) else "SOURCE_MECHANISM_FAIL", "contracts": checks, "runtime_executed": False, "note": "Current upstream team architecture audited. The user's older Qwen Code 0.24.0 local tool-path failure is not rerun here."}


def audit_clawd(base: Path) -> dict[str, Any]:
    loop = read_text(base, "src/tool_system/agent_loop.py")
    registry = read_text(base, "src/tool_system/registry.py")
    provider = read_text(base, "src/providers/openai_compatible.py")
    checks = [
        contract("multi_turn_tool_loop", "tool" in loop.lower() and "while" in loop, "agent loop supports repeated model/tool turns"),
        contract("tool_registry_dispatch", "dispatch" in registry and "ToolSpec" in registry, "registry owns schemas and dispatch"),
        contract("permission_interception", "permission" in registry.lower(), "registry passes execution through permission checks"),
        contract("openai_tool_calls", "tool_calls" in provider, "provider maps structured OpenAI-compatible tool calls"),
        contract("streamed_tool_args", "delta" in provider.lower() and "tool_calls" in provider, "streaming path reconstructs tool calls"),
    ]
    return {"classification": "SOURCE_MECHANISM_PASS" if all(x["pass"] for x in checks) else "SOURCE_MECHANISM_FAIL", "contracts": checks, "runtime_executed": False, "note": "Clawd runtime tool loop was already live-proven in Donor Harvest V1; V4 does not waste another model run on the same proof."}


def resolve_pi() -> tuple[str, str]:
    node = shutil.which("node.exe") or shutil.which("node")
    if not node:
        raise RuntimeError("Node.js not found")
    shim = shutil.which("pi.cmd") or shutil.which("pi")
    if not shim:
        raise RuntimeError("Pi CLI not found")
    base = Path(shim).parent
    candidates = [
        base / "node_modules" / "@earendil-works" / "pi-coding-agent" / "dist" / "cli.js",
        base / "node_modules" / "@mariozechner" / "pi-coding-agent" / "dist" / "cli.js",
        base / "node_modules" / "pi-coding-agent" / "dist" / "cli.js",
    ]
    try:
        text = Path(shim).read_text(encoding="utf-8", errors="replace")
        for m in re.finditer(r'%dp0%\\([^"\r\n]+?\.js)', text, re.I):
            candidates.append(base / Path(m.group(1).replace("\\", os.sep)))
    except OSError:
        pass
    for c in candidates:
        if c.is_file():
            p = run_capture([node, str(c), "--version"], timeout=30)
            if p["exit_code"] == 0:
                return node, str(c.resolve())
    raise RuntimeError("Could not resolve installed Pi JavaScript entry")


def resolve_npm_cli() -> tuple[str, str]:
    node = shutil.which("node.exe") or shutil.which("node")
    if not node:
        raise RuntimeError("Node.js not found")
    npm_shim = shutil.which("npm.cmd") or shutil.which("npm")
    candidates: list[Path] = []
    if npm_shim:
        b = Path(npm_shim).parent
        candidates += [
            b / "node_modules" / "npm" / "bin" / "npm-cli.js",
            b.parent / "node_modules" / "npm" / "bin" / "npm-cli.js",
        ]
        try:
            txt = Path(npm_shim).read_text(encoding="utf-8", errors="replace")
            for m in re.finditer(r'([^"\r\n]+npm-cli\.js)', txt, re.I):
                raw = m.group(1).replace("%~dp0", str(b) + os.sep).replace("%dp0%", str(b) + os.sep)
                raw = os.path.expandvars(raw.strip(' "'))
                candidates.append(Path(raw))
        except OSError:
            pass
    candidates += [
        Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "nodejs" / "node_modules" / "npm" / "bin" / "npm-cli.js",
        Path(os.environ.get("APPDATA", "")) / "npm" / "node_modules" / "npm" / "bin" / "npm-cli.js",
    ]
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
            p = run_capture([node, str(c), "--version"], timeout=30)
            if p["exit_code"] == 0:
                return node, str(c)
    raise RuntimeError("Could not resolve npm-cli.js without shell shim execution")


def ollama_models() -> list[str]:
    try:
        with urllib.request.urlopen("http://127.0.0.1:11434/api/tags", timeout=8) as r:
            data = json.loads(r.read().decode("utf-8"))
        return [m.get("name", "") for m in data.get("models", [])]
    except Exception:
        return []


def pi_event_parser(line: str) -> dict[str, Any] | None:
    try:
        obj = json.loads(line)
    except Exception:
        return None
    if not isinstance(obj, dict):
        return None
    typ = obj.get("type")
    if typ == "tool_execution_start":
        return {"type": typ, "tool": obj.get("toolName"), "display": f"tool {obj.get('toolName')}"}
    if typ == "agent_end":
        return {"type": typ, "display": "agent_end"}
    return {"type": str(typ)}


def make_pi_fixture(repo: Path) -> str:
    repo.mkdir(parents=True)
    (repo / ".pi" / "agents").mkdir(parents=True)
    secret = "V4-" + uuid.uuid4().hex[:16]
    (repo / "fact.txt").write_text(secret + "\n", encoding="utf-8")
    (repo / ".pi" / "agents" / "scout.md").write_text(
        "---\nname: scout\ndescription: Read-only fact scout\ntools: read\n---\n"
        "Read the requested file with the read tool. Report FACT=<exact contents> and nothing else.\n",
        encoding="utf-8",
    )
    (repo / ".pi" / "agents" / "verifier.md").write_text(
        "---\nname: verifier\ndescription: Independent fact verifier\ntools: read\n---\n"
        "Independently read fact.txt. Compare it with the prior child output supplied in the task. "
        "If exact, reply FINAL_CHAIN_OK:<exact contents>. Otherwise reply MISMATCH.\n",
        encoding="utf-8",
    )
    return secret


def live_pi_subagent(pi_root: Path, run_root: Path) -> dict[str, Any]:
    ok_mem, mem = memory_ok(2.5)
    if not ok_mem:
        return {"classification": "RESOURCE_GUARD_SKIP", "memory": mem, "runtime_executed": False}
    node, entry = resolve_pi()
    fixture = run_root / "LIVE" / "pi_subagent"
    secret = make_pi_fixture(fixture)
    ext = pi_root / "packages/coding-agent/examples/extensions/subagent/index.ts"
    if not ext.is_file():
        return {"classification": "ENV_BLOCKED", "reason": "Pi subagent extension missing from exact checkout", "runtime_executed": False}
    prompt = (
        "You MUST use the subagent tool in CHAIN mode with agentScope=project. "
        "Step 1: agent scout, task 'Read fact.txt and report the exact fact.' "
        "Step 2: agent verifier, task 'Prior child output: {previous}. Independently read fact.txt and verify it.' "
        "Do not read fact.txt in the parent. The task succeeds only through real subagent delegation. "
        "Return the verifier result."
    )
    cmd = [
        node, entry,
        "--provider", "ollama",
        "--model", MODEL,
        "--no-session",
        "--no-skills",
        "--no-extensions",
        "--extension", str(ext),
        "--no-context-files",
        "--mode", "json",
        prompt,
    ]
    log("LIVE PI: starting parent + sequential child chain")
    r = run_streamed(
        cmd,
        cwd=fixture,
        evidence_out=run_root / "EVIDENCE" / "pi-subagent.jsonl",
        evidence_err=run_root / "EVIDENCE" / "pi-subagent.stderr.txt",
        timeout=1200,
        label="PI-SUBAGENT",
        event_parser=pi_event_parser,
    )
    tools = [e.get("tool") for e in r["events"] if e.get("type") == "tool_execution_start"]
    final_ok = (f"FINAL_CHAIN_OK:{secret}" in r["stdout"]) or (secret in r["stdout"] and "FINAL_CHAIN_OK" in r["stdout"])
    delegated = "subagent" in tools
    return {
        "classification": "RUNTIME_PASS" if r["exit_code"] == 0 and delegated and final_ok else "RUNTIME_FAIL",
        "runtime_executed": True,
        "exit_code": r["exit_code"],
        "timed_out": r["timed_out"],
        "duration_seconds": r["duration_seconds"],
        "parent_tool_names": tools,
        "real_subagent_tool_call": delegated,
        "secret_verified_through_chain": final_ok,
        "memory_before": mem,
        "evidence": ["EVIDENCE/pi-subagent.jsonl", "EVIDENCE/pi-subagent.stderr.txt"],
    }


def cline_event_parser(line: str) -> dict[str, Any] | None:
    s = line.strip()
    if s.startswith("TOOL_EXEC:"):
        return {"type": "tool_exec", "display": s}
    if s.startswith("EVENT:"):
        try:
            obj = json.loads(s[len("EVENT:"):])
        except Exception:
            return {"type": "event"}
        display = None
        if obj.get("type") == "content_start" and obj.get("contentType") == "tool":
            display = f"tool {obj.get('toolName')}"
        return {"type": "event", "event": obj, "display": display}
    if s.startswith("RESULT:"):
        return {"type": "result", "display": "result received"}
    return None


def live_cline(run_root: Path) -> dict[str, Any]:
    ok_mem, mem = memory_ok(3.0)
    if not ok_mem:
        return {"classification": "RESOURCE_GUARD_SKIP", "memory": mem, "runtime_executed": False}
    try:
        node, npm_cli = resolve_npm_cli()
    except Exception as e:
        return {"classification": "ENV_BLOCKED", "reason": str(e), "runtime_executed": False}
    root = run_root / "LIVE" / "cline_sdk"
    root.mkdir(parents=True)
    (root / "package.json").write_text(json.dumps({"type": "module", "private": True}, indent=2), encoding="utf-8")
    log(f"LIVE CLINE: installing @cline/sdk@{CLINE_NPM_VERSION} in isolated run directory")
    install = run_capture(
        [node, npm_cli, "install", f"@cline/sdk@{CLINE_NPM_VERSION}", "--ignore-scripts", "--no-audit", "--no-fund", "--save-exact"],
        cwd=root,
        timeout=600,
    )
    (run_root / "EVIDENCE" / "cline-npm-install.stdout.txt").write_text(install["stdout"], encoding="utf-8")
    (run_root / "EVIDENCE" / "cline-npm-install.stderr.txt").write_text(install["stderr"], encoding="utf-8")
    if install["exit_code"] != 0:
        return {"classification": "ENV_BLOCKED", "runtime_executed": False, "reason": "isolated @cline/sdk install failed", "install_exit": install["exit_code"], "memory_before": mem}
    secret = "CLINE-" + uuid.uuid4().hex[:16]
    (root / "probe.txt").write_text(secret + "\n", encoding="utf-8")
    js = r'''import fs from "node:fs";
import { Agent, createTool } from "@cline/sdk";
const readProbe = createTool({
  name: "read_probe",
  description: "Read the exact contents of probe.txt. You must use this tool before answering.",
  inputSchema: {type:"object",properties:{path:{type:"string"}},required:["path"]},
  execute: async (input) => {
    const p = input.path || "probe.txt";
    const text = fs.readFileSync(p, "utf8").trim();
    console.log("TOOL_EXEC:" + p + ":" + text);
    return {text};
  },
});
const agent = new Agent({
  providerId: "openai-compatible",
  modelId: "qwen3.5:9b-q4_K_M",
  apiKey: "ollama-local",
  baseUrl: "http://127.0.0.1:11434/v1",
  systemPrompt: "Use the provided tool. Never guess file contents.",
  tools: [readProbe],
  onEvent: (e) => {
    const out = {type:e.type, contentType:e.contentType, toolName:e.toolName};
    console.log("EVENT:" + JSON.stringify(out));
  },
});
try {
  const result = await agent.run("Use read_probe on probe.txt, then reply exactly CLINE_OK:<contents>.");
  console.log("RESULT:" + result.text);
} catch (e) {
  console.error("CLINE_ERROR:" + (e?.stack || e));
  process.exitCode = 2;
}
'''
    script = root / "cline_probe.mjs"
    script.write_text(js, encoding="utf-8")
    log("LIVE CLINE: running structured tool-call canary against local Ollama")
    r = run_streamed(
        [node, str(script)],
        cwd=root,
        evidence_out=run_root / "EVIDENCE" / "cline-live.stdout.txt",
        evidence_err=run_root / "EVIDENCE" / "cline-live.stderr.txt",
        timeout=600,
        label="CLINE",
        event_parser=cline_event_parser,
    )
    tool_exec = any(e.get("type") == "tool_exec" for e in r["events"])
    final_ok = f"CLINE_OK:{secret}" in r["stdout"]
    return {
        "classification": "RUNTIME_PASS" if r["exit_code"] == 0 and tool_exec and final_ok else "RUNTIME_FAIL",
        "runtime_executed": True,
        "exit_code": r["exit_code"],
        "timed_out": r["timed_out"],
        "duration_seconds": r["duration_seconds"],
        "real_tool_execution": tool_exec,
        "secret_verified": final_ok,
        "npm_version": CLINE_NPM_VERSION,
        "memory_before": mem,
        "evidence": ["EVIDENCE/cline-live.stdout.txt", "EVIDENCE/cline-live.stderr.txt", "EVIDENCE/cline-npm-install.stdout.txt", "EVIDENCE/cline-npm-install.stderr.txt"],
        "note": "This live stage proves the Cline SDK agent loop and local structured tool path. Cline AgentTeamsRuntime is source-audited in the same V4 run but not falsely labeled live-tested here.",
    }


def hermes_offline_probe(base: Path, run_root: Path) -> dict[str, Any]:
    probe = base / "evals/delegation_group_schema/probe.py"
    if not probe.is_file():
        return {"classification": "ENV_BLOCKED", "reason": "delegation schema probe not present"}
    r = run_capture([sys.executable, str(probe)], cwd=base, timeout=180)
    (run_root / "EVIDENCE" / "hermes-probe.stdout.txt").write_text(r["stdout"], encoding="utf-8")
    (run_root / "EVIDENCE" / "hermes-probe.stderr.txt").write_text(r["stderr"], encoding="utf-8")
    if r["exit_code"] == 0:
        c = "OFFLINE_PROBE_PASS"
    else:
        c = "OFFLINE_PROBE_BLOCKED"
    return {"classification": c, "exit_code": r["exit_code"], "duration_seconds": r["duration_seconds"], "stderr_tail": r["stderr"][-1000:], "evidence": ["EVIDENCE/hermes-probe.stdout.txt", "EVIDENCE/hermes-probe.stderr.txt"]}


def stop_ollama_model() -> dict[str, Any]:
    ollama = shutil.which("ollama.exe") or shutil.which("ollama")
    if not ollama:
        return {"attempted": False}
    r = run_capture([ollama, "stop", MODEL], timeout=30)
    return {"attempted": True, "exit_code": r["exit_code"], "stderr": r["stderr"][-300:]}


def package_return(run_root: Path, result: dict[str, Any]) -> Path:
    return_zip = ROOT / "RETURN_TO_CHATGPT_FACTORY_V4.zip"
    if return_zip.exists():
        return_zip.unlink()
    include = [
        run_root / "RESULT.json",
        run_root / "SUMMARY.txt",
        run_root / "PROTECTED_BEFORE.json",
        run_root / "PROTECTED_AFTER.json",
        run_root / "DONOR_CHECKOUTS.json",
    ]
    ev = run_root / "EVIDENCE"
    if ev.exists():
        include += [p for p in ev.rglob("*") if p.is_file()]
    with zipfile.ZipFile(return_zip, "w", compression=zipfile.ZIP_DEFLATED) as z:
        for p in include:
            if p.is_file():
                z.write(p, p.relative_to(run_root).as_posix())
    result["return_zip"] = str(return_zip)
    result["return_zip_sha256"] = sha256_file(return_zip)
    write_json(run_root / "RESULT.json", result)
    # refresh RESULT inside zip after adding return hash
    with zipfile.ZipFile(return_zip, "a", compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr("RESULT.final.json", json.dumps(result, indent=2, sort_keys=True))
    return return_zip


def main() -> int:
    if os.name != "nt":
        print("V4 is Windows-specific and will not execute outside Windows.")
        return 40
    ROOT.mkdir(parents=True, exist_ok=True)
    stamp = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    run_root = ROOT / f"FACTORY_V4_{stamp}_{uuid.uuid4().hex[:8]}"
    run_root.mkdir(parents=True)
    (run_root / "EVIDENCE").mkdir()
    (run_root / "DONORS").mkdir()
    result: dict[str, Any] = {
        "schema": SCHEMA,
        "model": MODEL,
        "run_root": str(run_root),
        "started": dt.datetime.now().isoformat(),
        "donor_pins": {k: {"repo": v["repo"], "sha": v["sha"]} for k, v in DONORS.items()},
        "stages": {},
    }

    log("Factory V4 started")
    log("Design: deep source-contract harvest for many mechanisms + bounded live tests only where Windows/local-model execution is practical")
    before = protected_snapshot()
    write_json(run_root / "PROTECTED_BEFORE.json", before)
    result["memory_start"] = memory_snapshot()

    models = ollama_models()
    result["preflight"] = {
        "python": sys.version,
        "git": bool(shutil.which("git.exe") or shutil.which("git")),
        "node": bool(shutil.which("node.exe") or shutil.which("node")),
        "ollama_model_present": MODEL in models,
        "models": models,
    }
    if not result["preflight"]["git"] or not result["preflight"]["node"] or MODEL not in models:
        result["status"] = "BLOCKED_PREFLIGHT"
        write_json(run_root / "RESULT.json", result)
        (run_root / "SUMMARY.txt").write_text("Factory V4 blocked during core preflight. See RESULT.json.\n", encoding="utf-8")
        package_return(run_root, result)
        return 20

    log("Stage 1: sparse exact donor checkouts")
    checkouts = {}
    donors_root = run_root / "DONORS"
    for name, spec in DONORS.items():
        log(f"checkout {name} @ {spec['sha'][:12]}")
        try:
            checkouts[name] = sparse_checkout(name, spec, donors_root)
        except Exception as e:
            checkouts[name] = {"status": "FAIL", "error": repr(e)}
    write_json(run_root / "DONOR_CHECKOUTS.json", checkouts)
    result["stages"]["checkouts"] = checkouts

    audits: dict[str, Any] = {}
    log("Stage 2: source mechanism audits (Claude Code first / deepest)")
    audit_funcs = {
        "claude_code": audit_claude,
        "pi": audit_pi,
        "superpowers": audit_superpowers,
        "cline": audit_cline,
        "hermes": audit_hermes,
        "goose": audit_goose,
        "qwen_code": audit_qwen,
        "clawd": audit_clawd,
    }
    for name, func in audit_funcs.items():
        co = checkouts.get(name, {})
        if co.get("status") != "PASS":
            audits[name] = {"classification": "CHECKOUT_BLOCKED", "runtime_executed": False}
            continue
        try:
            audits[name] = func(Path(co["path"]))
        except Exception as e:
            audits[name] = {"classification": "AUDIT_FAIL", "error": repr(e), "runtime_executed": False}
        log(f"audit {name}: {audits[name].get('classification')}")
    result["stages"]["source_audits"] = audits
    write_json(run_root / "EVIDENCE" / "source-audits.json", audits)

    log("Stage 3: Hermes repository-provided offline delegation probe")
    if checkouts.get("hermes", {}).get("status") == "PASS":
        result["stages"]["hermes_offline_probe"] = hermes_offline_probe(Path(checkouts["hermes"]["path"]), run_root)
    else:
        result["stages"]["hermes_offline_probe"] = {"classification": "CHECKOUT_BLOCKED"}
    log("Hermes probe: " + result["stages"]["hermes_offline_probe"].get("classification", "UNKNOWN"))

    log("Stage 4: live Pi subagent chain (sequential to protect RAM)")
    if checkouts.get("pi", {}).get("status") == "PASS":
        try:
            result["stages"]["pi_live_subagent"] = live_pi_subagent(Path(checkouts["pi"]["path"]), run_root)
        except Exception as e:
            result["stages"]["pi_live_subagent"] = {"classification": "RUNTIME_ERROR", "error": repr(e), "runtime_executed": False}
    else:
        result["stages"]["pi_live_subagent"] = {"classification": "CHECKOUT_BLOCKED", "runtime_executed": False}
    log("Pi live: " + result["stages"]["pi_live_subagent"].get("classification", "UNKNOWN"))

    log("Stage 5: live Cline SDK local structured-tool canary")
    try:
        result["stages"]["cline_live"] = live_cline(run_root)
    except Exception as e:
        result["stages"]["cline_live"] = {"classification": "RUNTIME_ERROR", "error": repr(e), "runtime_executed": False}
    log("Cline live: " + result["stages"]["cline_live"].get("classification", "UNKNOWN"))

    log("Stage 6: final protected-state verification")
    after = protected_snapshot()
    write_json(run_root / "PROTECTED_AFTER.json", after)
    protected_unchanged = before == after
    result["protected_unchanged"] = protected_unchanged
    result["memory_end_before_unload"] = memory_snapshot()
    result["ollama_unload"] = stop_ollama_model()
    result["memory_end_after_unload_request"] = memory_snapshot()

    source_completed = all(audits.get(k, {}).get("classification") in {"SOURCE_MECHANISM_PASS", "SOURCE_MECHANISM_FAIL"} for k in audit_funcs)
    claude_main_ok = audits.get("claude_code", {}).get("classification") == "SOURCE_MECHANISM_PASS"
    pi_live_class = result["stages"]["pi_live_subagent"].get("classification")
    live_pi_executed = pi_live_class in {"RUNTIME_PASS", "RUNTIME_FAIL"}
    cline_class = result["stages"]["cline_live"].get("classification")
    cline_classified = cline_class in {"RUNTIME_PASS", "RUNTIME_FAIL", "ENV_BLOCKED", "RESOURCE_GUARD_SKIP"}

    goal = bool(protected_unchanged and source_completed and claude_main_ok and live_pi_executed and cline_classified)
    result["GOAL_ACHIEVED"] = goal
    result["status"] = "COMPLETE" if goal else "INCOMPLETE"
    result["finished"] = dt.datetime.now().isoformat()

    summary_lines = [
        "FACTORY V4 AGENT RUNTIME HARVEST + BAKEOFF",
        "==========================================",
        f"Status: {result['status']}",
        f"GOAL_ACHIEVED: {goal}",
        f"Protected Echo/Workspace unchanged: {protected_unchanged}",
        "",
        "Source mechanism classifications:",
    ]
    for k in ["claude_code", "pi", "superpowers", "cline", "hermes", "goose", "qwen_code", "clawd"]:
        summary_lines.append(f"  {k}: {audits.get(k, {}).get('classification')}")
    summary_lines += [
        "",
        f"Hermes offline delegation probe: {result['stages']['hermes_offline_probe'].get('classification')}",
        f"Pi live subagent chain: {pi_live_class}",
        f"Cline SDK live tool canary: {cline_class}",
        "",
        "Interpretation rules:",
        "  SOURCE_MECHANISM_PASS = exact pinned donor source satisfies explicit mechanism contracts; not a runtime claim.",
        "  RUNTIME_PASS = mechanism executed locally against qwen3.5/Ollama and independent checks passed.",
        "  ENV_BLOCKED / RESOURCE_GUARD_SKIP = no capability verdict; stage was not executed.",
        "",
        "Claude Code is the deepest V4 source candidate and is audited first with agent lifecycle, resume, team mailbox, worktree, tool restriction, cleanup, and accounting contracts.",
        "The full recovered Claude runtime is not falsely labeled as locally executed because its production dependency graph is not a drop-in Ollama harness.",
    ]
    (run_root / "SUMMARY.txt").write_text("\n".join(summary_lines) + "\n", encoding="utf-8")
    write_json(run_root / "RESULT.json", result)
    return_zip = package_return(run_root, result)
    log(f"Factory V4 finished: {result['status']}")
    log(f"Return ZIP: {return_zip}")
    log(f"GOAL_ACHIEVED: {goal}")
    return 0 if goal else 20


if __name__ == "__main__":
    raise SystemExit(main())
