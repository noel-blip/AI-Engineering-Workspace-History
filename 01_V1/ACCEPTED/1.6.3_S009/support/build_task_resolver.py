from dataclasses import dataclass, field
from pathlib import Path
import re
from typing import Iterable, List, Optional, Sequence


@dataclass
class BuildTaskResolution:
    tasks: List[str]
    source: str
    evidence: List[str] = field(default_factory=list)


class BuildTaskResolver:
    """Resolve only explicit, Gradle-shaped task names.

    Natural-language words such as ``testing`` or ``building`` are not
    Gradle tasks. Resolution prefers literal wrapper commands, then exact
    task-shaped tokens, then a single documented wrapper command.
    """

    DOCUMENT_NAMES = (
        "PROJECT_STATE.md",
        "WORKSPACE_SPECIFICATION.md",
        "README.md",
        "CHANGELOG.md",
    )

    TASK_PREFIXES = (
        "assemble",
        "bundle",
        "build",
        "test",
        "lint",
        "check",
        "compile",
    )

    GENERIC_TASKS = {
        "assemble",
        "bundle",
        "build",
        "test",
        "lint",
        "check",
        "compile",
    }

    WRAPPER_COMMAND_PATTERN = re.compile(
        r"(?:^|\s)(?:\.?[\\/])?gradlew(?:\.bat)?\s+([^\r\n]+)",
        re.IGNORECASE,
    )

    TOKEN_PATTERN = re.compile(
        r"(?<![A-Za-z0-9_.:-])"
        r"(:?[A-Za-z0-9_.-]+(?::[A-Za-z0-9_.-]+)*)"
    )

    SAFE_TASK_PATTERN = re.compile(
        r"^:?[A-Za-z0-9_.-]+(?::[A-Za-z0-9_.-]+)*$"
    )

    def __init__(self, max_document_bytes: int = 512 * 1024):
        self.max_document_bytes = max_document_bytes

    @classmethod
    def _task_segment_is_explicit(cls, segment: str) -> bool:
        value = segment.strip()
        if not value:
            return False

        lower = value.lower()
        for prefix in cls.TASK_PREFIXES:
            if not lower.startswith(prefix):
                continue

            suffix = value[len(prefix):]
            if not suffix:
                return True

            # Gradle variants conventionally continue with CamelCase,
            # digits, separators, or another qualified path. This rejects
            # prose words such as testing/building/checking.
            return (
                suffix[0].isupper()
                or suffix[0].isdigit()
                or suffix[0] in {"_", ".", "-"}
            )

        return False

    @classmethod
    def _safe_task(cls, value: str) -> Optional[str]:
        task = value.strip().strip("`'\".,;()[]{}")

        if not task or task.startswith("-"):
            return None

        if not cls.SAFE_TASK_PATTERN.fullmatch(task):
            return None

        segments = [part for part in task.lstrip(":").split(":") if part]
        if not segments:
            return None

        if not cls._task_segment_is_explicit(segments[-1]):
            return None

        return task

    @staticmethod
    def _unique(values: Sequence[str]) -> List[str]:
        result: List[str] = []
        seen = set()
        for value in values:
            key = value.lower()
            if key in seen:
                continue
            seen.add(key)
            result.append(value)
        return result

    @classmethod
    def _tasks_from_wrapper_commands(cls, text: str) -> List[str]:
        tasks: List[str] = []

        for match in cls.WRAPPER_COMMAND_PATTERN.finditer(text or ""):
            command_tail = match.group(1)

            for token in command_tail.split():
                if token.startswith("-"):
                    break

                task = cls._safe_task(token)
                if task:
                    tasks.append(task)

        return cls._unique(tasks)

    @classmethod
    def _tasks_from_text(cls, text: str) -> List[str]:
        tasks: List[str] = []

        for match in cls.TOKEN_PATTERN.finditer(text or ""):
            task = cls._safe_task(match.group(1))
            if task:
                tasks.append(task)

        return cls._unique(tasks)

    @classmethod
    def extract_explicit_tasks(
        cls,
        text: str,
        *,
        include_generic: bool = False,
    ) -> List[str]:
        """Extract tasks without interpreting natural-language verbs."""

        tasks = cls._tasks_from_wrapper_commands(text)
        if not tasks:
            tasks = cls._tasks_from_text(text)

        if include_generic:
            return tasks

        return [
            task
            for task in tasks
            if task.lstrip(":").lower() not in cls.GENERIC_TASKS
        ]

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

        # Literal wrapper commands are the strongest source of truth.
        description_wrapper = self._tasks_from_wrapper_commands(
            task_description
        )
        if description_wrapper:
            return BuildTaskResolution(
                tasks=description_wrapper,
                source="task_description_wrapper",
                evidence=[
                    "Resolved from explicit task command: "
                    + ", ".join(description_wrapper)
                ],
            )

        goal_wrapper = self._tasks_from_wrapper_commands(goal)
        if goal_wrapper:
            return BuildTaskResolution(
                tasks=goal_wrapper,
                source="goal_wrapper",
                evidence=[
                    "Resolved from approved goal command: "
                    + ", ".join(goal_wrapper)
                ],
            )

        description_tasks = self.extract_explicit_tasks(task_description)
        if description_tasks:
            return BuildTaskResolution(
                tasks=description_tasks,
                source="task_description",
                evidence=[
                    "Resolved from explicit task-shaped token: "
                    + ", ".join(description_tasks)
                ],
            )

        goal_tasks = self.extract_explicit_tasks(goal)
        if goal_tasks:
            return BuildTaskResolution(
                tasks=goal_tasks,
                source="goal",
                evidence=[
                    "Resolved from approved goal task-shaped token: "
                    + ", ".join(goal_tasks)
                ],
            )

        documented: List[str] = []
        evidence: List[str] = []

        for path in self._document_paths(root, resolved_build_root):
            text = self._read_document(path)
            tasks = self._tasks_from_wrapper_commands(text)

            for task in tasks:
                if task.lower() not in {
                    existing.lower() for existing in documented
                }:
                    documented.append(task)
                    evidence.append(f"{path.name}: gradlew {task}")

        if len(documented) == 1:
            return BuildTaskResolution(
                tasks=documented,
                source="project_documentation",
                evidence=evidence,
            )

        return None
