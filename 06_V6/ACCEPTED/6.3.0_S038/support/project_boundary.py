from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
import re
import subprocess
from typing import Dict, Iterable, List, Optional, Sequence, Set, Tuple


MAX_DISCOVERY_DEPTH = 4

CORE_DOCUMENTS = {
    "VISION.md",
    "WORKSPACE_SPECIFICATION.md",
    "PROJECT_STATE.md",
    "CHANGELOG.md",
    "KNOWLEDGE_BASE.md",
    "INVESTIGATION_LOG.md",
}

GENERATED_OR_TOOLING_DIRECTORIES = {
    ".git",
    ".gradle",
    ".idea",
    ".kotlin",
    ".cxx",
    "__pycache__",
    "node_modules",
    ".venv",
    "venv",
    "build",
    "out",
    "dist",
    "generated",
    "workspace_logs",
    "release-backups",
}

HISTORICAL_DIRECTORY_TOKENS = {
    "archive",
    "archives",
    "backup",
    "backups",
    "deprecated",
    "history",
    "historical",
    "obsolete",
    "old",
}

TOOLING_PREFIXES = (
    ".aider",
    ".continue",
    ".agents",
)

_TOKEN_SPLIT = re.compile(r"[^a-z0-9]+")


class ProjectBoundaryError(RuntimeError):
    """Raised when a selected parent contains multiple equally valid projects."""


@dataclass(frozen=True)
class ProjectBoundaryResolution:
    selected_path: str
    project_root: str
    score: int
    markers: Tuple[str, ...]
    discovered_nested_root: bool


def _normalized_tokens(name: str) -> Set[str]:
    return {
        token
        for token in _TOKEN_SPLIT.split(name.casefold())
        if token
    }


def is_non_active_directory(name: str) -> bool:
    """Classify generated, tooling, archive, and backup directories.

    The classification is path-role based, not timestamp based. A copied old
    backup created today must never outrank the Git working tree.
    """

    normalized = name.casefold().strip()
    if not normalized:
        return False

    if normalized in GENERATED_OR_TOOLING_DIRECTORIES:
        return True

    if normalized.startswith(TOOLING_PREFIXES):
        return True

    tokens = _normalized_tokens(normalized)
    if tokens.intersection(HISTORICAL_DIRECTORY_TOKENS):
        return True

    return False


