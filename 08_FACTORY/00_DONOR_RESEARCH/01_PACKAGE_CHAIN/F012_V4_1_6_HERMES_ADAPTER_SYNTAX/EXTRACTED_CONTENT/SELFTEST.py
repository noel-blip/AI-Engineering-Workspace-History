from __future__ import annotations

import hashlib
import json
import os
import re
import signal
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MANIFEST = ROOT / "MANIFEST.json"
RAN_RE = re.compile(r"Ran\s+(\d+)\s+tests?\s+in\s+([0-9.]+)s")


def sha256_file(path: Path) -> str:
    h=hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda:f.read(1024*1024),b''):
            h.update(chunk)
    return h.hexdigest()


def canonical_json_bytes(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode('utf-8')


def verify_manifest() -> None:
    if not MANIFEST.is_file():
        raise RuntimeError('MANIFEST.json missing')
    m=json.loads(MANIFEST.read_text(encoding='utf-8'))
    if m.get('schema')!='factory-v4.1.6-package-manifest-1':
        raise RuntimeError('manifest schema mismatch')
    expected_hash=m.get('manifest_sha256')
    calc=hashlib.sha256(canonical_json_bytes({k:v for k,v in m.items() if k!='manifest_sha256'})).hexdigest()
    if expected_hash!=calc:
        raise RuntimeError('manifest seal mismatch')
    expected={x['path']:x for x in m.get('files',[])}
    actual={
        p.relative_to(ROOT).as_posix()
        for p in ROOT.rglob('*')
        if p.is_file()
        and p.name!='MANIFEST.json'
        and '__pycache__' not in p.parts
        and not p.name.endswith(('.pyc','.pyo'))
    }
    if set(expected)!=actual:
        raise RuntimeError(f"package file-set mismatch missing={sorted(set(expected)-actual)} unexpected={sorted(actual-set(expected))}")
    for rel,rec in expected.items():
        p=ROOT/rel
        if p.stat().st_size!=rec['size_bytes']:
            raise RuntimeError(f'size mismatch: {rel}')
        if sha256_file(p)!=rec['sha256']:
            raise RuntimeError(f'hash mismatch: {rel}')
    print(f"PACKAGE MANIFEST: PASS files={len(expected)}")


def terminate_tree(p: subprocess.Popen) -> None:
    if p.poll() is not None:
        return
    if os.name=='nt':
        subprocess.run(['taskkill','/PID',str(p.pid),'/T','/F'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=False)
        return
    try: os.killpg(p.pid, signal.SIGTERM)
    except ProcessLookupError: return
    try: p.wait(timeout=2); return
    except subprocess.TimeoutExpired: pass
    try: os.killpg(p.pid, signal.SIGKILL)
    except ProcessLookupError: pass


def run_module(path: Path, timeout: int=90):
    cmd=[sys.executable,'-m','unittest','discover','-s',str(ROOT/'tests'),'-p',path.name,'-v']
    env=os.environ.copy(); env['PYTHONDONTWRITEBYTECODE']='1'
    kwargs={}
    if os.name=='nt': kwargs['creationflags']=subprocess.CREATE_NEW_PROCESS_GROUP
    else: kwargs['start_new_session']=True
    p=subprocess.Popen(cmd,cwd=str(ROOT),stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,encoding='utf-8',errors='replace',env=env,**kwargs)
    timed=False
    try: out,_=p.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        timed=True; terminate_tree(p)
        try: out,_=p.communicate(timeout=5)
        except subprocess.TimeoutExpired: p.kill(); out,_=p.communicate()
    matches=list(RAN_RE.finditer(out)); count=int(matches[-1].group(1)) if matches else 0
    return p.returncode if p.returncode is not None else 1, count, timed, out


def main() -> int:
    verify_manifest()
    modules=sorted((ROOT/'tests').glob('test_*.py'),key=lambda p:p.name.casefold())
    if not modules:
        raise RuntimeError('no test modules')
    total=0; failed=[]; started=time.monotonic()
    for m in modules:
        print(f"===== {m.name} =====",flush=True)
        rc,count,timed,out=run_module(m)
        print(out,end='' if out.endswith('\n') else '\n',flush=True)
        print(f"MODULE RESULT: {m.name} tests={count} returncode={rc} timed_out={str(timed).lower()}",flush=True)
        total+=count
        if rc!=0 or timed or count==0: failed.append(m.name)
    print('\n----------------------------------------------------------------------')
    print(f"Ran {total} tests in {time.monotonic()-started:.3f}s")
    if failed:
        print(f"FAILED (modules={len(failed)})")
        print('Failed modules: '+', '.join(failed))
        return 1
    print('\nOK')
    return 0


if __name__=='__main__':
    raise SystemExit(main())
