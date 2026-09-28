"""Deterministic IO, hashing, path safety, redaction, and manifest helpers."""

from __future__ import annotations

import hashlib
import json
import os
import re
import stat
import tempfile
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any, Iterable, Mapping, Optional

from .errors import ScopeViolation
from .models import to_plain

_SECRET_KEY_RE = re.compile(r"(?i)(api[_-]?key|token|password|secret|authorization|cookie|credential)")
_SECRET_VALUE_RE = re.compile(r"(?i)(bearer\s+[a-z0-9._\-]+|sk-[a-z0-9_\-]{12,}|AIza[a-z0-9_\-]{20,}|gh[pousr]_[a-z0-9_]{20,})")
_SECRET_ASSIGNMENT_RE = re.compile(
    r"(?im)(?P<prefix>[\"']?(?:api[_-]?key|token|password|secret|authorization|cookie|credential|client[_-]?secret|signing[_-]?key)[\"']?\s*[:=]\s*[\"'])(?P<value>[^\"'\r\n]{6,})(?P<suffix>[\"'])"
)


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def canonical_json_bytes(value: Any) -> bytes:
    return json.dumps(
        to_plain(value),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_text(text: str) -> str:
    return sha256_bytes(text.encode("utf-8"))


def sha256_file(path: os.PathLike[str] | str) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def atomic_write_bytes(path: os.PathLike[str] | str, data: bytes) -> None:
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    existing_mode = None
    if destination.exists() and not destination.is_symlink():
        existing_mode = stat.S_IMODE(destination.stat().st_mode)
    fd, temp_name = tempfile.mkstemp(prefix=f".{destination.name}.", dir=str(destination.parent))
    try:
        if existing_mode is not None:
            try:
                os.fchmod(fd, existing_mode)
            except (AttributeError, OSError):
                pass
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_name, destination)
        if existing_mode is not None:
            try:
                destination.chmod(existing_mode)
            except OSError:
                pass
    except BaseException:
        try:
            os.unlink(temp_name)
        except FileNotFoundError:
            pass
        raise


def atomic_write_text(path: os.PathLike[str] | str, text: str, *, newline: Optional[str] = None) -> None:
    if newline is not None:
        text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\n", newline)
    atomic_write_bytes(path, text.encode("utf-8"))


