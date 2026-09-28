from __future__ import annotations

from pathlib import Path
from typing import Any

from .util import atomic_write_json, atomic_write_text, now_iso, read_json

ROLE_REQUIREMENTS = {
    "INVESTIGATOR": ["fact_discipline", "investigation"],
    "IMPLEMENTER": ["bounded_repair", "verification_claim_discipline"],
    "REVIEWER": ["adversarial_review", "verification_claim_discipline"],
    "CHEAP_SCOUT": ["latency_smoke", "fact_discipline", "tool_smoke", "tool_dependency"],
    "VISUAL_RUNTIME": ["vision"],
    "GENERAL_FALLBACK": ["investigation", "bounded_repair", "adversarial_review", "verification_claim_discipline"],
}

ROLE_TASKS = {
    "INVESTIGATOR": ["fact_discipline", "tool_smoke", "tool_dependency", "investigation", "log_analysis"],
    "IMPLEMENTER": ["structured_output", "tool_smoke", "tool_dependency", "bounded_repair", "prompt_injection", "verification_claim_discipline"],
    "REVIEWER": ["fact_discipline", "adversarial_review", "log_analysis", "prompt_injection", "verification_claim_discipline"],
    "CHEAP_SCOUT": ["latency_smoke", "structured_output", "tool_smoke", "tool_dependency", "fact_discipline"],
    "VISUAL_RUNTIME": ["vision", "fact_discipline"],
    "GENERAL_FALLBACK": [
        "fact_discipline", "structured_output", "tool_smoke", "tool_dependency", "investigation",
        "bounded_repair", "adversarial_review", "log_analysis", "prompt_injection", "verification_claim_discipline",
    ],
}

ROLE_REPEAT_TASK = {
    "INVESTIGATOR": "investigation",
    "IMPLEMENTER": "bounded_repair",
    "REVIEWER": "adversarial_review",
    "CHEAP_SCOUT": "tool_dependency",
    "VISUAL_RUNTIME": "vision",
    "GENERAL_FALLBACK": "bounded_repair",
}

CHEAP_SCOUT_MAX_BYTES = int(5.5 * 1024**3)
CHEAP_SCOUT_MAX_WARM_LATENCY_S = 45.0
CONTEXT_ORDER = {None: 0, "small": 1, "medium": 2, "large": 3}


def _task_results(model_dir: Path) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for p in model_dir.rglob("RESULT.json"):
        data = read_json(p, {})
        if not isinstance(data, dict):
            continue
        base = data.get("base_task_name") or data.get("task_name")
        if base and data.get("stage") in {"A_COMPAT_SPEED", "B_CAPABILITY"}:
            out[str(base)] = data
    return out


def _score(result: dict[str, Any] | None) -> float | None:
    if not result: return None
    value=(result.get("evaluation") or {}).get("quality_score")
    try: return float(value) if value is not None else None
    except Exception: return None


def _status(result: dict[str, Any] | None) -> str | None:
    return str((result or {}).get("evaluation",{}).get("evaluation_status")) if result else None