def _run_git(path: Path, arguments: Sequence[str]) -> Optional[str]:
    try:
        completed = subprocess.run(
            ["git", "-C", str(path), *arguments],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=15,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None

    if completed.returncode != 0:
        return None

    value = completed.stdout.strip()
    return value or None


def _git_top_level(path: Path) -> Optional[Path]:
    value = _run_git(path, ["rev-parse", "--show-toplevel"])
    if not value:
        return None
    try:
        return Path(value).resolve()
    except OSError:
        return Path(value).absolute()


def _marker_names(path: Path) -> Set[str]:
    markers: Set[str] = set()

    for name in (
        ".git",
        "gradlew",
        "gradlew.bat",
        "settings.gradle",
        "settings.gradle.kts",
        "build.gradle",
        "build.gradle.kts",
        "PROJECT_STATE.md",
        "CHANGELOG.md",
    ):
        if (path / name).exists():
            markers.add(name)

    app = path / "app"
    if (app / "build.gradle").is_file():
        markers.add("app/build.gradle")
    if (app / "build.gradle.kts").is_file():
        markers.add("app/build.gradle.kts")

    document_count = sum(
        1 for name in CORE_DOCUMENTS if (path / name).is_file()
    )
    if document_count:
        markers.add(f"core_documents:{document_count}")

    return markers


def _is_root_candidate(path: Path) -> bool:
    markers = _marker_names(path)

    has_git = ".git" in markers or _git_top_level(path) == path.resolve()
    has_gradle_root = (
        bool({"settings.gradle", "settings.gradle.kts"}.intersection(markers))
        and bool({"gradlew", "gradlew.bat"}.intersection(markers))
    )
    has_complete_docs = all((path / name).is_file() for name in CORE_DOCUMENTS)

    return has_git or has_gradle_root or has_complete_docs


def _candidate_score(
    path: Path,
    selected: Path,
    markers: Set[str],
) -> int:
    score = 0

    git_root = _git_top_level(path)
    if git_root is not None and git_root == path.resolve():
        score += 100
    if ".git" in markers:
        score += 50

    if {"settings.gradle", "settings.gradle.kts"}.intersection(markers):
        score += 30
    if {"gradlew", "gradlew.bat"}.intersection(markers):
        score += 25
    if {"app/build.gradle", "app/build.gradle.kts"}.intersection(markers):
        score += 15

    document_markers = [
        value for value in markers if value.startswith("core_documents:")
    ]
    if document_markers:
        document_count = max(
            int(value.split(":", 1)[1]) for value in document_markers
        )
        score += min(document_count, len(CORE_DOCUMENTS)) * 4

    if path.resolve() == selected.resolve():
        score += 5

    try:
        depth = len(path.resolve().relative_to(selected.resolve()).parts)
    except ValueError:
        depth = 0
    score -= min(depth, MAX_DISCOVERY_DEPTH)

    return score


def _walk_candidate_directories(selected: Path) -> Iterable[Path]:
    selected = selected.resolve()

    for current_root, directories, filenames in os.walk(selected):
        current = Path(current_root)

        try:
            depth = len(current.relative_to(selected).parts)
        except ValueError:
            continue

        if _is_root_candidate(current):
            yield current

        if depth >= MAX_DISCOVERY_DEPTH:
            directories[:] = []
            continue

        directories[:] = sorted(
            name
            for name in directories
            if not is_non_active_directory(name)
        )


def discover_project_roots(selected_path: str) -> List[ProjectBoundaryResolution]:
    """Return deduplicated authoritative project-root candidates."""

    selected = Path(selected_path).expanduser().resolve()
    if not selected.is_dir():
        raise ValueError(f"Project folder does not exist: {selected}")

    roots: Dict[str, Path] = {}

    selected_git_root = _git_top_level(selected)
    if selected_git_root is not None:
        roots[os.path.normcase(str(selected_git_root))] = selected_git_root

    for candidate in _walk_candidate_directories(selected):
        git_root = _git_top_level(candidate)
        authoritative = git_root if git_root is not None else candidate.resolve()
        roots[os.path.normcase(str(authoritative))] = authoritative

    results: List[ProjectBoundaryResolution] = []
    for root in roots.values():
        markers = _marker_names(root)
        results.append(
            ProjectBoundaryResolution(
                selected_path=str(selected),
                project_root=str(root),
                score=_candidate_score(root, selected, markers),
                markers=tuple(sorted(markers)),
                discovered_nested_root=(root.resolve() != selected.resolve()),
            )
        )

    return sorted(
        results,
        key=lambda item: (
            -item.score,
            len(Path(item.project_root).parts),
            item.project_root.casefold(),
        ),
    )


def resolve_project_boundary(selected_path: str) -> ProjectBoundaryResolution:
    """Resolve a user-selected folder to one authoritative project root.

    A plain non-repository folder remains valid for compatibility. When one
    nested Git/Gradle project is found, that root becomes authoritative. When
    multiple candidates tie, resolution fails closed rather than mixing them.
    """

    selected = Path(selected_path).expanduser().resolve()
    if not selected.is_dir():
        raise ValueError(f"Project folder does not exist: {selected}")

    candidates = discover_project_roots(str(selected))
    if not candidates:
        return ProjectBoundaryResolution(
            selected_path=str(selected),
            project_root=str(selected),
            score=0,
            markers=tuple(),
            discovered_nested_root=False,
        )

    best_score = candidates[0].score
    best = [item for item in candidates if item.score == best_score]

    if len(best) > 1:
        paths = "\n- ".join(item.project_root for item in best)
        raise ProjectBoundaryError(
            "Selected folder contains multiple equally authoritative "
            "project roots. Select one project explicitly:\n- "
            + paths
        )

    return best[0]


def resolve_project_root(selected_path: str) -> str:
    return resolve_project_boundary(selected_path).project_root


def git_tracked_relative_paths(project_root: str) -> Optional[Set[str]]:
    """Return normalized Git-tracked paths, or None for non-Git projects."""

    root = Path(project_root).resolve()
    value = _run_git(root, ["ls-files", "-z"])
    if value is None:
        return None

    return {
        os.path.normcase(path.replace("\\", "/"))
        for path in value.split("\0")
        if path
    }
