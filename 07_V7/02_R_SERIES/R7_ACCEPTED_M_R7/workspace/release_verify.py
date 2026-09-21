"""Release-tree integrity verification for the delivered Workspace package."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict

from .errors import EvidenceError
from .io_utils import canonical_json_bytes, load_json, sha256_bytes, sha256_file

MANIFEST_NAME = "RELEASE_MANIFEST.json"


def verify_release(root: Path | str) -> Dict[str, Any]:
    release_root = Path(root).resolve()
    manifest_path = release_root / MANIFEST_NAME
    if not manifest_path.is_file():
        raise EvidenceError(f"Release manifest is missing: {manifest_path}")
    manifest = load_json(manifest_path)
    if manifest.get("schema") != "workspace-v7-release-manifest-1":
        raise EvidenceError("Unsupported release manifest schema.")
    expected_hash = manifest.get("manifest_sha256")
    calculated_hash = sha256_bytes(canonical_json_bytes({k: v for k, v in manifest.items() if k != "manifest_sha256"}))
    if expected_hash != calculated_hash:
        raise EvidenceError("Release manifest seal mismatch.")
    expected = {item["path"]: item for item in manifest.get("files", [])}
    actual = {
        path.relative_to(release_root).as_posix()
        for path in release_root.rglob("*")
        if path.is_file()
        and path.name != MANIFEST_NAME
        and "__pycache__" not in path.parts
        and ".git" not in path.parts
        and not path.name.endswith((".pyc", ".pyo"))
        and not path.relative_to(release_root).as_posix().startswith("runtime/")
        and not path.relative_to(release_root).as_posix().startswith("acceptance-logs/")
    }
    if set(expected) != actual:
        raise EvidenceError(
            "Release file set differs from the sealed manifest.",
            details={
                "missing": sorted(set(expected).difference(actual)),
                "unexpected": sorted(actual.difference(expected)),
            },
        )
    for relative, record in expected.items():
        path = release_root / relative
        if path.stat().st_size != int(record["size_bytes"]):
            raise EvidenceError(f"Release size mismatch: {relative}")
        if sha256_file(path) != record["sha256"]:
            raise EvidenceError(f"Release hash mismatch: {relative}")
    return {
        "verified": True,
        "release_id": manifest.get("release_id"),
        "file_count": len(expected),
        "total_bytes": sum(item["size_bytes"] for item in expected.values()),
        "manifest_sha256": expected_hash,
        "root": str(release_root),
    }
