from __future__ import annotations

from pathlib import Path


WORKSPACE_ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = WORKSPACE_ROOT / "config.json"
MODELS_PATH = WORKSPACE_ROOT / "models.json"
RUNTIME_ROOT = WORKSPACE_ROOT / "runtime"
STATE_ROOT = RUNTIME_ROOT / "state"
LAST_PROJECT_PATH = STATE_ROOT / "last_project.txt"
LOGS_ROOT = WORKSPACE_ROOT / "workspace_logs"
CONTRACT_LOGS_ROOT = LOGS_ROOT / "contracts"


def ensure_workspace_directories() -> None:
    STATE_ROOT.mkdir(parents=True, exist_ok=True)
    LOGS_ROOT.mkdir(parents=True, exist_ok=True)
    CONTRACT_LOGS_ROOT.mkdir(parents=True, exist_ok=True)
