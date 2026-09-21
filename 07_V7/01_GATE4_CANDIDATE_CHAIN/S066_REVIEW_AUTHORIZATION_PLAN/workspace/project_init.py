"""Deterministic initialization of a new project from a real buildable local template."""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any, Dict, Sequence

from .errors import ContractError, VerificationError
from .io_utils import atomic_write_json, safe_join, sha256_file, utc_now
from .repository import GitRepository, create_isolated_snapshot


def initialize_from_template(
    template_root: Path | str,
    destination_root: Path | str,
    *,
    project_id: str,
    exclude_globs: Sequence[str] = ("**/build/**", "**/.gradle/**", ".gradle/**"),
) -> Dict[str, Any]:
    """Copy a user-approved buildable Android template into a new Git repository.

    This does not fabricate a Gradle wrapper or claim that a template builds. The template
    must already contain real wrapper/plugin/module/manifest/source/resource files.
    """
    template = Path(template_root).resolve()
    destination = Path(destination_root).resolve()
    if not project_id.strip():
        raise ContractError("project_id is required.")
    if not template.is_dir():
        raise ContractError(f"Template root is missing: {template}")
    if destination.exists() and any(destination.iterdir()):
        raise ContractError(f"Destination must be absent or empty: {destination}")

    required_any = ["gradlew.bat", "gradlew"]
    if not any((template / name).is_file() for name in required_any):
        raise ContractError("Template has no Gradle wrapper script; no fake wrapper is generated.")
    if not (template / "settings.gradle.kts").is_file() and not (template / "settings.gradle").is_file():
        raise ContractError("Template has no Gradle settings file.")
    if not (template / "app").is_dir():
        raise ContractError("Template has no app module.")
    manifests = list((template / "app" / "src").glob("*/AndroidManifest.xml"))
    if not manifests:
        raise ContractError("Template app module has no AndroidManifest.xml.")

    snapshot = create_isolated_snapshot(template, destination, exclude_globs=exclude_globs)
    record = {
        "schema": "workspace-v7-new-project-initialization-1",
        "project_id": project_id,
        "template_root": str(template),
        "destination_root": str(destination),
        "template_head": GitRepository(template).inspect().head if (template / ".git").exists() else None,
        "template_copy_baseline_head": snapshot.baseline_commit,
        "copied_files": snapshot.copied_files,
        "copied_bytes": snapshot.copied_bytes,
        "excluded_paths": snapshot.excluded_paths,
        "required_files_verified": {
            "gradle_wrapper": True,
            "settings": True,
            "app_module": True,
            "manifest": True,
        },
        "build_verified": False,
        "created_utc": utc_now(),
    }
    atomic_write_json(destination / ".workspace-v7-initialization.json", record)
    repo = GitRepository(destination)
    repo._run(["add", ".workspace-v7-initialization.json"])
    repo._run(["commit", "-q", "-m", "Record Workspace V7 project initialization", "--no-gpg-sign"])
    result = dict(record)
    result["final_head"] = repo.inspect().head
    return result
