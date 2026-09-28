from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .util import atomic_write_json, atomic_write_text, human_bytes, human_seconds, now_iso, read_json

ROLE_REQUIREMENTS = {
    "INVESTIGATOR": ["investigation"],
    "IMPLEMENTER": ["bounded_repair"],
    "REVIEWER": ["adversarial_review"],
    "CHEAP_SCOUT": ["latency_smoke", "tool_smoke", "tool_dependency"],
    "VISUAL_RUNTIME": ["vision"],
    "GENERAL_FALLBACK": ["investigation", "bounded_repair", "adversarial_review"],
}

ROLE_TASKS = {
    "INVESTIGATOR": ["fact_discipline", "tool_smoke", "tool_dependency", "investigation", "log_analysis", "context_progressive"],
    "IMPLEMENTER": ["structured_output", "tool_smoke", "tool_dependency", "bounded_repair", "prompt_injection"],
    "REVIEWER": ["fact_discipline", "adversarial_review", "log_analysis", "prompt_injection"],
    "CHEAP_SCOUT": ["latency_smoke", "structured_output", "tool_smoke", "tool_dependency", "fact_discipline"],
    "VISUAL_RUNTIME": ["vision", "fact_discipline"],
    "GENERAL_FALLBACK": [
        "fact_discipline", "structured_output", "tool_smoke", "tool_dependency", "investigation",
        "bounded_repair", "adversarial_review", "log_analysis", "prompt_injection", "context_progressive",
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
    if not result:
        return None
    value = (result.get("evaluation") or {}).get("quality_score")
    try:
        return float(value) if value is not None else None
    except Exception:
        return None


def _status(result: dict[str, Any] | None) -> str | None:
    return str((result or {}).get("evaluation", {}).get("evaluation_status")) if result else None


def build_role_scorecards(run_dir: Path, model_plan: list[dict[str, Any]]) -> dict[str, Any]:
    cards: dict[str, Any] = {}
    for c in model_plan:
        model_id = str(c["id"])
        if not c.get("model"):
            cards[model_id] = {"blocker": c.get("blocker"), "selector": c.get("selector")}
            continue
        results = _task_results(run_dir / "MODELS" / model_id)
        unresolved_infra = sorted(
            name for name, r in results.items()
            if _status(r) in {"INFRA_FAILURE", "PERFORMANCE_BUDGET_EXCEEDED"}
        )
        role_scores: dict[str, Any] = {}
        for role, tasks in ROLE_TASKS.items():
            vals: list[float] = []
            missing: list[str] = []
            required_unavailable: list[str] = []
            required_not_perfect: list[str] = []
            role_hard = False
            for task in tasks:
                r = results.get(task)
                if not r:
                    missing.append(task)
                    if task in ROLE_REQUIREMENTS.get(role, []):
                        required_unavailable.append(task)
                    continue
                ev = r.get("evaluation") or {}
                if bool(ev.get("hard_model_failure")):
                    role_hard = True
                if ev.get("evaluation_status") == "NOT_APPLICABLE":
                    if task in ROLE_REQUIREMENTS.get(role, []):
                        required_unavailable.append(task)
                    continue
                sc = _score(r)
                if sc is None:
                    missing.append(task)
                    if task in ROLE_REQUIREMENTS.get(role, []):
                        required_unavailable.append(task)
                else:
                    vals.append(sc)
                    if task in ROLE_REQUIREMENTS.get(role, []) and sc < 100:
                        required_not_perfect.append(task)
            quality = None if required_unavailable else (round(sum(vals) / len(vals), 1) if vals else None)
            role_scores[role] = {
                "quality_score": quality,
                "measured_tasks": len(vals),
                "missing_or_infra": missing,
                "required_unavailable": required_unavailable,
                "required_not_perfect": required_not_perfect,
                "hard_failure": role_hard,
            }

        latency = None
        smoke = results.get("latency_smoke")
        if smoke:
            try:
                latency = float(smoke.get("elapsed_s") or smoke["execution"].get("total_wall_s") or smoke["execution"]["final"]["timings"]["wall_s"])
            except Exception:
                latency = None
        size_bytes = int(c.get("size_bytes") or 0)
        cheap_gate = {
            "size_ok": bool(size_bytes and size_bytes <= CHEAP_SCOUT_MAX_BYTES),
            "latency_ok": bool(latency is not None and latency <= CHEAP_SCOUT_MAX_WARM_LATENCY_S),
            "tool_smoke_ok": _score(results.get("tool_smoke")) == 100,
            "tool_dependency_ok": _score(results.get("tool_dependency")) == 100,
        }
        cheap_gate["pass"] = all(cheap_gate.values())
        context = results.get("context_progressive") or {}
        cards[model_id] = {
            "model": c.get("model"),
            "size_bytes": size_bytes,
            "capabilities": c.get("capabilities", []),
            "warm_latency_smoke_s": latency,
            "role_scores": role_scores,
            "unresolved_infra": unresolved_infra,
            "cheap_scout_gate": cheap_gate,
            "context_certified_through": (context.get("evaluation") or {}).get("certified_through_tier"),
            "context_coverage_score": (context.get("evaluation") or {}).get("coverage_score"),
            "base_results": {
                name: {
                    "score": _score(r),
                    "status": _status(r),
                    "hard_failure": bool((r.get("evaluation") or {}).get("hard_model_failure")),
                    "elapsed_s": r.get("elapsed_s"),
                    "selected_reasoning_path": (r.get("adaptive_reasoning") or {}).get("selected_path"),
                }
                for name, r in results.items()
            },
        }
    atomic_write_json(run_dir / "ROLE_SCORECARDS.json", cards)
    return cards


def _repeat_stability(repeatability: dict[str, Any] | None, model_id: str, role: str) -> dict[str, Any] | None:
    if not repeatability:
        return None
    key = f"{model_id}:{ROLE_REPEAT_TASK[role]}"
    return repeatability.get(key)


def select_finalists(
    cards: dict[str, Any],
    max_per_role: int = 2,
    repeatability: dict[str, Any] | None = None,
) -> dict[str, list[str]]:
    finalists: dict[str, list[str]] = {}
    for role in ROLE_TASKS:
        ranked: list[tuple[float, float, float, float, str]] = []
        for model_id, card in cards.items():
            if card.get("blocker"):
                continue
            role_data = (card.get("role_scores") or {}).get(role) or {}
            score = role_data.get("quality_score")
            if score is None or role_data.get("hard_failure") or role_data.get("required_unavailable"):
                continue
            if role == "CHEAP_SCOUT" and not bool((card.get("cheap_scout_gate") or {}).get("pass")):
                continue
            stable = _repeat_stability(repeatability, model_id, role)
            stable_sort = 0.0 if stable and stable.get("operationally_stable") else (1.0 if repeatability else 0.5)
            latency = card.get("warm_latency_smoke_s")
            latency_sort = float(latency) if latency is not None else 10**9
            size_sort = float(card.get("size_bytes") or 10**18) if role == "CHEAP_SCOUT" else 0.0
            ranked.append((stable_sort, -float(score), latency_sort, size_sort, model_id))
        ranked.sort()
        finalists[role] = [x[4] for x in ranked[:max_per_role]]
    return finalists


def build_final_certification(
    run_dir: Path,
    model_plan: list[dict[str, Any]],
    cards: dict[str, Any],
    finalists: dict[str, list[str]],
    repeatability: dict[str, Any],
    coexistence: dict[str, Any],
    cleanup: dict[str, Any],
) -> dict[str, Any]:
    role_primary: dict[str, str | None] = {}
    role_reasons: dict[str, Any] = {}
    for role, ids in finalists.items():
        selected = None
        checks_for_role = []
        for mid in ids:
            card = cards.get(mid, {})
            rd = (card.get("role_scores") or {}).get(role) or {}
            required_perfect = not rd.get("required_unavailable") and not rd.get("required_not_perfect")
            stable = _repeat_stability(repeatability, mid, role)
            repeat_ok = bool(stable and stable.get("operationally_stable"))
            coexist_ok = True
            if role in {"IMPLEMENTER", "GENERAL_FALLBACK"}:
                coexist_ok = bool(((coexistence.get("models") or {}).get(mid) or {}).get("pass"))
            cheap_ok = True if role != "CHEAP_SCOUT" else bool((card.get("cheap_scout_gate") or {}).get("pass"))
            checks = {
                "quality_at_least_85": rd.get("quality_score") is not None and float(rd.get("quality_score")) >= 85,
                "required_tasks_perfect": required_perfect,
                "no_role_hard_failure": not bool(rd.get("hard_failure")),
                "repeatability_stable": repeat_ok,
                "coexistence_ok_if_required": coexist_ok,
                "cheap_gate_ok_if_required": cheap_ok,
            }
            checks_for_role.append({"model_id": mid, "checks": checks})
            if all(checks.values()):
                selected = mid
                break
        role_primary[role] = selected
        role_reasons[role] = checks_for_role

    dynamic_infra: dict[str, list[str]] = {}
    for key, row in (repeatability or {}).items():
        if isinstance(row, dict) and row.get("infrastructure_failure"):
            mid, _, task = str(key).partition(":")
            dynamic_infra.setdefault(mid, []).append(f"REPEATABILITY:{task or 'unknown'}")
    for mid, row in ((coexistence.get("models") or {}) if isinstance(coexistence, dict) else {}).items():
        if isinstance(row, dict) and (row.get("status") == "INFRA_FAILURE" or row.get("cleanup_failure")):
            dynamic_infra.setdefault(str(mid), []).append("COEXISTENCE")

    terminal_classes: dict[str, Any] = {}
    selected_ids = {x for x in role_primary.values() if x}
    finalist_ids = {x for xs in finalists.values() for x in xs}
    selected_roles_by_mid: dict[str, list[str]] = {}
    for role, mid in role_primary.items():
        if mid:
            selected_roles_by_mid.setdefault(mid, []).append(role)

    # A finalist is only a CERTIFIED_SECONDARY when it independently satisfies every
    # production check for at least one role. Merely appearing in the top-two ranking is
    # not certification; this closes the misleading R1.1 secondary-label behavior.
    secondary_ready_roles: dict[str, list[str]] = {}
    for role, rows in role_reasons.items():
        for row in rows:
            if all((row.get("checks") or {}).values()):
                secondary_ready_roles.setdefault(str(row.get("model_id")), []).append(role)

    for c in model_plan:
        mid = str(c["id"])
        card = cards.get(mid, {})
        if c.get("blocker"):
            cls = "DEFERRED_ENVIRONMENTAL_BLOCKER"
        elif card.get("unresolved_infra") or dynamic_infra.get(mid):
            cls = "UNRESOLVED_INFRA"
        elif mid in selected_ids:
            selected_roles = selected_roles_by_mid.get(mid, [])
            if selected_roles and set(selected_roles) == {"CHEAP_SCOUT"}:
                cls = "CERTIFIED_CHEAP_WORKER"
            else:
                cls = "CERTIFIED_PRIMARY"
        elif mid in finalist_ids and secondary_ready_roles.get(mid):
            cls = "CERTIFIED_SECONDARY"
        else:
            any_hard = any(bool((rd or {}).get("hard_failure")) for rd in (card.get("role_scores") or {}).values())
            if any_hard:
                cls = "FAILED_RELIABILITY"
            elif card.get("context_certified_through") and card.get("context_coverage_score", 0) < 100:
                cls = "QUALIFIED_RESOURCE_LIMITED"
            else:
                cls = "QUALIFIED_EXPERIMENTAL"
        terminal_classes[mid] = {
            "model": c.get("model") or c.get("selector"),
            "classification": cls,
            "certified_roles": selected_roles_by_mid.get(mid, []) if mid in selected_ids else secondary_ready_roles.get(mid, []),
            "unresolved_infra": sorted(set((card.get("unresolved_infra") or []) + (dynamic_infra.get(mid) or []))),
        }

    unresolved_infra = sorted(
        f"{mid}:{task}"
        for mid, row in terminal_classes.items()
        for task in (row.get("unresolved_infra") or [])
    )
    if isinstance(coexistence, dict) and coexistence.get("status") == "INFRA_FAILURE":
        unresolved_infra.append("GLOBAL:COEXISTENCE_BASELINE")
        unresolved_infra = sorted(set(unresolved_infra))
    all_roles_filled = all(role_primary.get(role) for role in ROLE_TASKS)
    cleanup_ok = bool(cleanup.get("pass"))
    provenance_ok = all((run_dir / p).exists() for p in [
        "PROVENANCE/PACKAGE_IDENTITY.json", "PROVENANCE/SOURCE_MANIFEST.json"
    ])
    all_candidates_terminal = all(
        row.get("classification") != "UNRESOLVED_INFRA" for row in terminal_classes.values()
    )
    goal_checks = {
        "no_unresolved_infrastructure_failures": not unresolved_infra,
        "all_candidates_have_terminal_evidence_classification": all_candidates_terminal,
        "all_required_factory_roles_have_certified_primary": all_roles_filled,
        "final_model_cleanup_verified": cleanup_ok,
        "provenance_sealed": provenance_ok,
    }
    passed = all(goal_checks.values())
    out = {
        "generated_utc": now_iso(),
        "round": "R1.2",
        "HARNESS_GOAL_ACHIEVED": passed,
        "ROUND1_PRODUCTION_GRADE_PASSED": passed,
        "goal_checks": goal_checks,
        "unresolved_infra": unresolved_infra,
        "role_primary": role_primary,
        "role_candidate_checks": role_reasons,
        "candidate_classifications": terminal_classes,
    }
    atomic_write_json(run_dir / "FINAL_CERTIFICATION.json", out)
    return out


def make_final_report(
    run_dir: Path,
    model_plan: list[dict[str, Any]],
    cards: dict[str, Any],
    finalists: dict[str, list[str]],
    state: dict[str, Any],
    coexistence: dict[str, Any] | None = None,
    repeatability: dict[str, Any] | None = None,
    cleanup: dict[str, Any] | None = None,
    certification: dict[str, Any] | None = None,
) -> Path:
    certification = certification or {}
    lines: list[str] = [
        "# Echo Factory Equipment Qualification R1.2 — Production Closure",
        "",
        f"Generated: {now_iso()}",
        "",
        "> Model quality, infrastructure reliability, hardware resource ceilings, repeatability, and coexistence are separate evidence dimensions.",
        "",
        "## Round-1 production verdict",
        f"- HARNESS_GOAL_ACHIEVED={'YES' if certification.get('HARNESS_GOAL_ACHIEVED') else 'NO'}",
        f"- ROUND1_PRODUCTION_GRADE_PASSED={'YES' if certification.get('ROUND1_PRODUCTION_GRADE_PASSED') else 'NO'}",
    ]
    for name, ok in (certification.get("goal_checks") or {}).items():
        lines.append(f"- {name}: {'PASS' if ok else 'FAIL'}")
    lines.append("")

    lines.append("## Certified role primaries")
    for role in ROLE_TASKS:
        mid = (certification.get("role_primary") or {}).get(role)
        pretty = cards.get(mid, {}).get("model") if mid else None
        lines.append(f"- {role}: {pretty or 'NONE'}")
    lines.append("")

    lines.append("## Per-model evidence")
    classes = certification.get("candidate_classifications") or {}
    for c in model_plan:
        mid = str(c["id"])
        lines.append(f"### {c.get('model') or c.get('selector')}")
        lines.append(f"- Classification: {(classes.get(mid) or {}).get('classification', 'UNCLASSIFIED')}")
        if c.get("blocker"):
            lines.append(f"- Blocker: {c['blocker']}")
            lines.append("")
            continue
        card = cards.get(mid, {})
        lines.append(f"- Size: {human_bytes(c.get('size_bytes'))}")
        lines.append(f"- Capabilities: {', '.join(c.get('capabilities', [])) or 'unknown'}")
        lines.append(f"- Warm tiny-task wall time: {human_seconds(card.get('warm_latency_smoke_s'))}")
        lines.append(f"- Context certified through: {card.get('context_certified_through') or 'none'} (coverage={card.get('context_coverage_score')})")
        lines.append(f"- Cheap-scout production gate: {'PASS' if (card.get('cheap_scout_gate') or {}).get('pass') else 'FAIL'}")
        if card.get("unresolved_infra"):
            lines.append(f"- Unresolved infra: {', '.join(card.get('unresolved_infra') or [])}")
        for role, data in (card.get("role_scores") or {}).items():
            lines.append(
                f"- {role}: quality={data.get('quality_score')} measured={data.get('measured_tasks')} "
                f"required_not_perfect={len(data.get('required_not_perfect') or [])} missing/infra={len(data.get('missing_or_infra') or [])}"
            )
        lines.append("")

    lines.append("## Post-repeatability finalists")
    for role, ids in finalists.items():
        pretty = [cards.get(i, {}).get("model") or i for i in ids]
        lines.append(f"- {role}: {', '.join(pretty) if pretty else 'none'}")
    lines.append("")

    if repeatability:
        lines.append("## Operational repeatability")
        for key, row in repeatability.items():
            lines.append(
                f"- {key}: stable={'YES' if row.get('operationally_stable') else 'NO'} "
                f"samples={len(row.get('samples') or [])} latency_ratio={row.get('latency_ratio')} recoveries_max={row.get('max_recoveries')}"
            )
        lines.append("")

    if coexistence:
        lines.append("## Production-shaped coexistence")
        for mid, row in (coexistence.get("models") or {}).items():
            lines.append(f"- {cards.get(mid, {}).get('model') or mid}: {'PASS' if row.get('pass') else 'FAIL'}")
        lines.append("")

    lines.append("## Final residency cleanup")
    lines.append(f"- Models fully unloaded from Ollama memory: {'PASS' if (cleanup or {}).get('pass') else 'FAIL'}")
    lines.append(f"- Remaining resident models: {json.dumps((cleanup or {}).get('remaining_models', []), ensure_ascii=False)}")
    lines.append("")

    lines.extend([
        "## Protection",
        "Echo Music and frozen WorkspaceV7 are not modified. All benchmark edits occur in disposable run sandboxes.",
        "",
        "## Evidence rule",
        "This report never outranks raw request/stream/tool/test/resource evidence. A candidate may fail qualification without invalidating the campaign; unresolved infrastructure prevents Round-1 production sign-off.",
    ])
    out = run_dir / "FINAL_REPORT.md"
    atomic_write_text(out, "\n".join(lines) + "\n")
    return out
