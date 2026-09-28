from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import os
from pathlib import Path
import re
from typing import Dict, Iterable, List, Optional, Sequence, Tuple


class OwnerContractError(RuntimeError):
    pass


@dataclass(frozen=True)
class OwnerContractTarget:
    relative_path: str
    operation: str  # add | modify
    instruction: str


@dataclass(frozen=True)
class OwnerContract:
    goal: str
    project_root: str
    targets: Tuple[OwnerContractTarget, ...]
    evidence: Dict[str, object]
    build_tasks: Tuple[str, ...]
    expected_artifacts: Tuple[str, ...]
    device_required: bool

    @property
    def target_paths(self) -> List[str]:
        return [target.relative_path for target in self.targets]

    @property
    def target_operations(self) -> Dict[str, str]:
        return {
            target.relative_path.replace('\\', '/'): target.operation
            for target in self.targets
        }

    def decision_package(self) -> Dict[str, object]:
        implementation_tasks = []
        for target in self.targets:
            operation = 'create_file' if target.operation == 'add' else 'modify_file'
            implementation_tasks.append(
                {
                    'description': (
                        f"{operation.upper()} {target.relative_path}. "
                        "Apply only the exact owner-approved contract below.\n"
                        + target.instruction.strip()
                    ),
                    'targets': [target.relative_path],
                    'operation': operation,
                    'owner_contract': True,
                }
            )

        build_text = (
            'Run approved Gradle task(s): ' + ', '.join(self.build_tasks)
            if self.build_tasks
            else 'Run the explicitly approved project build and verify its artifacts.'
        )
        verification_plan = [
            build_text
            + ' Complete source-scope, repository-diff, APK integrity, manifest, dex, and desktop checks exactly as specified by the owner contract.'
        ]
        if self.device_required:
            verification_plan.append(
                'Run all approved device/runtime checks in one grouped phone block exactly as specified by the owner contract.'
            )

        return {
            'analysis': {
                'evidence_summary': (
                    'Exact owner-approved target scope was parsed and validated against the current project root. '
                    'Modify targets exist, add targets are absent, and generic evidence ranking was bypassed.'
                ),
                'root_cause': [
                    'The owner supplied a complete bounded implementation contract; open-ended model synthesis is neither required nor permitted.'
                ],
                'risks': [
                    'Incorrect platform metadata handling could display false technical values.',
                    'UI state could leak stale information between selected songs.',
                    'Resource or lifecycle mistakes could cause leaks, hangs, or crashes.',
                ],
                'tradeoffs': [
                    'Deterministic contract compilation removes speculative planning while preserving build and runtime verification gates.'
                ],
                'implementation_strategy': [
                    'Execute each exact ADD or MODIFY target independently using the corresponding owner-approved file contract.',
                    'Reject any source change outside the exact target set.',
                    'Require desktop build and grouped runtime verification before evaluation and learning.',
                ],
                'assumptions': [],
                'unknowns': [],
                'confidence': 'HIGH',
                'evidence_references': [],
            },
            'plan': {
                'summary': 'Deterministic execution of the exact owner-approved implementation contract.',
                'change_required': True,
                'verification_only': False,
                'target_files': self.target_paths,
                'implementation_tasks': implementation_tasks,
                'verification_plan': verification_plan,
                'rollback_plan': [
                    'Restore every modified target to its pre-execution hash.',
                    'Delete every newly created target if execution, build, review, verification, or evaluation fails.',
                    'Restore the pre-build artifact when a failed candidate replaced it.',
                ],
                'risks': [
                    'Platform metadata availability varies by format and Android version.',
                    'Compose state must remain keyed to the selected item.',
                    'Only exact approved target files may change.',
                ],
                'expected_outcome': 'The exact owner-approved feature is implemented, built, verified on desktop and device, evaluated, documented, and committed.',
                'estimated_impact': 'MEDIUM',
                'owner_contract_mode': True,
            },
            'owner_contract': {
                'enabled': True,
                'target_operations': self.target_operations,
                'build_tasks': list(self.build_tasks),
                'expected_artifacts': list(self.expected_artifacts),
                'device_required': self.device_required,
            },
        }


_SCOPE_HEADER = re.compile(r'(?im)^\s*EXACT FILE SCOPE\s*$')
_IMPL_HEADER = re.compile(r'(?im)^\s*EXACT IMPLEMENTATION\s*$')
_SECTION_BOUNDARY = re.compile(r'(?m)^={20,}\s*$')
_PATH_PATTERN = re.compile(r'^[A-Za-z0-9_.()\- /\\]+\.(?:kt|java|xml|kts|gradle|properties|json|md)$', re.I)
_FILE_TOKEN_PATTERN = re.compile(r'\b[A-Za-z_][A-Za-z0-9_.-]*\.(?:kt|java|xml|kts|gradle|properties|json|md)\b')
_BUILD_PATTERN = re.compile(r'(?im)\bgradlew(?:\.bat)?\s+([A-Za-z0-9_:.-]+)')
_ARTIFACT_PATTERN = re.compile(r'(?im)^\s*(?:APK|Expected APK|Expected artifact)\s*:\s*$\s*\n\s*([^\r\n]+\.(?:apk|aab|aar|jar))\s*$')