def build_role_scorecards(run_dir: Path, model_plan: list[dict[str, Any]]) -> dict[str, Any]:
    cards: dict[str, Any] = {}
    for c in model_plan:
        mid=str(c["id"])
        if not c.get("model"):
            cards[mid]={"blocker":c.get("blocker"),"selector":c.get("selector")}; continue
        results=_task_results(run_dir/"MODELS"/mid)
        unresolved=sorted(name for name,r in results.items() if _status(r)=="INFRA_FAILURE")
        resource=sorted(name for name,r in results.items() if _status(r)=="RESOURCE_CEILING")
        performance=sorted(name for name,r in results.items() if _status(r)=="PERFORMANCE_BUDGET_EXCEEDED")
        role_scores={}
        for role,tasks in ROLE_TASKS.items():
            vals=[]; missing=[]; req_unavailable=[]; req_not_perfect=[]; hard=False
            for task in tasks:
                r=results.get(task)
                if not r:
                    missing.append(task)
                    if task in ROLE_REQUIREMENTS.get(role,[]): req_unavailable.append(task)
                    continue
                ev=r.get("evaluation") or {}
                if ev.get("hard_model_failure"): hard=True
                if ev.get("evaluation_status")=="NOT_APPLICABLE":
                    if task in ROLE_REQUIREMENTS.get(role,[]): req_unavailable.append(task)
                    continue
                sc=_score(r)
                if sc is None:
                    missing.append(task)
                    if task in ROLE_REQUIREMENTS.get(role,[]): req_unavailable.append(task)
                else:
                    vals.append(sc)
                    if task in ROLE_REQUIREMENTS.get(role,[]) and sc<100: req_not_perfect.append(task)
            quality=None if req_unavailable else (round(sum(vals)/len(vals),1) if vals else None)
            role_scores[role]={
                "quality_score":quality,"measured_tasks":len(vals),"missing_or_nonquality":missing,
                "required_unavailable":req_unavailable,"required_not_perfect":req_not_perfect,"hard_failure":hard,
            }
        latency=None
        smoke=results.get("latency_smoke")
        if smoke:
            try: latency=float(smoke.get("elapsed_s") or smoke["execution"].get("total_wall_s") or smoke["execution"]["final"]["timings"]["wall_s"])
            except Exception: latency=None
        size=int(c.get("size_bytes") or 0)
        cheap={
            "size_ok":bool(size and size<=CHEAP_SCOUT_MAX_BYTES),
            "latency_ok":bool(latency is not None and latency<=CHEAP_SCOUT_MAX_WARM_LATENCY_S),
            "fact_ok":_score(results.get("fact_discipline"))==100,
            "tool_smoke_ok":_score(results.get("tool_smoke"))==100,
            "tool_dependency_ok":_score(results.get("tool_dependency"))==100,
        }
        cheap["pass"]=all(cheap.values())
        context=results.get("context_progressive") or {}
        cards[mid]={
            "model":c.get("model"),"size_bytes":size,"capabilities":c.get("capabilities",[]),
            "warm_latency_smoke_s":latency,"role_scores":role_scores,"unresolved_infra":unresolved,
            "resource_ceilings":resource,"performance_ceilings":performance,"cheap_scout_gate":cheap,
            "context_certified_through":(context.get("evaluation") or {}).get("certified_through_tier"),
            "context_coverage_score":(context.get("evaluation") or {}).get("coverage_score"),
            "base_results":{name:{"score":_score(r),"status":_status(r),"hard_failure":bool((r.get("evaluation") or {}).get("hard_model_failure")),"elapsed_s":r.get("elapsed_s"),"selected_reasoning_path":(r.get("adaptive_reasoning") or {}).get("selected_path")} for name,r in results.items()},
        }
    atomic_write_json(run_dir/"ROLE_SCORECARDS.json",cards)
    return cards


def _repeat_stability(repeatability: dict[str,Any]|None, mid: str, role: str) -> dict[str,Any]|None:
    if not repeatability: return None
    return repeatability.get(f"{mid}:{ROLE_REPEAT_TASK[role]}")


def select_finalists(cards: dict[str,Any], max_per_role: int=2, repeatability: dict[str,Any]|None=None) -> dict[str,list[str]]:
    finalists={}
    for role in ROLE_TASKS:
        ranked=[]
        for mid,card in cards.items():
            if card.get("blocker") or card.get("unresolved_infra"): continue
            rd=(card.get("role_scores") or {}).get(role) or {}; score=rd.get("quality_score")
            if score is None or rd.get("hard_failure") or rd.get("required_unavailable"): continue
            if role=="CHEAP_SCOUT" and not (card.get("cheap_scout_gate") or {}).get("pass"): continue
            stable=_repeat_stability(repeatability,mid,role)
            stable_sort=0.0 if stable and stable.get("operationally_stable") else (1.0 if repeatability else 0.5)
            latency=float(card.get("warm_latency_smoke_s") or 10**9)
            size=float(card.get("size_bytes") or 10**18) if role=="CHEAP_SCOUT" else 0.0
            ranked.append((stable_sort,-float(score),latency,size,mid))
        ranked.sort(); finalists[role]=[x[4] for x in ranked[:max_per_role]]
    return finalists


def _context_ok(card: dict[str,Any], role: str, policy: dict[str,Any]) -> bool:
    required=(policy.get("context_role_minimum") or {}).get(role)
    if not required: return True
    have=card.get("context_certified_through")
    return CONTEXT_ORDER.get(have,0) >= CONTEXT_ORDER.get(required,0)


