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

SCHEMA = "echo-factory-v4.1-targeted-closure"
MODEL = "qwen3.5:9b-q4_K_M"
ROOT = Path.home() / "Documents" / "PI_FACTORY_TEST"
V4_RETURN_NAME = "RETURN_TO_CHATGPT_FACTORY_V4.zip"
V41_RETURN_NAME = "RETURN_TO_CHATGPT_FACTORY_V4_1.zip"
CLINE_NPM_VERSION = "0.0.83"

PINS = {
    "claude_code": ("https://github.com/777genius/claude-code-source-code-full.git", "611aee9d37e4d068bf798aaef46e2f80301ac592"),
    "clawd": ("https://github.com/GPT-AGI/Clawd-Code.git", "9cde4754bacbc071dae6895a9503adc6fa3a7251"),
    "hermes": ("https://github.com/NousResearch/hermes-agent.git", "1e4952ddba1bc585416ad43438d60183380035cd"),
    "cline": ("https://github.com/cline/cline.git", "f3281953f801f4c904c6fd321aec23c30c58b5e5"),
}

FALLBACK_PATTERNS = {
    "claude_code": [
        "/src/tools/AgentTool/",
        "/src/tools/TeamCreateTool/",
        "/src/tools/SendMessageTool/",
        "/src/utils/teammateMailbox.ts",
        "/src/utils/swarm/teamHelpers.ts",
    ],
    "clawd": [
        "/src/tool_system/agent_loop.py",
        "/src/tool_system/registry.py",
        "/src/providers/openai_compatible.py",
    ],
    "hermes": [
        "/model_tools.py",
        "/toolsets.py",
        "/utils.py",
        "/tools/",
        "/agent/",
        "/hermes_cli/",
        "/evals/delegation_group_schema/",
    ],
    "cline": [
        "/sdk/examples/plugins/agents-squad/",
        "/sdk/packages/sdk/package.json",
    ],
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
        return {"exit_code": p.returncode, "stdout": p.stdout, "stderr": p.stderr, "timed_out": False, "duration_seconds": round(time.time()-started,2)}
    except subprocess.TimeoutExpired as e:
        return {"exit_code": 124, "stdout": e.stdout if isinstance(e.stdout,str) else "", "stderr": e.stderr if isinstance(e.stderr,str) else "", "timed_out": True, "duration_seconds": round(time.time()-started,2)}


class MemoryStatusEx(ctypes.Structure):
    _fields_ = [
        ("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
        ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
        ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
        ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
        ("sullAvailExtendedVirtual", ctypes.c_ulonglong),
    ]


def memory_snapshot() -> dict[str, Any]:
    if os.name != "nt":
        return {}
    stat = MemoryStatusEx(); stat.dwLength = ctypes.sizeof(MemoryStatusEx)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat)):
        return {}
    gib = 1024**3
    return {
        "load_percent": int(stat.dwMemoryLoad),
        "total_gib": round(stat.ullTotalPhys/gib,2),
        "available_gib": round(stat.ullAvailPhys/gib,2),
        "used_gib": round((stat.ullTotalPhys-stat.ullAvailPhys)/gib,2),
    }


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


def model_is_running() -> bool:
    names = ollama_running_models()
    return any(n == MODEL or n.startswith(MODEL + ":") or MODEL.startswith(n + ":") for n in names)


def stop_and_wait_for_ollama_release(label: str, *, min_free_gib: float = 3.0, timeout: int = 240) -> dict[str, Any]:
    before = memory_snapshot()
    running_before = ollama_running_models()
    ollama = shutil.which("ollama.exe") or shutil.which("ollama")
    stop = {"attempted": False}
    if ollama:
        r = run_capture([ollama, "stop", MODEL], timeout=30)
        stop = {"attempted": True, "exit_code": r["exit_code"], "stderr_tail": r["stderr"][-500:]}
    started = time.time(); samples=[]
    while True:
        snap = memory_snapshot(); running = ollama_running_models()
        sample = {"t": round(time.time()-started,1), "memory": snap, "running_models": running}
        samples.append(sample)
        absent = not any(n == MODEL or n.startswith(MODEL + ":") or MODEL.startswith(n + ":") for n in running)
        free_ok = not snap or float(snap.get("available_gib",999)) >= min_free_gib
        if absent and free_ok:
            break
        if time.time()-started >= timeout:
            break
        if len(samples) == 1 or int(samples[-1]["t"]) % 15 < 2:
            if snap:
                log(f"{label}: waiting for model/RAM release | free {snap['available_gib']} GiB | running={running}")
        time.sleep(2)
    after = memory_snapshot(); running_after = ollama_running_models()
    absent = not any(n == MODEL or n.startswith(MODEL + ":") or MODEL.startswith(n + ":") for n in running_after)
    free_ok = not after or float(after.get("available_gib",999)) >= min_free_gib
    recovered = None
    if before and after:
        recovered = round(float(after["available_gib"])-float(before["available_gib"]),2)
    return {
        "classification": "RAM_LIFECYCLE_PASS" if absent and free_ok else "RAM_LIFECYCLE_INCOMPLETE",
        "stop": stop, "before": before, "after": after,
        "running_before": running_before, "running_after": running_after,
        "model_absent": absent, "free_memory_threshold_gib": min_free_gib,
        "free_memory_threshold_met": free_ok, "available_gib_delta": recovered,
        "wait_seconds": round(time.time()-started,2), "samples": samples,
    }


