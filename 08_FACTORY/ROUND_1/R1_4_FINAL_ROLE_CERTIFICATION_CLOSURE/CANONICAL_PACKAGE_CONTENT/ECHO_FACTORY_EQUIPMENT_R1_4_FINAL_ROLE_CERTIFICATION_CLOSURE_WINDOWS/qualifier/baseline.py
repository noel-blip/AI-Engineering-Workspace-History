from __future__ import annotations
import hashlib, json, shutil, tempfile, zipfile
from pathlib import Path
from typing import Any
from .util import atomic_write_json, read_json, sha256_file


def _find_run_root(extracted: Path, run_id: str) -> Path:
    hits=[p for p in extracted.rglob(run_id) if p.is_dir() and (p/'QUALIFICATION_MANIFEST.json').exists()]
    if len(hits)!=1:
        raise RuntimeError(f'expected exactly one sealed baseline run {run_id}, found {len(hits)}')
    return hits[0]


def _verify_manifest(run_root: Path) -> dict[str, Any]:
    manifest=read_json(run_root/'QUALIFICATION_MANIFEST.json',{})
    rows=manifest.get('files') or []
    bad=[]
    for row in rows:
        p=run_root/str(row.get('path',''))
        if not p.is_file() or p.stat().st_size!=int(row.get('bytes',-1)) or sha256_file(p).lower()!=str(row.get('sha256','')).lower():
            bad.append(str(row.get('path')))
    if bad:
        raise RuntimeError('baseline manifest mismatch: '+', '.join(bad[:10]))
    return {'pass':True,'files_verified':len(rows),'manifest':str(run_root/'QUALIFICATION_MANIFEST.json')}


def import_validated_baseline(package_root: Path, run_dir: Path, state, console, current_plan: list[dict[str,Any]], validity: dict[str,Any]) -> dict[str,Any]:
    archive=package_root/validity['archive']
    expected=str(validity['sha256']).lower()
    actual=sha256_file(archive).lower()
    if actual!=expected:
        raise RuntimeError(f'baseline archive SHA mismatch expected={expected} actual={actual}')
    with tempfile.TemporaryDirectory(prefix='efr13_baseline_') as td:
        extracted=Path(td)
        with zipfile.ZipFile(archive,'r') as z:
            bad=z.testzip()
            if bad: raise RuntimeError(f'baseline archive CRC failure at {bad}')
            z.extractall(extracted)
        base=_find_run_root(extracted,str(validity['run_id']))
        manifest_receipt=_verify_manifest(base)
        old_plan=read_json(base/'MODEL_PLAN.json',[])
        old_by={str(x.get('id')):x for x in old_plan if isinstance(x,dict)}
        cur_by={str(x.get('id')):x for x in current_plan if isinstance(x,dict)}
        imported=[]; skipped=[]
        for mid, stages in (validity.get('valid_tasks') or {}).items():
            old=old_by.get(mid,{}) ; cur=cur_by.get(mid,{})
            same_digest=bool(old.get('digest') and cur.get('digest') and str(old.get('digest'))==str(cur.get('digest')))
            same_name=str(old.get('model'))==str(cur.get('model')) and bool(cur.get('model'))
            if not (same_digest and same_name):
                skipped.append({'model_id':mid,'reason':'model identity/digest changed; baseline evidence not reused','old_digest':old.get('digest'),'new_digest':cur.get('digest')})
                continue
            for stage,tasks in stages.items():
                for task in tasks:
                    src=base/'MODELS'/mid/stage/task/'RESULT.json'
                    if not src.is_file():
                        skipped.append({'model_id':mid,'stage':stage,'task':task,'reason':'baseline result missing'})
                        continue
                    dst=run_dir/'MODELS'/mid/stage/task
                    dst.mkdir(parents=True,exist_ok=True)
                    shutil.copy2(src,dst/'RESULT.json')
                    ref={'source_round':str(validity.get('source_round','BASELINE')),'source_run_id':validity['run_id'],'source_archive':validity['archive'],'source_archive_sha256':expected,'source_member':str(src.relative_to(base)).replace('\\','/'),'result_sha256':sha256_file(src),'reason':'explicitly validated prior-round evidence reused; invalidated tasks are excluded'}
                    atomic_write_json(dst/('IMPORTED_FROM_'+str(validity.get('source_round','BASELINE')).replace('.','_')+'.json'),ref)
                    result=read_json(src,{})
                    status=str((result.get('evaluation') or {}).get('evaluation_status') or 'IMPORTED')
                    state.set_done(mid,stage,task,str((dst/'RESULT.json').relative_to(run_dir)).replace('\\','/'),status)
                    imported.append({'model_id':mid,'stage':stage,'task':task,**ref})
        # Preserve only explicitly validated repeatability summaries; invalidated samples are excluded.
        old_repeat=read_json(base/'REPEATABILITY_SUMMARY.json',{})
        repeat={k:v for k,v in old_repeat.items() if k in set(validity.get('valid_repeatability_keys') or [])}
        atomic_write_json(run_dir/'REPEATABILITY_SUMMARY.json',repeat)
        global_imported=[]
        for rel in (validity.get('global_artifacts') or []):
            src=base/str(rel)
            if not src.is_file():
                raise RuntimeError(f'validated baseline global artifact missing: {rel}')
            dst=run_dir/str(rel)
            dst.parent.mkdir(parents=True,exist_ok=True)
            shutil.copy2(src,dst)
            global_imported.append({'path':str(rel),'sha256':sha256_file(src)})
        atomic_write_json(run_dir/'IMPORTED_GLOBAL_ARTIFACTS.json',{'source_round':validity.get('source_round'),'items':global_imported})
        receipt={'pass':True,'archive_sha256':actual,'manifest_verification':manifest_receipt,'imported_count':len(imported),'imported':imported,'skipped':skipped,'invalidated_reasons':validity.get('invalidated_reasons',{}),'repeatability_keys_imported':sorted(repeat),'global_artifacts_imported':global_imported,'source_round':validity.get('source_round')}
        atomic_write_json(run_dir/'BASELINE_IMPORT_RECEIPT.json',receipt)
        return receipt