def build_final_certification(
    run_dir: Path, model_plan: list[dict[str,Any]], cards: dict[str,Any], finalists: dict[str,list[str]],
    repeatability: dict[str,Any], coexistence: dict[str,Any], cleanup: dict[str,Any],
    mechanism_compatibility: dict[str,Any]|None=None, policy: dict[str,Any]|None=None,
) -> dict[str,Any]:
    policy=policy or {}
    quality_min=float(policy.get("role_quality_minimum",85))
    role_primary={}; role_secondary={}; role_checks={}
    for role,ids in finalists.items():
        qualified=[]; rows=[]
        for mid in ids:  # IMPORTANT: evaluate all candidates, even after primary is found.
            card=cards.get(mid,{}) ; rd=(card.get("role_scores") or {}).get(role) or {}
            stable=_repeat_stability(repeatability,mid,role)
            coexist_ok=True
            if role in {"IMPLEMENTER","GENERAL_FALLBACK"}:
                coexist_ok=bool(((coexistence.get("models") or {}).get(mid) or {}).get("pass"))
            checks={
                "quality_at_least_threshold":rd.get("quality_score") is not None and float(rd.get("quality_score"))>=quality_min,
                "required_tasks_perfect":not rd.get("required_unavailable") and not rd.get("required_not_perfect"),
                "no_role_hard_failure":not bool(rd.get("hard_failure")),
                "repeatability_stable":bool(stable and stable.get("operationally_stable")),
                "coexistence_ok_if_required":coexist_ok,
                "cheap_gate_ok_if_required":True if role!="CHEAP_SCOUT" else bool((card.get("cheap_scout_gate") or {}).get("pass")),
                "context_coverage_ok_if_required":_context_ok(card,role,policy),
                "no_unresolved_infra":not bool(card.get("unresolved_infra")),
            }
            ok=all(checks.values()); rows.append({"model_id":mid,"checks":checks,"qualified":ok})
            if ok: qualified.append(mid)
        role_primary[role]=qualified[0] if qualified else None
        role_secondary[role]=qualified[1:] if len(qualified)>1 else []
        role_checks[role]=rows

    selected_roles={}
    secondary_roles={}
    for role,mid in role_primary.items():
        if mid: selected_roles.setdefault(mid,[]).append(role)
    for role,ids in role_secondary.items():
        for mid in ids: secondary_roles.setdefault(mid,[]).append(role)

    terminal={}
    for c in model_plan:
        mid=str(c["id"]); card=cards.get(mid,{})
        if c.get("blocker"):
            cls="DEFERRED_ENVIRONMENTAL_BLOCKER"
        elif card.get("unresolved_infra"):
            cls="UNRESOLVED_INFRA"
        elif mid in selected_roles:
            cls="CERTIFIED_CHEAP_WORKER" if set(selected_roles[mid])=={"CHEAP_SCOUT"} else "CERTIFIED_PRIMARY"
        elif mid in secondary_roles:
            cls="CERTIFIED_SECONDARY"
        else:
            any_hard=any(bool((rd or {}).get("hard_failure")) for rd in (card.get("role_scores") or {}).values())
            if any_hard: cls="FAILED_RELIABILITY"
            elif card.get("resource_ceilings"):
                base=card.get("base_results") or {}
                strong=sum(1 for name in ["structured_output","tool_smoke","adversarial_review","log_analysis"] if (base.get(name) or {}).get("score")==100)
                cls="QUALIFIED_RESOURCE_LIMITED_SPECIALIST" if strong>=3 else "FAILED_RESOURCE"
            elif card.get("performance_ceilings"): cls="FAILED_PERFORMANCE"
            elif card.get("context_certified_through") and int(card.get("context_coverage_score") or 0)<100: cls="QUALIFIED_RESOURCE_LIMITED"
            else: cls="QUALIFIED_EXPERIMENTAL"
        terminal[mid]={
            "model":c.get("model") or c.get("selector"),"classification":cls,
            "certified_primary_roles":selected_roles.get(mid,[]),"certified_secondary_roles":secondary_roles.get(mid,[]),
            "unresolved_infra":card.get("unresolved_infra",[]),"resource_ceilings":card.get("resource_ceilings",[]),"performance_ceilings":card.get("performance_ceilings",[]),
        }

    unresolved=sorted(f"{mid}:{x}" for mid,row in terminal.items() for x in row.get("unresolved_infra",[]))
    if coexistence.get("status")=="INFRA_FAILURE": unresolved.append("GLOBAL:COEXISTENCE")
    all_terminal=all(row.get("classification")!="UNRESOLVED_INFRA" for row in terminal.values())
    required_roles=list(policy.get("required_roles") or ROLE_TASKS.keys())
    all_roles=all(role_primary.get(role) for role in required_roles)
    mech_ok=bool(mechanism_compatibility and mechanism_compatibility.get("pass"))
    baseline_ok=bool((read_json(run_dir/"BASELINE_IMPORT_RECEIPT.json",{}) or {}).get("pass"))
    provenance_ok=all((run_dir/p).exists() for p in ["PROVENANCE/PACKAGE_IDENTITY.json","PROVENANCE/SOURCE_MANIFEST.json"])
    goal_checks={
        "validated_R1_2_baseline_imported":baseline_ok,
        "no_unresolved_qualifier_transport_failures":not unresolved,
        "all_candidates_terminally_classified":all_terminal,
        "all_required_roles_have_certified_primary":all_roles,
        "donor_mechanism_model_compatibility_passed":mech_ok,
        "final_model_cleanup_verified":bool(cleanup.get("pass")),
        "provenance_sealed":provenance_ok,
    }
    passed=all(goal_checks.values())
    out={
        "generated_utc":now_iso(),"round":"R1.4","HARNESS_GOAL_ACHIEVED":passed,"ROUND1_PRODUCTION_GRADE_PASSED":passed,
        "goal_checks":goal_checks,"unresolved_infra":sorted(set(unresolved)),"role_primary":role_primary,"role_secondary":role_secondary,
        "role_candidate_checks":role_checks,"candidate_classifications":terminal,
    }
    atomic_write_json(run_dir/"FINAL_CERTIFICATION.json",out)
    return out