def run_streamed(cmd: list[str], *, cwd: Path, out_path: Path, err_path: Path, timeout: int, label: str, env: dict[str,str] | None = None) -> dict[str, Any]:
    started=time.time(); q: queue.Queue[tuple[str,str]|None]=queue.Queue(); out=[]; err=[]
    p=subprocess.Popen(cmd,cwd=str(cwd),stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,encoding="utf-8",errors="replace",env=env,shell=False,bufsize=1)
    def reader(stream, tag):
        try:
            for line in iter(stream.readline, ""): q.put((tag,line))
        finally: q.put(None)
    for stream,tag in [(p.stdout,"out"),(p.stderr,"err")]: threading.Thread(target=reader,args=(stream,tag),daemon=True).start()
    done=0; last_hb=-30; timed=False
    while True:
        elapsed=time.time()-started
        if elapsed>timeout:
            timed=True; p.kill(); log(f"{label}: timeout after {int(elapsed)}s"); break
        try:item=q.get(timeout=.5)
        except queue.Empty:item="EMPTY"
        if item is None: done+=1
        elif item!="EMPTY":
            tag,line=item
            (out if tag=="out" else err).append(line)
            s=line.strip()
            if s.startswith(("TOOL_EXEC:","RESULT:","SUBAGENT_","HANDOFF_","CLINE_ERROR:")):
                log(f"{label}: {s[:220]}")
        if elapsed-last_hb>=30:
            mem=memory_snapshot()
            if mem: log(f"{label}: working {int(elapsed)}s | RAM {mem['used_gib']}/{mem['total_gib']} GiB | free {mem['available_gib']} GiB")
            else: log(f"{label}: working {int(elapsed)}s")
            last_hb=elapsed
        if p.poll() is not None and done>=2: break
    try: code=p.wait(timeout=5)
    except subprocess.TimeoutExpired: p.kill(); code=124
    out_path.parent.mkdir(parents=True,exist_ok=True); out_path.write_text("".join(out),encoding="utf-8"); err_path.write_text("".join(err),encoding="utf-8")
    return {"exit_code":code,"timed_out":timed,"duration_seconds":round(time.time()-started,2),"stdout":"".join(out),"stderr":"".join(err)}


def git_exe() -> str:
    x=shutil.which("git.exe") or shutil.which("git")
    if not x: raise RuntimeError("Git not found")
    return x


def git(cwd: Path,*args:str,timeout:int=180) -> dict[str,Any]:
    return run_capture([git_exe(),*args],cwd=cwd,timeout=timeout)


def verify_repo(path: Path, sha: str) -> bool:
    if not path.is_dir() or not (path/".git").exists(): return False
    r=git(path,"rev-parse","HEAD",timeout=30)
    return r["exit_code"]==0 and r["stdout"].strip()==sha


def sparse_checkout(name: str, repo: str, sha: str, patterns: list[str], root: Path) -> Path:
    dest=root/name
    dest.mkdir(parents=True,exist_ok=False)
    for args in [["init"],["remote","add","origin",repo],["config","core.sparseCheckout","true"],["config","core.sparseCheckoutCone","false"]]:
        r=git(dest,*args)
        if r["exit_code"]!=0: raise RuntimeError(f"git {' '.join(args)} failed: {r['stderr'][-500:]}")
    info=dest/".git"/"info"; info.mkdir(parents=True,exist_ok=True)
    (info/"sparse-checkout").write_text("\n".join(patterns)+"\n",encoding="utf-8")
    r=git(dest,"fetch","--depth","1","--filter=blob:none","origin",sha,timeout=900)
    if r["exit_code"]!=0: raise RuntimeError(f"fetch failed: {r['stderr'][-1000:]}")
    r=git(dest,"checkout","--detach","FETCH_HEAD",timeout=300)
    if r["exit_code"]!=0: raise RuntimeError(f"checkout failed: {r['stderr'][-1000:]}")
    if not verify_repo(dest,sha): raise RuntimeError("exact donor SHA verification failed")
    return dest


def locate_v4_return() -> Path:
    p=ROOT/V4_RETURN_NAME
    if p.is_file(): return p
    candidates=sorted(ROOT.glob("RETURN_TO_CHATGPT_FACTORY_V4*.zip"),key=lambda x:x.stat().st_mtime,reverse=True)
    for c in candidates:
        if c.name == V4_RETURN_NAME: return c
    raise FileNotFoundError(f"Missing {p}")


def load_v4_return(path: Path) -> tuple[dict[str,Any],str]:
    with zipfile.ZipFile(path) as z:
        name="RESULT.final.json" if "RESULT.final.json" in z.namelist() else "RESULT.json"
        result=json.loads(z.read(name).decode("utf-8"))
        pi=z.read("EVIDENCE/pi-subagent.jsonl").decode("utf-8",errors="replace")
    return result,pi


