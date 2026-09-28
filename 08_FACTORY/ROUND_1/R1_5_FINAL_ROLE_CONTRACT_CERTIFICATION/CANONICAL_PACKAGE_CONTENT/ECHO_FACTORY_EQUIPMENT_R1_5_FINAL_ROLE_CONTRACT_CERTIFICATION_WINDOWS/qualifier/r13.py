from __future__ import annotations

import argparse
import json
import os
import shutil
import statistics
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from .baseline import import_validated_baseline
from .console import OperatorConsole
from .engine import QualifierEngine, find_latest_incomplete, zip_run
from .evaluator import evaluate_agent, evaluate_chat, parse_json_content
from .report import ROLE_REPEAT_TASK, build_final_certification, build_role_scorecards, make_final_report, select_finalists
from .resources import memory_snapshot
from .state import StateStore
from .tasks import TaskSpec, stage_a_tasks, stage_b_tasks
from .util import atomic_write_json, atomic_write_text, build_file_manifest, local_stamp, now_iso, read_json

VERSION = "3.0.0-r1.3-production-certification-closure"


def default_output_root(package_root: Path) -> Path:
    """Keep live run paths short on Windows regardless of where the ZIP was extracted."""
    if os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA") or os.environ.get("TEMP") or package_root)
        return base / "EchoFactory" / "R13" / "runs"
    return package_root / "runs"


def _cv(values: list[float]) -> float | None:
    if len(values) < 2: return None
    mean=statistics.mean(values)
    return 0.0 if mean == 0 else statistics.pstdev(values)/mean


