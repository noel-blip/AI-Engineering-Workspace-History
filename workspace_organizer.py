from __future__ import annotations

from support.console import configure_console_output
configure_console_output()

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
import argparse
import ast
import json
import os
import shutil
import subprocess
import sys
import tempfile
from typing import Dict, List, Optional, Sequence, Set, Tuple


LAYOUT_VERSION = "workspace-layout-v3.1-windows-safe-hashes"

CORE_DOCUMENTS: Tuple[str, ...] = (
    "VISION.md",
    "WORKSPACE_SPECIFICATION.md",
    "PROJECT_STATE.md",
    "CHANGELOG.md",
    "KNOWLEDGE_BASE.md",
    "INVESTIGATION_LOG.md",
)

# main.py remains the stable root entry point. Configuration remains at the
# root because the current runtime resolves config.json and models.json from
# the working directory.
MODULE_DESTINATIONS: Dict[str, str] = {
    # Central workflow coordination
    "orchestrator.py": "core/orchestrator.py",
    "execution_engine.py": "core/execution_engine.py",

    # Engineering lifecycle and execution engines
    "investigation_engine.py": "engines/investigation_engine.py",
    "engineering_analysis.py": "engines/engineering_analysis.py",
    "planning_engine.py": "engines/planning_engine.py",
    "review_engine.py": "engines/review_engine.py",
    "implementation_engine.py": "engines/implementation_engine.py",
    "change_engine.py": "engines/change_engine.py",
    "build_engine.py": "engines/build_engine.py",
    "verification_engine.py": "engines/verification_engine.py",
    "evaluation_engine.py": "engines/evaluation_engine.py",
    "learning_engine.py": "engines/learning_engine.py",

    # AI and model integrations
    "openwebui_client.py": "integrations/openwebui_client.py",
    "ai_collaboration.py": "integrations/ai_collaboration.py",
    "model_router.py": "integrations/model_router.py",

    # Project, source, build-task, and Git support
    "project_loader.py": "support/project_loader.py",
    "source_finder.py": "support/source_finder.py",
    "build_task_resolver.py": "support/build_task_resolver.py",
    "git_engine.py": "support/git_engine.py",
}

SPECIAL_DESTINATIONS: Dict[str, str] = {
    "last_project.txt": "runtime/state/last_project.txt",
    "ai_collaboration_before_qwen35_fix.py": (
        "archive/legacy/qwen35_pre_fix/"
        "ai_collaboration_before_qwen35_fix.py"
    ),
    "openwebui_client_before_qwen35_fix.py": (
        "archive/legacy/qwen35_pre_fix/"
        "openwebui_client_before_qwen35_fix.py"
    ),
}

OPTIONAL_DESTINATIONS: Dict[str, str] = {
    "agent_inventory.txt": (
        "workspace_logs/organization/inventory/agent_inventory.txt"
    ),
}

PACKAGE_DIRECTORIES: Tuple[str, ...] = (
    "core",
    "engines",
    "integrations",
    "support",
)

STRUCTURE_DIRECTORIES: Tuple[str, ...] = (
    "runtime/state",
    "archive/legacy/qwen35_pre_fix",
)

PRESERVED_ROOT_FILES: Set[str] = {
    "main.py",
    "config.json",
    "models.json",
    "workspace_organizer.py",
}

PRESERVED_ROOT_DIRECTORIES: Set[str] = {
    "documentation",
    "workspace_logs",
    "__pycache__",
    ".git",
}

REQUIRED_ROOT_FILES: Tuple[str, ...] = (
    "main.py",
    "config.json",
    "models.json",
    *MODULE_DESTINATIONS.keys(),
    *SPECIAL_DESTINATIONS.keys(),
)

IMPORT_MAP: Dict[str, str] = {
    Path(source).stem: (
        Path(destination)
        .with_suffix("")
        .as_posix()
        .replace("/", ".")
    )
    for source, destination in MODULE_DESTINATIONS.items()
}


@dataclass
class FileEvidence:
    relative_path: str
    size_bytes: int
    sha256: str


@dataclass
class OrganizationPlan:
    layout_version: str
    workspace_root: str
    created_utc: str
    required_files_present: bool
    documentation_complete: bool
    missing_required_files: List[str]
    missing_documents: List[str]
    moves: Dict[str, str]
    optional_moves: Dict[str, str]
    import_rewrite_files: List[str]
    state_path_rewrite: str
    preserved_root_files: List[str]
    preserved_root_directories: List[str]
    unknown_root_files: List[str]
    unknown_root_directories: List[str]
    source_evidence: List[FileEvidence]
    blockers: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    plan_path: str = ""


@dataclass
class OrganizationResult:
    success: bool
    organization_id: str
    workspace_root: str
    backup_directory: str
    report_path: str
    manifest_path: str
    moved_files: Dict[str, str]
    rewritten_files: List[str]
    created_packages: List[str]
    compile_verified: bool
    import_verified: bool
    documentation_hashes_preserved: bool
    configuration_hashes_preserved: bool
    cache_directories_removed: int