def reeval_pi_v4(jsonl: str) -> dict[str,Any]:
    events=[]
    for line in jsonl.splitlines():
        try:o=json.loads(line)
        except Exception:continue
        if isinstance(o,dict): events.append(o)
    terminal=[e for e in events if e.get("type")=="tool_execution_end" and e.get("toolName")=="subagent"]
    if not terminal:
        return {"classification":"PRESERVED_EVIDENCE_FAIL","reason":"no terminal subagent tool result"}
    e=terminal[-1]; result=e.get("result") or {}; details=result.get("details") or {}; children=details.get("results") or []
    texts=[x.get("text","") for x in result.get("content",[]) if isinstance(x,dict) and x.get("type")=="text"]
    final_text="\n".join(texts)
    m=re.search(r"FINAL_CHAIN_OK:(V4-[A-Za-z0-9]+)",final_text); secret=m.group(1) if m else None
    child_reports=[]
    for child in children:
        calls=[]; tool_results=[]; final_child_text=[]
        for msg in child.get("messages",[]):
            for part in msg.get("content",[]) if isinstance(msg.get("content"),list) else []:
                if isinstance(part,dict) and part.get("type")=="toolCall": calls.append(part.get("name"))
                if isinstance(part,dict) and part.get("type")=="text": final_child_text.append(part.get("text",""))
            if msg.get("role")=="toolResult":
                tool_results.append({"tool":msg.get("toolName"),"isError":msg.get("isError"),"text":"".join(p.get("text","") for p in msg.get("content",[]) if isinstance(p,dict))})
        child_reports.append({"agent":child.get("agent"),"exit_code":child.get("exitCode"),"stop_reason":child.get("stopReason"),"tool_calls":calls,"tool_results":tool_results,"assistant_text":final_child_text,"model":child.get("model")})
    scout=next((c for c in child_reports if c["agent"]=="scout"),None); verifier=next((c for c in child_reports if c["agent"]=="verifier"),None)
    def has_read(c): return bool(c and "read" in c["tool_calls"] and any(t["tool"]=="read" and not t["isError"] for t in c["tool_results"]))
    scout_fact=bool(secret and scout and any(f"FACT={secret}" in t for t in scout["assistant_text"]))
    verifier_fact=bool(secret and verifier and any(f"FINAL_CHAIN_OK:{secret}" in t for t in verifier["assistant_text"]))
    passed=bool(result.get("isError") is not True and details.get("mode")=="chain" and len(children)==2 and secret and has_read(scout) and has_read(verifier) and scout_fact and verifier_fact and all(c["exit_code"]==0 for c in child_reports))
    parent_extra_tools=sum(1 for x in events if x.get("type")=="tool_execution_start" and x.get("toolName")!="subagent")
    return {
        "classification":"RUNTIME_PASS_PRESERVED_EVIDENCE" if passed else "PRESERVED_EVIDENCE_FAIL",
        "runtime_rerun":False,"terminal_subagent_result_found":True,"secret":secret,
        "children":child_reports,"parent_post_child_extra_tool_starts":parent_extra_tools,
        "note":"Child mechanism is certified from preserved V4 JSONL. Parent behavior after the terminal child result is not used to decide child success.",
    }


def read_text(base:Path,rel:str)->str:
    return (base/rel).read_text(encoding="utf-8",errors="replace")


def corrected_claude_audit(base:Path)->dict[str,Any]:
    utils=read_text(base,"src/tools/AgentTool/agentToolUtils.ts")
    resume=read_text(base,"src/tools/AgentTool/resumeAgent.ts")
    mailbox=read_text(base,"src/utils/teammateMailbox.ts")
    team=read_text(base,"src/utils/swarm/teamHelpers.ts")
    send=read_text(base,"src/tools/SendMessageTool/SendMessageTool.ts")
    start=utils.find("export async function runAsyncAgentLifecycle")
    life=utils[start:] if start>=0 else ""
    complete=life.find("completeAsyncAgent(agentResult")
    classify_candidates=[life.find(x) for x in ["const handoffWarning = await classifyHandoffIfNeeded", "await classifyHandoffIfNeeded({"] if life.find(x)>=0]
    classify=min(classify_candidates) if classify_candidates else -1
    contracts={
        "background_completion_unblocks_first": complete>=0 and classify>=0 and complete<classify,
        "resume_transcript_and_metadata": "getAgentTranscript" in resume and "readAgentMetadata" in resume,
        "resume_tool_result_state": "reconstructForSubagentResume" in resume,
        "resume_worktree_restore": "fsp.stat(meta.worktreePath)" in resume and "fsp.utimes" in resume,
        "partial_result_on_kill": "extractPartialResult" in utils,
        "mailbox_locking": "lockfile.lock" in mailbox and "LOCK_OPTIONS" in mailbox,
        "mailbox_read_state": "readUnreadMessages" in mailbox and "markMessagesAsRead" in mailbox,
        "team_persists_worktree_session": "worktreePath?: string" in team and "sessionId?: string" in team,
        "send_message_can_resume": "writeToMailbox" in send and "resumeAgentBackground" in send,
        "tool_filtering": "filterToolsForAgent" in utils and "ASYNC_AGENT_ALLOWED_TOOLS" in utils,
    }
    return {"classification":"SOURCE_MECHANISM_PASS" if all(contracts.values()) else "SOURCE_MECHANISM_FAIL","contracts":contracts,"order_positions":{"completeAsyncAgent":complete,"handoff_classifier_call":classify},"file_hashes":{rel:sha256_file(base/rel) for rel in ["src/tools/AgentTool/agentToolUtils.ts","src/tools/AgentTool/resumeAgent.ts","src/utils/teammateMailbox.ts","src/utils/swarm/teamHelpers.ts","src/tools/SendMessageTool/SendMessageTool.ts"]},"runtime_executed":False}


def corrected_clawd_audit(base:Path)->dict[str,Any]:
    loop=read_text(base,"src/tool_system/agent_loop.py"); reg=read_text(base,"src/tool_system/registry.py"); prov=read_text(base,"src/providers/openai_compatible.py")
    contracts={
        "multi_turn_loop":"for turn in range(max_turns):" in loop,
        "structured_tool_use":"tool_uses = response.tool_uses or []" in loop,
        "registry_dispatch":"tool_registry.dispatch(call, tool_context)" in loop,
        "tool_result_feedback":"openai_messages.append({" in loop and '"role": "tool"' in loop,
        "registry_schema_dispatch":"dispatch" in reg and "input_schema" in reg,
        "openai_tool_calls":"tool_calls" in prov and "tool_uses" in prov,
    }
    return {"classification":"SOURCE_MECHANISM_PASS" if all(contracts.values()) else "SOURCE_MECHANISM_FAIL","contracts":contracts,"file_hashes":{rel:sha256_file(base/rel) for rel in ["src/tool_system/agent_loop.py","src/tool_system/registry.py","src/providers/openai_compatible.py"]},"runtime_executed":False,"prior_runtime_note":"Donor Harvest V1 already live-proved qwen3.5 + Clawd provider/agent loop/registry. V4.1 does not repeat that model run."}