def is_owner_approved_contract(goal: str) -> bool:
    lower = (goal or '').casefold()
    return all(
        marker in lower
        for marker in (
            'owner approval: granted',
            'exact file scope',
            'exact implementation',
            'goal_achieved',
        )
    )


def _section(text: str, header_pattern: re.Pattern[str]) -> str:
    match = header_pattern.search(text or '')
    if not match:
        return ''
    tail = text[match.end():]
    boundary = _SECTION_BOUNDARY.search(tail)
    if boundary:
        tail = tail[boundary.end():]
    next_boundary = _SECTION_BOUNDARY.search(tail)
    return tail[:next_boundary.start()] if next_boundary else tail


def _safe_relative_path(raw: str) -> str:
    value = str(raw or '').strip().strip('`"\'').replace('\\', '/')
    while value.startswith('./'):
        value = value[2:]
    if not value or Path(value).is_absolute():
        raise OwnerContractError(f'Owner-contract target must be a relative path: {raw!r}')
    normalized = Path(value)
    if any(part in {'', '.', '..'} for part in normalized.parts):
        raise OwnerContractError(f'Unsafe owner-contract target: {raw!r}')
    return '/'.join(normalized.parts)


def parse_owner_contract_scope(goal: str) -> List[Tuple[str, str]]:
    if not is_owner_approved_contract(goal):
        return []
    scope = _section(goal, _SCOPE_HEADER)
    if not scope:
        raise OwnerContractError('EXACT FILE SCOPE section is missing or empty.')

    lines = scope.splitlines()
    operations: List[Tuple[str, str]] = []
    pending: Optional[str] = None

    for raw_line in lines:
        line = raw_line.strip()
        if not line:
            continue
        inline = re.match(r'(?i)^(?:\d+\.\s*)?(ADD|MODIFY)\s*:\s*(.+)$', line)
        if inline:
            operation = inline.group(1).casefold()
            path = inline.group(2).strip()
            if _PATH_PATTERN.match(path):
                operations.append((operation, _safe_relative_path(path)))
                pending = None
            else:
                pending = operation
            continue
        marker = re.match(r'(?i)^(?:\d+\.\s*)?(ADD|MODIFY)\s*:\s*$', line)
        if marker:
            pending = marker.group(1).casefold()
            continue
        if pending and _PATH_PATTERN.match(line):
            operations.append((pending, _safe_relative_path(line)))
            pending = None

    if not operations:
        raise OwnerContractError('No ADD or MODIFY paths were parsed from EXACT FILE SCOPE.')

    seen = set()
    result = []
    for operation, path in operations:
        key = path.casefold()
        if key in seen:
            raise OwnerContractError(f'Duplicate owner-contract target: {path}')
        seen.add(key)
        result.append((operation, path))
    if len(result) > 12:
        raise OwnerContractError('Owner-contract target count exceeds the safe maximum of 12.')
    return result


def owner_contract_target_operations(goal: str) -> Dict[str, str]:
    return {path: operation for operation, path in parse_owner_contract_scope(goal)}


def _implementation_sections(goal: str) -> Dict[str, str]:
    body = _section(goal, _IMPL_HEADER)
    if not body:
        return {}
    pattern = re.compile(
        r'(?ms)^-{10,}\s*\n\s*[A-Z]\.\s+([^\r\n]+)\s*\n-{10,}\s*\n(.*?)(?=^-{10,}\s*\n\s*[A-Z]\.\s+|\Z)'
    )
    result: Dict[str, str] = {}
    for heading, content in pattern.findall(body):
        for token in _FILE_TOKEN_PATTERN.findall(heading):
            result[token.casefold()] = content.strip()
    return result


def _sha256(path: Path) -> str:
    digest = sha256()
    with path.open('rb') as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest().upper()


def _ignored_directory(name: str) -> bool:
    return name.casefold() in {
        '.git', '.gradle', '.idea', 'build', 'generated', '__pycache__',
        'node_modules', '.venv', 'venv', 'workspace_logs',
    }


def _resolve_supporting_files(project_root: Path, goal: str, target_paths: Sequence[str]) -> List[Path]:
    target_names = {Path(path).name.casefold() for path in target_paths}
    requested_names = {
        token.casefold()
        for token in _FILE_TOKEN_PATTERN.findall(goal or '')
        if token.casefold() not in target_names
    }
    if not requested_names:
        return []

    matches: Dict[str, List[Path]] = {name: [] for name in requested_names}
    for current, directories, filenames in os.walk(project_root):
        directories[:] = [name for name in directories if not _ignored_directory(name)]
        for filename in filenames:
            key = filename.casefold()
            if key in matches:
                matches[key].append(Path(current) / filename)

    resolved: List[Path] = []
    for name in sorted(matches):
        candidates = matches[name]
        if len(candidates) == 1:
            resolved.append(candidates[0])
    return resolved


