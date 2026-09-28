#!/usr/bin/env python3
from __future__ import annotations
import hashlib,json,zipfile
from pathlib import Path

def fail(msg:str)->None:
    print(f'SELF_CHECK_FAIL: {msg}'); raise SystemExit(1)

def sha256(path:Path)->str:
    h=hashlib.sha256();
    with path.open('rb') as fh:
        for chunk in iter(lambda:fh.read(1024*1024),b''): h.update(chunk)
    return h.hexdigest()

def main()->int:
    root=Path(__file__).resolve().parents[1]
    required=[
      'run_r1_4.py','RUN_R1_4.cmd','RESUME_R1_4.cmd','SELF_TEST.cmd','VERSION',
      'qualifier/r14.py','qualifier/r13.py','qualifier/engine.py','qualifier/ollama.py','qualifier/evaluator.py','qualifier/protocol.py','qualifier/report.py','qualifier/baseline.py','qualifier/sandbox.py',
      'config/profiles.json','config/candidates.json','config/baseline_validity.json','config/certification_policy.json',
      'docs/DONOR_SCOPE_AND_COMPATIBILITY.json','docs/R1_4_FINAL_ROLE_CONTRACTS.md','docs/R1_4_REQUIREMENTS_TRACEABILITY.md','docs/R1_4_CLOSURE_LEDGER.md',
      'baseline_r1_3_20260920_220831.zip'
    ]
    missing=[x for x in required if not (root/x).is_file()]
    if missing: fail('missing required files: '+', '.join(missing))
    version=(root/'VERSION').read_text().strip()
    if 'r1.4' not in version.lower(): fail('VERSION is not R1.4')
    r14=(root/'qualifier/r14.py').read_text(encoding='utf-8')
    engine=(root/'qualifier/engine.py').read_text(encoding='utf-8')
    report=(root/'qualifier/report.py').read_text(encoding='utf-8')
    protocol=(root/'qualifier/protocol.py').read_text(encoding='utf-8')
    ollama=(root/'qualifier/ollama.py').read_text(encoding='utf-8')
    if f'VERSION = "{version}"' not in r14: fail('R1.4 version mismatch')
    if f'VERSION = "{version}"' not in engine: fail('base engine version mismatch')

    validity=json.loads((root/'config/baseline_validity.json').read_text())
    if validity.get('source_round')!='R1.3': fail('baseline source must be R1.3')
    archive=root/str(validity.get('archive'))
    if sha256(archive).lower()!=str(validity.get('sha256','')).lower(): fail('embedded R1.3 baseline SHA mismatch')
    with zipfile.ZipFile(archive) as z:
        bad=z.testzip()
        if bad: fail(f'embedded R1.3 baseline CRC failure at {bad}')
        names=z.namelist()
        if not any(x.endswith('/QUALIFICATION_MANIFEST.json') for x in names): fail('baseline missing qualification manifest')
        if not any(x.endswith('/MECHANISM_COMPATIBILITY.json') for x in names): fail('baseline missing mechanism compatibility evidence')
    inv=validity.get('invalidated_reasons') or {}
    for key in ['qwen35_4b:A_COMPAT_SPEED:fact_discipline','qwen35_9b_incumbent:D_REPEATABILITY:bounded_repair','GLOBAL:E_COEXISTENCE']:
        if key not in inv: fail('missing invalidation: '+key)

    profiles=json.loads((root/'config/profiles.json').read_text())
    fs=profiles.get('FAST_STRUCTURED') or {}
    if fs.get('deep_think') is not True or int(fs.get('deep_num_predict',0))<512: fail('FAST_STRUCTURED deep capability still truncated')
    if int(fs.get('deep_num_ctx',0))<int(fs.get('num_ctx',0)): fail('FAST_STRUCTURED deep context shrank')
    for name in ['ROLE_IMPLEMENT_DECIDE','ROLE_IMPLEMENT_VERIFY']:
        if name not in profiles: fail('missing '+name)
    if profiles['ROLE_IMPLEMENT_DECIDE'].get('think') is not True: fail('implement decision must preserve deep reasoning')
    if profiles['ROLE_IMPLEMENT_VERIFY'].get('think') is not False: fail('verification should not burn deep reasoning')

    policy=json.loads((root/'config/certification_policy.json').read_text())
    if policy.get('round')!='R1.4': fail('policy round mismatch')
    req=set(policy.get('required_roles') or [])
    expected={'INVESTIGATOR','IMPLEMENTER','REVIEWER','CHEAP_SCOUT','VISUAL_RUNTIME'}
    if req!=expected: fail(f'project-specific required roles mismatch: {sorted(req)}')
    if 'GENERAL_FALLBACK' in req: fail('GENERAL_FALLBACK is routing policy, not required role')
    co=policy.get('coexistence') or {}
    if int(co.get('window_seconds',0))<10: fail('fixed coexistence window too short')
    if float(co.get('min_model_active_fraction',0))<0.8: fail('continuous inference pressure gate too weak')
    if not (policy.get('stop_rule') or {}).get('no_more_round1_qualifier_revision_after_fair_role_closure'): fail('Round-1 stop rule missing')

    # Concrete closure seals.
    seals=[
      ((root/'config/baseline_validity.json').read_text(encoding='utf-8'),'baseline_r1_3_20260920_220831.zip','R1.3 baseline reuse'),
      (r14,'MODEL_NOT_INSTALLED_FINAL_CLOSURE_NO_PULL','no model hunt/pull'),
      (r14,'TARGET_MODEL_IDENTITY_BLOCKER.json','target model digest protection'),
      (r14,'IMPLEMENTATION_HANDOFF.json','role-shaped investigator handoff'),
      (r14,'ROLE_IMPLEMENT_DECIDE','deep decision phase'),
      (r14,'ROLE_IMPLEMENT_VERIFY','receipt verification phase'),
      (r14,'--seconds",str(window)','fixed workload duration'),
      (r14,'while work.poll() is None','continuous model pressure loop'),
      (r14,'min_model_active_fraction','coexistence activity gate'),
      (engine,'capability_escalation_incomplete','deep failure not mislabeled as fast wrong answer'),
      (protocol,'fenced_json','Qwen fenced JSON adapter'),
      (protocol,'mistral_args','Mistral adapter'),
      (ollama,'PREFILL_BUDGET','prefill-aware supervision'),
      (report,'QUALIFIED_RESOURCE_LIMITED_SPECIALIST','resource-limited specialist classification'),
      (report,'required_roles=list(policy.get("required_roles")','policy-driven required roles'),
    ]
    for text,needle,label in seals:
        if needle not in text: fail('missing closure seal: '+label)

    if 'http://127.0.0.1:11434' not in engine+ollama: fail('localhost-only inference seal missing')
    for forbidden in [r'C:\Users\91939\Downloads\Echo-Music-main',r'C:\Users\91939\Documents\Evidence Collection on Agent\Agent']:
        if forbidden in engine+r14: fail('protected project path found in qualifier')
    if 'pull_streaming' in r14: fail('R1.4 final closure must not pull models')
    if 'final_model_cleanup' not in r14 or 'unload_all_verified' not in r14: fail('verified unload/cleanup missing')

    donor=json.loads((root/'docs/DONOR_SCOPE_AND_COMPATIBILITY.json').read_text())
    if 'r1_4_final_closure' not in donor: fail('R1.4 donor closure trace missing')

    for launcher in ['RUN_R1_4.cmd','RESUME_R1_4.cmd','SELF_TEST.cmd']:
        raw=(root/launcher).read_bytes()
        if b'\r\n' not in raw: fail(f'{launcher} is not Windows CRLF')
        text=raw.decode('utf-8',errors='replace')
        if launcher!='SELF_TEST.cmd' and 'pause' not in text.lower(): fail(f'{launcher} must remain visible after completion/failure')
        if 'R1_3' in text or 'run_r1_3.py' in text: fail(f'stale R1.3 operational entry in {launcher}')
    for stale in ['RUN_R1_3.cmd','RESUME_R1_3.cmd','run_r1_3.py']:
        if (root/stale).exists(): fail('stale R1.3 operational launcher survived: '+stale)

    manifest=root/'PACKAGE_MANIFEST.json'
    if manifest.exists():
        rows=json.loads(manifest.read_text()).get('files') or []
        listed=set()
        for row in rows:
            rel=str(row.get('path','')); target=root/rel
            if rel in listed: fail('duplicate manifest row: '+rel)
            listed.add(rel)
            if rel=='PACKAGE_MANIFEST.json': fail('manifest must self-exclude')
            if not target.is_file(): fail('manifest missing file: '+rel)
            if target.stat().st_size!=int(row.get('bytes',-1)): fail('manifest size mismatch: '+rel)
            if sha256(target).lower()!=str(row.get('sha256','')).lower(): fail('manifest hash mismatch: '+rel)
        actual={str(p.relative_to(root)).replace('\\','/') for p in root.rglob('*') if p.is_file() and p.name!='PACKAGE_MANIFEST.json' and '__pycache__' not in p.parts and p.suffix!='.pyc'}
        if listed!=actual: fail(f'manifest completeness mismatch missing={sorted(actual-listed)[:5]} extra={sorted(listed-actual)[:5]}')
    print('PACKAGE_SELF_CHECK: PASS')
    return 0

if __name__=='__main__': raise SystemExit(main())
