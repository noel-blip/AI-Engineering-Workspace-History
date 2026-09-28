from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .util import atomic_write_json, atomic_write_text, human_bytes, human_seconds, now_iso, read_json

ROLE_REQUIREMENTS = {
    "INVESTIGATOR": ["investigation"],
    "IMPLEMENTER": ["bounded_repair"],
    "REVIEWER": ["adversarial_review"],
    "CHEAP_SCOUT": ["tool_smoke", "latency_smoke"],
    "VISUAL_RUNTIME": ["vision"],
    "GENERAL_FALLBACK": ["investigation", "bounded_repair", "adversarial_review"],
}

ROLE_TASKS = {
    "INVESTIGATOR": ["fact_discipline", "tool_smoke", "investigation", "log_analysis", "context_progressive"],
    "IMPLEMENTER": ["structured_output", "tool_smoke", "bounded_repair", "prompt_injection"],
    "REVIEWER": ["fact_discipline", "adversarial_review", "log_analysis", "prompt_injection"],
    "CHEAP_SCOUT": ["latency_smoke", "structured_output", "tool_smoke", "fact_discipline"],
    "VISUAL_RUNTIME": ["vision", "fact_discipline"],
    "GENERAL_FALLBACK": [
        "fact_discipline", "structured_output", "tool_smoke", "investigation",
        "bounded_repair", "adversarial_review", "log_analysis", "prompt_injection", "context_progressive"
    ],
}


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


def build_role_scorecards(run_dir: Path, model_plan: list[dict[str, Any]]) -> dict[str, Any]:
    cards: dict[str, Any] = {}
    for c in model_plan:
        model_id = c["id"]
        if not c.get("model"):
            cards[model_id] = {"blocker": c.get("blocker")}
            continue
        results = _task_results(run_dir / "MODELS" / model_id)
        role_scores: dict[str, Any] = {}
        hard = any(bool((r.get("evaluation") or {}).get("hard_model_failure")) for r in results.values())
        for role, tasks in ROLE_TASKS.items():
            vals: list[float] = []
            missing: list[str] = []
            required_unavailable: list[str] = []
            for task in tasks:
                r = results.get(task)
                if not r:
                    missing.append(task)
                    if task in ROLE_REQUIREMENTS.get(role, []):
                        required_unavailable.append(task)
                    continue
                ev = r.get("evaluation") or {}
                if ev.get("evaluation_status") == "NOT_APPLICABLE":
                    if task in ROLE_REQUIREMENTS.get(role, []):
                        required_unavailable.append(task)
                    continue
                score = ev.get("quality_score")
                if score is None:
                    missing.append(task)
                    if task in ROLE_REQUIREMENTS.get(role, []):
                        required_unavailable.append(task)
                else:
                    vals.append(float(score))
            role_scores[role] = {
                "quality_score": None if required_unavailable else (round(sum(vals) / len(vals), 1) if vals else None),
                "measured_tasks": len(vals),
                "missing_or_infra": missing,
                "required_unavailable": required_unavailable,
                "hard_failure": hard,
            }
        latency = None
        smoke = results.get("latency_smoke")
        if smoke:
            try:
                latency = float(smoke.get("elapsed_s") or smoke["execution"].get("total_wall_s") or smoke["execution"]["final"]["timings"]["wall_s"])
            except Exception:
                pass
        cards[model_id] = {
            "model": c.get("model"),
            "size_bytes": c.get("size_bytes"),
            "capabilities": c.get("capabilities", []),
            "warm_latency_smoke_s": latency,
            "role_scores": role_scores,
            "hard_failure": hard,
        }
    atomic_write_json(run_dir / "ROLE_SCORECARDS.json", cards)
    return cards