def compile_owner_contract(project_root: str, goal: str) -> OwnerContract:
    if not is_owner_approved_contract(goal):
        raise OwnerContractError('Request is not an exact owner-approved contract.')

    root = Path(project_root).resolve()
    if not root.is_dir():
        raise OwnerContractError(f'Project root does not exist: {root}')

    scope = parse_owner_contract_scope(goal)
    sections = _implementation_sections(goal)
    targets: List[OwnerContractTarget] = []
    evidence_files: List[Dict[str, object]] = []

    for operation, relative in scope:
        absolute = (root / relative).resolve()
        try:
            absolute.relative_to(root)
        except ValueError as error:
            raise OwnerContractError(f'Target escapes project root: {relative}') from error
        if absolute.is_symlink():
            raise OwnerContractError(f'Target is a symbolic link: {relative}')
        if operation == 'modify' and not absolute.is_file():
            raise OwnerContractError(f'MODIFY target does not exist: {relative}')
        if operation == 'add' and absolute.exists():
            raise OwnerContractError(f'ADD target already exists: {relative}')
        basename = Path(relative).name.casefold()
        instruction = sections.get(basename) or _section(goal, _IMPL_HEADER).strip()
        if not instruction:
            raise OwnerContractError(f'No exact implementation contract found for: {relative}')
        targets.append(OwnerContractTarget(relative, operation, instruction))
        if absolute.is_file():
            evidence_files.append(
                {
                    'relative_path': relative,
                    'role': 'modify_target',
                    'sha256': _sha256(absolute),
                    'size_bytes': absolute.stat().st_size,
                    'lines': len(absolute.read_text(encoding='utf-8', errors='replace').splitlines()),
                }
            )
        else:
            evidence_files.append({'relative_path': relative, 'role': 'approved_new_target', 'exists': False})

    supporting = _resolve_supporting_files(root, goal, [target.relative_path for target in targets])
    for path in supporting:
        relative = str(path.relative_to(root)).replace('\\', '/')
        evidence_files.append(
            {
                'relative_path': relative,
                'role': 'owner_named_supporting_source',
                'sha256': _sha256(path),
                'size_bytes': path.stat().st_size,
                'lines': len(path.read_text(encoding='utf-8', errors='replace').splitlines()),
            }
        )

    build_tasks = []
    seen = set()
    for task in _BUILD_PATTERN.findall(goal or ''):
        key = task.casefold()
        if key not in seen:
            seen.add(key)
            build_tasks.append(task)
    artifacts = []
    for value in _ARTIFACT_PATTERN.findall(goal or ''):
        normalized = _safe_relative_path(value.strip())
        if normalized not in artifacts:
            artifacts.append(normalized)

    lower = (goal or '').casefold()
    device_required = any(
        marker in lower
        for marker in (
            'grouped device verification', 'grouped phone block',
            'device/runtime checks', 'phone verification',
        )
    )

    evidence = {
        'goal': goal,
        'files': evidence_files,
        'summary': (
            f'Owner contract validated {len(targets)} exact target(s) and '
            f'{len(supporting)} uniquely resolved supporting source file(s).'
        ),
        'context': '\n'.join(item['relative_path'] for item in evidence_files),
        'adequate': True,
        'adequacy_errors': [],
        'owner_contract_mode': True,
    }
    return OwnerContract(
        goal=goal,
        project_root=str(root),
        targets=tuple(targets),
        evidence=evidence,
        build_tasks=tuple(build_tasks),
        expected_artifacts=tuple(artifacts),
        device_required=device_required,
    )

def owner_contract_model_projection(
    goal: str,
    targets: Sequence[str],
) -> str:
    """Return a compact implementation-model view of an exact owner contract.

    The full owner request remains authoritative for orchestration, verification,
    evaluation, and learning. The implementation model receives only its exact
    target scope, global prohibitions, and the per-file task supplied separately.
    """

    if not is_owner_approved_contract(goal):
        return goal

    normalized_targets = [
        str(value).strip().replace("\\", "/")
        for value in targets
        if str(value).strip()
    ]
    operations = owner_contract_target_operations(goal)
    constraints: List[str] = []
    seen = set()
    for raw in (goal or "").splitlines():
        line = " ".join(raw.strip().split())
        lower = line.casefold()
        if not line:
            continue
        if lower.startswith(("do not ", "no other ", "never ")):
            key = lower
            if key not in seen:
                seen.add(key)
                constraints.append(line)
        if len(constraints) >= 24:
            break

    lines = [
        "OWNER-APPROVED EXACT IMPLEMENTATION CONTRACT",
        "The per-file IMPLEMENTATION TASK is authoritative.",
        "Allowed target operations:",
    ]
    for target in normalized_targets:
        lines.append(
            f"- {operations.get(target, 'modify').upper()}: {target}"
        )
    lines.append("No source file outside the allowed target list may change.")
    if constraints:
        lines.append("Global constraints:")
        lines.extend(f"- {item}" for item in constraints)
    return "\n".join(lines)

