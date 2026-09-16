from dataclasses import dataclass, field
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
import os
import platform
import queue
import signal
import subprocess
import threading
import time
from typing import Dict, Iterable, List, Optional, Sequence

from support.workspace_paths import LOGS_ROOT


ARTIFACT_EXTENSIONS = {
    ".apk",
    ".aab",
    ".aar",
    ".jar",
}


@dataclass
class BuildArtifact:
    path: str
    relative_path: str
    size_bytes: int
    sha256: str
    modified_utc: str
    created_or_updated: bool


@dataclass
class BuildResult:
    success: bool
    command: List[str]
    working_directory: str
    exit_code: int
    duration_seconds: float
    log_path: str
    output_tail: List[str] = field(default_factory=list)
    error_lines: List[str] = field(default_factory=list)
    artifacts: List[BuildArtifact] = field(default_factory=list)
    timed_out: bool = False


class BuildEngine:
    """Runs bounded Gradle builds and records reproducible build evidence.

    v6 responsibilities:
    - locate the project Gradle wrapper
    - execute explicit Gradle tasks without using an IDE
    - stream and persist complete output
    - enforce a timeout
    - collect likely build-error lines
    - discover and hash produced Android/JVM artifacts

    It never installs APKs, modifies source files, or connects to a device.
    """

    IGNORED_DIRECTORIES = {
        ".git",
        ".gradle",
        ".idea",
        ".cxx",
        "node_modules",
    }

    ERROR_MARKERS = (
        "FAILURE:",
        "BUILD FAILED",
        "What went wrong:",
        "Execution failed for task",
        "error:",
        "exception",
        "could not resolve",
        "compilation error",
    )

    def __init__(
        self,
        project_root: str,
        *,
        logs_dir: Optional[str] = None,
        timeout_seconds: int = 1800,
        output_tail_lines: int = 120,
    ):
        root = Path(project_root).resolve()
        if not root.is_dir():
            raise ValueError(f"Project root does not exist: {root}")

        if timeout_seconds < 1:
            raise ValueError("timeout_seconds must be at least 1.")

        self.project_root = root
        self.timeout_seconds = timeout_seconds
        self.output_tail_lines = max(20, output_tail_lines)
        self.logs_dir = (
            Path(logs_dir).resolve()
            if logs_dir
            else (LOGS_ROOT / "builds").resolve()
        )
        self.logs_dir.mkdir(parents=True, exist_ok=True)

    def _candidate_build_roots(self) -> List[Path]:
        candidates: List[Path] = []

        for current_root, directories, filenames in os.walk(self.project_root):
            current = Path(current_root)
            depth = len(current.relative_to(self.project_root).parts)

            directories[:] = [
                directory
                for directory in directories
                if directory not in self.IGNORED_DIRECTORIES
            ]

            if depth >= 3:
                directories[:] = []

            filename_set = set(filenames)
            has_wrapper = (
                "gradlew.bat" in filename_set
                or "gradlew" in filename_set
            )
            has_settings = (
                "settings.gradle" in filename_set
                or "settings.gradle.kts" in filename_set
            )

            if has_wrapper:
                candidates.append(current)

                # A wrapper next to settings.gradle is usually the real root.
                if has_settings:
                    candidates.insert(0, current)

        unique: List[Path] = []
        seen = set()

        for candidate in sorted(
            candidates,
            key=lambda item: (
                0
                if (
                    (item / "settings.gradle").is_file()
                    or (item / "settings.gradle.kts").is_file()
                )
                else 1,
                len(item.relative_to(self.project_root).parts),
                str(item).lower(),
            ),
        ):
            key = str(candidate).lower()
            if key not in seen:
                seen.add(key)
                unique.append(candidate)

        return unique

    def find_build_root(self) -> Path:
        candidates = self._candidate_build_roots()

        if not candidates:
            raise RuntimeError(
                "No Gradle wrapper was found within three directory levels "
                f"of {self.project_root}."
            )

        return candidates[0]

    @staticmethod
    def _wrapper_path(build_root: Path) -> Path:
        if os.name == "nt":
            wrapper = build_root / "gradlew.bat"
            if wrapper.is_file():
                return wrapper

        wrapper = build_root / "gradlew"
        if wrapper.is_file():
            return wrapper

        fallback = build_root / "gradlew.bat"
        if fallback.is_file():
            return fallback

        raise RuntimeError(f"Gradle wrapper is missing in {build_root}.")

    @staticmethod
    def _normalize_tasks(tasks: Sequence[str]) -> List[str]:
        normalized: List[str] = []

        for task in tasks:
            value = str(task).strip()
            if not value:
                continue

            if any(character.isspace() for character in value):
                raise ValueError(
                    f"Gradle task must not contain whitespace: {value!r}"
                )

            if value not in normalized:
                normalized.append(value)

        if not normalized:
            raise ValueError("At least one Gradle task is required.")

        return normalized

    @staticmethod
    def _command(
        wrapper: Path,
        tasks: Sequence[str],
        extra_args: Sequence[str],
    ) -> List[str]:
        arguments = [*tasks, *extra_args]

        if os.name == "nt" and wrapper.suffix.lower() == ".bat":
            return [
                "cmd.exe",
                "/d",
                "/s",
                "/c",
                str(wrapper),
                *arguments,
            ]

        return [str(wrapper), *arguments]

    @staticmethod
    def _digest_file(path: Path) -> str:
        digest = sha256()

        with path.open("rb") as file:
            for chunk in iter(lambda: file.read(1024 * 1024), b""):
                digest.update(chunk)

        return digest.hexdigest().upper()

    def _artifact_paths(self, build_root: Path) -> Iterable[Path]:
        for current_root, directories, filenames in os.walk(build_root):
            current = Path(current_root)

            directories[:] = [
                directory
                for directory in directories
                if directory not in self.IGNORED_DIRECTORIES
            ]

            # Build outputs are the useful search area. Avoid scanning source
            # trees after descending into a module. Also prune Gradle
            # intermediates: they are implementation details, not distributable
            # artifacts, and recording hundreds of generated jars obscures the
            # approved APK/AAB/AAR evidence.
            relative_parts = current.relative_to(build_root).parts
            lower_parts = tuple(part.lower() for part in relative_parts)
            if (
                relative_parts
                and "build" not in lower_parts
                and len(relative_parts) > 3
            ):
                directories[:] = []
                continue

            if "build" in lower_parts:
                build_index = lower_parts.index("build")
                after_build = lower_parts[build_index + 1:]
                if after_build and after_build[0] not in {"outputs", "libs"}:
                    directories[:] = []
                    continue

            for filename in filenames:
                path = current / filename
                if path.suffix.lower() in ARTIFACT_EXTENSIONS:
                    yield path

    def inspect_artifact(
        self,
        path: Path,
        *,
        build_root: Optional[Path] = None,
        build_started_epoch: Optional[float] = None,
    ) -> Optional[BuildArtifact]:
        """Return reproducible evidence for one explicit build artifact.

        An approved artifact remains valid evidence even when Gradle reports
        the packaging task UP-TO-DATE and therefore leaves its mtime
        unchanged. ``created_or_updated`` describes this build invocation; it
        does not decide whether the artifact may be recorded or verified.
        """

        candidate = Path(path).resolve()
        if not candidate.is_file():
            return None

        root = (build_root or self.find_build_root()).resolve()
        try:
            relative_path = candidate.relative_to(root)
            relative_text = str(relative_path).replace("\\", "/")
        except ValueError:
            relative_text = str(candidate)

        try:
            stat = candidate.stat()
            modified = datetime.fromtimestamp(
                stat.st_mtime,
                tz=timezone.utc,
            )
            updated = (
                build_started_epoch is not None
                and stat.st_mtime >= (build_started_epoch - 2.0)
            )
            return BuildArtifact(
                path=str(candidate),
                relative_path=relative_text,
                size_bytes=stat.st_size,
                sha256=self._digest_file(candidate),
                modified_utc=modified.isoformat(),
                created_or_updated=bool(updated),
            )
        except (OSError, ValueError):
            return None

    def _discover_artifacts(
        self,
        build_root: Path,
        build_started_epoch: float,
    ) -> List[BuildArtifact]:
        artifacts: List[BuildArtifact] = []

        for path in self._artifact_paths(build_root):
            artifact = self.inspect_artifact(
                path,
                build_root=build_root,
                build_started_epoch=build_started_epoch,
            )
            if artifact is not None:
                artifacts.append(artifact)

        return sorted(
            artifacts,
            key=lambda artifact: (
                not artifact.created_or_updated,
                artifact.relative_path.lower(),
            ),
        )

    @classmethod
    def _error_lines(cls, lines: Sequence[str]) -> List[str]:
        result: List[str] = []

        for line in lines:
            normalized = line.strip()
            lower = normalized.lower()

            if any(marker.lower() in lower for marker in cls.ERROR_MARKERS):
                if normalized and normalized not in result:
                    result.append(normalized)

        return result[-80:]

    @staticmethod
    def _stop_process_tree(process: subprocess.Popen) -> None:
        if process.poll() is not None:
            return

        if os.name == "nt":
            subprocess.run(
                [
                    "taskkill",
                    "/PID",
                    str(process.pid),
                    "/T",
                    "/F",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=10)
            return

        try:
            os.killpg(process.pid, signal.SIGTERM)
            process.wait(timeout=5)
        except (ProcessLookupError, subprocess.TimeoutExpired):
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass

    def run_gradle(
        self,
        tasks: Sequence[str],
        *,
        extra_args: Optional[Sequence[str]] = None,
        environment: Optional[Dict[str, str]] = None,
        print_output: bool = True,
    ) -> BuildResult:
        """Run exact Gradle tasks with a real wall-clock timeout.

        A background reader prevents ``stdout.readline()`` from blocking the
        timeout loop when Gradle is silent. This matters on Windows, where a
        stalled daemon can otherwise leave the Workspace waiting forever.
        """

        normalized_tasks = self._normalize_tasks(tasks)
        normalized_extra_args = [
            str(argument).strip()
            for argument in (extra_args or [])
            if str(argument).strip()
        ]

        build_root = self.find_build_root()
        wrapper = self._wrapper_path(build_root)
        command = self._command(wrapper, normalized_tasks, normalized_extra_args)

        timestamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        task_label = "-".join(
            task.replace(":", "_").replace("/", "_")
            for task in normalized_tasks
        )[:80]
        log_path = self.logs_dir / f"{timestamp}-{task_label}.log"

        process_environment = os.environ.copy()
        if environment:
            process_environment.update(
                {str(key): str(value) for key, value in environment.items()}
            )

        if os.name != "nt":
            wrapper.chmod(wrapper.stat().st_mode | 0o111)

        creation_flags = 0
        popen_kwargs: Dict[str, object] = {}
        if os.name == "nt":
            creation_flags = subprocess.CREATE_NEW_PROCESS_GROUP
        else:
            popen_kwargs["start_new_session"] = True

        started_monotonic = time.monotonic()
        started_epoch = time.time()
        output_lines: List[str] = []
        timed_out = False
        exit_code = -1

        with log_path.open("w", encoding="utf-8", errors="replace") as log_file:
            log_file.write(
                "COMMAND: "
                + subprocess.list2cmdline(command)
                + "\n"
                + f"WORKING_DIRECTORY: {build_root}\n"
                + f"PLATFORM: {platform.platform()}\n"
                + f"TIMEOUT_SECONDS: {self.timeout_seconds}\n\n"
            )
            log_file.flush()

            process = subprocess.Popen(
                command,
                cwd=build_root,
                env=process_environment,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                creationflags=creation_flags,
                **popen_kwargs,
            )
            line_queue: queue.Queue[Optional[str]] = queue.Queue()

            def pump_stdout() -> None:
                try:
                    assert process.stdout is not None
                    for line in process.stdout:
                        line_queue.put(line)
                finally:
                    line_queue.put(None)

            reader = threading.Thread(
                target=pump_stdout,
                name="workspace-gradle-output",
                daemon=True,
            )
            reader.start()

            try:
                stream_finished = False
                while not stream_finished:
                    if time.monotonic() - started_monotonic > self.timeout_seconds:
                        timed_out = True
                        log_file.write(
                            f"\nWORKSPACE_TIMEOUT: exceeded {self.timeout_seconds} seconds\n"
                        )
                        log_file.flush()
                        self._stop_process_tree(process)
                        break
                    try:
                        item = line_queue.get(timeout=0.10)
                    except queue.Empty:
                        if process.poll() is not None and not reader.is_alive():
                            break
                        continue
                    if item is None:
                        stream_finished = True
                        continue
                    clean_line = item.rstrip("\r\n")
                    output_lines.append(clean_line)
                    log_file.write(item)
                    log_file.flush()
                    if print_output:
                        print(clean_line)

                if timed_out:
                    reader.join(timeout=10)
                    while True:
                        try:
                            item = line_queue.get_nowait()
                        except queue.Empty:
                            break
                        if item is None:
                            continue
                        clean_line = item.rstrip("\r\n")
                        output_lines.append(clean_line)
                        log_file.write(item)
                elif process.poll() is None:
                    process.wait(timeout=30)
                exit_code = process.returncode if process.returncode is not None else -1
            finally:
                if process.poll() is None:
                    self._stop_process_tree(process)
                reader.join(timeout=10)
                if process.stdout is not None:
                    process.stdout.close()
                log_file.flush()

        duration = time.monotonic() - started_monotonic
        artifacts = self._discover_artifacts(build_root, started_epoch)
        success = exit_code == 0 and not timed_out

        return BuildResult(
            success=success,
            command=command,
            working_directory=str(build_root),
            exit_code=exit_code,
            duration_seconds=duration,
            log_path=str(log_path),
            output_tail=output_lines[-self.output_tail_lines :],
            error_lines=self._error_lines(output_lines),
            artifacts=artifacts,
            timed_out=timed_out,
        )

    @staticmethod
    def generate_report(result: BuildResult) -> str:
        report = [
            "=" * 70,
            "BUILD RESULT",
            "=" * 70,
            f"Success   : {result.success}",
            f"Exit Code : {result.exit_code}",
            f"Timed Out : {result.timed_out}",
            f"Duration  : {result.duration_seconds:.1f}s",
            f"Work Dir  : {result.working_directory}",
            f"Log       : {result.log_path}",
            "",
            "ARTIFACTS",
            "-" * 70,
        ]

        if result.artifacts:
            for artifact in result.artifacts:
                marker = "NEW/UPDATED" if artifact.created_or_updated else "EXISTING"
                report.extend(
                    [
                        f"- [{marker}] {artifact.relative_path}",
                        f"  Size: {artifact.size_bytes} bytes",
                        f"  SHA-256: {artifact.sha256}",
                    ]
                )
        else:
            report.append("- None")

        report.extend(
            [
                "",
                "ERROR SUMMARY",
                "-" * 70,
            ]
        )

        if result.error_lines:
            report.extend(f"- {line}" for line in result.error_lines)
        else:
            report.append("- None")

        return "\n".join(report)