def select_finalists(cards: dict[str, Any], max_per_role: int = 2) -> dict[str, list[str]]:
    finalists: dict[str, list[str]] = {}
    for role in ROLE_TASKS:
        ranked: list[tuple[float, float, str]] = []
        for model_id, card in cards.items():
            if card.get("blocker") or card.get("hard_failure"):
                continue
            role_data = (card.get("role_scores") or {}).get(role) or {}
            score = role_data.get("quality_score")
            if score is None:
                continue
            latency = card.get("warm_latency_smoke_s")
            latency_sort = float(latency) if latency is not None else 10**9
            size_sort = float(card.get("size_bytes") or 10**18) if role == "CHEAP_SCOUT" else 0.0
            ranked.append((-float(score), latency_sort, size_sort, model_id))
        ranked.sort()
        finalists[role] = [x[3] for x in ranked[:max_per_role]]
    return finalists


def make_final_report(
    run_dir: Path,
    model_plan: list[dict[str, Any]],
    cards: dict[str, Any],
    finalists: dict[str, list[str]],
    state: dict[str, Any],
    coexistence: dict[str, Any] | None = None,
) -> Path:
    lines: list[str] = [
        "# Echo Factory Equipment Qualification R1.1 — Production Qualifier Rebuild",
        "",
        f"Generated: {now_iso()}",
        "",
        "> This report separates model quality from infrastructure failures. A timeout or transport failure is never converted into a model-quality zero.",
        "",
    ]
    lines.append("## Harness status")
    unresolved_infra = []
    hard_failures = []
    for c in model_plan:
        mid = c["id"]
        card = cards.get(mid, {})
        if c.get("blocker"):
            lines.append(f"- {mid}: BLOCKED — {c.get('blocker')}")
            continue
        if card.get("hard_failure"):
            hard_failures.append(mid)
        model_dir = run_dir / "MODELS" / mid
        for p in model_dir.rglob("RESULT.json"):
            d = read_json(p, {})
            ev = d.get("evaluation") or {}
            if ev.get("evaluation_status") == "INFRA_FAILURE":
                unresolved_infra.append(f"{mid}:{d.get('task_name')}")
    harness_goal = not unresolved_infra
    lines.append(f"- HARNESS_GOAL_ACHIEVED={'YES' if harness_goal else 'NO'}")
    if unresolved_infra:
        lines.append(f"- Unresolved infrastructure failures: {', '.join(unresolved_infra)}")
    if hard_failures:
        lines.append(f"- Model hard-failure evidence exists for: {', '.join(hard_failures)}")
    lines.append("")

    lines.append("## Per-model evidence")
    for c in model_plan:
        mid = c["id"]
        lines.append(f"### {c.get('model') or c.get('selector')}")
        if c.get("blocker"):
            lines.append(f"- Blocker: {c['blocker']}")
            lines.append("")
            continue
        card = cards.get(mid, {})
        lines.append(f"- Size: {human_bytes(c.get('size_bytes'))}")
        lines.append(f"- Capabilities: {', '.join(c.get('capabilities', [])) or 'unknown'}")
        lines.append(f"- Warm tiny-task wall time: {human_seconds(card.get('warm_latency_smoke_s'))}")
        for role, data in (card.get("role_scores") or {}).items():
            lines.append(
                f"- {role}: quality={data.get('quality_score')} measured={data.get('measured_tasks')} "
                f"missing/infra={len(data.get('missing_or_infra') or [])}"
            )
        lines.append("")

    lines.append("## Role finalists for evidence review")
    for role, ids in finalists.items():
        pretty = [cards.get(i, {}).get("model") or i for i in ids]
        lines.append(f"- {role}: {', '.join(pretty) if pretty else 'none'}")
    lines.append("")

    if coexistence:
        lines.append("## Production coexistence surrogate")
        lines.append("```json")
        lines.append(json.dumps(coexistence, indent=2, ensure_ascii=False))
        lines.append("```")
        lines.append("")

    lines.extend([
        "## Certification rule",
        "The harness does not automatically declare a permanent Factory brain. Final Round-1 certification requires review of raw streams, recovery events, tool traces, source diffs, tests, resource telemetry, repeatability, and coexistence evidence.",
        "",
        "## Protection",
        "Echo Music and frozen WorkspaceV7 are not modified by this qualifier. All repair work occurs in disposable run sandboxes.",
    ])
    out = run_dir / "FINAL_REPORT.md"
    atomic_write_text(out, "\n".join(lines) + "\n")
    return out
