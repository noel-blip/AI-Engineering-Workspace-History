"""Atomic durable task state with idempotent side-effect checkpoints."""

from __future__ import annotations

from dataclasses import fields
from pathlib import Path
from typing import Optional

from .constants import STATE_PROTOCOL_VERSION
from .io_utils import atomic_write_json, load_json, utc_now
from .models import Phase, TaskState, Verdict


class StateStore:
    def __init__(self, path: Path):
        self.path = path

    def create(self, task_id: str, project_id: str, task_root: Path) -> TaskState:
        state = TaskState(
            protocol_version=STATE_PROTOCOL_VERSION,
            task_id=task_id,
            project_id=project_id,
            current_phase=Phase.UNDERSTAND.value,
            verdict=Verdict.PENDING.value,
            task_root=str(task_root),
            updated_utc=utc_now(),
        )
        self.save(state)
        return state

    def load(self) -> Optional[TaskState]:
        if not self.path.is_file():
            return None
        data = load_json(self.path)
        allowed = {field.name for field in fields(TaskState)}
        return TaskState(**{k: v for k, v in data.items() if k in allowed})

    def save(self, state: TaskState) -> None:
        state.updated_utc = utc_now()
        atomic_write_json(self.path, state)

    def increment_attempt(self, state: TaskState, phase: str) -> None:
        state.phase_attempts[phase] = state.phase_attempts.get(phase, 0) + 1
        self.save(state)

    def mark_phase_complete(self, state: TaskState, phase: str, next_phase: str) -> None:
        if phase not in state.completed_phases:
            state.completed_phases.append(phase)
        state.current_phase = next_phase
        self.save(state)

    def side_effect_done(self, state: TaskState, identifier: str) -> bool:
        return identifier in state.completed_side_effects

    def mark_side_effect_done(self, state: TaskState, identifier: str) -> None:
        if identifier not in state.completed_side_effects:
            state.completed_side_effects.append(identifier)
        self.save(state)
