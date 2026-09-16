from pathlib import Path
from typing import Dict
import os


CORE_PROJECT_DOCUMENTS = (
    "VISION.md",
    "WORKSPACE_SPECIFICATION.md",
    "PROJECT_STATE.md",
    "CHANGELOG.md",
    "KNOWLEDGE_BASE.md",
    "INVESTIGATION_LOG.md",
)


def find_project_documentation(project_path: str) -> Dict[str, str]:
    root = Path(project_path).resolve()
    candidates: Dict[Path, Dict[str, str]] = {}
    ignored = {".git", ".gradle", ".idea", "build", "node_modules"}

    for current_root, directories, filenames in os.walk(root):
        directories[:] = [name for name in directories if name not in ignored]
        current = Path(current_root)
        depth = len(current.relative_to(root).parts)
        if depth > 4:
            directories[:] = []
            continue
        matches = {
            name: str((current / name).resolve())
            for name in CORE_PROJECT_DOCUMENTS
            if name in filenames
        }
        if matches:
            candidates[current] = matches

    if not candidates:
        return {}

    ranked = sorted(
        candidates.items(),
        key=lambda item: (
            -len(item[1]),
            0 if {"PROJECT_STATE.md", "CHANGELOG.md"}.issubset(item[1]) else 1,
            len(item[0].relative_to(root).parts),
            str(item[0]).lower(),
        ),
    )
    return ranked[0][1]


def find_project_documentation_root(project_path: str) -> str:
    found = find_project_documentation(project_path)
    required = set(CORE_PROJECT_DOCUMENTS)
    missing = sorted(required.difference(found))
    if missing:
        raise RuntimeError(
            "Target-project documentation is incomplete. Missing: "
            + ", ".join(missing)
        )
    return str(Path(found["PROJECT_STATE.md"]).parent)
