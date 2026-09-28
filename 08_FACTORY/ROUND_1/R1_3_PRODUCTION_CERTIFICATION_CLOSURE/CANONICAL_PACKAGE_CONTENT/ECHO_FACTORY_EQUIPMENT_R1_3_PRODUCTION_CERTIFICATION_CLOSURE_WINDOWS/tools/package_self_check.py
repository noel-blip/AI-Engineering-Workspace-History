#!/usr/bin/env python3
from __future__ import annotations

import hashlib
import json
import re
import zipfile
from pathlib import Path


def fail(msg: str) -> None:
    print(f"SELF_CHECK_FAIL: {msg}")
    raise SystemExit(1)


def sha256(path: Path) -> str:
    h=hashlib.sha256()
    with path.open('rb') as fh:
        for chunk in iter(lambda: fh.read(1024*1024), b''):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    root=Path(__file__).resolve().parents[1]
    required=[
        'run_r1_3.py','RUN_R1_3.cmd','RESUME_R1_3.cmd','SELF_TEST.cmd','VERSION',
        'qualifier/r13.py','qualifier/engine.py','qualifier/ollama.py','qualifier/evaluator.py',
        'qualifier/protocol.py','qualifier/report.py','qualifier/resources.py','qualifier/baseline.py',
        'qualifier/sandbox.py','config/profiles.json','config/candidates.json',
        'config/baseline_validity.json','config/certification_policy.json',
        'docs/DONOR_SCOPE_AND_COMPATIBILITY.json','docs/R1_3_BUG_LEDGER.md',
        'assets/vision_sync_failed.png','baseline_r1_2_20260920_151729.zip',
    ]
    missing=[x for x in required if not (root/x).is_file()]
    if missing: fail('missing required files: '+', '.join(missing))

    version=(root/'VERSION').read_text(encoding='utf-8').strip()
    if 'r1.3' not in version.lower(): fail('VERSION is not R1.3')
    engine=(root/'qualifier/engine.py').read_text(encoding='utf-8')
    r13=(root/'qualifier/r13.py').read_text(encoding='utf-8')
    ollama=(root/'qualifier/ollama.py').read_text(encoding='utf-8')
    evaluator=(root/'qualifier/evaluator.py').read_text(encoding='utf-8')
    protocol=(root/'qualifier/protocol.py').read_text(encoding='utf-8')
    report=(root/'qualifier/report.py').read_text(encoding='utf-8')
    resources=(root/'qualifier/resources.py').read_text(encoding='utf-8')
    for name,text in [('engine',engine),('r13',r13)]:
        if f'VERSION = "{version}"' not in text: fail(f'VERSION mismatch in {name}')

    validity=json.loads((root/'config/baseline_validity.json').read_text(encoding='utf-8'))
    archive=root/str(validity.get('archive'))
    if sha256(archive).lower()!=str(validity.get('sha256','')).lower(): fail('embedded R1.2 baseline SHA mismatch')
    with zipfile.ZipFile(archive) as z:
        bad=z.testzip()
        if bad: fail(f'embedded R1.2 baseline CRC failure at {bad}')
        names=z.namelist()
        if not any(x.endswith('/QUALIFICATION_MANIFEST.json') for x in names): fail('embedded baseline has no sealed run manifest')

    candidates=json.loads((root/'config/candidates.json').read_text(encoding='utf-8'))
    primary=candidates.get('primary_candidates') or []
    if len(primary)!=5: fail(f'expected 5 primary candidates, found {len(primary)}')
    if any('cloud' in str(x.get('selector','')).lower() for x in primary): fail('cloud candidate found in local-only roster')

    profiles=json.loads((root/'config/profiles.json').read_text(encoding='utf-8'))
    expected=['FAST_TINY','FAST_STRUCTURED','TOOL_QUICK','INVESTIGATE','BOUNDED_EDIT','REVIEW','VISION','CONTEXT','COEXIST']
    for name in expected:
        p=profiles.get(name)
        if not isinstance(p,dict): fail(f'missing profile {name}')
        if p.get('think') is not False: fail(f'{name} fast/normal path must explicitly disable unnecessary thinking')
        if int(p.get('num_ctx',0))<=0 or int(p.get('num_predict',0))<=0: fail(f'{name} invalid context/output budget')
        if float(p.get('hard_timeout_seconds',0))<=float(p.get('soft_limit_seconds',0)): fail(f'{name} hard breaker must be later than soft diagnostic point')
        if float(p.get('overall_call_budget_seconds',0))<=0: fail(f'{name} missing whole-call budget')
        if float(p.get('memory_abort_percent',100))>95: fail(f'{name} memory pressure gate too permissive')
    for name in ['INVESTIGATE','BOUNDED_EDIT','REVIEW']:
        p=profiles[name]
        if p.get('deep_think') is not True: fail(f'{name} lost capability-preserving deep-thinking escalation')
        if int(p.get('deep_num_ctx',0)) < int(p.get('num_ctx',0)): fail(f'{name} deep path shrinks context')
        if int(p.get('deep_num_predict',0)) < int(p.get('num_predict',0)): fail(f'{name} deep path shrinks output capacity')

    policy=json.loads((root/'config/certification_policy.json').read_text(encoding='utf-8'))
    mem=policy.get('memory_stabilization') or {}
    if float(mem.get('max_load_percent',100))>75 or float(mem.get('min_available_gib',0))<3.5 or int(mem.get('stable_samples',0))<3:
        fail('candidate memory-stability gate regressed')
    co=policy.get('coexistence') or {}
    if int(co.get('baseline_samples',0))<3 or int(co.get('concurrent_samples',0))<3: fail('coexistence must use repeated samples')
    if float(co.get('min_median_workload_ratio',0)) < 0.50: fail('coexistence threshold was weakened below R1.2 rule')
    mech=set(policy.get('mechanism_gates') or [])
    required_mech={'bounded_tool_interface','model_native_protocol_normalization','progressive_context','durable_fresh_handoff','independent_verification','claim_receipt_consistency','adaptive_reasoning_preserved','fresh_session_subagent_contract','active_runtime_supervision'}
    if not required_mech.issubset(mech): fail('donor/local-model compatibility gate set incomplete: '+str(sorted(required_mech-mech)))

    # Close the concrete R1/R1.1/R1.2 failure modes, not just their labels.
    seals=[
        (protocol,'fenced_json','Qwen fenced-JSON tool adapter'),
        (protocol,'mistral_args','Mistral tool adapter'),
        (ollama,'PREFILL_BUDGET','prefill-aware first-event supervision'),
        (ollama,'wait_memory_stable','stable memory recovery'),
        (ollama,'recovery_memory_stable_samples','stable recovery before retry'),
        (engine,'_short_execution_repo','short Windows execution root'),
        (engine,'verification_claim_discipline','claim/receipt discipline'),
        (evaluator,'RESOURCE_CEILING','resource/model-quality separation'),
        (evaluator,'PERFORMANCE_BUDGET_EXCEEDED','performance/model-quality separation'),
        (evaluator,'false_verification_claim','false PASS detection'),
        (r13,'baseline_samples','repeated coexistence'),
        (r13,'fresh_session_subagent_contract','subagent contract compatibility'),
        (r13,'active_runtime_supervision','runtime-supervision compatibility'),
        (report,'role_secondary','independent secondary certification'),
        (resources,'max_ollama_size_vram_bytes','Ollama VRAM allocation telemetry'),
    ]
    for text,needle,label in seals:
        if needle not in text: fail(f'missing closure seal: {label}')

    source='\n'.join(p.read_text(encoding='utf-8',errors='replace') for p in (root/'qualifier').glob('*.py'))
    if 'http://127.0.0.1:11434' not in source: fail('localhost Ollama endpoint seal missing')
    for forbidden in [r'C:\\Users\\91939\\Downloads\\Echo-Music-main',r'C:\\Users\\91939\\Documents\\Evidence Collection on Agent\\Agent']:
        if forbidden in source: fail('protected project path found in qualifier source')
    if 'ROUND1_PRODUCTION_GRADE_PASSED' not in report: fail('final production-grade goal seal missing')
    if 'unload_all_verified' not in r13 or 'final_model_cleanup' not in r13: fail('verified final model cleanup missing')

    donor=json.loads((root/'docs/DONOR_SCOPE_AND_COMPATIBILITY.json').read_text(encoding='utf-8'))
    live=set(donor.get('r1_3_live_compatibility') or [])
    for x in ['bounded_action_interface','model_native_tool_protocols','progressive_context','durable_fresh_handoff','independent_verifier','claim_receipt_discipline','adaptive_reasoning','fresh_session_subagent_contract','active_runtime_supervision']:
        if x not in live: fail(f'donor/local-model compatibility scope missing {x}')
    deferred=set(donor.get('deferred_round2_or_later') or [])
    for x in ['aider_repo_map','uiautomator2_android_ui','semantic_memory_embeddings','browser_control','full_factory_controller']:
        if x not in deferred: fail(f'Round-2/later scope boundary missing {x}')

    for launcher in ['RUN_R1_3.cmd','RESUME_R1_3.cmd','SELF_TEST.cmd']:
        text=(root/launcher).read_text(encoding='utf-8',errors='replace')
        if 'RUN_R1_2.cmd' in text or 'RESUME_R1_2.cmd' in text or 'run_r1_2.py' in text or 'R1.2 OFFLINE ACCEPTANCE' in text:
            fail(f'stale R1.2 operational launcher/label in {launcher}')
        if launcher!='SELF_TEST.cmd' and 'pause' not in text.lower(): fail(f'{launcher} must remain visible after double-click completion/failure')
    for stale in ['RUN_R1_2.cmd','RESUME_R1_2.cmd','run_r1_2.py']:
        if (root/stale).exists(): fail(f'stale operational R1.2 launcher survived: {stale}')

    if (root/'assets/vision_sync_failed.png').stat().st_size < 1000: fail('vision fixture invalid/too small')

    manifest_path=root/'PACKAGE_MANIFEST.json'
    if manifest_path.exists():
        try: rows=json.loads(manifest_path.read_text(encoding='utf-8')).get('files') or []
        except Exception as exc: fail(f'PACKAGE_MANIFEST unreadable: {exc}')
        if not rows: fail('PACKAGE_MANIFEST contains no files')
        listed=set()
        for row in rows:
            rel=str(row.get('path','')); target=root/rel
            if rel in listed: fail(f'duplicate manifest row: {rel}')
            listed.add(rel)
            if rel=='PACKAGE_MANIFEST.json': fail('manifest must self-exclude')
            if not target.is_file(): fail(f'manifest file missing: {rel}')
            if target.stat().st_size!=int(row.get('bytes',-1)): fail(f'manifest size mismatch: {rel}')
            if sha256(target).lower()!=str(row.get('sha256','')).lower(): fail(f'manifest SHA mismatch: {rel}')
        actual={str(p.relative_to(root)).replace('\\','/') for p in root.rglob('*') if p.is_file() and p.name!='PACKAGE_MANIFEST.json' and '__pycache__' not in p.parts and not p.suffix=='.pyc'}
        if listed!=actual:
            fail(f'manifest completeness mismatch missing={sorted(actual-listed)[:5]} extra={sorted(listed-actual)[:5]}')

    print('PACKAGE_SELF_CHECK: PASS')
    return 0


if __name__=='__main__':
    raise SystemExit(main())
