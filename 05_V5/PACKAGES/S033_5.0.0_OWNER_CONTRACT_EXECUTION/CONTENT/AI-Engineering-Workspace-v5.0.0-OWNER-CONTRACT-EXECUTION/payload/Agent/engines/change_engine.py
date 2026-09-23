from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
import os
import tempfile
from typing import Optional


MAX_TEXT_FILE_SIZE = 2 * 1024 * 1024  # 2 MB


@dataclass
class ChangeResult:
    path: str
    changed: bool
    before_sha256: str
    after_sha256: str
    replacements: int
    bytes_before: int
    bytes_after: int
    dry_run: bool


class ChangeEngine:
    """Applies small, bounded, deterministic text changes safely.

    v1.0:
    - only edits files inside the selected project root
    - rejects symlinks, binary files, and oversized files
    - supports exact-text replacement
    - supports expected-hash protection against stale evidence
    - writes atomically
    - never executes commands or chooses changes itself
    """

    def __init__(
        self,
        project_root: str,
        max_file_size: int = MAX_TEXT_FILE_SIZE,
    ):
        root = Path(project_root).resolve()

        if not root.is_dir():
            raise ValueError(f"Project root does not exist: {root}")

        self.project_root = root
        self.max_file_size = max_file_size

    @staticmethod
    def _digest(data: bytes) -> str:
        return sha256(data).hexdigest().upper()


    def _resolve_candidate(self, relative_path: str) -> Path:
        candidate = (self.project_root / relative_path).resolve()
        try:
            candidate.relative_to(self.project_root)
        except ValueError as error:
            raise ValueError(
                f"Change target escapes project root: {relative_path}"
            ) from error
        if candidate.is_symlink():
            raise ValueError(
                f"Change target is a symbolic link: {relative_path}"
            )
        return candidate

    def _resolve_target(self, relative_path: str) -> Path:
        candidate = self._resolve_candidate(relative_path)

        if not candidate.is_file():
            raise FileNotFoundError(
                f"Change target does not exist: {relative_path}"
            )

        size = candidate.stat().st_size
        if size > self.max_file_size:
            raise ValueError(
                f"Change target exceeds {self.max_file_size} bytes: "
                f"{relative_path}"
            )

        return candidate

    @staticmethod
    def _decode_text(data: bytes, relative_path: str) -> str:
        if b"\x00" in data:
            raise ValueError(
                f"Change target appears to be binary: {relative_path}"
            )

        try:
            return data.decode("utf-8")
        except UnicodeDecodeError as error:
            raise ValueError(
                f"Change target is not valid UTF-8 text: {relative_path}"
            ) from error

    @staticmethod
    def _atomic_write(path: Path, data: bytes) -> None:
        temp_path: Optional[Path] = None

        try:
            with tempfile.NamedTemporaryFile(
                mode="wb",
                dir=path.parent,
                prefix=f".{path.name}.",
                suffix=".tmp",
                delete=False,
            ) as temp_file:
                temp_file.write(data)
                temp_file.flush()
                os.fsync(temp_file.fileno())
                temp_path = Path(temp_file.name)

            os.replace(temp_path, path)
            temp_path = None
        finally:
            if temp_path is not None and temp_path.exists():
                temp_path.unlink()

    def inspect(self, relative_path: str) -> dict:
        target = self._resolve_target(relative_path)
        data = target.read_bytes()
        text = self._decode_text(data, relative_path)

        return {
            "path": str(target),
            "relative_path": relative_path.replace("\\", "/"),
            "sha256": self._digest(data),
            "bytes": len(data),
            "lines": len(text.splitlines()),
        }

    def replace_exact(
        self,
        relative_path: str,
        old_text: str,
        new_text: str,
        *,
        expected_sha256: Optional[str] = None,
        expected_occurrences: int = 1,
        dry_run: bool = False,
    ) -> ChangeResult:
        if not old_text:
            raise ValueError("old_text must not be empty.")

        if expected_occurrences < 1:
            raise ValueError("expected_occurrences must be at least 1.")

        target = self._resolve_target(relative_path)
        before_bytes = target.read_bytes()
        before_text = self._decode_text(before_bytes, relative_path)
        before_hash = self._digest(before_bytes)

        if expected_sha256:
            normalized_expected = expected_sha256.strip().upper()
            if before_hash != normalized_expected:
                raise RuntimeError(
                    "Change blocked because the file hash no longer matches "
                    "the verified evidence."
                )

        occurrences = before_text.count(old_text)
        if occurrences != expected_occurrences:
            raise RuntimeError(
                f"Expected {expected_occurrences} exact occurrence(s), "
                f"found {occurrences}: {relative_path}"
            )

        after_text = before_text.replace(
            old_text,
            new_text,
            expected_occurrences,
        )
        after_bytes = after_text.encode("utf-8")
        after_hash = self._digest(after_bytes)

        changed = before_bytes != after_bytes

        if changed and not dry_run:
            self._atomic_write(target, after_bytes)

            written_hash = self._digest(target.read_bytes())
            if written_hash != after_hash:
                raise RuntimeError(
                    "Atomic write verification failed."
                )

        return ChangeResult(
            path=str(target),
            changed=changed,
            before_sha256=before_hash,
            after_sha256=after_hash,
            replacements=expected_occurrences,
            bytes_before=len(before_bytes),
            bytes_after=len(after_bytes),
            dry_run=dry_run,
        )
    def create_text(
        self,
        relative_path: str,
        new_text: str,
        *,
        dry_run: bool = False,
    ) -> ChangeResult:
        if not isinstance(new_text, str) or not new_text:
            raise ValueError("new_text must be non-empty UTF-8 text.")
        target = self._resolve_candidate(relative_path)
        if target.exists():
            raise FileExistsError(
                f"Create target already exists: {relative_path}"
            )
        data = new_text.encode("utf-8")
        if len(data) > self.max_file_size:
            raise ValueError(
                f"Create target exceeds {self.max_file_size} bytes: {relative_path}"
            )
        if not dry_run:
            target.parent.mkdir(parents=True, exist_ok=True)
            self._atomic_write(target, data)
            if self._digest(target.read_bytes()) != self._digest(data):
                raise RuntimeError("Atomic create verification failed.")
        return ChangeResult(
            path=str(target),
            changed=True,
            before_sha256="ABSENT",
            after_sha256=self._digest(data),
            replacements=1,
            bytes_before=0,
            bytes_after=len(data),
            dry_run=dry_run,
        )

    def delete_created(
        self,
        relative_path: str,
        *,
        expected_sha256: str,
    ) -> None:
        target = self._resolve_candidate(relative_path)
        if not target.is_file():
            return
        actual = self._digest(target.read_bytes())
        if actual != str(expected_sha256).strip().upper():
            raise RuntimeError(
                "Created file hash changed; refusing rollback deletion: "
                + relative_path
            )
        target.unlink()
        parent = target.parent
        while parent != self.project_root and parent.is_dir():
            try:
                parent.rmdir()
            except OSError:
                break
            parent = parent.parent

