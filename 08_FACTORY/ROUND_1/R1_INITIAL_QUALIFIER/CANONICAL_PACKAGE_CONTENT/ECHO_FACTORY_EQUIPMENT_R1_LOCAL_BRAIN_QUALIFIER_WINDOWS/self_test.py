#!/usr/bin/env python3
from pathlib import Path
import sys, tempfile
import run_round1 as r
def check(cond,msg):
    if not cond: raise AssertionError(msg)
with tempfile.TemporaryDirectory() as td:
    root=Path(td)/"repo"; r.make_repo(root)
    check((root/"src/service.py").exists(),"fixture missing")
    try:
        r.secure_path(root,"../escape.txt"); raise AssertionError("traversal was not rejected")
    except PermissionError: pass
    try:
        r.tool_exec(root,"write_file",{"path":"src/banner.py","content":"bad"},allowed_writes={"src/service.py"})
        raise AssertionError("write boundary was not enforced")
    except PermissionError: pass
    before=(root/"src/service.py").read_text()
    fixed=before.replace("order_age_hours // 24 + 1","(order_age_hours + 23) // 24")
    r.tool_exec(root,"write_file",{"path":"src/service.py","content":fixed},allowed_writes={"src/service.py"})
    vis=r.run_cmd([sys.executable,"-m","unittest","discover","-s","tests","-v"],cwd=root,timeout=30)
    hid=r.hidden_semantic(root)
    check(vis["returncode"]==0,"visible tests fail after canonical repair")
    check(hid["returncode"]==0,"hidden semantics fail after canonical repair")
    score,_=r.score_json_answer('{"claim_a":"SUPPORTED","claim_b":"SUPPORTED","claim_c":"BLOCKED"}',
                                 {"claim_a":"SUPPORTED","claim_b":"SUPPORTED","claim_c":"BLOCKED"})
    check(score==100,"scoring failed")
print("ROUND1_HARNESS_SELF_TEST: PASS")
