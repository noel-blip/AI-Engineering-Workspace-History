"""Atomic durable task state with idempotent side-effect checkpoints."""

from __future__ import annotations

from dataclasses import asdict, fields
from pathlib import Path
from typing import Optional

from .constants import STATE_PROTOCOL_VERSION
from .errors import EvidenceError
from .io_utils import atomic_write_json, canonical_json_bytes, load_json, sha256_bytes, utc_now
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
        if not isinstance(data, dict):
            raise EvidenceError("Task state is not one JSON object.")
        allowed = {field.name for field in fields(TaskState)}
        unknown = sorted(set(data).difference(allowed))
        if unknown:
            raise EvidenceError("Task state contains unknown keys.", details={"unknown_keys": unknown})
        claimed = str(data.get("state_sha256", ""))
        unsigned = dict(data)
        unsigned["state_sha256"] = ""
        calculated = sha256_bytes(canonical_json_bytes(unsigned))
        if not claimed or claimed != calculated:
            raise EvidenceError(
                "Task state integrity hash mismatch.",
                details={"expected": calculated, "actual": claimed or None},
            )
        state = TaskState(**data)
        if state.protocol_version != STATE_PROTOCOL_VERSION:
            raise EvidenceError(
                "Task state protocol mismatch.",
                details={"expected": STATE_PROTOCOL_VERSION, "actual": state.protocol_version},
            )
        return state

    def save(self, state: TaskState) -> None:
        state.updated_utc = utc_now()
        state.state_sha256 = ""
        state.state_sha256 = sha256_bytes(canonical_json_bytes(asdict(state)))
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

    def clear_side_effect(self, state: TaskState, identifier: str) -> None:
        if identifier in state.completed_side_effects:
            state.completed_side_effects.remove(identifier)
        self.save(state)
