from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys
from typing import Any, Dict, Iterable


RELEASE_VERSION = "6.2.0"
MANIFEST_NAME = "release_manifest.json"
IGNORED_TOP_LEVEL = {"config.json", "workspace_logs", "runtime"}
IGNORED_NAMES = {"__pycache__", ".pytest_cache", ".mypy_cache"}
IGNORED_SUFFIXES = {".pyc", ".pyo"}
FORBIDDEN_LEGACY_PATHS = {
    "machine_preflight.py",
    "workspace_acceptance_test.py",
    "workspace_organizer.py",
    "RUN_PHASE7_SECOND_RUNTIME_CRASH.cmd",
    "core/execution_engine.py",
    "core/orchestrator.py",
    "engines/implementation_engine.py",
    "engines/code_review_engine.py",
    "engines/evaluation_engine.py",
    "engines/learning_engine.py",
    "integrations/ai_collaboration.py",
    "integrations/openwebui_client.py",
    "support/runtime_evidence.py",
}


def digest(path: Path) -> str:
    value = sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            value.update(chunk)
    return value.hexdigest().upper()


def managed_files(root: Path) -> Dict[str, Path]:
    result: Dict[str, Path] = {}
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        relative = path.relative_to(root)
        if relative.as_posix() == MANIFEST_NAME:
            continue
        if relative.parts and relative.parts[0] in IGNORED_TOP_LEVEL:
            continue
        if any(part in IGNORED_NAMES for part in relative.parts):
            continue
        if path.suffix.casefold() in IGNORED_SUFFIXES:
            continue
        result[relative.as_posix()] = path
    return result


def load_manifest(root: Path) -> Dict[str, Any]:
    path = root / MANIFEST_NAME
    if not path.is_file():
        raise RuntimeError(f"Missing {MANIFEST_NAME}: {path}")
    raw = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(raw, dict):
        raise RuntimeError("Release manifest must be a JSON object.")
    return raw


def verify(root: Path) -> Dict[str, Any]:
    root = root.resolve()
    manifest = load_manifest(root)
    errors: list[str] = []
    if str(manifest.get("release_version", "")) != RELEASE_VERSION:
        errors.append(
            f"Manifest release_version is {manifest.get('release_version')!r}; expected {RELEASE_VERSION!r}."
        )
    if int(manifest.get("manifest_version", 0)) != 1:
        errors.append("manifest_version must be 1.")

    declared_raw = manifest.get("files")
    if not isinstance(declared_raw, list):
        errors.append("Manifest files must be a list.")
        declared_raw = []
    declared: Dict[str, Dict[str, Any]] = {}
    for index, item in enumerate(declared_raw, start=1):
        if not isinstance(item, dict):
            errors.append(f"Manifest files[{index}] must be an object.")
            continue
        relative = str(item.get("relative_path", "")).replace("\\", "/").strip()
        if not relative or relative in declared:
            errors.append(f"Invalid or duplicate manifest path: {relative!r}.")
            continue
        declared[relative] = item

    actual = managed_files(root)
    missing = sorted(set(declared) - set(actual))
    unexpected = sorted(set(actual) - set(declared))
    if missing:
        errors.append("Manifest files missing from release: " + ", ".join(missing))
    if unexpected:
        errors.append("Unmanifested release files: " + ", ".join(unexpected))

    for relative in sorted(set(declared) & set(actual)):
        item = declared[relative]
        path = actual[relative]
        actual_size = path.stat().st_size
        actual_hash = digest(path)
        try:
            expected_size = int(item.get("size_bytes", -1))
        except (TypeError, ValueError):
            expected_size = -1
        expected_hash = str(item.get("sha256", "")).upper()
        if actual_size != expected_size:
            errors.append(
                f"Size mismatch for {relative}: expected {expected_size}, found {actual_size}."
            )
        if actual_hash != expected_hash:
            errors.append(
                f"SHA-256 mismatch for {relative}: expected {expected_hash}, found {actual_hash}."
            )

    forbidden_present = sorted(path for path in FORBIDDEN_LEGACY_PATHS if (root / path).exists())
    if forbidden_present:
        errors.append("Legacy patch-chain files are present: " + ", ".join(forbidden_present))

    required = {
        "main.py",
        "workspace_v6_acceptance_test.py",
        "verify_release.py",
        "support/transactional_installer.py",
        "support/install_entrypoint.py",
        "support/execution_contract.py",
        "core/analysis_runner.py",
        "core/immutable_execution.py",
        "core/contract_runner.py",
        "engines/contract_review_engine.py",
        "engines/build_engine.py",
        "engines/device_engine.py",
        "engines/verification_engine.py",
        "integrations/ollama_client.py",
        "integrations/model_router.py",
        "support/git_engine.py",
        "support/project_boundary.py",
        "README-FIRST.md",
        "INSTALL_WORKSPACE_V6.cmd",
        "VALIDATE_WORKSPACE_V6.cmd",
    }
    absent_required = sorted(path for path in required if path not in actual)
    if absent_required:
        errors.append("Required v6 files are absent: " + ", ".join(absent_required))

    return {
        "success": not errors,
        "root": str(root),
        "release_version": RELEASE_VERSION,
        "managed_file_count": len(actual),
        "errors": errors,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify AI Engineering Workspace v6 release integrity.")
    parser.add_argument("--root", default=str(Path(__file__).resolve().parent))
    args = parser.parse_args()
    try:
        result = verify(Path(args.root))
    except Exception as error:
        print("RELEASE VERIFICATION: FAIL")
        print(f"{type(error).__name__}: {error}")
        return 1
    if not result["success"]:
        print("RELEASE VERIFICATION: FAIL")
        for error in result["errors"]:
            print("- " + error)
        return 1
    print("RELEASE VERIFICATION: PASS")
    print(f"Release: {result['release_version']}")
    print(f"Managed files: {result['managed_file_count']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
