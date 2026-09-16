"""Truthful owner-facing progress events for long Workspace operations.

This module exposes only controller state, file/task names, counts, hashes, elapsed time,
and transport progress. It never exposes model hidden reasoning or unvalidated model prose.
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


def is_enabled() -> bool:
    return str(os.environ.get("WORKSPACE_LIVE_VIEW", "")).strip().casefold() in _TRUTHY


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


def event(
    stage: str,
    action: str,
    detail: str = "",
    *,
    data: Optional[Mapping[str, Any]] = None,
) -> None:
    """Emit one concise, truthful live-workbench event when explicitly enabled."""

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
    line = f"[{record['elapsed']}] {normalized_stage:<16} | {normalized_action}"
    if normalized_detail:
        line += f" | {normalized_detail}"
    with _LOCK:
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
