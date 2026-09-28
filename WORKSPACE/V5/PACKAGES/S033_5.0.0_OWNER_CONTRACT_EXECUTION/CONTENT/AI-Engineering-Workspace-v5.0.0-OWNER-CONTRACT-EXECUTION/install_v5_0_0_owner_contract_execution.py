from __future__ import annotations
import hashlib, json, os, shutil, subprocess, sys
from datetime import datetime, timezone
from pathlib import Path

VERSION = "v5.0.0-owner-contract-execution"
AGENT = Path(os.environ.get("AI_WORKSPACE_AGENT", r"C:\Users\91939\Documents\Evidence Collection on Agent\Agent"))
ROOT = Path(__file__).resolve().parent
PAYLOAD = ROOT / "payload" / "Agent"
OLD_HASHES = {'main.py': '7DCC9477322EF01BA4F2D64421B1FCE1D611D1E9C88ADA9BA89EC316635C46D8', 'core/orchestrator.py': '7101B96E4A1C846EC4AEC59C89A7C7D6F9B91887F56803198C87D1CDE978284C', 'engines/planning_engine.py': '745C79471898B68DD9958780552BFA08A98909929588105468991882809CEF54', 'core/execution_engine.py': 'A273081D3D358C8F6EABCCD1E0F803DA20F32128A5822535006AD045E1456E17', 'engines/change_engine.py': '474F32318167196E471215586C15511C3B8EC9E918C6C85654A34F9DDDDE60CD', 'engines/implementation_engine.py': '2E79859F8A30A95EC1039057A8BC972847053C95DBA9A3B01F36F69C50B312F4', 'engines/code_review_engine.py': '0207DD18D90E18465BB5854E9204546A07E62095B6B3C9C1D10AF4501C4FB41D'}
NEW_HASHES = {'main.py': '8C6C565338FA1F105F00DB81FA55A984B51FC4CF4A133D9D489B62845A072747', 'core/orchestrator.py': '03E1C28D0AA27EA502F5B14B675CF0540C6C59C6D84914B5C72FDB9EE913E434', 'engines/planning_engine.py': '4F8A081E63B321417001E1ECEAD320D20F43054A6517B754C300E8B90090F831', 'core/execution_engine.py': 'FB88AEE3D37AE97EAFCFEC694F31F5F554359A940318B10712196BE5DC38E793', 'engines/change_engine.py': 'EC1BBCEF93967AB87A47AB41EFF39E8C6DB95427465D687607DE74B95C365905', 'engines/implementation_engine.py': 'CE96970CD6382EE88325FDA3CE469983A82B4EC8073DAB073210C1FDA4A4AEBE', 'engines/code_review_engine.py': 'E3D685054CD6D5C47F2C354F112F843E04C9A3B8EB5CB51C31AF9D0F616E8B71', 'support/owner_contract.py': '80392376D145157808E1EFE131C1F3AE72FFC826348496B6F34FBA42379F3343'}
TARGETS = ['main.py', 'core/orchestrator.py', 'engines/planning_engine.py', 'core/execution_engine.py', 'engines/change_engine.py', 'engines/implementation_engine.py', 'engines/code_review_engine.py']
NEW_TARGET = "support/owner_contract.py"

class Blocked(RuntimeError): pass

def sha(path: Path) -> str:
    h=hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda:f.read(1024*1024), b""): h.update(chunk)
    return h.hexdigest().upper()

