from dataclasses import dataclass, field
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
import re
from typing import Any, Dict, List, Optional, Sequence

from engines.change_engine import ChangeEngine
from support.owner_contract import owner_contract_model_projection
from support.strict_policy import (
    deterministic_implementation_contract,
    fail_closed_message,
    StrictPolicyViolation,
)


@dataclass
class ImplementationPatch:
    model: str
    changes: List[Dict[str, Any]] = field(default_factory=list)
    attempts: int = 1
    no_change_reason: str = ""


class ImplementationEngine:
    """Generate exact, evidence-bound source patches through the model router."""

    MAX_TARGETS = 3
    MAX_CHANGES = 6
    MAX_OUTPUT_TOKENS = 1800
    CONTEXT_WINDOW = 8192
    RETRY_CONTEXT_WINDOW = 12288
    CONTEXT_RADIUS = 55
    IMPORT_LINES = 120
    FALLBACK_LINES = 220

    WORD_PATTERN = re.compile(r"[A-Za-z_][A-Za-z0-9_]{2,}")

    def __init__(
        self,
        client,
        model_router,
        *,
        max_attempts: int = 2,
        logs_dir: Optional[str] = None,
    ):
        self.client = client
        self.model_router = model_router
        self.max_attempts = max(1, max_attempts)
        self.logs_dir = (
            Path(logs_dir).resolve()
            if logs_dir
            else (
                Path.cwd()
                / "workspace_logs"
                / "implementation"
            ).resolve()
        )
        self.logs_dir.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def _extract_json_object(text: str) -> Dict[str, Any]:
        decoder = json.JSONDecoder()
        for index, character in enumerate(text):
            if character != "{":
                continue
            try:
                value, _ = decoder.raw_decode(text[index:])
            except json.JSONDecodeError:
                continue
            if isinstance(value, dict):
                return value
        raise ValueError("Implementation model response contained no JSON object.")

    @staticmethod
    def _safe_target(project_root: Path, relative_path: str) -> Path:
        target = (project_root / relative_path).resolve()
        try:
            target.relative_to(project_root)
        except ValueError as error:
            raise ValueError(
                f"Implementation target escapes project root: {relative_path}"
            ) from error
        if target.is_symlink():
            raise ValueError(
                f"Implementation target is a symbolic link: {relative_path}"
            )
        if not target.is_file():
            raise FileNotFoundError(
                f"Implementation target does not exist: {relative_path}"
            )
        return target

    @staticmethod
    def _file_hash(path: Path) -> str:
        return sha256(path.read_bytes()).hexdigest().upper()

    @staticmethod
    def _detect_newline(data: bytes) -> str:
        if b"\r\n" in data:
            return "\r\n"
        if b"\n" in data:
            return "\n"
        if b"\r" in data:
            return "\r"
        return "\n"

    @staticmethod
    def _normalize_line_endings(text: str, newline: str) -> str:
        normalized = (
            text.replace("\r\n", "\n")
            .replace("\r", "\n")
        )
        return normalized.replace("\n", newline)

    @staticmethod
    def _strip_source_line_prefixes(text: str) -> str:
        """Remove accidental `L0042 | ` prefixes copied from source context."""

        lines = text.splitlines(keepends=True)
        non_empty = [line for line in lines if line.strip()]

        if not non_empty:
            return text

        pattern = re.compile(r"^L\d{4,}\s+\|\s?")
        if not all(
            pattern.match(line.rstrip("\r\n"))
            for line in non_empty
        ):
            return text

        cleaned = []
        for line in lines:
            ending = ""
            body = line

            if body.endswith("\r\n"):
                body = body[:-2]
                ending = "\r\n"
            elif body.endswith("\n") or body.endswith("\r"):
                ending = body[-1]
                body = body[:-1]

            cleaned.append(
                pattern.sub("", body, count=1) + ending
            )

        return "".join(cleaned)

    @staticmethod
    def _line_without_ending(line: str) -> str:
        return line.rstrip("\r\n")

    @staticmethod
    def _ensure_trailing_newline(
        text: str,
        newline: str,
    ) -> str:
        if text.endswith(("\r\n", "\n", "\r")):
            return text
        return text + newline

    @classmethod
    def _unique_line_context_change(
        cls,
        source_text: str,
        *,
        line_number: int,
        expected_line: str,
        insert_text: str,
        operation: str,
        newline: str,
    ) -> tuple[str, str]:
        lines = source_text.splitlines(keepends=True)

        if not 1 <= line_number <= len(lines):
            raise ValueError(
                f"line_number is outside the file: {line_number}"
            )

        target_index = line_number - 1
        actual_line = cls._line_without_ending(
            lines[target_index]
        )
        expected = cls._strip_source_line_prefixes(
            expected_line
        ).rstrip("\r\n")

        if expected != actual_line:
            if expected.strip() != actual_line.strip():
                raise ValueError(
                    "expected_line does not match current source at "
                    f"line {line_number}. Actual: {actual_line!r}"
                )

        normalized_insert = cls._normalize_line_endings(
            cls._strip_source_line_prefixes(insert_text),
            newline,
        )
        normalized_insert = cls._ensure_trailing_newline(
            normalized_insert,
            newline,
        )

        for radius in range(0, 81):
            start = max(0, target_index - radius)
            end = min(len(lines), target_index + radius + 1)
            old_text = "".join(lines[start:end])

            if source_text.count(old_text) != 1:
                continue

            replacement_lines = list(lines[start:end])
            relative_index = target_index - start

            if operation == "insert_before_line":
                replacement_lines.insert(
                    relative_index,
                    normalized_insert,
                )
            elif operation == "insert_after_line":
                replacement_lines.insert(
                    relative_index + 1,
                    normalized_insert,
                )
            else:
                raise ValueError(
                    f"Unsupported insertion operation: {operation}"
                )

            return old_text, "".join(replacement_lines)

        raise ValueError(
            "Could not derive a unique source context around "
            f"line {line_number}."
        )

    def _write_attempt_log(
        self,
        *,
        task_id: str,
        attempt: int,
        model: str,
        response: Dict[str, Any],
        validation_errors: List[str],
    ) -> str:
        timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        safe_task_id = re.sub(
            r"[^A-Za-z0-9_.-]+",
            "-",
            task_id or "task",
        )
        path = self.logs_dir / (
            f"{timestamp}-{safe_task_id}-attempt-{attempt}.json"
        )
        path.write_text(
            json.dumps(
                {
                    "model": model,
                    "attempt": attempt,
                    "response": response,
                    "validation_errors": validation_errors,
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        return str(path)

    @classmethod
    def _keywords(cls, text: str) -> List[str]:
        stop_words = {
            "add", "apply", "change", "code", "debug", "file",
            "implementation", "modify", "smallest", "source",
            "statement", "task", "the", "this", "when", "with",
        }
        result: List[str] = []
        for match in cls.WORD_PATTERN.findall(text or ""):
            word = match.lower()
            if word in stop_words or word in result:
                continue
            result.append(word)
        return result[:12]

    @staticmethod
    def _merge_ranges(
        ranges: Sequence[tuple[int, int]],
    ) -> List[tuple[int, int]]:
        merged: List[tuple[int, int]] = []
        for start, end in sorted(ranges):
            if not merged or start > merged[-1][1] + 1:
                merged.append((start, end))
                continue
            old_start, old_end = merged[-1]
            merged[-1] = (old_start, max(old_end, end))
        return merged

    def _focused_ranges(
        self,
        lines: List[str],
        task_description: str,
        payload: Dict[str, Any],
    ) -> List[tuple[int, int]]:
        ranges: List[tuple[int, int]] = []
        if lines:
            ranges.append((1, min(len(lines), self.IMPORT_LINES)))

        requested_line = payload.get("line_number")
        try:
            line_number = int(requested_line)
        except (TypeError, ValueError):
            line_number = 0

        if 1 <= line_number <= len(lines):
            ranges.append(
                (
                    max(1, line_number - self.CONTEXT_RADIUS),
                    min(len(lines), line_number + self.CONTEXT_RADIUS),
                )
            )

        keywords = self._keywords(task_description)
        matched_lines: List[int] = []
        for index, line in enumerate(lines, start=1):
            lower = line.lower()
            if any(keyword in lower for keyword in keywords):
                matched_lines.append(index)
            if len(matched_lines) >= 4:
                break

        for matched_line in matched_lines:
            ranges.append(
                (
                    max(1, matched_line - self.CONTEXT_RADIUS),
                    min(len(lines), matched_line + self.CONTEXT_RADIUS),
                )
            )

        if len(ranges) == 1 and lines:
            ranges.append((1, min(len(lines), self.FALLBACK_LINES)))

        return self._merge_ranges(ranges)

    def _source_context(
        self,
        project_root: Path,
        relative_path: str,
        task_description: str,
        payload: Dict[str, Any],
    ) -> str:
        target = self._safe_target(project_root, relative_path)
        data = target.read_bytes()
        if b"\x00" in data:
            raise ValueError(
                f"Implementation target appears binary: {relative_path}"
            )

        text = data.decode("utf-8")
        lines = text.splitlines()
        ranges = self._focused_ranges(lines, task_description, payload)
        sections = [
            f"TARGET: {relative_path}",
            f"SHA256: {self._file_hash(target)}",
            f"TOTAL_LINES: {len(lines)}",
        ]

        for start, end in ranges:
            sections.append(f"\n[LINES {start}-{end}]")
            for line_number in range(start, end + 1):
                sections.append(
                    f"L{line_number:04d} | {lines[line_number - 1]}"
                )

        return "\n".join(sections)

    @staticmethod
    def _schema() -> Dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "changes": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "relative_path": {"type": "string"},
                            "operation": {
                                "type": "string",
                                "enum": [
                                    "replace_exact",
                                    "insert_before_line",
                                    "insert_after_line",
                                    "create_file",
                                ],
                            },
                            "old_text": {"type": "string"},
                            "new_text": {"type": "string"},
                            "line_number": {
                                "type": "integer",
                                "minimum": 1,
                            },
                            "expected_line": {"type": "string"},
                            "insert_text": {"type": "string"},
                            "expected_occurrences": {
                                "type": "integer",
                                "minimum": 1,
                            },
                        },
                        "required": [
                            "relative_path",
                            "operation",
                        ],
                    },
                    "minItems": 1,
                }
            },
            "required": ["changes"],
        }


    def _build_prompt(
        self,
        goal: str,
        task_description: str,
        targets: List[str],
        source_sections: List[str],
        validation_feedback: str = "",
        previous_response: Optional[Dict[str, Any]] = None,
    ) -> str:
        prompt = (
            "Create the smallest exact source patch for one approved "
            "implementation task.\n\n"
            f"ENGINEERING GOAL\n{goal}\n\n"
            f"IMPLEMENTATION TASK\n{task_description}\n\n"
            "ALLOWED TARGETS\n"
            + "\n".join(f"- {target}" for target in targets)
            + "\n\nFOCUSED CURRENT SOURCE\n"
            + "\n\n".join(source_sections)
            + """

Return exactly one JSON object.

For inserting new code, strongly prefer:
{
  "changes": [
    {
      "relative_path": "one allowed target",
      "operation": "insert_before_line",
      "line_number": 462,
      "expected_line": "verbatim content of L0462 without the L0462 prefix",
      "insert_text": "complete code to insert with correct indentation"
    }
  ]
}

For creating an approved new file, use:
{
  "changes": [
    {
      "relative_path": "one allowed ADD target",
      "operation": "create_file",
      "new_text": "complete UTF-8 file content"
    }
  ]
}

For replacing existing code, use:
{
  "changes": [
    {
      "relative_path": "one allowed target",
      "operation": "replace_exact",
      "old_text": "verbatim current text copied from supplied source",
      "new_text": "complete replacement text",
      "expected_occurrences": 1
    }
  ]
}

Rules:
- Produce only the smallest change required by the implementation task.
- Use create_file only for an approved ADD target that is currently absent.
- Use only allowed target paths.
- Use insert_before_line or insert_after_line for pure insertions.
- line_number must refer to a supplied L#### source line.
- expected_line must contain only that source line's code, not `L#### |`.
- For replace_exact, old_text must be verbatim current source.
- Preserve indentation and unrelated code.
- Do not assume imports exist. Add a validated import or use a fully
  qualified API name when required.
- Do not return a diff, Markdown, commentary, or shell commands.
- Do not add build, Git, ADB, verification, or documentation work.
- Never invent APIs or code that is not justified by current source.
"""
        )

        if validation_feedback:
            prompt += (
                "\nThe previous patch failed deterministic validation.\n"
                "Correct only these errors:\n"
                + validation_feedback
            )

        if previous_response is not None:
            prompt += (
                "\n\nPREVIOUS INVALID JSON\n"
                + json.dumps(
                    previous_response,
                    ensure_ascii=False,
                    separators=(",", ":"),
                )
            )

        return prompt

    def _validate_changes(
        self,
        project_root: Path,
        allowed_targets: List[str],
        response: Dict[str, Any],
    ) -> tuple[List[Dict[str, Any]], List[str]]:
        errors: List[str] = []
        changes = response.get("changes")
        if not isinstance(changes, list) or not changes:
            return [], ["changes must be a non-empty list."]

        if len(changes) > self.MAX_CHANGES:
            errors.append(f"changes exceeds maximum of {self.MAX_CHANGES}.")

        allowed = {
            target.replace("\\", "/"): target
            for target in allowed_targets
        }
        change_engine = ChangeEngine(str(project_root))
        normalized_changes: List[Dict[str, Any]] = []

        for index, change in enumerate(changes, start=1):
            if not isinstance(change, dict):
                errors.append(f"Change {index} is not an object.")
                continue

            path_key = str(
                change.get("relative_path", "")
            ).strip().replace("\\", "/")
            canonical_path = allowed.get(path_key)
            if canonical_path is None:
                errors.append(
                    f"Change {index} uses an unauthorized target: "
                    f"{path_key or '[empty]'}"
                )
                continue

            operation = str(
                change.get("operation", "replace_exact")
            ).strip()

            try:
                if operation == "create_file":
                    candidate = (project_root / canonical_path).resolve()
                    try:
                        candidate.relative_to(project_root)
                    except ValueError as error:
                        raise ValueError(
                            f"Implementation target escapes project root: {canonical_path}"
                        ) from error
                    if candidate.exists():
                        raise FileExistsError(
                            f"create_file target already exists: {canonical_path}"
                        )
                    new_text = change.get("new_text")
                    if not isinstance(new_text, str) or not new_text.strip():
                        raise ValueError("new_text is required for create_file.")
                    new_text = self._normalize_line_endings(
                        self._strip_source_line_prefixes(new_text), "\n"
                    )
                    change_engine.create_text(
                        canonical_path, new_text, dry_run=True
                    )
                    details = {"sha256": "ABSENT"}
                    old_text = ""
                    occurrences = 1
                else:
                    target = self._safe_target(
                        project_root,
                        canonical_path,
                    )
                    target_bytes = target.read_bytes()
                    source_text = target_bytes.decode("utf-8")
                    newline = self._detect_newline(target_bytes)

                if operation == "replace_exact":
                    old_text = change.get("old_text")
                    new_text = change.get("new_text")

                    if not isinstance(old_text, str) or not old_text:
                        raise ValueError("old_text is empty.")
                    if not isinstance(new_text, str):
                        raise ValueError("new_text is invalid.")

                    old_text = self._normalize_line_endings(
                        self._strip_source_line_prefixes(old_text),
                        newline,
                    )
                    new_text = self._normalize_line_endings(
                        self._strip_source_line_prefixes(new_text),
                        newline,
                    )

                    if old_text == new_text:
                        raise ValueError(
                            "replacement does not alter the source."
                        )

                    occurrences = int(
                        change.get("expected_occurrences", 1)
                    )
                elif operation in {
                    "insert_before_line",
                    "insert_after_line",
                }:
                    line_number = int(change.get("line_number", 0))
                    expected_line = change.get("expected_line")
                    insert_text = change.get("insert_text")

                    if not isinstance(expected_line, str):
                        raise ValueError(
                            "expected_line is required for insertion."
                        )
                    if not isinstance(insert_text, str) or not insert_text:
                        raise ValueError(
                            "insert_text is required for insertion."
                        )

                    old_text, new_text = (
                        self._unique_line_context_change(
                            source_text,
                            line_number=line_number,
                            expected_line=expected_line,
                            insert_text=insert_text,
                            operation=operation,
                            newline=newline,
                        )
                    )
                    occurrences = 1
                elif operation != "create_file":
                    raise ValueError(
                        f"unsupported operation: {operation}"
                    )

                if operation != "create_file":
                    details = change_engine.inspect(canonical_path)
                    change_engine.replace_exact(
                        canonical_path,
                        old_text,
                        new_text,
                        expected_sha256=details["sha256"],
                        expected_occurrences=occurrences,
                        dry_run=True,
                    )
            except Exception as error:
                errors.append(f"Change {index}: {error}")
                continue

            normalized_changes.append(
                {
                    "relative_path": canonical_path,
                    "operation": operation,
                    "old_text": old_text,
                    "new_text": new_text,
                    "expected_sha256": details["sha256"],
                    "expected_occurrences": occurrences,
                }
            )

        if not normalized_changes and not errors:
            errors.append("No valid source changes were produced.")

        return normalized_changes, errors


    @staticmethod
    def _runtime_crash_request(
        goal: str,
        task_description: str,
        targets: Sequence[str],
    ) -> bool:
        lower = (goal or "").lower()
        task_lower = (task_description or "").lower()
        normalized_targets = [
            str(value).replace("\\", "/").lower() for value in targets
        ]
        task_compact = re.sub(r"\s+", "", task_lower)
        bounded_route_contract = (
            "navigationitems.firstornull" in task_compact
            or "navigationitems.map{it.route}.toset()" in task_compact
            or "navigationitems.mapnotnull{it?.route}.toset()" in task_compact
            or "mainactivity.kt:627" in task_compact
            or "line627" in task_compact
            or (
                "navigationitems" in task_compact
                and "route" in task_compact
                and ("null" in task_compact or "map" in task_compact)
            )
        )
        runtime_crash_goal = (
            "runtime crash" in lower
            or "nullpointerexception" in lower
            or "screens.getroute" in lower
            or "mainactivity.kt:627" in lower
        )
        return (
            runtime_crash_goal
            and "collector mode" in lower
            and "mainactivity.kt" in " ".join(normalized_targets)
            and bounded_route_contract
        )

    @staticmethod
    def _main_screens_initialization_request(
        goal: str,
        task_description: str,
        targets: Sequence[str],
    ) -> bool:
        lower = (goal or "").lower()
        task_lower = (task_description or "").lower()
        normalized_targets = [
            str(value).replace("\\", "/").lower() for value in targets
        ]
        return (
            "collector mode" in lower
            and any(
                marker in lower
                for marker in (
                    "mainscreens",
                    "parameter screen",
                    "floatingnavigationtoolbar",
                    "second crash",
                    "initialization cycle",
                )
            )
            and len(normalized_targets) == 1
            and normalized_targets[0].endswith(
                "app/src/main/kotlin/com/music/echo/ui/screens/screens.kt"
            )
            and "mainscreens" in task_lower
            and any(
                marker in task_lower
                for marker in ("getter", "listof(home", "eager", "computed")
            )
        )

    def _main_screens_initialization_patch(
        self,
        project_root: Path,
        goal: str,
        task,
        targets: List[str],
    ) -> Optional[ImplementationPatch]:
        if not self._main_screens_initialization_request(
            goal,
            task.description,
            targets,
        ):
            return None
        relative_path = targets[0]
        target = self._safe_target(project_root, relative_path)
        source = target.read_text(encoding="utf-8")
        old_pattern = re.compile(
            r"val\s+MainScreens\s*=\s*"
            r"listOf\s*\(\s*Home\s*,\s*Search\s*,\s*"
            r"ListenTogether\s*,\s*Library\s*\)",
            re.DOTALL,
        )
        safe = (
            "val MainScreens: List<Screens>\n"
            "            get() = listOf(Home, Search, ListenTogether, Library)"
        )
        matches = list(old_pattern.finditer(source))
        if not matches:
            if re.sub(r"\s+", "", safe) in re.sub(r"\s+", "", source):
                return ImplementationPatch(
                    model="deterministic-main-screens-init-implementation",
                    changes=[],
                    attempts=0,
                    no_change_reason=(
                        "The computed Screens.MainScreens getter already exists."
                    ),
                )
            raise ValueError(
                "MainScreens initialization contract drifted: the exact eager "
                "companion property was not found. No model fallback is allowed."
            )
        if len(matches) != 1:
            raise ValueError(
                "MainScreens initialization contract drifted: expected exactly "
                f"one eager property, found {len(matches)}."
            )
        old_text = matches[0].group(0)
        raw = {
            "changes": [
                {
                    "relative_path": relative_path,
                    "operation": "replace_exact",
                    "old_text": old_text,
                    "new_text": safe,
                    "expected_occurrences": 1,
                }
            ]
        }
        changes, errors = self._validate_changes(project_root, targets, raw)
        if errors:
            raise ValueError("; ".join(errors))
        return ImplementationPatch(
            model="deterministic-main-screens-init-implementation",
            changes=changes,
            attempts=0,
        )

    def _runtime_crash_patch(
        self,
        project_root: Path,
        goal: str,
        task,
        targets: List[str],
    ) -> Optional[ImplementationPatch]:
        if not self._runtime_crash_request(goal, task.description, targets):
            return None
        if len(targets) != 1:
            raise ValueError(
                "Deterministic runtime-crash implementation requires exactly "
                "one MainActivity.kt target."
            )
        relative_path = targets[0]
        target = self._safe_target(project_root, relative_path)
        source = target.read_text(encoding="utf-8")

        contracts = [
            {
                "kind": "nullable_navigation_item_map",
                "pattern": re.compile(
                    r"navigationItems\s*\.\s*map\s*\{\s*"
                    r"it\s*\.\s*route\s*\}\s*\.\s*toSet\s*\(\s*\)",
                    re.DOTALL,
                ),
                "safe": "navigationItems.mapNotNull { it?.route }.toSet()",
            },
            {
                "kind": "forced_first_or_null_route",
                "pattern": re.compile(
                    r"navigationItems\s*\.\s*firstOrNull\s*\{\s*"
                    r"it\s*\.\s*route\s*==\s*currentRoute\s*\}\s*"
                    r"!!\s*\.\s*route",
                    re.DOTALL,
                ),
                "safe": (
                    "navigationItems.firstOrNull { it.route == currentRoute }?.route "
                    "?: navigationItems.firstOrNull()?.route ?: Screens.Home.route"
                ),
            },
        ]

        all_matches = []
        near_matches = []
        for contract in contracts:
            safe_compact = re.sub(r"\s+", "", contract["safe"])
            source_compact = re.sub(r"\s+", "", source)
            found = list(contract["pattern"].finditer(source))
            if safe_compact in source_compact and not found:
                return ImplementationPatch(
                    model="deterministic-runtime-crash-implementation",
                    changes=[],
                    attempts=0,
                    no_change_reason=(
                        "The exact null-safe MainActivity route expression already exists."
                    ),
                )
            for match in found:
                start_line = source.count("\n", 0, match.start()) + 1
                end_line = source.count("\n", 0, match.end()) + 1
                distance = 0 if start_line <= 627 <= end_line else min(
                    abs(627 - start_line), abs(627 - end_line)
                )
                item = (distance, start_line, contract, match)
                all_matches.append(item)
                if distance <= 12:
                    near_matches.append(item)

        matches = near_matches if near_matches else all_matches
        if len(matches) != 1:
            raise ValueError(
                "Runtime-crash source contract drifted: expected exactly one "
                "supported null-producing route expression, "
                f"found {len(matches)}. No model fallback is allowed for this proven crash."
            )

        matches.sort(key=lambda item: (item[0], item[1], item[2]["kind"]))
        _, _, contract, match = matches[0]
        unsafe_expression = match.group(0)
        safe_expression = contract["safe"]
        raw = {
            "changes": [
                {
                    "relative_path": relative_path,
                    "operation": "replace_exact",
                    "old_text": unsafe_expression,
                    "new_text": safe_expression,
                    "expected_occurrences": 1,
                }
            ]
        }
        changes, errors = self._validate_changes(project_root, targets, raw)
        if errors:
            raise ValueError("; ".join(errors))
        return ImplementationPatch(
            model="deterministic-runtime-crash-implementation",
            changes=changes,
            attempts=0,
        )

    @staticmethod
    def _phase7_transition_request(goal: str, task_description: str, targets: Sequence[str]) -> bool:
        goal_lower = (goal or "").lower()
        task_lower = (task_description or "").lower()
        normalized_targets = [str(value).replace("\\", "/").lower() for value in targets]
        return (
            "collector mode" in goal_lower
            and "online home" in goal_lower
            and "mainactivity.kt" in " ".join(normalized_targets)
            and (
                "previouscollectormode" in task_lower
                or "launchedeffect(collectormode, currentroute)" in task_lower
            )
        )

    @staticmethod
    def _line_start_offsets(text: str) -> List[int]:
        offsets = [0]
        for match in re.finditer(r"\n", text):
            offsets.append(match.end())
        return offsets

    @staticmethod
    def _find_balanced_kotlin_block(text: str, anchor: str) -> tuple[int, int]:
        start = text.find(anchor)
        if start < 0:
            raise ValueError(f"Required Kotlin anchor was not found: {anchor}")
        if text.find(anchor, start + 1) >= 0:
            raise ValueError(f"Required Kotlin anchor is not unique: {anchor}")
        brace = text.find("{", start)
        if brace < 0:
            raise ValueError(f"Kotlin block has no opening brace: {anchor}")
        depth = 0
        in_string = False
        escaped = False
        for index in range(brace, len(text)):
            character = text[index]
            if in_string:
                if escaped:
                    escaped = False
                elif character == "\\":
                    escaped = True
                elif character == '"':
                    in_string = False
                continue
            if character == '"':
                in_string = True
                continue
            if character == "{":
                depth += 1
            elif character == "}":
                depth -= 1
                if depth == 0:
                    end = index + 1
                    if end < len(text) and text[end] == "\r":
                        end += 1
                    if end < len(text) and text[end] == "\n":
                        end += 1
                    return start, end
        raise ValueError(f"Kotlin block is unbalanced: {anchor}")

    def _phase7_transition_patch(
        self,
        project_root: Path,
        goal: str,
        task,
        targets: List[str],
    ) -> Optional[ImplementationPatch]:
        if not self._phase7_transition_request(goal, task.description, targets):
            return None
        if len(targets) != 1:
            raise ValueError("Deterministic Phase 7 implementation requires exactly one MainActivity.kt target.")

        relative_path = targets[0]
        target = self._safe_target(project_root, relative_path)
        data = target.read_bytes()
        source = data.decode("utf-8")
        newline = self._detect_newline(data)
        task_lower = task.description.lower()
        collector_pattern = re.compile(
            r"^(?P<indent>[ \t]*)val \(collectorMode\) = rememberPreference\(CollectorModeKey, defaultValue = false\)[ \t]*$",
            re.MULTILINE,
        )
        matches = list(collector_pattern.finditer(source))
        if len(matches) != 1:
            raise ValueError(
                "Deterministic Phase 7 implementation requires one exact "
                "rememberPreference(CollectorModeKey) declaration."
            )
        collector_match = matches[0]
        indent = collector_match.group("indent")
        state_line = (
            f"{indent}val previousCollectorMode = remember {{ "
            "mutableStateOf(collectorMode) }"
        )

        if "add a previouscollectormode state" in task_lower:
            nearby_end = source.find(newline, collector_match.end())
            nearby = source[collector_match.start(): nearby_end + len(newline) + 240]
            if "previousCollectorMode" in nearby:
                return ImplementationPatch(
                    model="deterministic-phase7-implementation",
                    changes=[],
                    attempts=0,
                    no_change_reason=(
                        "previousCollectorMode state already satisfies the approved task."
                    ),
                )
            old_line = collector_match.group(0)
            new_line = old_line + newline + state_line
            raw = {
                "changes": [
                    {
                        "relative_path": relative_path,
                        "operation": "replace_exact",
                        "old_text": old_line,
                        "new_text": new_line,
                        "expected_occurrences": 1,
                    }
                ]
            }
            changes, errors = self._validate_changes(project_root, targets, raw)
            if errors:
                raise ValueError("; ".join(errors))
            return ImplementationPatch(
                model="deterministic-phase7-implementation",
                changes=changes,
                attempts=0,
            )

        if "update launchedeffect(collectormode, currentroute)" not in task_lower:
            return None

        if state_line not in source:
            raise ValueError(
                "previousCollectorMode state is missing before the approved "
                "LaunchedEffect transition task."
            )

        anchor = f"{indent}LaunchedEffect(collectorMode, currentRoute) {{"
        effect_start, effect_end = self._find_balanced_kotlin_block(source, anchor)
        effect = source[effect_start:effect_end]
        if "previousCollectorMode.value && !collectorMode" in effect:
            return ImplementationPatch(
                model="deterministic-phase7-implementation",
                changes=[],
                attempts=0,
                no_change_reason=(
                    "The guarded true-to-false Collector Mode transition already exists."
                ),
            )

        expected_true_condition = (
            "if (collectorMode && (currentRoute == Screens.Home.route || "
            "currentRoute == Screens.ListenTogether.route)) {"
        )
        if effect.count(expected_true_condition) != 1:
            raise ValueError(
                "Existing Collector Mode enabled redirect does not match the "
                "approved source contract; refusing a deterministic rewrite."
            )
        effect_lines = effect.splitlines(keepends=True)
        if len(effect_lines) < 3:
            raise ValueError("Collector Mode LaunchedEffect is unexpectedly short.")
        outer_close = effect_lines[-1].rstrip("\r\n")
        if outer_close.strip() != "}" or not outer_close.startswith(indent):
            raise ValueError("Collector Mode LaunchedEffect closing brace is not exact.")
        body = effect_lines[1:-1]
        if not body or body[-1].strip() != "}":
            raise ValueError(
                "Collector Mode LaunchedEffect must contain only the approved "
                "one-sided enabled branch before deterministic expansion."
            )
        branch_indent = indent + "    "
        statement_indent = branch_indent + "    "
        body[-1] = (
            f"{branch_indent}}} else if (previousCollectorMode.value && !collectorMode) {{{newline}"
        )
        body.extend(
            [
                f"{statement_indent}navController.navigate(Screens.Home.route) {{{newline}",
                f"{statement_indent}    popUpTo(navController.graph.startDestinationId){newline}",
                f"{statement_indent}    launchSingleTop = true{newline}",
                f"{statement_indent}}}{newline}",
                f"{branch_indent}}}{newline}",
                f"{branch_indent}previousCollectorMode.value = collectorMode{newline}",
            ]
        )
        new_effect = effect_lines[0] + "".join(body) + effect_lines[-1]

        broad_start = collector_match.start()
        broad_old = source[broad_start:effect_end]
        relative_effect_start = effect_start - broad_start
        broad_new = (
            broad_old[:relative_effect_start]
            + new_effect
            + broad_old[relative_effect_start + len(effect):]
        )
        raw = {
            "changes": [
                {
                    "relative_path": relative_path,
                    "operation": "replace_exact",
                    "old_text": broad_old,
                    "new_text": broad_new,
                    "expected_occurrences": 1,
                }
            ]
        }
        changes, errors = self._validate_changes(project_root, targets, raw)
        if errors:
            raise ValueError("; ".join(errors))
        return ImplementationPatch(
            model="deterministic-phase7-implementation",
            changes=changes,
            attempts=0,
        )

    def generate_patch(self, project_root: str, goal: str, task) -> ImplementationPatch:
        root = Path(project_root).resolve()
        targets = [
            str(target).strip()
            for target in task.targets[: self.MAX_TARGETS]
            if str(target).strip()
        ]
        if not targets:
            raise ValueError("Implementation task has no allowed target files.")

        deterministic_patch = self._main_screens_initialization_patch(
            root,
            goal,
            task,
            targets,
        )
        if deterministic_patch is not None:
            print(
                "Selected implementation compiler: "
                "deterministic-main-screens-init-implementation (no model call)"
            )
            return deterministic_patch

        deterministic_patch = self._runtime_crash_patch(
            root,
            goal,
            task,
            targets,
        )
        if deterministic_patch is not None:
            print(
                "Selected implementation compiler: "
                "deterministic-runtime-crash-implementation (no model call)"
            )
            return deterministic_patch

        deterministic_patch = self._phase7_transition_patch(
            root,
            goal,
            task,
            targets,
        )
        if deterministic_patch is not None:
            print(
                "Selected implementation compiler: "
                "deterministic-phase7-implementation (no model call)"
            )
            return deterministic_patch

        strict_contract = deterministic_implementation_contract(goal, targets)
        if strict_contract is not None:
            raise StrictPolicyViolation(
                fail_closed_message("IMPLEMENTATION", strict_contract)
            )

        effective_goal = owner_contract_model_projection(goal, targets)
        source_sections = []
        for target in targets:
            candidate = (root / target).resolve()
            operation = str(task.payload.get("operation", "")).strip().lower()
            if operation == "create_file" and not candidate.exists():
                section = (
                    "TARGET: " + target
                    + "\nSTATE: APPROVED NEW FILE; TARGET DOES NOT EXIST"
                    + "\nCreate the complete file from the exact owner contract."
                )
                siblings = [
                    path for path in sorted(candidate.parent.glob("*" + candidate.suffix))
                    if path.is_file() and not path.is_symlink()
                ][:2]
                for sibling in siblings:
                    data = sibling.read_bytes()
                    if b"\x00" in data:
                        continue
                    text = data.decode("utf-8", errors="replace")
                    lines = text.splitlines()[:160]
                    relative = str(sibling.relative_to(root)).replace("\\", "/")
                    section += (
                        "\n\nSIBLING SOURCE REFERENCE: " + relative
                        + "\n" + "\n".join(lines)
                    )
                source_sections.append(section)
            else:
                source_sections.append(
                    self._source_context(
                        root, target, task.description, task.payload
                    )
                )

        model = self.model_router.resolve(
            "implementation", prompt=effective_goal
        )
        print(f"Selected implementation model: {model}")

        validation_errors: List[str] = []
        previous_response: Optional[Dict[str, Any]] = None

        for attempt in range(1, self.max_attempts + 1):
            feedback = "\n".join(
                f"- {error}" for error in validation_errors
            )
            prompt = self._build_prompt(
                effective_goal,
                task.description,
                targets,
                source_sections,
                feedback,
                previous_response,
            )
            try:
                response_text = self.client.structured_chat(
                    [{"role": "user", "content": prompt}],
                    max_tokens=self.MAX_OUTPUT_TOKENS,
                    temperature=0,
                    response_format=self._schema(),
                    model=model,
                    context_window=(
                        self.CONTEXT_WINDOW
                        if attempt == 1
                        else self.RETRY_CONTEXT_WINDOW
                    ),
                )
                response = self._extract_json_object(response_text)
            except Exception as error:
                response = {}
                changes = []
                validation_errors = [
                    f"Implementation JSON protocol failure: {error}"
                ]
            else:
                changes, validation_errors = self._validate_changes(
                    root,
                    targets,
                    response,
                )
            attempt_log = self._write_attempt_log(
                task_id=getattr(task, "task_id", "task"),
                attempt=attempt,
                model=model,
                response=response,
                validation_errors=validation_errors,
            )
            if not validation_errors:
                return ImplementationPatch(
                    model=model,
                    changes=changes,
                    attempts=attempt,
                )
            previous_response = response

        raise RuntimeError(
            "Implementation patch failed deterministic validation:\n"
            + "\n".join(f"- {error}" for error in validation_errors)
            + f"\nAttempt log: {attempt_log}"
        )
