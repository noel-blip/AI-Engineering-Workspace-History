from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .util import atomic_write_json, now_iso, read_json


@dataclass
class RunState:
    run_id: str
    created_utc: str
    status: str = "INITIALIZING"
    current_model: str | None = None
    current_stage: str | None = None
    current_task: str | None = None
    completed: dict[str, Any] = field(default_factory=dict)
    model_status: dict[str, Any] = field(default_factory=dict)
    events: list[dict[str, Any]] = field(default_factory=list)
    updated_utc: str = field(default_factory=now_iso)

    def mark_event(self, kind: str, **data: Any) -> None:
        row = {"utc": now_iso(), "kind": kind, **data}
        self.events.append(row)
        # Keep the live state compact; durable event logs live elsewhere.
        if len(self.events) > 100:
            self.events = self.events[-100:]
        self.updated_utc = row["utc"]

    def key(self, model_id: str, stage: str, task: str) -> str:
        return f"{model_id}::{stage}::{task}"

    def is_done(self, model_id: str, stage: str, task: str) -> bool:
        return self.key(model_id, stage, task) in self.completed

    def set_done(self, model_id: str, stage: str, task: str, result_path: str, status: str) -> None:
        self.completed[self.key(model_id, stage, task)] = {
            "result_path": result_path,
            "status": status,
            "completed_utc": now_iso(),
        }
        self.updated_utc = now_iso()

    def to_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "created_utc": self.created_utc,
            "status": self.status,
            "current_model": self.current_model,
            "current_stage": self.current_stage,
            "current_task": self.current_task,
            "completed": self.completed,
            "model_status": self.model_status,
            "events": self.events,
            "updated_utc": self.updated_utc,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "RunState":
        return cls(
            run_id=data["run_id"],
            created_utc=data["created_utc"],
            status=data.get("status", "UNKNOWN"),
            current_model=data.get("current_model"),
            current_stage=data.get("current_stage"),
            current_task=data.get("current_task"),
            completed=data.get("completed", {}),
            model_status=data.get("model_status", {}),
            events=data.get("events", []),
            updated_utc=data.get("updated_utc", now_iso()),
        )


class StateStore:
    def __init__(self, path: Path) -> None:
        self.path = path

    def create(self, run_id: str) -> RunState:
        state = RunState(run_id=run_id, created_utc=now_iso())
        self.save(state)
        return state

    def load(self) -> RunState:
        data = read_json(self.path)
        if not isinstance(data, dict):
            raise RuntimeError(f"Invalid or missing state file: {self.path}")
        return RunState.from_dict(data)

    def save(self, state: RunState) -> None:
        state.updated_utc = now_iso()
        atomic_write_json(self.path, state.to_dict())
