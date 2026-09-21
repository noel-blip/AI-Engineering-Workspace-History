"""Truthful owner-facing progress events for long Workspace operations.

The default technical view exposes concise controller telemetry. The opt-in construction
view translates the same validated events into plain-language, watchable worksite actions.
Neither view exposes hidden model reasoning or unvalidated model prose.
"""

from __future__ import annotations

import json
import os
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Mapping, Optional

_LOCK = threading.Lock()
_PROCESS_STARTED = time.monotonic()
_TRUTHY = {"1", "true", "yes", "on"}
_LAST_CONSTRUCTION_STAGE = ""


def is_enabled() -> bool:
    return str(os.environ.get("WORKSPACE_LIVE_VIEW", "")).strip().casefold() in _TRUTHY


def _construction_enabled() -> bool:
    return str(os.environ.get("WORKSPACE_LIVE_STYLE", "")).strip().casefold() in {
        "construction", "worksite", "plain"
    }


def _elapsed_text() -> str:
    seconds = max(0, int(time.monotonic() - _PROCESS_STARTED))
    hours, remainder = divmod(seconds, 3600)
    minutes, seconds = divmod(remainder, 60)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}"


def _append_jsonl(record: Mapping[str, Any]) -> None:
    raw_path = str(os.environ.get("WORKSPACE_LIVE_LOG", "")).strip()
    if not raw_path:
        return
    path = Path(raw_path)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8", newline="\n") as stream:
            stream.write(json.dumps(dict(record), ensure_ascii=False, sort_keys=True, default=str))
            stream.write("\n")
    except OSError:
        # Progress logging must never change the engineering verdict.
        return


def _basename(value: str) -> str:
    normalized = str(value).replace("\\", "/").rstrip("/")
    return normalized.rsplit("/", 1)[-1] if normalized else "the selected file"


def _construction_stage_title(stage: str) -> Optional[str]:
    return {
        "UNDERSTAND": "1. INSPECTING THE EXISTING APP",
        "DECIDE": "2. DRAWING THE SMALLEST REPAIR PLAN",
        "IMPLEMENT": "3. ASSEMBLING A SAFE WORKING COPY",
        "REVIEW": "4. SECOND INSPECTOR CHECK",
        "CONTRACT": "5. SEALING THE JOB PLAN",
        "OWNER GATE": "6. WAITING AT THE OWNER SAFETY GATE",
        "EXECUTE": "6. APPLYING THE APPROVED JOB TO A SAFE COPY",
        "BUILD_AND_VERIFY": "7. BUILDING AND CHECKING THE APK",
        "EVALUATE": "8. CHECKING THE FINISHED WORK",
        "LEARN": "9. PACKING EVIDENCE AND CLOSING THE JOB",
    }.get(stage)


