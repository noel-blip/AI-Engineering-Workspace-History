#!/usr/bin/env python3
from __future__ import annotations
import hashlib, json, zipfile
from pathlib import Path

def fail(msg:str)->None:
    print(f"SELF_CHECK_FAIL: {msg}")
    raise SystemExit(1)

def sha256(path:Path)->str:
    h=hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda:fh.read(1024*1024),b""): h.update(chunk)
    return h.hexdigest()

def main()->int:
    root=Path(__file__).resolve().parents[1]
    required=[
      "run_r1_5.py","RUN_R1_5.cmd","RESUME_R1_5.cmd","SELF_TEST.cmd","VERSION",
      "qualifier/r15.py","qualifier/r14.py","qualifier/r13.py","qualifier/engine.py","qualifier/ollama.py",
      "qualifier/evaluator.py","qualifier/protocol.py","qualifier/baseline.py","qualifier/sandbox.py",
      "config/profiles.json","config/candidates.json","config/baseline_validity.json","config/certification_policy.json",
      "docs/DONOR_SCOPE_AND_COMPATIBILITY.json","docs/R1_5_FINAL_ROLE_CONTRACTS.md",
      "docs/R1_5_REQUIREMENTS_TRACEABILITY.md","docs/R1_5_CLOSURE_LEDGER.md",
      "baseline_r1_4_20260921_204145.zip"
    ]
    missing=[x for x in required if not (root/x).is_file()]
    if missing: fail("missing required files: "+", ".join(missing))
    version=(root/"VERSION").read_text().strip()
    if "r1.5" not in version.lower(): fail("VERSION is not R1.5")
    r15=(root/"qualifier/r15.py").read_text(encoding="utf-8")
    engine=(root/"qualifier/engine.py").read_text(encoding="utf-8")
    protocol=(root/"qualifier/protocol.py").read_text(encoding="utf-8")
    ollama=(root/"qualifier/ollama.py").read_text(encoding="utf-8")
    if f'VERSION = "{version}"' not in r15: fail("R1.5 version mismatch")
    if f'VERSION = "{version}"' not in engine: fail("base engine version mismatch")

    validity=json.loads((root/"config/baseline_validity.json").read_text())
    if validity.get("source_round")!="R1.4": fail("baseline source must be R1.4")
    archive=root/str(validity.get("archive"))
    if sha256(archive).lower()!=str(validity.get("sha256","")).lower(): fail("embedded R1.4 baseline SHA mismatch")
    with zipfile.ZipFile(archive) as z:
        bad=z.testzip()
        if bad: fail(f"embedded R1.4 baseline CRC failure at {bad}")
        names=z.namelist()
        for suffix in ["/QUALIFICATION_MANIFEST.json","/MECHANISM_COMPATIBILITY.json","/COEXISTENCE_SUMMARY.json","/FINAL_CERTIFICATION.json"]:
            if not any(x.endswith(suffix) for x in names): fail("baseline missing "+suffix)
    inv=validity.get("invalidated_reasons") or {}
    for key in ["qwen35_4b:A_COMPAT_SPEED:fact_discipline","qwen35_9b_incumbent:D_REPEATABILITY:bounded_repair","GLOBAL:E_COEXISTENCE_ROLE_GATE"]:
        if key not in inv: fail("missing invalidation: "+key)

    policy=json.loads((root/"config/certification_policy.json").read_text())
    if policy.get("round")!="R1.5": fail("policy round mismatch")
    if set(policy.get("required_roles") or [])!={"INVESTIGATOR","IMPLEMENTER","REVIEWER","CHEAP_SCOUT","VISUAL_RUNTIME"}:
        fail("project-specific required role set mismatch")
    if (policy.get("scheduler_policy") or {}).get("coexistence_is_role_gate") is not False:
        fail("coexistence must be a host scheduler input, not role gate")
    if not (policy.get("stop_rule") or {}).get("round1_ends_after_fair_role_contract_closure"):
        fail("Round-1 stop rule missing")

    profiles=json.loads((root/"config/profiles.json").read_text())
    for name in ["ROLE_SCOUT_FAST","ROLE_SCOUT_DEEP","ROLE_IMPLEMENT_FAST","ROLE_IMPLEMENT_DEEP"]:
        if name not in profiles: fail("missing role profile "+name)
    if profiles["ROLE_SCOUT_FAST"].get("think") is not False: fail("Scout fast profile must not force thinking")
    if profiles["ROLE_SCOUT_DEEP"].get("think") is not True or int(profiles["ROLE_SCOUT_DEEP"].get("num_predict",0))<2048:
        fail("Scout deep capability budget is still truncated")
    if profiles["ROLE_IMPLEMENT_FAST"].get("think") is not False: fail("Implementer must start fast")
    if profiles["ROLE_IMPLEMENT_DEEP"].get("think") is not True: fail("Implementer deep escalation missing")

    seals=[
      (r15,"locate_player_offset","production Scout role task"),
      (r15,"collector_route_triage","production Scout route task"),
      (r15,"crash_evidence_handoff","production Scout handoff task"),
      (r15,"refund_boundary","production repair 1"),
      (r15,"player_offset","production repair 2"),
      (r15,"cache_ttl","production repair 3"),
      (r15,"ROLE_IMPLEMENT_FAST","fast-first implementation"),
      (r15,"ROLE_IMPLEMENT_DEEP","deep implementation escalation"),
      (r15,"deterministic_verification","controller verification"),
      (r15,"HOST_SCHEDULING_POLICY.json","host scheduling policy"),
      (r15,"OUTPUT_BUDGET_EXHAUSTED_BEFORE_FINAL_ACTION","output-budget exhaustion is non-quality"),
      (r15,"TARGET_MODEL_IDENTITY_BLOCKER.json","target digest protection"),
      (r15,'"role_gate":False',"coexistence removed from model-role gate"),
      (protocol,"fenced_json","Qwen fenced JSON adapter"),
      (protocol,"mistral_args","Mistral tool adapter"),
      (ollama,"PREFILL_BUDGET","prefill-aware supervision"),
      (engine,"capability_escalation_incomplete","non-quality escalation failure handling"),
    ]
    for text,needle,label in seals:
        if needle not in text: fail("missing closure seal: "+label)

    if "http://127.0.0.1:11434" not in engine+ollama: fail("localhost-only inference seal missing")
    for forbidden in [r"C:\Users\91939\Downloads\Echo-Music-main",r"C:\Users\91939\Documents\Evidence Collection on Agent\Agent"]:
        if forbidden in engine+r15: fail("protected project path found in qualifier")
    if "pull_streaming" in r15: fail("R1.5 must not hunt/pull models")
    if "final_model_cleanup" not in r15 or "unload_all_verified" not in r15: fail("verified unload/cleanup missing")

    donor=json.loads((root/"docs/DONOR_SCOPE_AND_COMPATIBILITY.json").read_text())
    if "r1_5_final_role_contracts" not in donor: fail("R1.5 donor trace missing")

    for launcher in ["RUN_R1_5.cmd","RESUME_R1_5.cmd","SELF_TEST.cmd"]:
        raw=(root/launcher).read_bytes()
        if b"\r\n" not in raw: fail(f"{launcher} is not Windows CRLF")
        text=raw.decode("utf-8",errors="replace")
        if launcher!="SELF_TEST.cmd" and "pause" not in text.lower(): fail(f"{launcher} must remain visible")
        if "R1_4" in text or "run_r1_4.py" in text: fail(f"stale R1.4 operational entry in {launcher}")
    for stale in ["RUN_R1_4.cmd","RESUME_R1_4.cmd","run_r1_4.py"]:
        if (root/stale).exists(): fail("stale R1.4 operational launcher survived: "+stale)

    manifest=root/"PACKAGE_MANIFEST.json"
    if manifest.exists():
        rows=json.loads(manifest.read_text()).get("files") or []
        listed=set()
        for row in rows:
            rel=str(row.get("path","")); target=root/rel
            if rel in listed: fail("duplicate manifest row: "+rel)
            listed.add(rel)
            if rel=="PACKAGE_MANIFEST.json": fail("manifest must self-exclude")
            if not target.is_file(): fail("manifest missing file: "+rel)
            if target.stat().st_size!=int(row.get("bytes",-1)): fail("manifest size mismatch: "+rel)
            if sha256(target).lower()!=str(row.get("sha256","")).lower(): fail("manifest hash mismatch: "+rel)
        actual={str(p.relative_to(root)).replace("\\","/") for p in root.rglob("*") if p.is_file() and p.name!="PACKAGE_MANIFEST.json" and "__pycache__" not in p.parts and p.suffix!=".pyc"}
        if listed!=actual: fail(f"manifest completeness mismatch missing={sorted(actual-listed)[:5]} extra={sorted(listed-actual)[:5]}")
    print("PACKAGE_SELF_CHECK: PASS")
    return 0

if __name__=="__main__": raise SystemExit(main())