class WorkspaceOrganizer:
    def __init__(
        self,
        workspace_root: str = ".",
    ):
        self.root = Path(workspace_root).resolve()
        self.logs_root = (
            self.root
            / "workspace_logs"
            / "organization"
        )
        self.logs_root.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def _sha(path: Path) -> str:
        return sha256(path.read_bytes()).hexdigest().upper()

    @staticmethod
    def _utc_stamp(prefix: str) -> str:
        timestamp = datetime.now(
            timezone.utc
        ).strftime("%Y%m%d_%H%M%S_UTC")
        return f"{prefix}_{timestamp}"

    def _ensure_root(self) -> None:
        if not self.root.is_dir():
            raise FileNotFoundError(
                f"Workspace root does not exist: {self.root}"
            )

    @staticmethod
    def _is_inside(
        path: Path,
        parent: Path,
    ) -> bool:
        try:
            path.resolve().relative_to(parent.resolve())
            return True
        except ValueError:
            return False

    def _documentation_paths(self) -> List[Path]:
        root = self.root / "documentation"
        if not root.is_dir():
            return []
        return sorted(
            path
            for path in root.rglob("*.md")
            if path.is_file()
        )

    def _inventory_paths(self) -> List[Path]:
        """Inventory relevant Agent files without traversing generated logs."""

        paths: List[Path] = []
        logs_root = self.root / "workspace_logs"

        for path in self.root.rglob("*"):
            if not path.is_file():
                continue

            if self._is_inside(path, logs_root):
                continue

            if "__pycache__" in path.parts:
                continue

            paths.append(path)

        return sorted(paths)

    def _existing_target_conflicts(self) -> List[str]:
        targets = [
            *MODULE_DESTINATIONS.values(),
            *SPECIAL_DESTINATIONS.values(),
        ]
        targets.extend(
            destination
            for source, destination in OPTIONAL_DESTINATIONS.items()
            if (self.root / source).is_file()
        )

        return sorted(
            target
            for target in targets
            if (self.root / target).exists()
        )

    def inspect(self) -> OrganizationPlan:
        self._ensure_root()

        missing = [
            name
            for name in REQUIRED_ROOT_FILES
            if not (self.root / name).is_file()
        ]

        documentation_root = self.root / "documentation"
        missing_documents = [
            name
            for name in CORE_DOCUMENTS
            if not (documentation_root / name).is_file()
        ]

        conflicts = self._existing_target_conflicts()

        known_root_files = {
            *REQUIRED_ROOT_FILES,
            *PRESERVED_ROOT_FILES,
            *OPTIONAL_DESTINATIONS.keys(),
        }

        unknown_root_files = sorted(
            path.name
            for path in self.root.iterdir()
            if path.is_file()
            and path.name not in known_root_files
            and not path.name.startswith(".")
        )

        unknown_root_directories = sorted(
            path.name
            for path in self.root.iterdir()
            if path.is_dir()
            and path.name not in PRESERVED_ROOT_DIRECTORIES
            and not path.name.startswith(".")
        )

        blockers: List[str] = []
        warnings: List[str] = []

        if missing:
            blockers.append(
                "Required workspace files are missing."
            )

        if missing_documents:
            blockers.append(
                "The permanent documentation set is incomplete."
            )

        if conflicts:
            blockers.append(
                "One or more organization targets already exist."
            )

        if unknown_root_files:
            blockers.append(
                "Unknown root files must be classified before organization."
            )

        if unknown_root_directories:
            blockers.append(
                "Unknown root directories must be classified before "
                "organization."
            )

        optional_moves = {
            source: destination
            for source, destination in OPTIONAL_DESTINATIONS.items()
            if (self.root / source).is_file()
        }

        evidence = [
            FileEvidence(
                relative_path=path.relative_to(self.root).as_posix(),
                size_bytes=path.stat().st_size,
                sha256=self._sha(path),
            )
            for path in self._inventory_paths()
        ]

        rewrite_files = [
            "main.py",
            *sorted(MODULE_DESTINATIONS.keys()),
        ]

        plan = OrganizationPlan(
            layout_version=LAYOUT_VERSION,
            workspace_root=str(self.root),
            created_utc=datetime.now(
                timezone.utc
            ).isoformat(),
            required_files_present=not missing,
            documentation_complete=not missing_documents,
            missing_required_files=missing,
            missing_documents=missing_documents,
            moves={
                **MODULE_DESTINATIONS,
                **SPECIAL_DESTINATIONS,
            },
            optional_moves=optional_moves,
            import_rewrite_files=rewrite_files,
            state_path_rewrite=(
                'LAST_PROJECT_FILE: "last_project.txt" -> '
                '"runtime/state/last_project.txt"'
            ),
            preserved_root_files=sorted(
                PRESERVED_ROOT_FILES
            ),
            preserved_root_directories=sorted(
                PRESERVED_ROOT_DIRECTORIES
            ),
            unknown_root_files=unknown_root_files,
            unknown_root_directories=unknown_root_directories,
            source_evidence=evidence,
            blockers=blockers,
            warnings=warnings,
        )

        plan_id = self._utc_stamp("PLAN")
        plan_path = (
            self.logs_root
            / "plans"
            / f"{plan_id}.json"
        )
        plan_path.parent.mkdir(parents=True, exist_ok=True)
        plan.plan_path = str(plan_path)
        plan_path.write_text(
            json.dumps(
                asdict(plan),
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        return plan

    @staticmethod
    def _line_starts(text: str) -> List[int]:
        starts = [0]
        for index, character in enumerate(text):
            if character == "\n":
                starts.append(index + 1)
        return starts

    @staticmethod
    def _span(
        starts: Sequence[int],
        node: ast.AST,
    ) -> Tuple[int, int]:
        start = starts[node.lineno - 1] + node.col_offset
        end = (
            starts[node.end_lineno - 1]
            + node.end_col_offset
        )
        return start, end

    @staticmethod
    def _render_import(node: ast.Import) -> str:
        aliases = []

        for alias in node.names:
            mapped = IMPORT_MAP.get(alias.name)
            if mapped:
                binding = alias.asname or alias.name
                aliases.append(
                    f"{mapped} as {binding}"
                )
            elif alias.asname:
                aliases.append(
                    f"{alias.name} as {alias.asname}"
                )
            else:
                aliases.append(alias.name)

        return "import " + ", ".join(aliases)

    @staticmethod
    def _render_import_from(
        node: ast.ImportFrom,
    ) -> Optional[str]:
        if node.level:
            return None

        module = node.module or ""
        mapped = IMPORT_MAP.get(module)
        if not mapped:
            return None

        names = []
        for alias in node.names:
            if alias.asname:
                names.append(
                    f"{alias.name} as {alias.asname}"
                )
            else:
                names.append(alias.name)

        return (
            f"from {mapped} import "
            + ", ".join(names)
        )

    @classmethod
    def rewrite_imports(
        cls,
        source_text: str,
        filename: str,
    ) -> Tuple[str, bool]:
        try:
            tree = ast.parse(
                source_text,
                filename=filename,
            )
        except SyntaxError as error:
            raise RuntimeError(
                f"Cannot organize syntactically invalid file "
                f"{filename}: {error}"
            ) from error

        starts = cls._line_starts(source_text)
        replacements: List[Tuple[int, int, str]] = []

        for node in ast.walk(tree):
            replacement: Optional[str] = None

            if isinstance(node, ast.ImportFrom):
                replacement = cls._render_import_from(node)
            elif isinstance(node, ast.Import):
                if any(
                    alias.name in IMPORT_MAP
                    for alias in node.names
                ):
                    replacement = cls._render_import(node)

            if replacement is None:
                continue

            start, end = cls._span(starts, node)
            replacements.append(
                (start, end, replacement)
            )

        if not replacements:
            return source_text, False

        updated = source_text
        for start, end, replacement in sorted(
            replacements,
            reverse=True,
        ):
            updated = (
                updated[:start]
                + replacement
                + updated[end:]
            )

        ast.parse(updated, filename=filename)
        return updated, updated != source_text

    @classmethod
    def rewrite_last_project_path(
        cls,
        source_text: str,
        filename: str = "main.py",
    ) -> Tuple[str, bool]:
        tree = ast.parse(
            source_text,
            filename=filename,
        )
        starts = cls._line_starts(source_text)
        matches: List[ast.Constant] = []

        for node in ast.walk(tree):
            if not isinstance(node, ast.Assign):
                continue

            if not any(
                isinstance(target, ast.Name)
                and target.id == "LAST_PROJECT_FILE"
                for target in node.targets
            ):
                continue

            if (
                isinstance(node.value, ast.Constant)
                and isinstance(node.value.value, str)
            ):
                matches.append(node.value)

        if len(matches) != 1:
            raise RuntimeError(
                "Expected exactly one LAST_PROJECT_FILE string assignment "
                f"in {filename}; found {len(matches)}."
            )

        value = matches[0]
        if value.value not in {
            "last_project.txt",
            "runtime/state/last_project.txt",
        }:
            raise RuntimeError(
                "LAST_PROJECT_FILE has an unexpected value: "
                f"{value.value!r}"
            )

        if value.value == "runtime/state/last_project.txt":
            return source_text, False

        start, end = cls._span(starts, value)
        updated = (
            source_text[:start]
            + repr("runtime/state/last_project.txt")
            + source_text[end:]
        )
        ast.parse(updated, filename=filename)
        return updated, True

    @staticmethod
    def _local_import_targets(
        source_text: str,
        filename: str,
    ) -> Set[str]:
        tree = ast.parse(
            source_text,
            filename=filename,
        )
        targets: Set[str] = set()

        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                if node.level == 0 and node.module:
                    targets.add(node.module)
            elif isinstance(node, ast.Import):
                targets.update(
                    alias.name
                    for alias in node.names
                )

        return targets

    @staticmethod
    def _module_exists(
        root: Path,
        module_name: str,
    ) -> bool:
        parts = module_name.split(".")
        module_file = (
            root.joinpath(*parts).with_suffix(".py")
        )
        package_init = (
            root.joinpath(*parts)
            / "__init__.py"
        )
        return module_file.is_file() or package_init.is_file()

    @classmethod
    def _validate_local_import_graph(
        cls,
        root: Path,
        python_files: Sequence[Path],
    ) -> List[str]:
        local_prefixes = {
            "core",
            "engines",
            "integrations",
            "support",
        }
        errors = []

        for path in python_files:
            text = path.read_text(
                encoding="utf-8"
            )
            for target in cls._local_import_targets(
                text,
                str(path),
            ):
                top = target.split(".", 1)[0]
                if top not in local_prefixes:
                    continue

                if not cls._module_exists(root, target):
                    errors.append(
                        f"{path.relative_to(root)} imports missing "
                        f"local module {target}."
                    )

        return errors

    @staticmethod
    def _package_init_text(
        package_name: str,
    ) -> str:
        return (
            f'"""AI Engineering Workspace '
            f'{package_name} package."""\n'
        )

    def _stage_layout(
        self,
        staging_root: Path,
    ) -> Tuple[
        Dict[str, str],
        List[str],
        List[Path],
        Dict[str, str],
    ]:
        rewritten_files: List[str] = []
        staged_python_files: List[Path] = []
        hashes: Dict[str, str] = {}
        special_hashes: Dict[str, str] = {}

        for package in PACKAGE_DIRECTORIES:
            package_dir = staging_root / package
            package_dir.mkdir(parents=True, exist_ok=True)
            init_path = package_dir / "__init__.py"
            init_path.write_text(
                self._package_init_text(package),
                encoding="utf-8",
            )
            staged_python_files.append(init_path)

        for directory in STRUCTURE_DIRECTORIES:
            (staging_root / directory).mkdir(
                parents=True,
                exist_ok=True,
            )

        main_source = (
            self.root
            / "main.py"
        ).read_text(encoding="utf-8")

        main_updated, import_changed = self.rewrite_imports(
            main_source,
            "main.py",
        )
        main_updated, state_changed = self.rewrite_last_project_path(
            main_updated,
            "main.py",
        )

        staged_main = staging_root / "main.py"
        staged_main.write_text(
            main_updated,
            encoding="utf-8",
        )
        staged_python_files.append(staged_main)
        hashes["main.py"] = self._sha(staged_main)

        if import_changed or state_changed:
            rewritten_files.append("main.py")

        for source_name, destination in (
            MODULE_DESTINATIONS.items()
        ):
            source_path = self.root / source_name
            source_text = source_path.read_text(
                encoding="utf-8"
            )
            updated, changed = self.rewrite_imports(
                source_text,
                source_name,
            )

            destination_path = staging_root / destination
            destination_path.parent.mkdir(
                parents=True,
                exist_ok=True,
            )
            destination_path.write_text(
                updated,
                encoding="utf-8",
            )
            staged_python_files.append(destination_path)
            hashes[destination] = self._sha(
                destination_path
            )

            if changed:
                rewritten_files.append(source_name)

        for config_name in (
            "config.json",
            "models.json",
        ):
            shutil.copy2(
                self.root / config_name,
                staging_root / config_name,
            )

        all_special = dict(SPECIAL_DESTINATIONS)
        all_special.update(
            {
                source: destination
                for source, destination in OPTIONAL_DESTINATIONS.items()
                if (self.root / source).is_file()
            }
        )

        for source_name, destination in all_special.items():
            source = self.root / source_name
            target = staging_root / destination
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
            special_hashes[destination] = self._sha(target)

        return (
            hashes,
            sorted(set(rewritten_files)),
            staged_python_files,
            special_hashes,
        )

    @staticmethod
    def _run_py_compile(
        python_files: Sequence[Path],
        *,
        cwd: Path,
    ) -> Tuple[bool, str]:
        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "py_compile",
                *[str(path) for path in python_files],
            ],
            cwd=str(cwd),
            capture_output=True,
            text=True,
            timeout=180,
        )
        output = (
            result.stdout
            + result.stderr
        ).strip()
        return result.returncode == 0, output

    @staticmethod
    def _run_import_smoke(
        *,
        cwd: Path,
    ) -> Tuple[bool, str]:
        modules = [
            "core.orchestrator",
            "core.execution_engine",
            "engines.investigation_engine",
            "engines.engineering_analysis",
            "engines.planning_engine",
            "engines.review_engine",
            "engines.implementation_engine",
            "engines.change_engine",
            "engines.build_engine",
            "engines.verification_engine",
            "engines.evaluation_engine",
            "engines.learning_engine",
            "integrations.openwebui_client",
            "integrations.ai_collaboration",
            "integrations.model_router",
            "support.project_loader",
            "support.source_finder",
            "support.build_task_resolver",
            "support.git_engine",
            "main",
        ]
        code = (
            "import importlib\n"
            f"modules = {modules!r}\n"
            "for name in modules:\n"
            "    importlib.import_module(name)\n"
            "print('ORGANIZED_IMPORT_SMOKE_PASS')\n"
        )
        result = subprocess.run(
            [sys.executable, "-c", code],
            cwd=str(cwd),
            capture_output=True,
            text=True,
            timeout=180,
        )
        output = (
            result.stdout
            + result.stderr
        ).strip()
        return result.returncode == 0, output

    def _backup(
        self,
        organization_id: str,
        optional_sources: Sequence[str],
    ) -> Tuple[Path, Dict[str, str]]:
        backup_root = (
            self.logs_root
            / "backups"
            / organization_id
        )
        if backup_root.exists():
            raise RuntimeError(
                f"Backup already exists: {backup_root}"
            )
        backup_root.mkdir(parents=True, exist_ok=False)

        source_names = [
            "main.py",
            "config.json",
            "models.json",
            *MODULE_DESTINATIONS.keys(),
            *SPECIAL_DESTINATIONS.keys(),
            *optional_sources,
        ]

        original_hashes: Dict[str, str] = {}
        for source_name in source_names:
            path = self.root / source_name
            if not path.is_file():
                continue

            target = backup_root / source_name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, target)
            original_hashes[source_name] = self._sha(path)

        return backup_root, original_hashes

    @staticmethod
    def _remove_if_exists(path: Path) -> None:
        if path.is_file() or path.is_symlink():
            path.unlink()
        elif path.is_dir():
            shutil.rmtree(path)

    def _restore_from_manifest(
        self,
        manifest: Dict[str, object],
    ) -> None:
        backup_root = Path(
            str(manifest["backup_directory"])
        )
        created_paths = [
            self.root / str(relative)
            for relative in manifest.get(
                "created_paths",
                [],
            )
        ]

        for path in sorted(
            created_paths,
            key=lambda value: len(value.parts),
            reverse=True,
        ):
            self._remove_if_exists(path)

        for relative in manifest.get(
            "original_files",
            [],
        ):
            relative_path = Path(str(relative))
            backup = backup_root / relative_path
            destination = self.root / relative_path
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(backup, destination)

        for directory in (
            *PACKAGE_DIRECTORIES,
            "runtime/state",
            "runtime",
            "archive/legacy/qwen35_pre_fix",
            "archive/legacy",
            "archive",
        ):
            path = self.root / directory
            if path.is_dir():
                try:
                    path.rmdir()
                except OSError:
                    pass

    def _write_manifest(
        self,
        path: Path,
        *,
        organization_id: str,
        backup_root: Path,
        original_hashes: Dict[str, str],
        created_paths: Sequence[str],
        status: str,
    ) -> Dict[str, object]:
        manifest = {
            "layout_version": LAYOUT_VERSION,
            "organization_id": organization_id,
            "workspace_root": str(self.root),
            "backup_directory": str(backup_root),
            "original_files": sorted(original_hashes),
            "original_hashes": original_hashes,
            "created_paths": sorted(
                set(created_paths)
            ),
            "status": status,
            "updated_utc": datetime.now(
                timezone.utc
            ).isoformat(),
        }
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(
                manifest,
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        return manifest

    def _remove_caches(self) -> int:
        caches = sorted(
            {
                path
                for path in self.root.rglob("__pycache__")
                if path.is_dir()
                and not self._is_inside(
                    path,
                    self.root / "workspace_logs",
                )
            },
            key=lambda value: len(value.parts),
            reverse=True,
        )
        removed = 0
        for cache in caches:
            shutil.rmtree(cache, ignore_errors=True)
            removed += 1
        return removed

    def _write_report(
        self,
        *,
        result: OrganizationResult,
        source_hashes: Dict[str, str],
        organized_hashes: Dict[str, str],
        special_hashes: Dict[str, str],
    ) -> None:
        path = Path(result.report_path)
        path.parent.mkdir(parents=True, exist_ok=True)

        lines = [
            "# Complete Agent Folder Organization Report",
            "",
            f"Organization ID: {result.organization_id}",
            f"Layout: {LAYOUT_VERSION}",
            f"Workspace: {result.workspace_root}",
            "",
            "## Verification",
            "",
            f"- Success: {result.success}",
            f"- Compile verification: {result.compile_verified}",
            f"- Import verification: {result.import_verified}",
            (
                "- Documentation hashes preserved: "
                f"{result.documentation_hashes_preserved}"
            ),
            (
                "- Configuration hashes preserved: "
                f"{result.configuration_hashes_preserved}"
            ),
            (
                "- Cache directories removed after verification: "
                f"{result.cache_directories_removed}"
            ),
            f"- Backup: {result.backup_directory}",
            f"- Manifest: {result.manifest_path}",
            "",
            "## Final Layout",
            "",
            "```text",
            "Agent/",
            "├── main.py",
            "├── config.json",
            "├── models.json",
            "├── workspace_organizer.py",
            "├── core/",
            "├── engines/",
            "├── integrations/",
            "├── support/",
            "├── runtime/",
            "│   └── state/last_project.txt",
            "├── archive/",
            "│   └── legacy/qwen35_pre_fix/",
            "├── documentation/",
            "└── workspace_logs/",
            "```",
            "",
            "## Moves",
            "",
        ]

        for source_name, destination in sorted(
            result.moved_files.items()
        ):
            lines.append(
                f"- `{source_name}` → `{destination}`"
            )

        lines.extend(
            [
                "",
                "## Rewritten Files",
                "",
            ]
        )
        lines.extend(
            f"- `{name}`"
            for name in result.rewritten_files
        )

        lines.extend(
            [
                "",
                "## Original Evidence Hashes",
                "",
            ]
        )
        for name, digest in sorted(source_hashes.items()):
            lines.append(f"- `{name}`: `{digest}`")

        lines.extend(
            [
                "",
                "## Organized Code Hashes",
                "",
            ]
        )
        for name, digest in sorted(organized_hashes.items()):
            lines.append(f"- `{name}`: `{digest}`")

        lines.extend(
            [
                "",
                "## Organized State, Archive, and Inventory Hashes",
                "",
            ]
        )
        for name, digest in sorted(special_hashes.items()):
            lines.append(f"- `{name}`: `{digest}`")

        lines.extend(
            [
                "",
                "## Runtime Commands",
                "",
                "```bat",
                "python main.py",
                "python -m engines.learning_engine --help",
                "python -m engines.evaluation_engine --help",
                "```",
                "",
            ]
        )

        path.write_text(
            "\n".join(lines),
            encoding="utf-8",
        )

    def apply(self) -> OrganizationResult:
        plan = self.inspect()
        if plan.blockers:
            details = [
                "Organization is blocked:",
                *[f"- {item}" for item in plan.blockers],
            ]
            if plan.missing_required_files:
                details.append(
                    "- Missing files: "
                    + ", ".join(plan.missing_required_files)
                )
            if plan.missing_documents:
                details.append(
                    "- Missing documents: "
                    + ", ".join(plan.missing_documents)
                )
            if plan.unknown_root_files:
                details.append(
                    "- Unknown files: "
                    + ", ".join(plan.unknown_root_files)
                )
            if plan.unknown_root_directories:
                details.append(
                    "- Unknown directories: "
                    + ", ".join(plan.unknown_root_directories)
                )
            raise RuntimeError("\n".join(details))

        organization_id = self._utc_stamp("ORG")
        source_hashes = {
            evidence.relative_path: evidence.sha256
            for evidence in plan.source_evidence
        }

        document_hashes_before = {
            path.relative_to(self.root).as_posix(): self._sha(path)
            for path in self._documentation_paths()
        }
        configuration_hashes_before = {
            name: self._sha(self.root / name)
            for name in ("config.json", "models.json")
        }

        with tempfile.TemporaryDirectory(
            prefix="agent-organization-stage-"
        ) as temp_dir:
            staging_root = Path(temp_dir)
            (
                organized_hashes,
                rewritten_files,
                staged_python_files,
                special_hashes,
            ) = self._stage_layout(staging_root)

            graph_errors = self._validate_local_import_graph(
                staging_root,
                staged_python_files,
            )
            if graph_errors:
                raise RuntimeError(
                    "Staged local import graph is invalid:\n"
                    + "\n".join(
                        f"- {item}"
                        for item in graph_errors
                    )
                )

            compile_ok, compile_output = self._run_py_compile(
                staged_python_files,
                cwd=staging_root,
            )
            if not compile_ok:
                raise RuntimeError(
                    "Staged compilation failed:\n"
                    + compile_output
                )

            import_ok, import_output = self._run_import_smoke(
                cwd=staging_root,
            )
            if not import_ok:
                raise RuntimeError(
                    "Staged import smoke test failed:\n"
                    + import_output
                )

            optional_sources = sorted(plan.optional_moves)
            backup_root, original_hashes = self._backup(
                organization_id,
                optional_sources,
            )
            manifest_path = (
                self.logs_root
                / "manifests"
                / f"{organization_id}.json"
            )
            report_path = (
                self.logs_root
                / "reports"
                / f"{organization_id}-organization-report.md"
            )

            created_paths: List[str] = []
            manifest = self._write_manifest(
                manifest_path,
                organization_id=organization_id,
                backup_root=backup_root,
                original_hashes=original_hashes,
                created_paths=created_paths,
                status="APPLYING",
            )

            all_moves = {
                **MODULE_DESTINATIONS,
                **SPECIAL_DESTINATIONS,
                **plan.optional_moves,
            }

            try:
                for package in PACKAGE_DIRECTORIES:
                    target_dir = self.root / package
                    target_dir.mkdir(
                        parents=True,
                        exist_ok=False,
                    )
                    created_paths.append(package)

                    init_source = (
                        staging_root
                        / package
                        / "__init__.py"
                    )
                    init_target = (
                        target_dir
                        / "__init__.py"
                    )
                    shutil.copy2(init_source, init_target)
                    created_paths.append(
                        init_target.relative_to(
                            self.root
                        ).as_posix()
                    )

                for directory in STRUCTURE_DIRECTORIES:
                    target_dir = self.root / directory
                    target_dir.mkdir(
                        parents=True,
                        exist_ok=False,
                    )
                    created_paths.append(directory)

                shutil.copy2(
                    staging_root / "main.py",
                    self.root / "main.py",
                )

                for source_name, destination in all_moves.items():
                    source = staging_root / destination
                    target = self.root / destination
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(source, target)
                    created_paths.append(destination)

                for source_name in all_moves:
                    (self.root / source_name).unlink()

                manifest = self._write_manifest(
                    manifest_path,
                    organization_id=organization_id,
                    backup_root=backup_root,
                    original_hashes=original_hashes,
                    created_paths=created_paths,
                    status="VERIFYING",
                )

                actual_python_files = [
                    self.root / "main.py",
                    *[
                        self.root / destination
                        for destination in (
                            MODULE_DESTINATIONS.values()
                        )
                    ],
                    *[
                        self.root
                        / package
                        / "__init__.py"
                        for package in PACKAGE_DIRECTORIES
                    ],
                ]

                graph_errors = self._validate_local_import_graph(
                    self.root,
                    actual_python_files,
                )
                if graph_errors:
                    raise RuntimeError(
                        "Post-organization import graph failed:\n"
                        + "\n".join(
                            f"- {item}"
                            for item in graph_errors
                        )
                    )

                compile_ok, compile_output = self._run_py_compile(
                    actual_python_files,
                    cwd=self.root,
                )
                if not compile_ok:
                    raise RuntimeError(
                        "Post-organization compilation failed:\n"
                        + compile_output
                    )

                import_ok, import_output = self._run_import_smoke(
                    cwd=self.root,
                )
                if not import_ok:
                    raise RuntimeError(
                        "Post-organization import smoke test failed:\n"
                        + import_output
                    )

                actual_hashes = {
                    relative: self._sha(self.root / relative)
                    for relative in organized_hashes
                }
                if actual_hashes != organized_hashes:
                    raise RuntimeError(
                        "Organized code hashes differ from verified "
                        "staging hashes."
                    )

                actual_special_hashes = {
                    relative: self._sha(self.root / relative)
                    for relative in special_hashes
                }
                if actual_special_hashes != special_hashes:
                    raise RuntimeError(
                        "Organized state/archive hashes differ from "
                        "verified staging hashes."
                    )

                document_hashes_after = {
                    path.relative_to(self.root).as_posix(): self._sha(path)
                    for path in self._documentation_paths()
                }
                documentation_preserved = (
                    document_hashes_before
                    == document_hashes_after
                )
                if not documentation_preserved:
                    raise RuntimeError(
                        "Permanent documentation changed during "
                        "folder organization."
                    )

                configuration_hashes_after = {
                    name: self._sha(self.root / name)
                    for name in ("config.json", "models.json")
                }
                configuration_preserved = (
                    configuration_hashes_before
                    == configuration_hashes_after
                )
                if not configuration_preserved:
                    raise RuntimeError(
                        "Configuration changed during folder organization."
                    )

                cache_count = self._remove_caches()

                result = OrganizationResult(
                    success=True,
                    organization_id=organization_id,
                    workspace_root=str(self.root),
                    backup_directory=str(backup_root),
                    report_path=str(report_path),
                    manifest_path=str(manifest_path),
                    moved_files=all_moves,
                    rewritten_files=rewritten_files,
                    created_packages=list(PACKAGE_DIRECTORIES),
                    compile_verified=True,
                    import_verified=True,
                    documentation_hashes_preserved=True,
                    configuration_hashes_preserved=True,
                    cache_directories_removed=cache_count,
                )

                self._write_report(
                    result=result,
                    source_hashes=source_hashes,
                    organized_hashes=actual_hashes,
                    special_hashes=actual_special_hashes,
                )
                self._write_manifest(
                    manifest_path,
                    organization_id=organization_id,
                    backup_root=backup_root,
                    original_hashes=original_hashes,
                    created_paths=created_paths,
                    status="COMPLETE",
                )
                return result

            except Exception:
                self._restore_from_manifest(
                    {
                        **manifest,
                        "created_paths": created_paths,
                    }
                )
                self._write_manifest(
                    manifest_path,
                    organization_id=organization_id,
                    backup_root=backup_root,
                    original_hashes=original_hashes,
                    created_paths=created_paths,
                    status="ROLLED_BACK_AFTER_FAILURE",
                )
                raise

    def rollback(
        self,
        manifest_path: str,
    ) -> None:
        path = Path(manifest_path).resolve()
        if not path.is_file():
            raise FileNotFoundError(
                f"Organization manifest not found: {path}"
            )

        manifest = json.loads(
            path.read_text(encoding="utf-8")
        )
        expected_root = Path(
            str(manifest["workspace_root"])
        ).resolve()
        if expected_root != self.root:
            raise RuntimeError(
                "Manifest belongs to a different workspace root."
            )

        self._restore_from_manifest(manifest)
        manifest["status"] = "ROLLED_BACK_BY_USER"
        manifest["updated_utc"] = datetime.now(
            timezone.utc
        ).isoformat()
        path.write_text(
            json.dumps(
                manifest,
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )

    @staticmethod
    def print_plan(plan: OrganizationPlan) -> None:
        print("=" * 70)
        print("COMPLETE AGENT FOLDER ORGANIZATION PLAN")
        print("=" * 70)
        print(f"Workspace      : {plan.workspace_root}")
        print(
            "Ready          : "
            + ("Yes" if not plan.blockers else "No")
        )
        print(
            "Documentation  : "
            + (
                "Complete"
                if plan.documentation_complete
                else "Incomplete"
            )
        )
        print(f"Plan file      : {plan.plan_path}")
        print()

        print("TARGET LAYOUT")
        print("-" * 70)
        print("Agent/")
        print("├── main.py")
        print("├── config.json")
        print("├── models.json")
        print("├── workspace_organizer.py")
        print("├── core/")
        print("├── engines/")
        print("├── integrations/")
        print("├── support/")
        print("├── runtime/state/")
        print("├── archive/legacy/qwen35_pre_fix/")
        print("├── documentation/")
        print("└── workspace_logs/")
        print()

        print("FILE MOVES")
        print("-" * 70)
        for source, destination in sorted(
            plan.moves.items()
        ):
            print(f"{source} -> {destination}")

        for source, destination in sorted(
            plan.optional_moves.items()
        ):
            print(f"{source} -> {destination}")

        print()
        print("PATH MIGRATION")
        print("-" * 70)
        print(plan.state_path_rewrite)

        print()
        print("PRESERVED")
        print("-" * 70)
        print("documentation/ — hashes must remain unchanged")
        print("workspace_logs/ — existing evidence retained")
        print("config.json and models.json — hashes must remain unchanged")

        print()
        print("CLEANUP")
        print("-" * 70)
        print("__pycache__/ directories are regenerated and removed after tests.")

        if plan.blockers:
            print()
            print("BLOCKERS")
            print("-" * 70)
            for item in plan.blockers:
                print(f"- {item}")
            if plan.missing_required_files:
                print(
                    "- Missing files: "
                    + ", ".join(plan.missing_required_files)
                )
            if plan.missing_documents:
                print(
                    "- Missing documents: "
                    + ", ".join(plan.missing_documents)
                )
            if plan.unknown_root_files:
                print(
                    "- Unknown files: "
                    + ", ".join(plan.unknown_root_files)
                )
            if plan.unknown_root_directories:
                print(
                    "- Unknown directories: "
                    + ", ".join(plan.unknown_root_directories)
                )

    @staticmethod
    def print_result(
        result: OrganizationResult,
    ) -> None:
        print("=" * 70)
        print("COMPLETE AGENT FOLDER ORGANIZATION RESULT")
        print("=" * 70)
        print(f"Success          : {result.success}")
        print(
            f"Organization     : "
            f"{result.organization_id}"
        )
        print(
            f"Files moved      : "
            f"{len(result.moved_files)}"
        )
        print(
            f"Imports/path edits: "
            f"{len(result.rewritten_files)}"
        )
        print(
            f"Compile verified : "
            f"{result.compile_verified}"
        )
        print(
            f"Import verified  : "
            f"{result.import_verified}"
        )
        print(
            "Docs preserved   : "
            f"{result.documentation_hashes_preserved}"
        )
        print(
            "Config preserved : "
            f"{result.configuration_hashes_preserved}"
        )
        print(
            "Caches removed   : "
            f"{result.cache_directories_removed}"
        )
        print(
            f"Backup           : "
            f"{result.backup_directory}"
        )
        print(
            f"Manifest         : "
            f"{result.manifest_path}"
        )
        print(
            f"Report           : "
            f"{result.report_path}"
        )
        print()
        print("Root command remains: python main.py")
        print(
            "Engine CLI example: "
            "python -m engines.learning_engine --help"
        )



PARENT_DOCUMENTATION_CANDIDATES: Tuple[str, ...] = (
    "AI_Engineering_Workspace_Documentation",
    "Documentation",
)

DOCUMENT_NAME_ALIASES: Dict[str, str] = {
    "INESTIGATION_LOG.md": "INVESTIGATION_LOG.md",
}

SAFE_PARENT_ENTRIES: Set[str] = {
    "desktop.ini",
    "Thumbs.db",
    ".DS_Store",
}


class FinalWorkspaceOrganizer(WorkspaceOrganizer):
    """Final organizer for the complete Evidence Collection on Agent folder.

    It organizes the Agent codebase and removes obsolete parent-level
    documentation copies only after:
    - the authoritative Agent/documentation set is complete,
    - every authoritative document contains a Learning Engine managed section,
    - the obsolete set contains only the six expected documents,
    - the obsolete documents are different from the authoritative documents,
    - the obsolete directory is backed up inside workspace_logs.
    """

    def __init__(
        self,
        workspace_root: str = ".",
    ):
        super().__init__(workspace_root)
        self.parent_root = self.root.parent
        self._planned_parent_duplicates: List[str] = []
        self._last_removed_parent_duplicates: List[str] = []

    @staticmethod
    def _canonical_document_name(name: str) -> str:
        return DOCUMENT_NAME_ALIASES.get(
            name,
            name,
        )

    def _authoritative_document_state(
        self,
    ) -> Tuple[Dict[str, Path], List[str]]:
        documentation_root = self.root / "documentation"
        records: Dict[str, Path] = {}
        errors: List[str] = []

        for canonical_name in CORE_DOCUMENTS:
            path = documentation_root / canonical_name
            if not path.is_file():
                errors.append(
                    f"Missing authoritative document: {path}"
                )
                continue

            content = path.read_text(
                encoding="utf-8-sig",
            )
            if "AI_WORKSPACE_MANAGED_START" not in content:
                errors.append(
                    f"Authoritative document has no verified Learning "
                    f"Engine managed section: {canonical_name}"
                )
            records[canonical_name] = path

        return records, errors

    def _inspect_parent_duplicate(
        self,
        candidate: Path,
        authoritative: Dict[str, Path],
    ) -> Tuple[bool, List[str]]:
        errors: List[str] = []

        if not candidate.is_dir():
            return False, errors

        files = sorted(
            path
            for path in candidate.rglob("*")
            if path.is_file()
        )
        directories = sorted(
            path
            for path in candidate.rglob("*")
            if path.is_dir()
        )

        if directories:
            errors.append(
                f"{candidate.name} contains nested directories and "
                "cannot be deleted automatically."
            )

        mapped: Dict[str, Path] = {}
        for path in files:
            if path.parent != candidate:
                errors.append(
                    f"{candidate.name} contains nested file: "
                    f"{path.relative_to(candidate)}"
                )
                continue

            canonical = self._canonical_document_name(
                path.name
            )
            if canonical not in CORE_DOCUMENTS:
                errors.append(
                    f"{candidate.name} contains unexpected file: "
                    f"{path.name}"
                )
                continue

            if canonical in mapped:
                errors.append(
                    f"{candidate.name} contains duplicate identity: "
                    f"{canonical}"
                )
                continue

            mapped[canonical] = path

        missing = sorted(
            set(CORE_DOCUMENTS).difference(mapped)
        )
        if missing:
            errors.append(
                f"{candidate.name} is missing documents: "
                + ", ".join(missing)
            )

        if errors:
            return False, errors

        identical: List[str] = []
        newer_or_equal: List[str] = []

        for canonical in CORE_DOCUMENTS:
            active_path = authoritative[canonical]
            old_path = mapped[canonical]

            if self._sha(active_path) == self._sha(old_path):
                identical.append(canonical)

            if old_path.stat().st_mtime >= active_path.stat().st_mtime:
                newer_or_equal.append(canonical)

        if identical:
            errors.append(
                f"{candidate.name} contains documents identical to the "
                "authoritative set, so its obsolete status is ambiguous: "
                + ", ".join(sorted(identical))
            )

        if newer_or_equal:
            errors.append(
                f"{candidate.name} contains documents not older than the "
                "authoritative Agent/documentation files: "
                + ", ".join(sorted(newer_or_equal))
            )

        return not errors, errors

    def _inspect_parent_root(
        self,
    ) -> Tuple[List[str], List[str], List[str]]:
        authoritative, errors = (
            self._authoritative_document_state()
        )
        duplicate_names: List[str] = []

        if not errors:
            for name in PARENT_DOCUMENTATION_CANDIDATES:
                candidate = self.parent_root / name
                valid, candidate_errors = (
                    self._inspect_parent_duplicate(
                        candidate,
                        authoritative,
                    )
                )
                errors.extend(candidate_errors)
                if valid:
                    duplicate_names.append(name)

        allowed_names = {
            self.root.name,
            *PARENT_DOCUMENTATION_CANDIDATES,
            *SAFE_PARENT_ENTRIES,
        }
        unknown_entries = sorted(
            path.name
            for path in self.parent_root.iterdir()
            if path.name not in allowed_names
            and not path.name.startswith(".")
        )

        if unknown_entries:
            errors.append(
                "Unclassified entries exist in the parent "
                "Evidence Collection on Agent folder: "
                + ", ".join(unknown_entries)
            )

        warnings = [
            (
                f"Verified obsolete parent documentation scheduled for "
                f"backup and deletion: {name}"
            )
            for name in duplicate_names
        ]

        return duplicate_names, errors, warnings

    def _rewrite_plan_file(
        self,
        plan: OrganizationPlan,
    ) -> None:
        Path(plan.plan_path).write_text(
            json.dumps(
                asdict(plan),
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )

    def inspect(self) -> OrganizationPlan:
        plan = super().inspect()
        duplicates, parent_errors, parent_warnings = (
            self._inspect_parent_root()
        )
        self._planned_parent_duplicates = duplicates

        for error in parent_errors:
            if error not in plan.blockers:
                plan.blockers.append(error)

        for warning in parent_warnings:
            if warning not in plan.warnings:
                plan.warnings.append(warning)

        if not duplicates and not parent_errors:
            plan.warnings.append(
                "No obsolete parent-level documentation folder exists."
            )

        self._rewrite_plan_file(plan)
        return plan

    def _backup_parent_duplicates(
        self,
        backup_root: Path,
        duplicate_names: Sequence[str],
    ) -> Dict[str, str]:
        backup_map: Dict[str, str] = {}
        parent_backup_root = (
            backup_root
            / "parent_obsolete_documentation"
        )
        parent_backup_root.mkdir(
            parents=True,
            exist_ok=True,
        )

        for name in duplicate_names:
            source = self.parent_root / name
            destination = parent_backup_root / name

            if destination.exists():
                raise RuntimeError(
                    f"Parent duplicate backup already exists: "
                    f"{destination}"
                )

            shutil.copytree(
                source,
                destination,
                copy_function=shutil.copy2,
            )
            backup_map[name] = str(destination)

        return backup_map

    def _delete_parent_duplicates(
        self,
        duplicate_names: Sequence[str],
    ) -> None:
        for name in duplicate_names:
            path = self.parent_root / name
            if path.exists():
                shutil.rmtree(path)

        remaining = [
            name
            for name in duplicate_names
            if (self.parent_root / name).exists()
        ]
        if remaining:
            raise RuntimeError(
                "Failed to delete obsolete parent documentation: "
                + ", ".join(remaining)
            )

    def _restore_parent_duplicates(
        self,
        backup_map: Dict[str, str],
    ) -> None:
        for name, backup_value in backup_map.items():
            backup = Path(backup_value)
            destination = self.parent_root / name

            if destination.exists():
                shutil.rmtree(destination)

            shutil.copytree(
                backup,
                destination,
                copy_function=shutil.copy2,
            )

    @staticmethod
    def _extend_manifest(
        manifest_path: Path,
        *,
        parent_root: Path,
        duplicate_names: Sequence[str],
        backup_map: Dict[str, str],
        status: str,
    ) -> None:
        manifest = json.loads(
            manifest_path.read_text(
                encoding="utf-8"
            )
        )
        manifest.update(
            {
                "parent_workspace_root": str(parent_root),
                "removed_parent_documentation": list(
                    duplicate_names
                ),
                "parent_documentation_backups": backup_map,
                "status": status,
                "updated_utc": datetime.now(
                    timezone.utc
                ).isoformat(),
            }
        )
        manifest_path.write_text(
            json.dumps(
                manifest,
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )

    @staticmethod
    def _extend_report(
        report_path: Path,
        *,
        parent_root: Path,
        duplicate_names: Sequence[str],
        backup_map: Dict[str, str],
    ) -> None:
        lines = [
            "",
            "## Parent Folder Cleanup",
            "",
            f"Parent root: `{parent_root}`",
            "",
        ]

        if duplicate_names:
            lines.append(
                "The following obsolete documentation copies were "
                "verified, backed up, and deleted:"
            )
            lines.append("")
            for name in duplicate_names:
                lines.append(
                    f"- `{name}` → backup `{backup_map[name]}`"
                )
        else:
            lines.append(
                "No obsolete parent-level documentation copies existed."
            )

        lines.extend(
            [
                "",
                "The authoritative documentation remains:",
                "",
                "`Agent/documentation/`",
                "",
            ]
        )

        with report_path.open(
            "a",
            encoding="utf-8",
        ) as report:
            report.write("\n".join(lines))

    def apply(self) -> OrganizationResult:
        print("[1/4] Validating complete parent and Agent workspace...")
        plan = self.inspect()
        if plan.blockers:
            raise RuntimeError(
                "Final organization is blocked:\n"
                + "\n".join(
                    f"- {item}"
                    for item in plan.blockers
                )
            )

        duplicate_names = list(
            self._planned_parent_duplicates
        )

        print(
            "[2/4] Staging, compiling, import-testing, backing up, "
            "and organizing Agent..."
        )
        result = super().apply()
        print("[3/4] Agent organization and hashes verified.")
        backup_map: Dict[str, str] = {}

        try:
            print(
                "[4/4] Finalizing parent cleanup, manifest, and report..."
            )
            backup_root = Path(
                result.backup_directory
            )
            manifest_path = Path(
                result.manifest_path
            )
            report_path = Path(
                result.report_path
            )

            backup_map = self._backup_parent_duplicates(
                backup_root,
                duplicate_names,
            )
            self._delete_parent_duplicates(
                duplicate_names
            )

            self._extend_manifest(
                manifest_path,
                parent_root=self.parent_root,
                duplicate_names=duplicate_names,
                backup_map=backup_map,
                status="COMPLETE_PARENT_AND_AGENT",
            )
            self._extend_report(
                report_path,
                parent_root=self.parent_root,
                duplicate_names=duplicate_names,
                backup_map=backup_map,
            )
            self._last_removed_parent_duplicates = (
                duplicate_names
            )
            return result

        except Exception:
            if backup_map:
                self._restore_parent_duplicates(
                    backup_map
                )

            WorkspaceOrganizer.rollback(
                self,
                result.manifest_path,
            )
            raise

    def rollback(
        self,
        manifest_path: str,
    ) -> None:
        path = Path(manifest_path).resolve()
        if not path.is_file():
            raise FileNotFoundError(
                f"Organization manifest not found: {path}"
            )

        manifest = json.loads(
            path.read_text(
                encoding="utf-8"
            )
        )
        backup_map = {
            str(name): str(value)
            for name, value in manifest.get(
                "parent_documentation_backups",
                {},
            ).items()
        }

        WorkspaceOrganizer.rollback(
            self,
            manifest_path,
        )

        if backup_map:
            self._restore_parent_duplicates(
                backup_map
            )

        refreshed = json.loads(
            path.read_text(
                encoding="utf-8"
            )
        )
        refreshed["status"] = (
            "ROLLED_BACK_PARENT_AND_AGENT"
        )
        refreshed["updated_utc"] = datetime.now(
            timezone.utc
        ).isoformat()
        path.write_text(
            json.dumps(
                refreshed,
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )

    def print_plan(
        self,
        plan: OrganizationPlan,
    ) -> None:
        WorkspaceOrganizer.print_plan(plan)
        print()
        print("PARENT FOLDER CLEANUP")
        print("-" * 70)
        if self._planned_parent_duplicates:
            for name in self._planned_parent_duplicates:
                print(
                    f"{name}/ -> backed up, then deleted"
                )
        else:
            print(
                "No obsolete parent documentation folder scheduled."
            )
        print()
        print(
            "Authoritative documentation: "
            "Agent/documentation/"
        )

    def print_result(
        self,
        result: OrganizationResult,
    ) -> None:
        WorkspaceOrganizer.print_result(result)
        print()
        print("PARENT CLEANUP")
        print("-" * 70)
        if self._last_removed_parent_duplicates:
            for name in (
                self._last_removed_parent_duplicates
            ):
                print(
                    f"Deleted obsolete folder after backup: {name}"
                )
        else:
            print(
                "No obsolete parent documentation folder existed."
            )
        print(
            "Authoritative documentation remains: "
            "Agent/documentation/"
        )


def _main() -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Safely organize the complete Evidence Collection on Agent "
            "workspace, including Agent code and obsolete parent "
            "documentation cleanup."
        )
    )
    parser.add_argument(
        "--workspace",
        default=".",
        help="Agent workspace root. Defaults to current directory.",
    )
    group = parser.add_mutually_exclusive_group(
        required=True
    )
    group.add_argument(
        "--plan",
        action="store_true",
        help=(
            "Recursively inventory the Agent folder and print the "
            "complete proposed layout without modifying anything."
        ),
    )
    group.add_argument(
        "--apply",
        action="store_true",
        help=(
            "Back up, stage, validate, organize, compile, import-test, "
            "hash-verify, and clean the Agent folder."
        ),
    )
    group.add_argument(
        "--rollback",
        metavar="MANIFEST",
        help=(
            "Restore the original flat Agent layout using a prior "
            "organization manifest."
        ),
    )
    args = parser.parse_args()

    organizer = FinalWorkspaceOrganizer(args.workspace)

    if args.plan:
        plan = organizer.inspect()
        organizer.print_plan(plan)
        return 0 if not plan.blockers else 1

    if args.apply:
        result = organizer.apply()
        organizer.print_result(result)
        return 0

    organizer.rollback(args.rollback)
    print("Workspace organization rollback complete.")
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
