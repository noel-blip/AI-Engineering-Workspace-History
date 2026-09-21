"""Deterministic evidence archives whose claims are derived from recorded bytes."""

from __future__ import annotations

import json
import os
import tempfile
import zipfile
from pathlib import Path
from typing import Any, Dict, Iterable

from .errors import EvidenceError
from .io_utils import (
    canonical_json_bytes,
    decode_text,
    normalize_relative_path,
    redact,
    sha256_bytes,
    sha256_file,
    utc_now,
)

_MANIFEST_NAME = "EVIDENCE_BUNDLE_MANIFEST.json"
_FIXED_ZIP_TIME = (1980, 1, 1, 0, 0, 0)
_FIXED_FILE_MODE = 0o100644 << 16


def _iter_files(root: Path) -> Iterable[Path]:
    seen_casefold: dict[str, str] = {}
    for path in sorted(root.rglob("*"), key=lambda item: item.as_posix().casefold()):
        relative = path.relative_to(root).as_posix()
        if path.is_symlink():
            raise EvidenceError(f"Evidence bundle contains a symlink: {relative}")
        if not path.is_file() or path.name == _MANIFEST_NAME:
            continue
        collision = relative.casefold()
        previous = seen_casefold.get(collision)
        if previous is not None and previous != relative:
            raise EvidenceError(
                "Evidence bundle source contains case-colliding paths.",
                details={"first": previous, "second": relative},
            )
        seen_casefold[collision] = relative
        yield path


def _looks_binary(data: bytes) -> bool:
    if not data:
        return False
    if b"\x00" in data:
        return True
    sample = data[:8192]
    control = sum(1 for byte in sample if byte < 32 and byte not in (9, 10, 13, 12, 8))
    return control / max(1, len(sample)) > 0.02


def _bundle_bytes(path: Path) -> tuple[bytes, bool]:
    try:
        data = path.read_bytes()
    except OSError as exc:
        raise EvidenceError(
            f"Evidence file could not be read: {path}",
            details={"path": str(path), "error_type": type(exc).__name__, "error": str(exc)},
        ) from exc
    if _looks_binary(data):
        return data, False
    try:
        text, _ = decode_text(data)
    except UnicodeDecodeError:
        return data, False
    redacted = redact(text)
    if redacted == text:
        return data, False
    return str(redacted).encode("utf-8"), True


def _zip_info(relative: str) -> zipfile.ZipInfo:
    info = zipfile.ZipInfo(relative, date_time=_FIXED_ZIP_TIME)
    info.compress_type = zipfile.ZIP_DEFLATED
    info.external_attr = _FIXED_FILE_MODE
    info.create_system = 3
    return info


def create_evidence_bundle(task_root: Path | str, destination: Path | str) -> Dict[str, Any]:
    root = Path(task_root).resolve()
    output = Path(destination).resolve()
    if not root.is_dir():
        raise EvidenceError(f"Task evidence root is missing: {root}")
    if output == root or root in output.parents:
        raise EvidenceError("Evidence archive must be written outside the task root.")

    records = []
    bundled_content: Dict[str, bytes] = {}
    for path in _iter_files(root):
        relative = path.relative_to(root).as_posix()
        normalized = normalize_relative_path(relative)
        if normalized != relative:
            raise EvidenceError(f"Evidence file path is not canonical: {relative}")
        data, was_redacted = _bundle_bytes(path)
        bundled_content[relative] = data
        record = {
            "path": relative,
            "size_bytes": len(data),
            "sha256": sha256_bytes(data),
            "redacted": was_redacted,
        }
        if was_redacted:
            record["original_size_bytes"] = path.stat().st_size
            record["original_sha256"] = sha256_file(path)
        records.append(record)
    records.sort(key=lambda item: item["path"].casefold())
    manifest = {
        "schema": "workspace-v7-evidence-bundle-1",
        "created_utc": utc_now(),
        "task_root_name": root.name,
        "file_count": len(records),
        "total_bytes": sum(item["size_bytes"] for item in records),
        "files": records,
    }
    manifest["manifest_sha256"] = sha256_bytes(
        canonical_json_bytes({k: v for k, v in manifest.items() if k != "manifest_sha256"})
    )

    output.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=f".{output.name}.", suffix=".tmp", dir=str(output.parent))
    os.close(fd)
    try:
        with zipfile.ZipFile(temp_name, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
            for relative in sorted(bundled_content, key=str.casefold):
                archive.writestr(_zip_info(relative), bundled_content[relative])
            archive.writestr(
                _zip_info(_MANIFEST_NAME),
                json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True).encode("utf-8") + b"\n",
            )
        os.replace(temp_name, output)
    except Exception:
        try:
            os.unlink(temp_name)
        except FileNotFoundError:
            pass
        raise
    return {
        **manifest,
        "archive_path": str(output),
        "archive_sha256": sha256_file(output),
        "archive_size_bytes": output.stat().st_size,
    }