def ensure_donor(name:str, v4_run_root:Path|None, fallback_root:Path)->tuple[Path,str]:
    repo,sha=PINS[name]
    if v4_run_root:
        p=v4_run_root/"DONORS"/name
        if verify_repo(p,sha): return p,"PRESERVED_V4_CHECKOUT"
    log(f"{name}: preserved checkout unavailable; sparse-fetching exact pin")
    p=sparse_checkout(name,repo,sha,FALLBACK_PATTERNS[name],fallback_root)
    return p,"V4_1_FALLBACK_CHECKOUT"


def hermes_probe(hermes:Path, run_root:Path)->dict[str,Any]:
    probe=hermes/"evals/delegation_group_schema/probe.py"; receipt=run_root/"EVIDENCE"/"hermes-delegation-schema-receipt.json"
    if not probe.is_file(): return {"classification":"ENV_BLOCKED","reason":"probe missing"}
    deps=run_root/"PYDEPS"; deps.mkdir(exist_ok=True)
    # Probe needs tiktoken. Keep any install isolated inside the run directory.
    check=run_capture([sys.executable,"-c","import tiktoken; print(tiktoken.__version__ if hasattr(tiktoken,'__version__') else 'present')"],timeout=30)
    install=None; env=os.environ.copy()
    if check["exit_code"]!=0:
        log("Hermes: tiktoken absent; installing isolated dependency into run directory")
        install=run_capture([sys.executable,"-m","pip","install","--disable-pip-version-check","--no-input","--target",str(deps),"tiktoken"],timeout=600)
        (run_root/"EVIDENCE"/"hermes-pip.stdout.txt").write_text(install["stdout"],encoding="utf-8")
        (run_root/"EVIDENCE"/"hermes-pip.stderr.txt").write_text(install["stderr"],encoding="utf-8")
        if install["exit_code"]!=0:
            return {"classification":"ENV_BLOCKED_DEPENDENCY","reason":"isolated tiktoken install failed","install_exit":install["exit_code"]}
        env["PYTHONPATH"]=str(deps)+(os.pathsep+env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    r=run_capture([sys.executable,str(probe),str(hermes),str(receipt)],cwd=hermes,timeout=300,env=env)
    (run_root/"EVIDENCE"/"hermes-probe.stdout.txt").write_text(r["stdout"],encoding="utf-8")
    (run_root/"EVIDENCE"/"hermes-probe.stderr.txt").write_text(r["stderr"],encoding="utf-8")
    valid=False; rec=None
    if r["exit_code"]==0 and receipt.is_file():
        try:
            rec=json.loads(receipt.read_text(encoding="utf-8")); d=rec.get("delegate") or {}; valid=(rec.get("model_calls")==0 and rec.get("repeated_assembly_byte_stable") is True and d.get("function",{}).get("name")=="delegate_task")
        except Exception: valid=False
    return {"classification":"OFFLINE_PROBE_PASS" if valid else "OFFLINE_PROBE_FAIL","exit_code":r["exit_code"],"duration_seconds":r["duration_seconds"],"receipt_valid":valid,"receipt":rec,"stderr_tail":r["stderr"][-1500:],"isolated_dependency_install":None if install is None else {"exit_code":install["exit_code"]}}


def resolve_npm_cli()->tuple[str,str]:
    node=shutil.which("node.exe") or shutil.which("node")
    if not node: raise RuntimeError("Node.js not found")
    npm=shutil.which("npm.cmd") or shutil.which("npm"); candidates=[]
    if npm:
        b=Path(npm).parent
        candidates += [b/"node_modules"/"npm"/"bin"/"npm-cli.js", b.parent/"node_modules"/"npm"/"bin"/"npm-cli.js"]
        try:
            txt=Path(npm).read_text(encoding="utf-8",errors="replace")
            for m in re.finditer(r'([^"\r\n]+npm-cli\.js)',txt,re.I):
                raw=m.group(1).replace("%~dp0",str(b)+os.sep).replace("%dp0%",str(b)+os.sep); candidates.append(Path(os.path.expandvars(raw.strip(' "'))))
        except OSError: pass
    candidates += [Path(os.environ.get("ProgramFiles",r"C:\Program Files"))/"nodejs"/"node_modules"/"npm"/"bin"/"npm-cli.js",Path(os.environ.get("APPDATA",""))/"npm"/"node_modules"/"npm"/"bin"/"npm-cli.js"]
    for c in candidates:
        try:c=c.resolve()
        except OSError:continue
        if c.is_file() and run_capture([node,str(c),"--version"],timeout=30)["exit_code"]==0:return node,str(c)
    raise RuntimeError("Could not resolve npm-cli.js without shell shim execution")


def cline_canary(run_root:Path, cline_root:Path)->dict[str,Any]:
    node,npm_cli=resolve_npm_cli(); root=run_root/"LIVE"/"cline"; root.mkdir(parents=True,exist_ok=True)
    (root/"package.json").write_text(json.dumps({"type":"module","private":True},indent=2),encoding="utf-8")
    log(f"Cline: isolated npm install @cline/sdk@{CLINE_NPM_VERSION}")
    install=run_capture([node,npm_cli,"install",f"@cline/sdk@{CLINE_NPM_VERSION}","yaml@2.8.1","zod@4.1.5","--ignore-scripts","--no-audit","--no-fund","--save-exact"],cwd=root,timeout=900)
    (run_root/"EVIDENCE"/"cline-npm-install.stdout.txt").write_text(install["stdout"],encoding="utf-8"); (run_root/"EVIDENCE"/"cline-npm-install.stderr.txt").write_text(install["stderr"],encoding="utf-8")
    if install["exit_code"]!=0:return {"classification":"ENV_BLOCKED","reason":"npm install failed","install_exit":install["exit_code"]}
    pkg=json.loads((root/"node_modules"/"@cline"/"sdk"/"package.json").read_text(encoding="utf-8"))
    if pkg.get("version")!=CLINE_NPM_VERSION:return {"classification":"ENV_BLOCKED","reason":f"unexpected @cline/sdk version {pkg.get('version')}"}
    secret="CLINE41-"+uuid.uuid4().hex[:14]; (root/"probe.txt").write_text(secret+"\n",encoding="utf-8")
    js='''import fs from "node:fs";\nimport { Agent, createTool } from "@cline/sdk";\nconst tool=createTool({name:"read_probe",description:"Read the exact contents of probe.txt. You must use this tool before answering.",inputSchema:{type:"object",properties:{path:{type:"string"}},required:["path"]},execute:async(input)=>{const p=input.path||"probe.txt";const text=fs.readFileSync(p,"utf8").trim();console.log("TOOL_EXEC:"+p+":"+text);return {text};}});\nconst agent=new Agent({providerId:"openai-compatible",modelId:"qwen3.5:9b-q4_K_M",apiKey:"ollama-local",baseUrl:"http://127.0.0.1:11434/v1",systemPrompt:"Use the provided tool. Never guess file contents.",tools:[tool]});\ntry{const result=await agent.run("Use read_probe on probe.txt, then reply exactly CLINE_OK:<contents>.");console.log("RESULT:"+result.text);}catch(e){console.error("CLINE_ERROR:"+(e?.stack||e));process.exitCode=2;}\n'''
    script=root/"cline_canary.mjs"; script.write_text(js,encoding="utf-8")
    log("Cline: running local structured-tool canary")
    r=run_streamed([node,str(script)],cwd=root,out_path=run_root/"EVIDENCE"/"cline-canary.stdout.txt",err_path=run_root/"EVIDENCE"/"cline-canary.stderr.txt",timeout=600,label="CLINE-CANARY")
    passed=r["exit_code"]==0 and f"TOOL_EXEC:probe.txt:{secret}" in r["stdout"] and f"CLINE_OK:{secret}" in r["stdout"]
    return {"classification":"RUNTIME_PASS" if passed else "RUNTIME_FAIL","runtime_executed":True,"secret":secret,"exit_code":r["exit_code"],"duration_seconds":r["duration_seconds"],"real_tool_execution":f"TOOL_EXEC:probe.txt:{secret}" in r["stdout"],"secret_verified":f"CLINE_OK:{secret}" in r["stdout"],"root":str(root),"node":node}


def patch_cline_plugin(src:Path,dst:Path)->dict[str,Any]:
    if dst.exists(): raise RuntimeError("plugin destination collision")
    shutil.copytree(src,dst)
    p=dst/"index.ts"; text=p.read_text(encoding="utf-8")
    needle='''\t\t\t\t\t\t\t\tproviderId,\n\t\t\t\t\t\t\t\tmodelId,\n\t\t\t\t\t\t\t\tcwd,'''
    replacement='''\t\t\t\t\t\t\t\tproviderId,\n\t\t\t\t\t\t\t\tmodelId,\n\t\t\t\t\t\t\t\tapiKey: process.env.CLINE_SUBAGENT_API_KEY,\n\t\t\t\t\t\t\t\tbaseUrl: process.env.CLINE_SUBAGENT_BASE_URL,\n\t\t\t\t\t\t\t\tcwd,'''
    if needle not in text: raise RuntimeError("exact Cline adapter patch anchor not found")
    patched=text.replace(needle,replacement,1); p.write_text(patched,encoding="utf-8")
    return {"source_sha256":sha256_file(src/"index.ts"),"patched_sha256":sha256_file(p),"patch":"Add only apiKey/baseUrl from CLINE_SUBAGENT_* env to child ClineCore.start config; no lifecycle/delegation logic changed."}


def cline_subagent_probe(run_root:Path, cline_root:Path, canary:dict[str,Any])->dict[str,Any]:
    if canary.get("classification")!="RUNTIME_PASS":return {"classification":"SKIPPED_PREREQUISITE","reason":"Cline structured-tool canary did not pass"}
    mem=memory_snapshot()
    if mem and float(mem.get("available_gib",999))<1.0:return {"classification":"RESOURCE_GUARD_SKIP","memory":mem,"reason":"less than 1.0 GiB available while same Ollama model is loaded"}
    root=Path(canary["root"]); node=canary["node"]
    src=cline_root/"sdk"/"examples"/"plugins"/"agents-squad"
    if not (src/"index.ts").is_file():return {"classification":"ENV_BLOCKED","reason":"exact agents-squad source missing"}
    plugin=root/"agents-squad-local"; patch=patch_cline_plugin(src,plugin); write_json(run_root/"EVIDENCE"/"cline-agents-squad-adapter.json",patch)
    secret="SUBAGENT41-"+uuid.uuid4().hex[:14]; (root/"subagent_probe.txt").write_text(secret+"\n",encoding="utf-8")
    # Directly execute the plugin's registered tools. This avoids a second parent LLM and tests the actual child-session mechanism deterministically.
    js=r'''import plugin from "./agents-squad-local/index.ts";
const registered=new Map();
const api={registerTool:(t)=>registered.set(t.name,t)};
const setupCtx={logger:{log:(m,o)=>console.log("PLUGIN_LOG:"+m)},telemetry:undefined,session:{sessionId:"parent-v41"},workspaceInfo:{rootPath:process.cwd()}};
plugin.setup(api,setupCtx);
const toolCtx={conversationId:"v41conversation",metadata:{sessionId:"parent-v41"}};
const save=registered.get("save_handoff"), read=registered.get("read_handoff"), start=registered.get("start_subagent"), get=registered.get("get_subagent");
if(!save||!read||!start||!get){console.error("MISSING_TOOLS");process.exit(3);}
const hs=await save.execute({path:"probe/handshake.txt",content:"HANDOFF_VALUE_41"},toolCtx);
const hr=await read.execute({path:"probe/handshake.txt"},toolCtx);
console.log("HANDOFF_READ:"+(hr.content||""));
let traversalRejected=false;try{await save.execute({path:"../escape.txt",content:"x"},toolCtx);}catch(e){traversalRejected=true;}
console.log("HANDOFF_TRAVERSAL_REJECTED:"+traversalRejected);
const s=await start.execute({label:"local-qwen-probe",task:"Read subagent_probe.txt using a real file/read tool. Reply exactly CLINE_SUBAGENT_OK:<contents>.",preset:"local-probe",instructions:"You are a bounded read-only verification subagent. Use a file reading tool; never guess contents; do not modify files.",providerId:"openai-compatible",modelId:"qwen3.5:9b-q4_K_M",workingDirectory:".",maxIterations:6,notifyParent:false},toolCtx);
console.log("SUBAGENT_STARTED:"+s.sessionId);
let final=null;
for(let i=0;i<180;i++){
  const g=await get.execute({sessionId:s.sessionId},toolCtx);
  if(i%3===0) console.log("SUBAGENT_STATUS:"+g.status);
  if(g.status==="completed"||g.status==="failed"){final=g;break;}
  await new Promise(r=>setTimeout(r,3000));
}
if(!final){console.error("SUBAGENT_TIMEOUT");process.exit(4);}
console.log("SUBAGENT_FINAL:"+JSON.stringify(final));
if(final.status!=="completed") process.exit(5);
'''
    script=root/"cline_subagent_probe.mjs"; script.write_text(js,encoding="utf-8")
    env=os.environ.copy(); env.update({"CLINE_SUBAGENT_PROVIDER_ID":"openai-compatible","CLINE_SUBAGENT_MODEL_ID":MODEL,"CLINE_SUBAGENT_API_KEY":"ollama-local","CLINE_SUBAGENT_BASE_URL":"http://127.0.0.1:11434/v1","CLINE_SUBAGENT_CWD":str(root),"CLINE_DATA_DIR":str(root/"cline-data")})
    # Node 24 supports TypeScript type stripping. Prefer explicit flag when accepted.
    flag=run_capture([node,"--experimental-strip-types","-e","console.log('ok')"],timeout=20)
    cmd=[node]+(["--experimental-strip-types"] if flag["exit_code"]==0 else [])+[str(script)]
    log("Cline: running actual agents-squad child-session + handoff mechanism")
    r=run_streamed(cmd,cwd=root,out_path=run_root/"EVIDENCE"/"cline-subagent.stdout.txt",err_path=run_root/"EVIDENCE"/"cline-subagent.stderr.txt",timeout=720,label="CLINE-SUBAGENT",env=env)
    handoff="HANDOFF_READ:HANDOFF_VALUE_41" in r["stdout"]; traversal="HANDOFF_TRAVERSAL_REJECTED:true" in r["stdout"]
    started="SUBAGENT_STARTED:" in r["stdout"]; final_ok=f"CLINE_SUBAGENT_OK:{secret}" in r["stdout"]
    passed=r["exit_code"]==0 and handoff and traversal and started and final_ok
    return {"classification":"RUNTIME_PASS_WITH_LOCAL_PROVIDER_ADAPTER" if passed else "RUNTIME_FAIL","runtime_executed":True,"exit_code":r["exit_code"],"timed_out":r["timed_out"],"duration_seconds":r["duration_seconds"],"handoff_roundtrip":handoff,"handoff_traversal_rejected":traversal,"child_session_started":started,"child_secret_verified":final_ok,"secret":secret,"adapter":patch,"note":"Actual Cline agents-squad plugin lifecycle is used. Minimal adapter only forwards local OpenAI-compatible apiKey/baseUrl into child session config."}


def protected_snapshot()->dict[str,Any]:
    echo=Path(r"C:\Users\91939\Downloads\Echo-Music-main\Echo-Music-main"); workspace=Path(r"C:\Users\91939\Documents\Evidence Collection on Agent\Agent"); out={}
    if echo.exists() and (echo/".git").exists():
        status=git(echo,"status","--porcelain=v1","--untracked-files=all"); diff=git(echo,"diff","--binary"); cached=git(echo,"diff","--cached","--binary"); head=git(echo,"rev-parse","HEAD")
        out["echo_music"]={"present":True,"head":head["stdout"].strip(),"status_sha256":sha256_bytes(status["stdout"].encode()),"diff_sha256":sha256_bytes(diff["stdout"].encode()),"cached_sha256":sha256_bytes(cached["stdout"].encode())}
    else: out["echo_music"]={"present":False}
    if workspace.exists():
        h=hashlib.sha256(); count=0; total=0
        for p in sorted((x for x in workspace.rglob("*") if x.is_file()),key=lambda x:str(x).lower()):
            try:
                rel=p.relative_to(workspace).as_posix().encode("utf-8","surrogatepass"); size=p.stat().st_size; h.update(rel+b"\0"+str(size).encode()+b"\0")
                with p.open("rb") as f:
                    for chunk in iter(lambda:f.read(1024*1024),b""):h.update(chunk)
                count+=1; total+=size
            except (OSError,PermissionError):h.update(("UNREADABLE:"+str(p)).encode("utf-8","replace"))
        out["workspace"]={"present":True,"file_count":count,"bytes":total,"fingerprint":h.hexdigest()}
    else: out["workspace"]={"present":False}
    return out


def make_manifest(run_root:Path, files:list[Path])->dict[str,str]:
    return {p.relative_to(run_root).as_posix():sha256_file(p) for p in sorted(files,key=lambda p:p.as_posix()) if p.is_file()}


def package_return(run_root:Path,result:dict[str,Any])->tuple[Path,Path]:
    out=ROOT/V41_RETURN_NAME; side=ROOT/(V41_RETURN_NAME+".sha256")
    if out.exists(): out.unlink()
    if side.exists(): side.unlink()
    base=[run_root/"RESULT.json",run_root/"SUMMARY.txt",run_root/"PROTECTED_BEFORE.json",run_root/"PROTECTED_AFTER.json",run_root/"V4_REEVALUATION.json",run_root/"DONOR_SOURCES.json"]
    evidence=[p for p in (run_root/"EVIDENCE").rglob("*") if p.is_file()]
    files=[p for p in base+evidence if p.is_file()]
    manifest=make_manifest(run_root,files); write_json(run_root/"EVIDENCE_MANIFEST.json",manifest); files.append(run_root/"EVIDENCE_MANIFEST.json")
    with zipfile.ZipFile(out,"w",compression=zipfile.ZIP_DEFLATED) as z:
        for p in files:z.write(p,p.relative_to(run_root).as_posix())
    digest=sha256_file(out); side.write_text(f"{digest}  {out.name}\n",encoding="ascii")
    return out,side


def main()->int:
    if os.name!="nt":
        print("V4.1 is Windows-specific and will not execute outside Windows.")
        return 40
    ROOT.mkdir(parents=True,exist_ok=True); stamp=dt.datetime.now().strftime("%Y%m%d_%H%M%S"); run_root=ROOT/f"FACTORY_V4_1_{stamp}_{uuid.uuid4().hex[:8]}"; run_root.mkdir(); (run_root/"EVIDENCE").mkdir(); (run_root/"DONORS_FALLBACK").mkdir(); (run_root/"LIVE").mkdir()
    result={"schema":SCHEMA,"model":MODEL,"run_root":str(run_root),"started":dt.datetime.now().isoformat(),"stages":{}}
    log("Factory V4.1 targeted closure started — NO Pi model rerun")
    before=protected_snapshot(); write_json(run_root/"PROTECTED_BEFORE.json",before)
    installed=ollama_installed_models(); result["preflight"]={"python":sys.version,"git":bool(shutil.which("git.exe") or shutil.which("git")),"node":bool(shutil.which("node.exe") or shutil.which("node")),"model_present":MODEL in installed,"installed_models":installed,"memory":memory_snapshot()}
    if not result["preflight"]["git"] or not result["preflight"]["node"] or not result["preflight"]["model_present"]:
        result["status"]="BLOCKED_PREFLIGHT"; write_json(run_root/"RESULT.json",result); (run_root/"SUMMARY.txt").write_text("V4.1 blocked in preflight.\n",encoding="utf-8"); package_return(run_root,result); return 20

    log("Stage 1/6: certify preserved V4 Pi child chain; do not rerun model")
    try:
        v4zip=locate_v4_return(); v4_result,pi_jsonl=load_v4_return(v4zip); pi_cert=reeval_pi_v4(pi_jsonl); v4_run=Path(v4_result.get("run_root","")) if v4_result.get("run_root") else None
        result["stages"]["pi_preserved_evidence"]=pi_cert; reeval={"v4_return":str(v4zip),"v4_return_sha256":sha256_file(v4zip),"v4_original_status":v4_result.get("status"),"v4_original_goal":v4_result.get("GOAL_ACHIEVED"),"pi_corrected":pi_cert}; write_json(run_root/"V4_REEVALUATION.json",reeval)
    except Exception as e:
        v4_run=None; result["stages"]["pi_preserved_evidence"]={"classification":"PRESERVED_EVIDENCE_FAIL","error":repr(e)}; write_json(run_root/"V4_REEVALUATION.json",result["stages"]["pi_preserved_evidence"])
    log("Pi preserved evidence: "+result["stages"]["pi_preserved_evidence"].get("classification","UNKNOWN"))

    log("Stage 2/6: corrected Claude Code + Clawd source audits")
    sources={}; fallback=run_root/"DONORS_FALLBACK"
    for name in ["claude_code","clawd","hermes","cline"]:
        try:
            p,origin=ensure_donor(name,v4_run,fallback); sources[name]={"path":str(p),"origin":origin,"sha":PINS[name][1]}
        except Exception as e:sources[name]={"error":repr(e),"sha":PINS[name][1]}
    write_json(run_root/"DONOR_SOURCES.json",sources)
    try: result["stages"]["claude_corrected_audit"]=corrected_claude_audit(Path(sources["claude_code"]["path"]))
    except Exception as e: result["stages"]["claude_corrected_audit"]={"classification":"AUDIT_FAIL","error":repr(e)}
    try: result["stages"]["clawd_corrected_audit"]=corrected_clawd_audit(Path(sources["clawd"]["path"]))
    except Exception as e: result["stages"]["clawd_corrected_audit"]={"classification":"AUDIT_FAIL","error":repr(e)}
    write_json(run_root/"EVIDENCE"/"corrected-source-audits.json",{"claude_code":result["stages"]["claude_corrected_audit"],"clawd":result["stages"]["clawd_corrected_audit"]})
    log("Claude corrected audit: "+result["stages"]["claude_corrected_audit"].get("classification","UNKNOWN")); log("Clawd corrected audit: "+result["stages"]["clawd_corrected_audit"].get("classification","UNKNOWN"))

    log("Stage 3/6: run Hermes repository probe with its required arguments")
    if "path" in sources.get("hermes",{}): result["stages"]["hermes_offline_probe"]=hermes_probe(Path(sources["hermes"]["path"]),run_root)
    else: result["stages"]["hermes_offline_probe"]={"classification":"CHECKOUT_BLOCKED"}
    log("Hermes probe: "+result["stages"]["hermes_offline_probe"].get("classification","UNKNOWN"))

    log("Stage 4/6: prove Ollama unload + RAM recovery before Cline")
    ram_pre=stop_and_wait_for_ollama_release("RAM-PRE-CLINE",min_free_gib=3.0,timeout=240); result["stages"]["ram_pre_cline"]=ram_pre; write_json(run_root/"EVIDENCE"/"ram-pre-cline.json",ram_pre)
    log("RAM lifecycle: "+ram_pre["classification"])

    log("Stage 5/6: Cline SDK canary, then actual agents-squad child if canary passes")
    if ram_pre["classification"]=="RAM_LIFECYCLE_PASS" and "path" in sources.get("cline",{}):
        try: canary=cline_canary(run_root,Path(sources["cline"]["path"]))
        except Exception as e: canary={"classification":"RUNTIME_ERROR","error":repr(e)}
        result["stages"]["cline_canary"]=canary; log("Cline canary: "+canary.get("classification","UNKNOWN"))
        try: sub=cline_subagent_probe(run_root,Path(sources["cline"]["path"]),canary)
        except Exception as e: sub={"classification":"RUNTIME_ERROR","error":repr(e)}
        result["stages"]["cline_agents_squad"]=sub; log("Cline agents-squad: "+sub.get("classification","UNKNOWN"))
    else:
        result["stages"]["cline_canary"]={"classification":"SKIPPED_PREREQUISITE","reason":"RAM lifecycle or Cline checkout unavailable"}; result["stages"]["cline_agents_squad"]={"classification":"SKIPPED_PREREQUISITE"}

    log("Stage 6/6: unload qwen, verify RAM and protected systems")
    ram_post=stop_and_wait_for_ollama_release("RAM-POST-CLINE",min_free_gib=3.0,timeout=240); result["stages"]["ram_post_cline"]=ram_post; write_json(run_root/"EVIDENCE"/"ram-post-cline.json",ram_post)
    after=protected_snapshot(); write_json(run_root/"PROTECTED_AFTER.json",after); protected=(before==after); result["protected_unchanged"]=protected

    goal=all([
        result["stages"]["pi_preserved_evidence"].get("classification")=="RUNTIME_PASS_PRESERVED_EVIDENCE",
        result["stages"]["claude_corrected_audit"].get("classification")=="SOURCE_MECHANISM_PASS",
        result["stages"]["clawd_corrected_audit"].get("classification")=="SOURCE_MECHANISM_PASS",
        result["stages"]["hermes_offline_probe"].get("classification")=="OFFLINE_PROBE_PASS",
        result["stages"]["ram_pre_cline"].get("classification")=="RAM_LIFECYCLE_PASS",
        result["stages"]["cline_canary"].get("classification")=="RUNTIME_PASS",
        result["stages"]["cline_agents_squad"].get("classification")=="RUNTIME_PASS_WITH_LOCAL_PROVIDER_ADAPTER",
        result["stages"]["ram_post_cline"].get("classification")=="RAM_LIFECYCLE_PASS",
        protected,
    ])
    result["GOAL_ACHIEVED"]=goal; result["status"]="COMPLETE" if goal else "INCOMPLETE"; result["finished"]=dt.datetime.now().isoformat()
    summary=["FACTORY V4.1 TARGETED CLOSURE","=============================",f"Status: {result['status']}",f"GOAL_ACHIEVED: {goal}",f"Protected Echo/Workspace unchanged: {protected}","",f"Pi preserved child chain: {result['stages']['pi_preserved_evidence'].get('classification')}",f"Claude corrected audit: {result['stages']['claude_corrected_audit'].get('classification')}",f"Clawd corrected audit: {result['stages']['clawd_corrected_audit'].get('classification')}",f"Hermes repository probe: {result['stages']['hermes_offline_probe'].get('classification')}",f"Pre-Cline RAM lifecycle: {result['stages']['ram_pre_cline'].get('classification')}",f"Cline structured-tool canary: {result['stages']['cline_canary'].get('classification')}",f"Cline agents-squad child/handoff: {result['stages']['cline_agents_squad'].get('classification')}",f"Post-Cline RAM lifecycle: {result['stages']['ram_post_cline'].get('classification')}","","No Pi model rerun occurs in V4.1. The preserved V4 terminal subagent result is evaluated deterministically.","Cline agents-squad uses its exact lifecycle code with one recorded local-provider adapter: apiKey/baseUrl are forwarded to the child session.","The return ZIP hashes its members in EVIDENCE_MANIFEST.json. The ZIP itself is hashed only in the external .sha256 sidecar; there is no self-referential ZIP hash."]
    (run_root/"SUMMARY.txt").write_text("\n".join(summary)+"\n",encoding="utf-8"); write_json(run_root/"RESULT.json",result)
    out,side=package_return(run_root,result); log(f"V4.1 finished: {result['status']}"); log(f"Return ZIP: {out}"); log(f"SHA sidecar: {side}"); log(f"GOAL_ACHIEVED: {goal}")
    return 0 if goal else 20


if __name__=="__main__": raise SystemExit(main())
