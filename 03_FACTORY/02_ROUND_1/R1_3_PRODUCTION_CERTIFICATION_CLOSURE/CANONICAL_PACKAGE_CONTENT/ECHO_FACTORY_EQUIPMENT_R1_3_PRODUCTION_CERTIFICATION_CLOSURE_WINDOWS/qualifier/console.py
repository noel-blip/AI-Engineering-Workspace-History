from __future__ import annotations

import sys
import threading
from datetime import datetime
from typing import Any

from .util import human_bytes, human_seconds


class OperatorConsole:
    """Compact, human-readable CMD observability for long local runs."""

    def __init__(self) -> None:
        self._lock = threading.Lock()

    def _write(self, line: str = "") -> None:
        with self._lock:
            print(line, flush=True)

    @staticmethod
    def _ts() -> str:
        return datetime.now().strftime("%H:%M:%S")

    def banner(self, title: str, subtitle: str | None = None) -> None:
        self._write("=" * 78)
        self._write(title)
        if subtitle:
            self._write(subtitle)
        self._write("=" * 78)

    def section(self, title: str) -> None:
        self._write("")
        self._write("-" * 78)
        self._write(title)
        self._write("-" * 78)

    def event(self, level: str, area: str, message: str) -> None:
        self._write(f"{self._ts()}  {level:<8} {area:<14} {message}")

    def model_header(self, index: int, total: int, model: str, stage: str) -> None:
        self.section(f"MODEL {index}/{total}  {model}  |  {stage}")

    def task_start(self, stage: str, model: str, task: str, profile: str) -> None:
        self.event("START", stage, f"{model} :: {task}  profile={profile}")

    def task_done(self, stage: str, model: str, task: str, status: str, elapsed_s: float, score: Any) -> None:
        score_text = "n/a" if score is None else str(score)
        self.event(status, stage, f"{model} :: {task}  score={score_text}  elapsed={human_seconds(elapsed_s)}")

    def tool(self, model: str, name: str, args: dict[str, Any]) -> None:
        compact = str(args)
        if len(compact) > 120:
            compact = compact[:117] + "..."
        self.event("TOOL", model[:14], f"{name} {compact}")

    def heartbeat(
        self,
        *,
        model: str,
        task: str,
        elapsed_s: float,
        since_progress_s: float,
        chars: int,
        thinking_chars: int,
        memory: dict[str, Any] | None,
        note: str = "RUNNING",
    ) -> None:
        mem_text = "RAM n/a"
        if memory:
            total = memory.get("total_phys")
            used = memory.get("used_phys")
            load = memory.get("load_percent")
            if total and used is not None:
                mem_text = f"RAM {human_bytes(used)}/{human_bytes(total)} {load}%"
        self.event(
            "HEART",
            model[:14],
            f"{task}  {note}  elapsed={human_seconds(elapsed_s)}  idle={int(since_progress_s)}s  "
            f"content={chars}ch think={thinking_chars}ch  {mem_text}",
        )

    def diagnostic(self, model: str, task: str, reason: str, action: str) -> None:
        self.event("RECOVER", model[:14], f"{task}  reason={reason}  action={action}")

    def failure(self, area: str, message: str) -> None:
        self.event("FAIL", area, message)

    def success(self, area: str, message: str) -> None:
        self.event("PASS", area, message)