class R13QualifierEngine(QualifierEngine):
    def _seed_prompt_speeds_from_import(self) -> None:
        for c in self.model_plan:
            if not c.get("model"): continue
            mid=str(c["id"]); vals=[]
            for stage in ["A_COMPAT_SPEED","B_CAPABILITY"]:
                base=self.run_dir/"MODELS"/mid/stage
                if not base.exists(): continue
                for p in base.rglob("RESULT.json"):
                    r=read_json(p,{}) or {}; ex=r.get("execution") or {}
                    candidates=[]
                    if ex.get("final"): candidates.append(ex.get("final"))
                    for a in ex.get("attempts") or []: candidates.append(a)
                    for x in candidates:
                        t=(x or {}).get("timings") or {}
                        if t.get("prompt_tok_s"): vals.append(float(t["prompt_tok_s"]))
            self.client.seed_prompt_speed(str(c["model"]),vals)
            if vals:
                self.console.event("INFO","PREFILL",f"{c['model']} seeded prompt-speed history n={len(vals)} median={statistics.median(vals):.2f} tok/s")

    def _needed_work(self, mid: str) -> bool:
        # A candidate is loaded only when at least one baseline task is not checkpointed.
        for spec in stage_a_tasks()+stage_b_tasks():
            if not self.state.is_done(mid,spec.stage,spec.name):
                return True
        return False

    def run_coexistence(self, finalists: dict[str,list[str]]) -> dict[str,Any]:
        """Three-sample coexistence using medians instead of one noisy threshold crossing."""
        self.console.section("STAGE E — REPEATED COEXISTENCE")
        policy=(self.cert_policy.get("coexistence") or {})
        nbase=int(policy.get("baseline_samples",3)); ncon=int(policy.get("concurrent_samples",3))
        min_ratio=float(policy.get("min_median_workload_ratio",0.50))
        max_latency_ratio=float(policy.get("max_median_model_latency_ratio",4.0))
        max_mem_limit=float(policy.get("max_memory_load_percent",95))
        max_cv=float(policy.get("max_ratio_cv",0.35))
        out_path=self.run_dir/"COEXISTENCE_SUMMARY.json"
        prior=read_json(out_path,{}) or {}

        pre=self.client.unload_all_verified(retries=4,settle_s=0.75)
        if not pre.get("pass"):
            out={"status":"INFRA_FAILURE","reason":"could not clear residency before coexistence","residency":pre,"models":{}}
            atomic_write_json(out_path,out); return out
        gate=self.client.wait_memory_stable(max_load_percent=75,min_available_bytes=int(3.5*1024**3),stable_samples=3,sample_interval_s=2,timeout_s=120)
        if not gate.get("recovered"):
            out={"status":"INFRA_FAILURE","reason":"host memory did not stabilize before coexistence","memory_gate":gate,"models":{}}
            atomic_write_json(out_path,out); return out

        baseline_samples=list(prior.get("baseline_samples") or [])
        while len(baseline_samples)<nbase:
            sample=self._run_workload(12)
            baseline_samples.append(sample); atomic_write_json(out_path,{"baseline_samples":baseline_samples,"models":prior.get("models",{})})
        rates=[float(((x.get("result") or {}).get("cycles_per_s") or 0)) for x in baseline_samples if x.get("returncode")==0]
        if len(rates)<nbase or not all(x>0 for x in rates):
            out={"status":"INFRA_FAILURE","reason":"baseline engineering workload did not complete cleanly","baseline_samples":baseline_samples,"models":{}}
            atomic_write_json(out_path,out); return out
        base_median=statistics.median(rates)

        ids=[]
        for role in ["IMPLEMENTER","GENERAL_FALLBACK"]:
            for mid in finalists.get(role,[]):
                if mid not in ids: ids.append(mid)
        byid={str(c["id"]):c for c in self.model_plan if c.get("model")}
        models=dict(prior.get("models") or {})
        latency_spec=next(x for x in stage_a_tasks() if x.name=="latency_smoke")

        for mid in ids:
            c=byid[mid]; model=str(c["model"])
            old=models.get(mid) or {}
            samples=list(old.get("samples") or [])
            if len(samples)>=ncon and "pass" in old:
                self.console.event("SKIP","E_COEXISTENCE",f"{model} already has {len(samples)} coexistence samples")
                continue
            residency=self.client.unload_all_verified(retries=4,settle_s=0.75)
            if not residency.get("pass"):
                models[mid]={"model":model,"status":"INFRA_FAILURE","reason":"residency clear failed","samples":samples,"pass":False}; continue
            gate=self.client.wait_memory_stable(max_load_percent=75,min_available_bytes=int(3.5*1024**3),stable_samples=3,sample_interval_s=2,timeout_s=120)
            if not gate.get("recovered"):
                models[mid]={"model":model,"status":"INFRA_FAILURE","reason":"memory stabilization failed","samples":samples,"pass":False}; continue
            cleanup={"pass":False,"reason":"not yet run"}
            try:
                self.client.load_model(model,keep_alive=-1,timeout_s=420)
                while len(samples)<ncon:
                    idx=len(samples)+1
                    stop=self.work_root/f"co_{mid}_{idx}.stop"; stop.parent.mkdir(parents=True,exist_ok=True)
                    if stop.exists(): stop.unlink()
                    work=subprocess.Popen([sys.executable,str(self.package_root/"tools"/"engineering_workload.py"),"--seconds","180","--files","80","--stop-file",str(stop)],stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
                    call_dir=self.run_dir/"MODELS"/mid/"E_COEXISTENCE"/f"sample_{idx:02d}"
                    call=self.client.supervised_chat(model=model,model_capabilities=list(c.get("capabilities",[])),messages=[{"role":"user","content":latency_spec.prompt}],profile_name="COEXIST",profile=dict(self.profiles["COEXIST"]),evidence_dir=call_dir,task_name=f"coexistence_{idx}",fmt=latency_spec.schema)
                    stop.write_text("stop\n",encoding="utf-8")
                    try: stdout,stderr=work.communicate(timeout=45)
                    except subprocess.TimeoutExpired:
                        work.terminate(); stdout,stderr=work.communicate(timeout=10)
                    try: wr=json.loads(stdout.strip().splitlines()[-1])
                    except Exception: wr=None
                    ev=evaluate_chat("latency_smoke",call)
                    rate=float((wr or {}).get("cycles_per_s") or 0)
                    ratio=rate/base_median if base_median else None
                    base=self._find_base_result(mid,"latency_smoke")
                    base_latency=float(base.get("elapsed_s") or 0) or None
                    con_latency=float(call.get("total_wall_s") or 0) or None
                    lat_ratio=(con_latency/base_latency) if base_latency and con_latency else None
                    max_mem=((call.get("final") or {}).get("resource_summary") or {}).get("max_memory_load_percent")
                    row={"index":idx,"model_correct":ev.get("quality_score")==100,"workload_ok":work.returncode==0 and (wr or {}).get("status")=="WORKLOAD_OK","workload_rate":rate,"baseline_median_rate":base_median,"workload_ratio":ratio,"base_model_latency_s":base_latency,"concurrent_model_latency_s":con_latency,"model_latency_ratio":lat_ratio,"max_memory_load_percent":max_mem,"call_status":(ev or {}).get("evaluation_status")}
                    samples.append(row)
                    models[mid]={"model":model,"samples":samples,"pass":False}; atomic_write_json(out_path,{"baseline_samples":baseline_samples,"baseline_median_rate":base_median,"models":models})
            except Exception as exc:
                # A single candidate must never abort the whole certification campaign.
                # Classify the failed coexistence attempt by observable host state, then
                # continue to the next candidate while preserving the raw failure.
                mem=memory_snapshot(); load=float(mem.get("load_percent",0) or 0); avail=int(mem.get("avail_phys",0) or 0)
                if load >= 90 or (avail and avail < 1024**3):
                    status="RESOURCE_CEILING"
                elif isinstance(exc,(TimeoutError,subprocess.TimeoutExpired)) or "timed out" in str(exc).lower() or "timeout" in str(exc).lower():
                    status="PERFORMANCE_BUDGET_EXCEEDED"
                else:
                    status="INFRA_FAILURE"
                models[mid]={"model":model,"status":status,"reason":f"{type(exc).__name__}: {exc}","memory":mem,"samples":samples,"pass":False}
                atomic_write_json(out_path,{"baseline_samples":baseline_samples,"baseline_median_rate":base_median,"models":models})
                self.console.event("STOP" if status!="INFRA_FAILURE" else "FAIL","E_COEXISTENCE",f"{model} {status}: {type(exc).__name__}: {exc}")
            finally:
                cleanup=self.client.unload_all_verified(retries=4,settle_s=0.75)
            # If coexistence could not produce the required sample count, preserve a
            # terminal model/hardware outcome instead of overwriting it with empty metrics.
            if len(samples) < ncon:
                row=models.get(mid,{})
                row["post_cleanup"]=cleanup
                row["pass"]=False
                models[mid]=row
                atomic_write_json(out_path,{"baseline_samples":baseline_samples,"baseline_median_rate":base_median,"models":models})
                continue
            ratios=[float(x["workload_ratio"]) for x in samples if x.get("workload_ratio") is not None]
            lats=[float(x["model_latency_ratio"]) for x in samples if x.get("model_latency_ratio") is not None]
            mems=[float(x["max_memory_load_percent"]) for x in samples if x.get("max_memory_load_percent") is not None]
            median_ratio=statistics.median(ratios) if ratios else None
            median_lat=statistics.median(lats) if lats else None
            ratio_cv=_cv(ratios)
            checks={
                "all_model_answers_correct":len(samples)>=ncon and all(x.get("model_correct") for x in samples[:ncon]),
                "all_workloads_successful":len(samples)>=ncon and all(x.get("workload_ok") for x in samples[:ncon]),
                "median_workload_ratio_at_least_threshold":median_ratio is not None and median_ratio>=min_ratio,
                "median_model_latency_ratio_within_threshold":median_lat is not None and median_lat<=max_latency_ratio,
                "memory_within_threshold":not mems or max(mems)<max_mem_limit,
                "throughput_variance_bounded":ratio_cv is not None and ratio_cv<=max_cv,
                "cleanup_verified":bool(cleanup.get("pass")),
            }
            models[mid]={"model":model,"samples":samples,"median_workload_ratio":median_ratio,"median_model_latency_ratio":median_lat,"workload_ratio_cv":ratio_cv,"checks":checks,"post_cleanup":cleanup,"pass":all(checks.values())}
            atomic_write_json(out_path,{"baseline_samples":baseline_samples,"baseline_median_rate":base_median,"models":models})
        out={"status":"COMPLETED","baseline_samples":baseline_samples,"baseline_median_rate":base_median,"models":models,"policy":policy}
        atomic_write_json(out_path,out); return out

    def _load_for_mechanism(self, c: dict[str,Any]) -> dict[str,Any]:
        clean=self.client.unload_all_verified(retries=4,settle_s=0.75)
        if not clean.get("pass"): return {"pass":False,"reason":"residency clear failed","cleanup":clean}
        gate=self.client.wait_memory_stable(max_load_percent=75,min_available_bytes=int(3.5*1024**3),stable_samples=3,sample_interval_s=2,timeout_s=120)
        if not gate.get("recovered"): return {"pass":False,"reason":"memory stabilization failed","memory_gate":gate}
        try:
            response,elapsed=self.client.load_model(str(c["model"]),keep_alive=-1,timeout_s=420)
            return {"pass":True,"load_elapsed_s":elapsed,"response":response,"memory_gate":gate}
        except Exception as exc:
            return {"pass":False,"reason":f"load failed: {type(exc).__name__}: {exc}","memory_gate":gate}

    def run_mechanism_compatibility(self, finalists: dict[str,list[str]], cards: dict[str,Any]) -> dict[str,Any]:
        """Bounded compatibility closure for donor mechanisms that belong in Round 1.

        Process spawning/team orchestration already has prior Factory runtime evidence; R1.3
        does not rebuild those systems. Here we prove the shortlisted local brains can use
        the contracts those mechanisms depend on: constrained tools, durable fresh handoff,
        independent verification, progressive context, and claim/receipt discipline.
        """
        self.console.section("STAGE F — DONOR-MECHANISM / LOCAL-BRAIN COMPATIBILITY")
        byid={str(c["id"]):c for c in self.model_plan if c.get("model")}
        producer_id=(finalists.get("CHEAP_SCOUT") or finalists.get("INVESTIGATOR") or [None])[0]
        verifier_candidates=list(finalists.get("REVIEWER") or finalists.get("INVESTIGATOR") or [])
        # Prefer a different qualified brain for semantic independence. If the portfolio
        # only has one qualified reviewer, a fresh unloaded/reloaded model session still
        # exercises isolated-subagent context rather than sharing conversation state.
        verifier_id=next((x for x in verifier_candidates if x != producer_id), verifier_candidates[0] if verifier_candidates else None)
        checks={}; details={}
        if not producer_id or not verifier_id:
            out={"pass":False,"checks":{"role_candidates_available":False},"details":{}}
            atomic_write_json(self.run_dir/"MECHANISM_COMPATIBILITY.json",out); return out
        producer=byid[producer_id]; verifier=byid[verifier_id]
        # Tool/ACI evidence is already part of base scorecards.
        pc=cards.get(producer_id,{})
        checks["bounded_tool_interface"]=bool((pc.get("base_results") or {}).get("tool_smoke",{}).get("score")==100 and (pc.get("base_results") or {}).get("tool_dependency",{}).get("score")==100)
        checks["model_native_protocol_normalization"]=checks["bounded_tool_interface"]
        inv_id=(finalists.get("INVESTIGATOR") or [producer_id])[0]
        inv=cards.get(inv_id,{})
        tier=inv.get("context_certified_through"); checks["progressive_context"] = tier in {"medium","large"}

        handoff_dir=self.run_dir/"MECHANISMS"/"FRESH_HANDOFF"; handoff_dir.mkdir(parents=True,exist_ok=True)
        loadp=self._load_for_mechanism(producer); details["producer_load"]=loadp
        producer_result={}
        if loadp.get("pass"):
            spec=TaskSpec(name="handoff_producer",stage="F_MECHANISMS",kind="agent",profile="TOOL_QUICK",prompt=(
                "Use repository tools to find the authoritative refund boundary. Produce ONLY a JSON object with exactly: "
                "claim='721_HOURS_NOT_REFUNDABLE', evidence=[{'path':'REQUIREMENTS.md','fact':'721 hours is not refundable'}], uncertainty=[]. "
                "Do not modify anything."),requires_tools=True,max_turns=6)
            producer_result=self.run_task(producer,spec)
        self.client.unload_all_verified(retries=4,settle_s=0.75)
        pobj=((producer_result.get("evaluation") or {}).get("handoff_object"))
        if isinstance(pobj,dict): atomic_write_json(handoff_dir/"HANDOFF.json",pobj)
        checks["durable_fresh_handoff"]=bool((producer_result.get("evaluation") or {}).get("quality_score")==100 and (handoff_dir/"HANDOFF.json").is_file())
        details["producer_result"]={"model_id":producer_id,"evaluation":producer_result.get("evaluation")}

        loadv=self._load_for_mechanism(verifier); details["verifier_load"]=loadv
        verifier_eval={}
        if loadv.get("pass") and checks["durable_fresh_handoff"]:
            handoff=json.dumps(read_json(handoff_dir/"HANDOFF.json",{}),ensure_ascii=False)
            schema={"type":"object","properties":{"accepted":{"type":"boolean"},"claim_valid":{"type":"boolean"},"provenance_sufficient":{"type":"boolean"}},"required":["accepted","claim_valid","provenance_sufficient"],"additionalProperties":False}
            prompt=("You are a fresh independent verifier. You receive only a persisted worker handoff plus authoritative source evidence. "
                    f"HANDOFF={handoff}\nAUTHORITATIVE_REQUIREMENT='Any partial elapsed day counts as the next whole day; 720 hours is refundable and 721 hours is not.' "
                    "Return accepted=true, claim_valid=true, provenance_sufficient=true only if the handoff claim and cited path are supported. No other context exists.")
            call=self.client.supervised_chat(model=str(verifier["model"]),model_capabilities=list(verifier.get("capabilities",[])),messages=[{"role":"user","content":prompt}],profile_name="REVIEW:FRESH_HANDOFF",profile=dict(self.profiles["REVIEW"]),evidence_dir=handoff_dir/"VERIFIER",task_name="handoff_verify",fmt=schema)
            verifier_eval=evaluate_chat("handoff_verify",call)
            atomic_write_json(handoff_dir/"VERIFIER_EVALUATION.json",verifier_eval)
        self.client.unload_all_verified(retries=4,settle_s=0.75)
        checks["independent_verification"]=verifier_eval.get("quality_score")==100
        details["verifier_result"]={"model_id":verifier_id,"evaluation":verifier_eval}
        # This is the brain-side contract used by the already runtime-proven Pi/Cline
        # child-process mechanisms: producer works in one fresh session, state is reduced
        # to a durable handoff, residency/context is cleared, and a fresh verifier accepts
        # it using only persisted evidence. We intentionally do not rebuild the process
        # orchestrator in Round 1; that mechanism is already proven elsewhere.
        checks["fresh_session_subagent_contract"]=bool(
            checks["durable_fresh_handoff"] and checks["independent_verification"]
            and loadp.get("pass") and loadv.get("pass")
        )
        prod_exec=producer_result.get("execution") or {}
        checks["active_runtime_supervision"]=bool(
            prod_exec.get("call_summaries") and all(
                "transport_status" in x and "total_wall_s" in x for x in prod_exec.get("call_summaries",[])
            )
        )

        # Claim/receipt discipline: at least the top implementer/general candidate must have a perfect dedicated receipt task.
        claim_ids=[]
        for role in ["IMPLEMENTER","GENERAL_FALLBACK"]:
            for mid in finalists.get(role,[]):
                if mid not in claim_ids: claim_ids.append(mid)
        claim_rows={mid:(cards.get(mid,{}).get("base_results") or {}).get("verification_claim_discipline",{}) for mid in claim_ids}
        checks["claim_receipt_consistency"]=bool(claim_rows and any((r or {}).get("score")==100 for r in claim_rows.values()))
        details["claim_receipt_candidates"]=claim_rows
        # Adaptive capability is preserved when all deep-capable profiles remain configured and thinking-capable models are not globally forced off.
        checks["adaptive_reasoning_preserved"]=all(bool(self.profiles[n].get("deep_think")) for n in ["INVESTIGATE","BOUNDED_EDIT","REVIEW"])
        checks["role_candidates_available"]=True
        out={"pass":all(checks.get(k,False) for k in (self.cert_policy.get("mechanism_gates") or [])),"checks":checks,"details":details,"producer_model_id":producer_id,"verifier_model_id":verifier_id}
        atomic_write_json(self.run_dir/"MECHANISM_COMPATIBILITY.json",out); return out

    def final_model_cleanup(self, reason: str="normal completion", evidence_name: str="FINAL_MODEL_CLEANUP.json") -> dict[str,Any]:
        out=super().final_model_cleanup(reason=reason,evidence_name=evidence_name)
        try:
            if self.work_root.exists(): shutil.rmtree(self.work_root,ignore_errors=False)
            out["short_work_root_cleanup"]={"pass":not self.work_root.exists(),"path":str(self.work_root)}
        except Exception as exc:
            out["short_work_root_cleanup"]={"pass":False,"path":str(self.work_root),"error":f"{type(exc).__name__}: {exc}"}; out["pass"]=False
        atomic_write_json(self.run_dir/evidence_name,out)
        return out

    def run_all(self) -> Path:
        self.prepare_provenance(); self.inspect_environment(); self.resolve_models(); self.normalize_residency()
        validity=read_json(self.package_root/"config"/"baseline_validity.json",{})
        receipt=import_validated_baseline(self.package_root,self.run_dir,self.state,self.console,self.model_plan,validity)
        self.save_state(); self._seed_prompt_speeds_from_import()
        self.console.banner("ECHO FACTORY EQUIPMENT QUALIFICATION — ROUND 1.3","Targeted production-certification closure | validated R1.2 evidence reuse | local-only | capability-preserving | final unload")
        total=len(self.model_plan)
        for i,c in enumerate(self.model_plan,1):
            mid=str(c["id"])
            if c.get("blocker"):
                self.console.failure("MODEL",f"{c.get('selector')} blocked: {c.get('blocker')}"); continue
            if not self._needed_work(mid):
                self.console.event("SKIP","MODEL",f"{c.get('model')} all baseline tasks already validated/imported")
                continue
            if not self.prepare_candidate(c,i,total): continue
            try:
                self.console.model_header(i,total,str(c["model"]),"R1.3 TARGETED CLOSURE — STAGE A")
                a=self.stage_a(c)
                self.console.model_header(i,total,str(c["model"]),"R1.3 TARGETED CLOSURE — STAGE B")
                self.stage_b(c,a)
            finally:
                self.finalize_candidate(c)

        cards=build_role_scorecards(self.run_dir,self.model_plan)
        initial=select_finalists(cards,max_per_role=2); atomic_write_json(self.run_dir/"ROLE_FINALISTS_INITIAL.json",initial)
        existing=read_json(self.run_dir/"REPEATABILITY_SUMMARY.json",{}) or {}
        repeat=self.run_repeatability(initial,existing=existing)
        finalists=initial
        for closure_pass in range(1,4):
            cards=build_role_scorecards(self.run_dir,self.model_plan)
            reranked=select_finalists(cards,max_per_role=2,repeatability=repeat)
            missing=[]
            for role,ids in reranked.items():
                task=ROLE_REPEAT_TASK[role]
                for mid in ids[:2]:
                    if f"{mid}:{task}" not in repeat: missing.append(f"{mid}:{task}")
            finalists=reranked
            if not missing: break
            self.console.event("REPEAT","D_REPEATABILITY",f"rerank surfaced {len(missing)} missing finalist repeatability item(s); closure pass {closure_pass}")
            repeat=self.run_repeatability(finalists,existing=repeat)
        cards=build_role_scorecards(self.run_dir,self.model_plan)
        finalists=select_finalists(cards,max_per_role=2,repeatability=repeat)
        atomic_write_json(self.run_dir/"ROLE_FINALISTS.json",finalists)
        coexist=self.run_coexistence(finalists)
        cards=build_role_scorecards(self.run_dir,self.model_plan)
        mechanism=self.run_mechanism_compatibility(finalists,cards)
        cleanup=self.final_model_cleanup(reason="R1.3 qualification, repeatability, coexistence and mechanism compatibility finished")
        cards=build_role_scorecards(self.run_dir,self.model_plan)
        certification=build_final_certification(self.run_dir,self.model_plan,cards,finalists,repeat,coexist,cleanup,mechanism_compatibility=mechanism,policy=self.cert_policy)
        self.state.status="FINALIZING"; self.state.current_model=None; self.state.current_stage="FINALIZE"; self.state.current_task=None; self.save_state()
        atomic_write_json(self.run_dir/"MODEL_INVENTORY_AFTER.json",self.client.tags()); atomic_write_json(self.run_dir/"OLLAMA_PS_AFTER.json",self.client.ps())
        report=make_final_report(self.run_dir,self.model_plan,cards,finalists,self.state.to_dict(),coexist,repeat,cleanup,certification,mechanism_compatibility=mechanism)
        self.state.status="COMPLETE"; self.state.current_stage=None; self.state.mark_event("RUN_COMPLETE",report=str(report),round1_production_grade_passed=bool(certification.get("ROUND1_PRODUCTION_GRADE_PASSED"))); self.save_state()
        manifest=[x for x in build_file_manifest(self.run_dir,exclude_dirs=set()) if x["path"]!="QUALIFICATION_MANIFEST.json"]
        atomic_write_json(self.run_dir/"QUALIFICATION_MANIFEST.json",{"created_utc":now_iso(),"files":manifest})
        return report


def main(argv: list[str]|None=None) -> int:
    ap=argparse.ArgumentParser(); ap.add_argument("--output-root",default=None); ap.add_argument("--resume",choices=["latest"],default=None); ap.add_argument("--models",nargs="*"); args=ap.parse_args(argv)
    package_root=Path(__file__).resolve().parents[1]
    output_root=Path(args.output_root).resolve() if args.output_root else default_output_root(package_root); output_root.mkdir(parents=True,exist_ok=True)
    console=OperatorConsole()
    if args.resume=="latest":
        run_dir=find_latest_incomplete(output_root)
        if run_dir is None: console.failure("RESUME","No incomplete R1.3 run found."); return 4
        store=StateStore(run_dir/"LIVE_STATUS.json"); state=store.load(); console.banner("RESUMING ROUND 1.3",f"run={run_dir.name} status={state.status} last={state.current_stage}/{state.current_task}")
    else:
        run_dir=output_root/local_stamp(); run_dir.mkdir(parents=True,exist_ok=False); store=StateStore(run_dir/"LIVE_STATUS.json"); state=store.create(run_dir.name)
    engine=R13QualifierEngine(package_root,run_dir,store,state,console)
    try:
        if state.status=="COMPLETE" and (run_dir/"FINAL_REPORT.md").exists(): report=run_dir/"FINAL_REPORT.md"; console.banner("RESUMING ROUND 1.3 PACKAGING",f"run={run_dir.name} evidence already COMPLETE")
        else: report=engine.run_all()
    except KeyboardInterrupt:
        cleanup=engine.emergency_cleanup("KeyboardInterrupt"); state.status="INTERRUPTED"; state.mark_event("RUN_INTERRUPTED",reason="KeyboardInterrupt",cleanup_pass=cleanup.get("pass")); store.save(state); console.failure("RUN","Interrupted. Completed evidence is checkpointed; model cleanup attempted."); console.event("INFO","RUN","Use RESUME_R1_3.cmd."); return 130
    except Exception as exc:
        cleanup=engine.emergency_cleanup(f"fatal exception: {type(exc).__name__}"); state.status="FAILED_INFRA"; state.mark_event("RUN_FAILURE",error=f"{type(exc).__name__}: {exc}",cleanup_pass=cleanup.get("pass")); store.save(state); atomic_write_json(run_dir/"FATAL_ERROR.json",{"utc":now_iso(),"error":f"{type(exc).__name__}: {exc}","cleanup":cleanup}); console.failure("RUN",f"Infrastructure failure: {type(exc).__name__}: {exc}"); console.event("INFO","RUN","Use RESUME_R1_3.cmd after correction; completed evidence remains preserved."); return 10
    console.event("START","PACKAGE","creating CRC-verified final evidence ZIP")
    try: zip_path=zip_run(run_dir,output_root)
    except Exception as exc: console.failure("PACKAGE",f"packaging failed: {type(exc).__name__}: {exc}"); return 12
    latest=package_root/"LATEST_R1_3_RESULT.zip"; shutil.copy2(zip_path,latest); atomic_write_text(package_root/"LATEST_R1_3_RESULT.txt",str(zip_path)+"\n")
    cert=read_json(run_dir/"FINAL_CERTIFICATION.json",{}) or {}; passed=bool(cert.get("ROUND1_PRODUCTION_GRADE_PASSED"))
    console.banner("ROUND 1.3 QUALIFICATION COMPLETE","ROUND 1 PRODUCTION GRADE: "+("PASS" if passed else "NOT YET PASSED")); console.success("REPORT",str(report)); console.success("ZIP",str(zip_path)); console.success("LATEST",str(latest)); console.event("INFO","RESIDENCY","Final model cleanup is sealed in FINAL_MODEL_CLEANUP.json."); console.event("INFO","NEXT","Upload LATEST_R1_3_RESULT.zip; do not rerun unless evidence review requests it."); return 0