def _construction_message(stage: str, action: str, detail: str, data: Mapping[str, Any]) -> list[str]:
    action_key = action.casefold()
    lines: list[str] = []

    if action_key == "phase active":
        return lines

    if action_key == "bounded evidence loaded":
        checkpoints = int(data.get("checkpointed_chunks", 0) or 0)
        facts = int(data.get("all_fact_count", data.get("fact_count", 0)) or 0)
        lines.append(
            f"Reusing the completed inspection: {checkpoints} saved checkpoints and {facts} verified facts."
        )
        lines.append("The app does not need to be inspected again, and no app file has been touched.")
        return lines

    if action_key == "engineering decision requested":
        lines.append("The planner is choosing the smallest exact repair from the verified evidence.")
        lines.append("It is not allowed to widen the job or invent another feature.")
        return lines

    if action_key == "revalidating saved decision":
        lines.append("A previously saved repair map is being checked before any reuse.")
        return lines

    if action_key == "target plan validated":
        paths = [str(item) for item in data.get("target_paths", [])]
        names = ", ".join(_basename(item) for item in paths)
        lines.append(f"Repair map accepted: {len(paths)} exact pieces are in the job.")
        if names:
            lines.append(f"Pieces: {names}")
        lines.append("Everything outside those pieces remains locked.")
        return lines

    if action_key == "controller sealing adopt":
        path = detail.split(";", 1)[0].strip()
        lines.append(f"Keeping {_basename(path)} exactly as already verified. No rewrite is allowed.")
        return lines

    if action_key == "bounded edit requested":
        path = detail.split(";", 1)[0].strip()
        lines.append(f"Preparing one tiny edit inside {_basename(path)}.")
        lines.append("Whole-file replacement is locked out.")
        return lines

    if action_key in {"target checkpoint sealed", "checkpoint reused"}:
        path = detail.split(";", 1)[0].strip()
        lines.append(f"{_basename(path)} is secured in the safe working copy.")
        return lines

    if action_key == "candidate materialized":
        lines.append("The safe working copy has been assembled.")
        lines.append("The original Echo Music folder is still untouched.")
        return lines

    if action_key == "independent review requested":
        lines.append("A second inspector is comparing the before-and-after copy.")
        lines.append("The worker that prepared the edit is not allowed to approve its own work.")
        return lines

    if action_key == "candidate approved":
        lines.append("The second inspector found no unintended change in the prepared copy.")
        return lines

    if action_key in {"new contract sealed", "contract ready for inspection"}:
        lines.append("The complete job plan has been sealed for owner inspection.")
        lines.append("No Echo Music source change has been applied yet.")
        lines.append("The Workspace is waiting at the safety gate.")
        return lines

    if action_key in {"unsafe transaction archived", "stale decide transaction quarantined"}:
        lines.append("The failed draft has been moved into a sealed evidence archive.")
        lines.append("The completed app inspection remains preserved for the next attempt.")
        return lines

    if action_key == "rejection recovery already clean":
        lines.append("The rejected draft is already safely archived. The planning table is clean.")
        return lines

    if action_key == "rejecting exact unsafe seal":
        lines.append("The exact rejected plan is being locked away without touching the app.")
        return lines

    if action_key in {"request started", "protocol repair started"}:
        purpose = str(data.get("purpose", "work")).casefold()
        descriptions = {
            "decision": "The planner has started drawing the repair map.",
            "implementation": "The repair worker has started preparing the bounded edit.",
            "review": "The second inspector has started checking the prepared copy.",
            "facts": "The evidence reader has started extracting verified notes.",
            "selection": "The evidence reader has started choosing the relevant folders and files.",
        }
        lines.append(descriptions.get(purpose, "A local worker has started its assigned job."))
        if action_key == "protocol repair started":
            lines.append("The first draft was rejected, so one strictly bounded correction attempt is running.")
        return lines

    if action_key == "connection established":
        lines.append("The local worker is connected and actively working on this laptop.")
        return lines

    if action_key == "model stream active":
        elapsed = int(float(data.get("elapsed_seconds", 0.0) or 0.0))
        lines.append(f"The local worker is still active... {elapsed} seconds elapsed.")
        return lines

    if action_key == "model response complete":
        lines.append("The local worker finished its part. Deterministic safety checks are inspecting the result.")
        return lines

    if action_key == "blocked safely":
        details = data.get("details", {}) if isinstance(data.get("details", {}), Mapping) else {}
        if details.get("kind") == "request_too_large":
            actual = int(details.get("request_bytes", 0) or 0)
            maximum = int(details.get("max_request_bytes", 0) or 0)
            excess = max(0, actual - maximum)
            lines.append("WORK STOPPED SAFELY before the planner received the package.")
            lines.append(f"The sealed planning packet was {excess} bytes larger than its safety envelope.")
        else:
            lines.append("WORK STOPPED SAFELY before an unsafe step could continue.")
            lines.append(f"Reason: {detail}")
        lines.append("Echo Music is untouched. Completed evidence and checkpoints remain preserved.")
        return lines

    if detail:
        lines.append(detail)
    else:
        lines.append(action)
    return lines


def _print_construction(record: Mapping[str, Any]) -> None:
    global _LAST_CONSTRUCTION_STAGE
    stage = str(record["stage"])
    action = str(record["action"])
    detail = str(record["detail"])
    data = record.get("data", {}) if isinstance(record.get("data", {}), Mapping) else {}
    title = _construction_stage_title(stage)
    output: list[str] = []
    if title and stage != _LAST_CONSTRUCTION_STAGE:
        output.extend([
            "",
            "[WORKSITE] ============================================================",
            f"[WORKSITE] {title}",
            "[WORKSITE] ============================================================",
        ])
        _LAST_CONSTRUCTION_STAGE = stage
    for line in _construction_message(stage, action, detail, data):
        output.append(f"[WORKSITE] {line}")
    if output:
        print("\n".join(output), flush=True)


def event(
    stage: str,
    action: str,
    detail: str = "",
    *,
    data: Optional[Mapping[str, Any]] = None,
) -> None:
    """Emit one truthful live-workbench event when explicitly enabled."""

    if not is_enabled():
        return
    normalized_stage = str(stage).strip().upper() or "WORKSPACE"
    normalized_action = str(action).strip() or "working"
    normalized_detail = str(detail).strip()
    record = {
        "created_local": datetime.now().astimezone().isoformat(),
        "elapsed": _elapsed_text(),
        "stage": normalized_stage,
        "action": normalized_action,
        "detail": normalized_detail,
        "data": dict(data or {}),
    }
    with _LOCK:
        if _construction_enabled():
            _print_construction(record)
        else:
            line = f"[{record['elapsed']}] {normalized_stage:<16} | {normalized_action}"
            if normalized_detail:
                line += f" | {normalized_detail}"
            print(line, flush=True)
        _append_jsonl(record)


def model_stream(
    *,
    purpose: str,
    model: str,
    elapsed_seconds: float,
    response_bytes: int,
    event_count: int,
    final: bool = False,
) -> None:
    action = "model response complete" if final else "model stream active"
    detail = (
        f"{model} / {purpose}; {event_count} streamed events; "
        f"{response_bytes / 1024.0:.1f} KiB; {elapsed_seconds:.0f}s"
    )
    event(
        "LOCAL MODEL",
        action,
        detail,
        data={
            "purpose": purpose,
            "model": model,
            "elapsed_seconds": round(float(elapsed_seconds), 3),
            "response_bytes": int(response_bytes),
            "event_count": int(event_count),
            "final": bool(final),
        },
    )