def atomic_write_json(path: os.PathLike[str] | str, value: Any) -> None:
    payload = json.dumps(to_plain(value), ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    atomic_write_text(path, payload)


def load_json(path: os.PathLike[str] | str) -> Any:
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def path_looks_absolute(value: str) -> bool:
    return Path(value).is_absolute() or PureWindowsPath(value).is_absolute() or PurePosixPath(value).is_absolute()


def normalize_relative_path(value: str) -> str:
    raw = str(value).strip().replace("\\", "/")
    if not raw:
        raise ScopeViolation("Empty path is not allowed.")
    if path_looks_absolute(raw):
        raise ScopeViolation(f"Absolute path is not allowed in a contract: {value}")
    normalized = PurePosixPath(raw)
    if any(part in ("", ".", "..") for part in normalized.parts):
        raise ScopeViolation(f"Unsafe relative path: {value}")
    return normalized.as_posix()


def safe_join(root: os.PathLike[str] | str, relative: str, *, allow_root: bool = False) -> Path:
    normalized = normalize_relative_path(relative)
    root_path = Path(root).resolve()
    candidate = root_path.joinpath(*PurePosixPath(normalized).parts)
    # Resolve existing parent components to catch symlink escapes while allowing a new leaf.
    existing_parent = candidate.parent.resolve()
    resolved = existing_parent / candidate.name
    try:
        common = os.path.commonpath([str(root_path), str(resolved)])
    except ValueError as exc:
        raise ScopeViolation(f"Path is outside root: {relative}") from exc
    if Path(common) != root_path:
        raise ScopeViolation(f"Path is outside root: {relative}")
    if not allow_root and resolved == root_path:
        raise ScopeViolation("Workspace root itself is not a valid target.")
    return resolved


def ensure_no_symlink_escape(root: os.PathLike[str] | str, path: os.PathLike[str] | str) -> None:
    root_path = Path(root).resolve()
    path_obj = Path(path)
    current = root_path
    try:
        relative = path_obj.resolve(strict=False).relative_to(root_path)
    except ValueError as exc:
        raise ScopeViolation(f"Path escapes root: {path_obj}") from exc
    for part in relative.parts:
        current = current / part
        if current.is_symlink():
            target = current.resolve()
            try:
                target.relative_to(root_path)
            except ValueError as exc:
                raise ScopeViolation(f"Symlink escapes root: {current} -> {target}") from exc


def _binary_control_ratio(data: bytes) -> float:
    if not data:
        return 0.0
    sample = data[:8192]
    controls = sum(1 for byte in sample if byte < 32 and byte not in (8, 9, 10, 12, 13))
    return controls / max(1, len(sample))


def decode_text(data: bytes) -> tuple[str, str]:
    """Decode only explicitly supported Unicode text.

    Arbitrary single-byte fallbacks are intentionally forbidden because they can
    turn binary or corrupt UTF-8 input into plausible-looking source text.
    UTF-16 is accepted only when a BOM makes byte order explicit.
    """
    if data.startswith(b"\xef\xbb\xbf"):
        return data.decode("utf-8-sig"), "utf-8-sig"
    if data.startswith(b"\xff\xfe"):
        return data.decode("utf-16-le")[1:], "utf-16-le-bom"
    if data.startswith(b"\xfe\xff"):
        return data.decode("utf-16-be")[1:], "utf-16-be-bom"
    if b"\x00" in data or _binary_control_ratio(data) > 0.02:
        raise UnicodeDecodeError("workspace", data, 0, min(1, len(data)), "binary content is not supported as source text")
    try:
        return data.decode("utf-8"), "utf-8"
    except UnicodeDecodeError as exc:
        raise UnicodeDecodeError("workspace", data, exc.start, exc.end, "unsupported or invalid UTF-8 text") from exc


def detect_newline(data: bytes) -> str:
    try:
        text, _ = decode_text(data)
        crlf = text.count("\r\n")
        lf = text.count("\n") - crlf
        cr = text.count("\r") - crlf
    except UnicodeDecodeError:
        crlf = data.count(b"\r\n")
        lf = data.count(b"\n") - crlf
        cr = data.count(b"\r") - crlf
    present = sum(1 for count in (crlf, lf, cr) if count > 0)
    if present > 1:
        return "MIXED"
    if crlf > 0:
        return "CRLF"
    if lf > 0:
        return "LF"
    if cr > 0:
        return "CR"
    return "NONE"


def redact(value: Any) -> Any:
    if isinstance(value, Mapping):
        result = {}
        for key, item in value.items():
            if _SECRET_KEY_RE.search(str(key)):
                result[str(key)] = "<REDACTED>"
            else:
                result[str(key)] = redact(item)
        return result
    if isinstance(value, list):
        return [redact(item) for item in value]
    if isinstance(value, tuple):
        return [redact(item) for item in value]
    if isinstance(value, str):
        text = _SECRET_VALUE_RE.sub("<REDACTED>", value)
        return _SECRET_ASSIGNMENT_RE.sub(lambda match: match.group("prefix") + "<REDACTED>" + match.group("suffix"), text)
    return value


def contains_sensitive(value: Any) -> bool:
    return redact(value) != value


def file_manifest(root: os.PathLike[str] | str, paths: Optional[Iterable[str]] = None) -> list[dict[str, Any]]:
    root_path = Path(root).resolve()
    if paths is None:
        candidates = [p for p in root_path.rglob("*") if p.is_file()]
    else:
        candidates = [safe_join(root_path, p) for p in paths]
    records = []
    for path in sorted(candidates, key=lambda p: p.as_posix().casefold()):
        if not path.is_file():
            continue
        relative = path.relative_to(root_path).as_posix()
        records.append({
            "path": relative,
            "size_bytes": path.stat().st_size,
            "sha256": sha256_file(path),
        })
    return records


def manifest_sha256(records: list[dict[str, Any]]) -> str:
    return sha256_bytes(canonical_json_bytes(records))
