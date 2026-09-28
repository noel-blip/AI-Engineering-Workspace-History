from dataclasses import dataclass, field
from pathlib import Path
import re
from typing import Iterable, List, Optional


@dataclass
class BuildTaskResolution:
    tasks: List[str]
    source: str
    evidence: List[str] = field(default_factory=list)


class BuildTaskResolver:
    """Resolves explicit Gradle tasks without executing arbitrary commands."""

    DOCUMENT_NAMES = (
        "PROJECT_STATE.md",
        "WORKSPACE_SPECIFICATION.md",
        "README.md",
        "CHANGELOG.md",
    )

    TASK_PATTERN = re.compile(
        r"(?<![A-Za-z0-9_.:-])"
        r"((?::?[A-Za-z0-9_.-]+:)*"
        r"(?:assemble|bundle|build|test|lint|check|compile)"
        r"[A-Za-z0-9_.:-]*)",
        re.IGNORECASE,
    )

    WRAPPER_COMMAND_PATTERN = re.compile(
        r"(?:^|\s)(?:\.?[\\/])?gradlew(?:\.bat)?\s+"
        r"([^\r\n]+)",
        re.IGNORECASE,
    )

    SAFE_TASK_PATTERN = re.compile(
        r"^:?[A-Za-z0-9_.-]+(?::[A-Za-z0-9_.-]+)*$"
    )

    def __init__(self, max_document_bytes: int = 512 * 1024):
        self.max_document_bytes = max_document_bytes

    @classmethod
    def _safe_task(cls, value: str) -> Optional[str]:
        task = value.strip().strip("`'\".,;()[]{}")

        if not task or task.startswith("-"):
            return None

        if not cls.SAFE_TASK_PATTERN.fullmatch(task):
            return None

        if not cls.TASK_PATTERN.fullmatch(task):
            return None

        return task

    @classmethod
    def _tasks_from_text(cls, text: str) -> List[str]:
        tasks: List[str] = []

        for match in cls.TASK_PATTERN.finditer(text):
            task = cls._safe_task(match.group(1))
            if task and task not in tasks:
                tasks.append(task)

        return tasks

    @classmethod
    def _tasks_from_wrapper_commands(cls, text: str) -> List[str]:
        tasks: List[str] = []

        for match in cls.WRAPPER_COMMAND_PATTERN.finditer(text):
            command_tail = match.group(1)

            for token in command_tail.split():
                if token.startswith("-"):
                    break

                task = cls._safe_task(token)
                if task and task not in tasks:
                    tasks.append(task)

        return tasks

    def _document_paths(
        self,
        project_root: Path,
        build_root: Optional[Path],
    ) -> Iterable[Path]:
        roots = [project_root]

        if build_root is not None and build_root != project_root:
            roots.append(build_root)

        seen = set()

        for root in roots:
            for name in self.DOCUMENT_NAMES:
                path = root / name
                key = str(path).lower()

                if key in seen:
                    continue

                seen.add(key)

                if path.is_file():
                    yield path

    def _read_document(self, path: Path) -> str:
        if path.stat().st_size > self.max_document_bytes:
            return ""

        try:
            return path.read_text(
                encoding="utf-8",
                errors="replace",
            )
        except OSError:
            return ""

    def resolve(
        self,
        project_root: str,
        *,
        task_description: str = "",
        goal: str = "",
        build_root: Optional[str] = None,
    ) -> Optional[BuildTaskResolution]:
        root = Path(project_root).resolve()
        resolved_build_root = (
            Path(build_root).resolve()
            if build_root
            else None
        )

        description_tasks = self._tasks_from_text(task_description)
        specific_description_tasks = [
            task
            for task in description_tasks
            if task.lower() not in {
                "build",
                "test",
                "check",
                "lint",
            }
        ]
        if specific_description_tasks:
            return BuildTaskResolution(
                tasks=specific_description_tasks,
                source="task_description",
                evidence=[
                    "Resolved from task description: "
                    + ", ".join(specific_description_tasks)
                ],
            )

        goal_tasks = self._tasks_from_text(goal)
        specific_goal_tasks = [
            task
            for task in goal_tasks
            if task.lower() not in {
                "build",
                "test",
                "check",
                "lint",
            }
        ]

        if specific_goal_tasks:
            return BuildTaskResolution(
                tasks=specific_goal_tasks,
                source="goal",
                evidence=[
                    "Resolved from approved goal: "
                    + ", ".join(specific_goal_tasks)
                ],
            )

        documented = []
        evidence = []

        for path in self._document_paths(
            root,
            resolved_build_root,
        ):
            text = self._read_document(path)
            tasks = self._tasks_from_wrapper_commands(text)

            for task in tasks:
                if task not in documented:
                    documented.append(task)
                    evidence.append(
                        f"{path.name}: gradlew {task}"
                    )

        if len(documented) == 1:
            return BuildTaskResolution(
                tasks=documented,
                source="project_documentation",
                evidence=evidence,
            )

        return None