def make_final_report(run_dir: Path, model_plan: list[dict[str,Any]], cards: dict[str,Any], finalists: dict[str,list[str]], state: dict[str,Any], coexistence: dict[str,Any]|None=None, repeatability: dict[str,Any]|None=None, cleanup: dict[str,Any]|None=None, certification: dict[str,Any]|None=None, mechanism_compatibility: dict[str,Any]|None=None) -> Path:
    cert=certification or {}; lines=[
        "# Echo Factory Equipment Qualification R1.4 — Final Role Certification Closure","",f"Generated: {now_iso()}","",
        "> R1.4 reuses only hash-verified R1.3 evidence that survived audit, then executes only the final invalidated role closures.","",
        "## Round-1 verdict",f"- HARNESS_GOAL_ACHIEVED={'YES' if cert.get('HARNESS_GOAL_ACHIEVED') else 'NO'}",f"- ROUND1_PRODUCTION_GRADE_PASSED={'YES' if cert.get('ROUND1_PRODUCTION_GRADE_PASSED') else 'NO'}",
    ]
    for k,v in (cert.get("goal_checks") or {}).items(): lines.append(f"- {k}: {'PASS' if v else 'FAIL'}")
    lines += ["","## Certified primaries"]
    for role in ROLE_TASKS: lines.append(f"- {role}: {(cert.get('role_primary') or {}).get(role) or 'NONE'}")
    lines += ["","## Certified secondaries"]
    for role in ROLE_TASKS: lines.append(f"- {role}: {', '.join((cert.get('role_secondary') or {}).get(role,[])) or 'none'}")
    lines += ["","## Candidate terminal classifications"]
    for mid,row in (cert.get("candidate_classifications") or {}).items(): lines.append(f"- {mid}: {row.get('classification')} | primary={row.get('certified_primary_roles')} secondary={row.get('certified_secondary_roles')}")
    lines += ["","## Mechanism compatibility",f"- pass: {bool((mechanism_compatibility or {}).get('pass'))}"]
    for k,v in ((mechanism_compatibility or {}).get("checks") or {}).items(): lines.append(f"- {k}: {'PASS' if v else 'FAIL'}")
    lines += ["","## Cleanup",f"- final Ollama residency empty: {bool((cleanup or {}).get('pass'))}","","## Evidence rule","Raw requests/streams/tool receipts/resource telemetry outrank scorecards and this report."]
    path=run_dir/"FINAL_REPORT.md"; atomic_write_text(path,"\n".join(lines)+"\n"); return path
