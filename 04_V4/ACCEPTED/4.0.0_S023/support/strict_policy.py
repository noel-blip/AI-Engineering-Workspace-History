"""Fail-closed policy for high-confidence deterministic engineering contracts.

The Workspace is allowed to use local models for open-ended engineering judgment.
It is not allowed to fall back to a model when runtime evidence and source state
identify an exact mechanical decision or exact source transform.  Contract drift
must stop the run instead of silently changing execution strategy.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Sequence


class StrictPolicyViolation(RuntimeError):
    """Raised when a deterministic contract would otherwise fall back to AI."""


@dataclass(frozen=True)
class DeterministicContract:
    name: str
    reason: str


_FIRST_CRASH_MARKERS = (
    "screens.getroute",
    "mainactivity.kt:627",
    "navigationitems.map { it.route }.toset()",
    "navigationitems.mapnotnull { it?.route }.toset()",
)

_SECOND_CRASH_MARKERS = (
    "parameter screen",
    "floatingnavigationtoolbar.kt:251",
    "toolbaritemscontainer",
    "mainscreens",
)


def _lower(value: str) -> str:
    return (value or "").lower()


def deterministic_decision_contract(goal: str) -> DeterministicContract | None:
    """Return the exact contract class that must never use a model fallback."""

    lower = _lower(goal)
    if "collector mode" not in lower:
        return None

    if any(marker in lower for marker in _SECOND_CRASH_MARKERS) and (
        "nullpointerexception" in lower or "runtime crash" in lower
    ):
        return DeterministicContract(
            name="collector-mode-second-runtime-crash",
            reason=(
                "The request names the null `screen` parameter and the exact "
                "FloatingNavigationToolbar frame; DECIDE must compile from runtime "
                "and source evidence or stop."
            ),
        )

    if any(marker in lower for marker in _FIRST_CRASH_MARKERS) and (
        "nullpointerexception" in lower or "runtime crash" in lower
    ):
        return DeterministicContract(
            name="collector-mode-first-runtime-crash",
            reason=(
                "The request names the exact Screens.getRoute/MainActivity crash "
                "contract; DECIDE must compile from runtime and source evidence or stop."
            ),
        )

    return None


def deterministic_implementation_contract(
    goal: str,
    targets: Sequence[str],
) -> DeterministicContract | None:
    contract = deterministic_decision_contract(goal)
    if contract is None:
        return None

    normalized = [str(item).replace("\\", "/").lower() for item in targets]
    exact_targets = {
        "collector-mode-first-runtime-crash": (
            "app/src/main/kotlin/com/music/echo/mainactivity.kt",
        ),
        "collector-mode-second-runtime-crash": (
            "app/src/main/kotlin/com/music/echo/ui/screens/screens.kt",
        ),
    }
    allowed = exact_targets.get(contract.name, ())
    if len(normalized) == 1 and normalized[0].endswith(allowed):
        return contract
    return None


def fail_closed_message(stage: str, contract: DeterministicContract) -> str:
    return (
        f"STRICT POLICY BLOCKED {stage}: deterministic contract "
        f"`{contract.name}` was recognized, but the exact compiler could not "
        "prove a valid result. No model fallback is permitted. "
        + contract.reason
    )


def assert_paths_within_root(root: Path, paths: Iterable[Path]) -> None:
    resolved_root = root.resolve()
    for path in paths:
        resolved = path.resolve()
        try:
            resolved.relative_to(resolved_root)
        except ValueError as exc:
            raise StrictPolicyViolation(
                f"Path escapes approved root: {resolved} (root {resolved_root})"
            ) from exc