def run(cmd, cwd, timeout):
    return subprocess.run(cmd, cwd=str(cwd), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace", timeout=timeout, check=False)

def classify():
    old=new=0; errors=[]
    for rel in TARGETS:
        p=AGENT/rel
        if not p.is_file(): errors.append(rel+": missing"); continue
        actual=sha(p)
        if actual==OLD_HASHES[rel]: old+=1
        elif actual==NEW_HASHES[rel]: new+=1
        else: errors.append(rel+": unexpected "+actual)
    p=AGENT/NEW_TARGET
    if p.exists():
        if p.is_file() and sha(p)==NEW_HASHES[NEW_TARGET]: new+=1
        else: errors.append(NEW_TARGET+": unexpected state")
    else: old+=1
    if errors: raise Blocked("Active Workspace differs from collected v4.2.1-R2 state:\n- "+"\n- ".join(errors))
    total=len(TARGETS)+1
    if old==total:return "PRE_RELEASE"
    if new==total:return "INSTALLED"
    raise Blocked("Partial v5.0.0 installation detected.")

def restore(backup):
    for rel in TARGETS:
        src=backup/rel; dst=AGENT/rel
        if src.is_file(): dst.parent.mkdir(parents=True,exist_ok=True); shutil.copy2(src,dst)
    p=AGENT/NEW_TARGET
    if p.exists(): p.unlink()

def main():
    if not AGENT.is_dir(): raise Blocked("Workspace Agent directory is missing.")
    for rel,expected in NEW_HASHES.items():
        p=PAYLOAD/rel
        if not p.is_file() or sha(p)!=expected: raise Blocked("Payload hash failed: "+rel)
    state=classify()
    if state=="INSTALLED":
        print("AI ENGINEERING WORKSPACE v5.0.0 OWNER CONTRACT EXECUTION: ALREADY INSTALLED")
        return 0
    stamp=datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-UTC")
    backup=AGENT.parent/"release-backups"/("v5.0.0-owner-contract-execution-"+stamp)
    backup.mkdir(parents=True)
    for rel in TARGETS:
        src=AGENT/rel; dst=backup/rel; dst.parent.mkdir(parents=True,exist_ok=True); shutil.copy2(src,dst)
    try:
        for rel in list(TARGETS)+[NEW_TARGET]:
            src=PAYLOAD/rel; dst=AGENT/rel; dst.parent.mkdir(parents=True,exist_ok=True); shutil.copy2(src,dst)
        compile_result=run([sys.executable,"-m","py_compile",*[str(AGENT/rel) for rel in list(TARGETS)+[NEW_TARGET]]], AGENT, 300)
        (backup/"py-compile-output.txt").write_text(compile_result.stdout,encoding="utf-8")
        if compile_result.returncode!=0: raise Blocked("Python compilation failed.")
        full=run([sys.executable,str(AGENT/"workspace_acceptance_test.py")], AGENT, 5400)
        (backup/"workspace-acceptance-output.txt").write_text(full.stdout,encoding="utf-8")
        if full.returncode!=0: raise Blocked("Full existing Workspace acceptance failed: "+str(backup/"workspace-acceptance-output.txt"))
        focused=run(
            [
                sys.executable,
                str(ROOT/"focused_acceptance.py"),
                "--agent",
                str(AGENT),
            ],
            ROOT,
            900,
        )
        (backup/"focused-acceptance-output.txt").write_text(focused.stdout,encoding="utf-8")
        if focused.returncode!=0: raise Blocked("Owner-contract focused acceptance failed: "+str(backup/"focused-acceptance-output.txt"))
        for rel,expected in NEW_HASHES.items():
            if sha(AGENT/rel)!=expected: raise Blocked("Post-test hash drift: "+rel)
        manifest={"version":VERSION,"installed_utc":datetime.now(timezone.utc).isoformat(),"old_hashes":OLD_HASHES,"new_hashes":NEW_HASHES,"full_acceptance":full.returncode,"focused_acceptance":focused.returncode,"echo_music_changed":False,"git_write":False,"models_used":False,"adb_or_phone":False}
        (backup/"release-manifest.json").write_text(json.dumps(manifest,indent=2),encoding="utf-8")
    except Exception:
        restore(backup)
        raise
    print("="*72)
    print("AI ENGINEERING WORKSPACE v5.0.0 OWNER CONTRACT EXECUTION: PASS")
    print("="*72)
    print("Accurate startup version: PASS")
    print("Exact owner scope parser: PASS")
    print("Generic UNDERSTAND/DECIDE model bypass for approved contracts: PASS")
    print("Per-file ADD/MODIFY execution queue: PASS")
    print("New-file creation and rollback: PASS")
    print("Deterministic owner-contract code review: PASS")
    print("Full existing Workspace acceptance suite: PASS")
    print("Echo Music changed: NO")
    print("Git write created: NO")
    print("Models used during installation: NO")
    print("Phone/ADB touched: NO")
    print("Backup and evidence: "+str(backup))
    return 0

if __name__=="__main__":
    try: raise SystemExit(main())
    except subprocess.TimeoutExpired as e:
        print("RELEASE BLOCKED SAFELY: timeout",e,file=sys.stderr); raise SystemExit(2)
    except Blocked as e:
        print("RELEASE BLOCKED SAFELY:\n"+str(e),file=sys.stderr); print("All replaced files were restored.",file=sys.stderr); raise SystemExit(2)
    except Exception as e:
        print("RELEASE FAILED SAFELY: "+type(e).__name__+": "+str(e),file=sys.stderr); print("All replaced files were restored.",file=sys.stderr); raise SystemExit(3)
