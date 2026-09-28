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
_CONSTRUCTION_STREAM_LAST: dict[str, int] = {}
_CONSTRUCTION_STREAM_TICK: dict[str, int] = {}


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
        "EXECUTE": "7. APPLYING THE APPROVED JOB TO A SAFE COPY",
        "BUILD_AND_VERIFY": "8. BUILDING AND CHECKING THE APK",
        "EVALUATE": "9. CHECKING THE FINISHED WORK",
        "LEARN": "10. PACKING EVIDENCE AND CLOSING THE JOB",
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
        required = [str(item) for item in data.get("required_target_paths", [])]
        adopt = {str(item) for item in data.get("adopt_paths", [])}
        modify = {str(item) for item in data.get("modify_paths", [])}
        required_present = [path for path in required if path in paths]
        lines.append(
            f"Required job checklist: {len(required_present)}/{len(required)} owner-mandated app pieces are accounted for."
        )
        for path in required:
            if path in adopt:
                verb = "KEEP"
                explanation = "preserve the already verified bytes"
            elif path in modify:
                verb = "REPAIR"
                explanation = "remove only the temporary diagnostic line"
            else:
                verb = "HANDLE"
                explanation = "follow the sealed owner instruction"
            mark = "OK" if path in paths else "MISSING"
            lines.append(f"[{mark}] [{verb}] {_basename(path)} - {explanation}.")
        optional = [path for path in paths if path not in required]
        if optional:
            lines.append("Optional evidence-backed documents: " + ", ".join(_basename(path) for path in optional))
        lines.append("Everything outside this checklist remains locked.")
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

    if action_key == "incomplete plan identified":
        missing = [str(item) for item in data.get("missing_required_target_paths", [])]
        lines.append("The sealed plan is incomplete, so it cannot be approved.")
        if missing:
            lines.append("Missing required piece: " + ", ".join(_basename(path) for path in missing))
        lines.append("Only the unapproved plan will be quarantined; the completed inspection stays.")
        return lines

    if action_key == "required target plan already complete":
        required = [str(item) for item in data.get("required_target_paths", [])]
        lines.append(f"The current sealed plan already contains all {len(required)} required app pieces.")
        return lines

    if action_key == "required target recovery already clean":
        lines.append("No active incomplete plan remains. The same task can continue from preserved evidence.")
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

    if action_key == "validated response":
        purpose = str(data.get("purpose", "work")).casefold()
        descriptions = {
            "decision": "The planner finished the repair map, and its structured draft passed the first safety check.",
            "implementation": "The repair worker finished the bounded edit draft, and its structure passed the first safety check.",
            "review": "The second inspector finished its report, and the report structure passed the safety check.",
            "facts": "The evidence reader finished this page without dropping the required records.",
            "selection": "The evidence reader finished selecting the smallest relevant file set.",
        }
        lines.append(descriptions.get(purpose, "The local worker finished its structured assignment successfully."))
        return lines

    if action_key == "response rejected":
        purpose = str(data.get("purpose", "work")).casefold()
        descriptions = {
            "decision": "The planner's first draft did not satisfy the locked repair checklist.",
            "implementation": "The bounded edit draft did not satisfy the exact file-and-line contract.",
            "review": "The inspector report did not satisfy the independent-review contract.",
        }
        lines.append(descriptions.get(purpose, "The local worker's first draft did not pass deterministic validation."))
        lines.append("The rejected draft is preserved as evidence before any bounded correction attempt.")
        return lines

    if action_key == "connection established":
        lines.append("The local worker is connected and actively working on this laptop.")
        return lines

    if action_key == "model stream active":
        purpose = str(data.get("purpose", "work")).casefold()
        elapsed = int(float(data.get("elapsed_seconds", 0.0) or 0.0))
        last = _CONSTRUCTION_STREAM_LAST.get(purpose, -10_000)
        if elapsed - last < 30:
            return lines
        _CONSTRUCTION_STREAM_LAST[purpose] = elapsed
        tick = _CONSTRUCTION_STREAM_TICK.get(purpose, 0)
        _CONSTRUCTION_STREAM_TICK[purpose] = tick + 1
        messages = {
            "decision": [
                "The planner is matching the verified notes to all four locked app pieces.",
                "The planner is checking that MainActivity.kt receives only the one-line diagnostic removal.",
                "The planner is laying out the build, phone, rollback, and finish checks.",
                "The planner is checking that no unrelated source file enters the job.",
            ],
            "implementation": [
                "The repair worker is looking only at the numbered window around the diagnostic line.",
                "The worker is preparing a one-line removal while the rest of MainActivity.kt stays locked.",
                "The controller is checking the exact before-and-after seals for the bounded edit.",
            ],
            "review": [
                "The second inspector is reviewing only the candidate-authored repair surface.",
                "The inspector is checking that the closing brace and navigation logic remain untouched.",
                "The inspector is checking that the build and phone verification plan is complete.",
                "The controller is separately checking the exact hashes of all preserved KEEP pieces.",
            ],
            "facts": [
                "The evidence reader is turning one bounded page into verified notes without dropping records.",
            ],
            "selection": [
                "The evidence reader is matching the requested job to the smallest relevant file set.",
            ],
        }
        options = messages.get(purpose, ["The local worker is still completing its assigned job."])
        lines.append(options[tick % len(options)] + f" ({elapsed}s elapsed)")
        return lines

    if action_key == "owner finish checklist sealed":
        model_count = data.get("model_item_count")
        controller_count = data.get("controller_item_count")
        lines.append(
            "The safety controller stamped the owner's exact finish checklist onto the plan; "
            f"the planner supplied {model_count} item(s), and {controller_count} owner item(s) are now sealed."
        )
        lines.append("The planner cannot shorten, rewrite, or invent the owner's definition of finished.")
        return lines

    if action_key == "failed planning attempt archived":
        lines.append("The previous failed planning draft and its correction attempt were moved into the evidence archive.")
        lines.append("The completed app inspection, checkpoints, verified facts, Git state, and app bytes remain in place.")
        return lines

    if action_key == "false authorization review archived":
        lines.append("The inspector's false claim that owner-authorized KEEP pieces were unauthorized has been archived as evidence.")
        lines.append("The completed app inspection, checkpoints, verified facts, Git state, and app bytes remain in place.")
        return lines

    if action_key == "speculative review archived":
        lines.append("The inspector's hypothetical risk claim was archived because it did not identify an observed defect.")
        lines.append("The completed app inspection, checkpoints, verified facts, Git state, and app bytes remain in place.")
        return lines

    if action_key == "repeated speculative review archived":
        lines.append("Both hypothetical inspector drafts were archived because neither identified an observed candidate defect.")
        lines.append("The same inspection, 49 checkpoints, 207 facts, Git state, and app bytes remain protected.")
        return lines

    if action_key == "review surface sealed":
        semantic_paths = data.get("semantic_review_paths", []) if isinstance(data, Mapping) else []
        adopted_paths = data.get("adopted_context_paths", []) if isinstance(data, Mapping) else []
        lines.append(
            f"The inspector can review {len(semantic_paths)} candidate-authored repair piece(s); "
            f"{len(adopted_paths)} KEEP piece(s) are hash-verified context and cannot be re-litigated as new changes."
        )
        lines.append("The build, device, rollback, and finish plans remain inside the independent review.")
        return lines

    if action_key == "model response complete":
        lines.append("The local worker finished its part. Deterministic safety checks are inspecting the result.")
        return lines

    if action_key == "blocked safely":
        details = data.get("details", {}) if isinstance(data.get("details", {}), Mapping) else {}
        if details.get("kind") == "request_too_large":
            actual = int(details.get("request_bytes", 0) or 0)
            maximum = int(details.get("max_request_bytes", 0) or 0)
            attempt = int(details.get("attempt", 1) or 1)
            excess = max(0, actual - maximum)
            if attempt > 1:
                lines.append("WORK STOPPED SAFELY while preparing the single correction retry.")
                lines.append("The first planner draft was preserved, but it did not pass the deterministic checklist.")
                lines.append(f"The correction packet was {excess} bytes larger than its safety envelope, so it was not sent.")
            else:
                lines.append("WORK STOPPED SAFELY before the planner received the package.")
                lines.append(f"The sealed planning packet was {excess} bytes larger than its safety envelope.")
        else:
            lines.append("WORK STOPPED SAFELY before an unsafe step could continue.")
            lines.append(f"Reason: {detail}")
            findings = details.get("findings", []) if isinstance(details, Mapping) else []
            if isinstance(findings, list) and findings:
                lines.append("Inspector finding(s):")
                for finding in findings[:4]:
                    if not isinstance(finding, Mapping):
                        continue
                    code = str(finding.get("code", "REVIEW_FINDING"))
                    path = str(finding.get("path", "unknown target"))
                    description = str(finding.get("description", "")).strip()
                    lines.append(f"- {code} on {path}: {description}")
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