def _validate_member_name(name: str) -> str:
    if name == _MANIFEST_NAME:
        return name
    try:
        normalized = normalize_relative_path(name)
    except Exception as exc:
        raise EvidenceError(f"Evidence archive contains an unsafe member path: {name}") from exc
    if normalized != name or "\\" in name:
        raise EvidenceError(f"Evidence archive member path is not canonical: {name}")
    return normalized


def _validate_member_metadata(info: zipfile.ZipInfo) -> None:
    if info.is_dir():
        raise EvidenceError(f"Evidence archive contains an unexpected directory member: {info.filename}")
    if info.flag_bits & 0x1:
        raise EvidenceError(f"Evidence archive contains an encrypted member: {info.filename}")
    if info.compress_type != zipfile.ZIP_DEFLATED:
        raise EvidenceError(f"Evidence archive member uses an unexpected compression method: {info.filename}")
    if info.date_time != _FIXED_ZIP_TIME:
        raise EvidenceError(f"Evidence archive member timestamp mismatch: {info.filename}")
    if info.create_system != 3 or info.external_attr != _FIXED_FILE_MODE:
        raise EvidenceError(f"Evidence archive member metadata mismatch: {info.filename}")


def verify_evidence_bundle(path: Path | str) -> Dict[str, Any]:
    archive_path = Path(path).resolve()
    if not archive_path.is_file():
        raise EvidenceError(f"Evidence archive is missing: {archive_path}")
    try:
        with zipfile.ZipFile(archive_path, "r") as archive:
            corrupt = archive.testzip()
            if corrupt:
                raise EvidenceError(f"Evidence archive contains corrupt member: {corrupt}")
            infos = archive.infolist()
            names = [info.filename for info in infos]
            if len(names) != len(set(names)):
                raise EvidenceError("Evidence archive contains duplicate member names.")
            casefolded = [name.casefold() for name in names]
            if len(casefolded) != len(set(casefolded)):
                raise EvidenceError("Evidence archive contains case-colliding member names.")
            for info in infos:
                _validate_member_name(info.filename)
                _validate_member_metadata(info)
            if _MANIFEST_NAME not in names:
                raise EvidenceError("Evidence archive manifest is missing.")
            manifest = json.loads(archive.read(_MANIFEST_NAME).decode("utf-8-sig"))
            if manifest.get("schema") != "workspace-v7-evidence-bundle-1":
                raise EvidenceError("Unsupported evidence archive schema.")
            claimed_hash = manifest.get("manifest_sha256")
            calculated_hash = sha256_bytes(
                canonical_json_bytes({k: v for k, v in manifest.items() if k != "manifest_sha256"})
            )
            if claimed_hash != calculated_hash:
                raise EvidenceError("Evidence manifest hash mismatch.")
            records = manifest.get("files")
            if not isinstance(records, list):
                raise EvidenceError("Evidence manifest files list is invalid.")
            record_paths = [str(item.get("path", "")) for item in records if isinstance(item, dict)]
            if len(record_paths) != len(records):
                raise EvidenceError("Evidence manifest contains an invalid file record.")
            if len(record_paths) != len(set(record_paths)):
                raise EvidenceError("Evidence manifest contains duplicate file paths.")
            if len({item.casefold() for item in record_paths}) != len(record_paths):
                raise EvidenceError("Evidence manifest contains case-colliding file paths.")
            if record_paths != sorted(record_paths, key=str.casefold):
                raise EvidenceError("Evidence manifest file records are not canonically ordered.")
            expected_order = sorted(record_paths, key=str.casefold) + [_MANIFEST_NAME]
            if names != expected_order:
                raise EvidenceError("Evidence archive members are not in canonical order.")
            expected = {item["path"]: item for item in records}
            actual_names = set(names).difference({_MANIFEST_NAME})
            if set(expected) != actual_names:
                raise EvidenceError("Evidence archive member set does not match its manifest.")
            calculated_total = 0
            for name, record in expected.items():
                _validate_member_name(name)
                data = archive.read(name)
                if len(data) != int(record["size_bytes"]):
                    raise EvidenceError(f"Evidence member size mismatch: {name}")
                if sha256_bytes(data) != record["sha256"]:
                    raise EvidenceError(f"Evidence member hash mismatch: {name}")
                calculated_total += len(data)
            if int(manifest.get("file_count", -1)) != len(records):
                raise EvidenceError("Evidence manifest file count mismatch.")
            if int(manifest.get("total_bytes", -1)) != calculated_total:
                raise EvidenceError("Evidence manifest total byte count mismatch.")
    except zipfile.BadZipFile as exc:
        raise EvidenceError(f"Evidence archive is not a valid ZIP: {archive_path}") from exc
    except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
        raise EvidenceError(f"Evidence archive manifest is invalid: {archive_path}") from exc
    return {
        "verified": True,
        "archive_path": str(archive_path),
        "archive_sha256": sha256_file(archive_path),
        "file_count": manifest["file_count"],
        "total_bytes": manifest["total_bytes"],
        "manifest_sha256": manifest["manifest_sha256"],
    }
