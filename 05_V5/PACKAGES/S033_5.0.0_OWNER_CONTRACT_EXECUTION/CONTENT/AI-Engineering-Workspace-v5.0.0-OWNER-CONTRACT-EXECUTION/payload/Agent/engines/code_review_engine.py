from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
import json
import re
from typing import Any, Dict, List, Optional, Sequence

from support.owner_contract import (
    is_owner_approved_contract,
    parse_owner_contract_scope,
)
from support.strict_policy import (
    deterministic_implementation_contract,
    fail_closed_message,
)


@dataclass
class CodeReviewFinding:
    severity: str
    requirement: str
    evidence: str
    recommendation: str


@dataclass
class CodeReviewResult:
    approved: bool
    status: str
    summary: str
    findings: List[CodeReviewFinding] = field(default_factory=list)
    model: str = ""
    attempts: int = 0
    log_path: str = ""


class CodeReviewEngine:
    """Review the actual applied patch against the approved goal.

    The build proves syntax and packaging. This engine checks whether the
    implementation itself matches the approved behavioral and privacy
    contract before a build is accepted as meaningful evidence.
    """

    MAX_ATTEMPTS = 2
    CONTEXT_WINDOW = 8192
    RETRY_CONTEXT_WINDOW = 12288
    MAX_OUTPUT_TOKENS = 1600

    def __init__(
        self,
        client,
        model_router,
        *,
        max_attempts: int = MAX_ATTEMPTS,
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
                / "code_review"
            ).resolve()
        )
        self.logs_dir.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def _schema() -> Dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "status": {
                    "type": "string",
                    "enum": ["APPROVED", "BLOCKED"],
                },
                "summary": {
                    "type": "string",
                    "minLength": 1,
                },
                "findings": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "severity": {
                                "type": "string",
                                "enum": ["LOW", "MEDIUM", "HIGH"],
                            },
                            "requirement": {
                                "type": "string",
                                "minLength": 1,
                            },
                            "evidence": {
                                "type": "string",
                                "minLength": 1,
                            },
                            "recommendation": {
                                "type": "string",
                                "minLength": 1,
                            },
                        },
                        "required": [
                            "severity",
                            "requirement",
                            "evidence",
                            "recommendation",
                        ],
                    },
                },
            },
            "required": ["status", "summary", "findings"],
        }

    @staticmethod
    def _extract_json_object(text: str) -> Dict[str, Any]:
        decoder = json.JSONDecoder()
        for index, character in enumerate(text or ""):
            if character != "{":
                continue
            try:
                value, _ = decoder.raw_decode(text[index:])
            except json.JSONDecodeError:
                continue
            if isinstance(value, dict):
                return value
        raise ValueError("Code-review response contained no JSON object.")

    @staticmethod
    def _normalized_changes(
        changes: Sequence[Dict[str, Any]],
    ) -> List[Dict[str, str]]:
        result: List[Dict[str, str]] = []
        for change in changes:
            if not isinstance(change, dict):
                continue
            relative_path = str(
                change.get("relative_path", "")
            ).strip().replace("\\", "/")
            operation = str(change.get("operation", "replace_exact"))
            old_text = str(change.get("old_text", ""))
            new_text = str(change.get("new_text", ""))
            if not relative_path or old_text == new_text:
                continue
            result.append(
                {
                    "relative_path": relative_path,
                    "operation": operation,
                    "old_text": old_text,
                    "new_text": new_text,
                }
            )
        return result

    @staticmethod
    def _requested_tag(goal: str) -> str:
        match = re.search(
            r"(?im)^\s*-?\s*tag\s*:\s*([A-Za-z0-9_.-]+)\s*$",
            goal or "",
        )
        return match.group(1) if match else ""

    @classmethod
    def _deterministic_contract_findings(
        cls,
        goal: str,
        changes: Sequence[Dict[str, str]],
    ) -> List[CodeReviewFinding]:
        findings: List[CodeReviewFinding] = []
        goal_lower = (goal or "").lower()
        combined_new = "\n".join(
            change["new_text"] for change in changes
        )
        changed_lines = [
            line.strip()
            for line in combined_new.splitlines()
            if line.strip()
        ]

        requested_tag = cls._requested_tag(goal)
        timber_lines = [
            line
            for line in changed_lines
            if "Timber" in line and ".d(" in line
        ]

        if requested_tag and timber_lines:
            tag_expression = f'Timber.tag("{requested_tag}")'
            if not any(tag_expression in line for line in timber_lines):
                findings.append(
                    CodeReviewFinding(
                        severity="HIGH",
                        requirement=(
                            f"Use the requested logging tag {requested_tag}."
                        ),
                        evidence=" | ".join(timber_lines),
                        recommendation=(
                            f"Use {tag_expression}.d(...) rather than passing "
                            "the tag as Timber.d's message argument."
                        ),
                    )
                )

        count_only_required = (
            "message must include only" in goal_lower
            and (
                "byte count" in goal_lower
                or "artwork byte count" in goal_lower
            )
        )
        if count_only_required and timber_lines:
            for line in timber_lines:
                # Plain words in a debug message violate a count-only
                # requirement. Format tokens and interpolations are allowed.
                without_tag = re.sub(
                    r'Timber\.tag\("[^"]*"\)',
                    "Timber.tag()",
                    line,
                )
                literals = re.findall(r'"([^"\\]*(?:\\.[^"\\]*)*)"', without_tag)
                message_literals = [
                    literal
                    for literal in literals
                    if literal
                ]
                invalid_literal = any(
                    re.search(r"[A-Za-z]{2,}", literal)
                    and not re.fullmatch(
                        r"(?:%[0-9$]*d|\$\{[A-Za-z0-9_.]+\})+",
                        literal,
                    )
                    for literal in message_literals
                )
                if invalid_literal:
                    findings.append(
                        CodeReviewFinding(
                            severity="HIGH",
                            requirement=(
                                "The diagnostic message must contain only "
                                "the extracted byte count."
                            ),
                            evidence=line,
                            recommendation=(
                                "Log only artwork.size, for example "
                                'Timber.tag("TAG").d("%d", artwork.size).'
                            ),
                        )
                    )
                    break

        privacy_terms = []
        for term in ("song name", "uri", "file path", "metadata", "artwork contents"):
            if f"do not log the {term}" in goal_lower or f"do not log {term}" in goal_lower:
                privacy_terms.append(term)

        if privacy_terms and timber_lines:
            prohibited_identifiers = {
                "song name": ("song", "title", "name"),
                "uri": ("uri",),
                "file path": ("path", "file"),
                "metadata": ("metadata", "retriever"),
                "artwork contents": ("artwork.content", "content", "bytes.tostring"),
            }
            for line in timber_lines:
                lower = line.lower()
                leaked = [
                    term
                    for term in privacy_terms
                    if any(
                        identifier in lower
                        for identifier in prohibited_identifiers[term]
                    )
                    and not (
                        term == "artwork contents"
                        and "artwork.size" in lower
                    )
                ]
                if leaked:
                    findings.append(
                        CodeReviewFinding(
                            severity="HIGH",
                            requirement="Do not log prohibited metadata.",
                            evidence=line,
                            recommendation=(
                                "Remove references to: " + ", ".join(leaked)
                            ),
                        )
                    )
                    break

        return findings

    @classmethod
    def deterministic_contract_findings(
        cls,
        goal: str,
        source_states: Sequence[Dict[str, str]],
    ) -> List[CodeReviewFinding]:
        """Run deterministic owner-contract checks against current source."""

        normalized: List[Dict[str, str]] = []
        for state in source_states:
            if not isinstance(state, dict):
                continue
            relative_path = str(
                state.get("relative_path", "")
            ).strip().replace("\\", "/")
            content = str(
                state.get("new_text", state.get("content", ""))
            )
            if not relative_path or not content:
                continue
            normalized.append(
                {
                    "relative_path": relative_path,
                    "old_text": "",
                    "new_text": content,
                }
            )

        return cls._deterministic_contract_findings(
            goal,
            normalized,
        )

    @classmethod
    def _main_screens_initialization_current_state_review(
        cls,
        goal: str,
        source_states: Sequence[Dict[str, Any]],
    ) -> Optional[CodeReviewResult]:
        """Review an already-fixed MainScreens getter without inventing a patch.

        Verification-only execution supplies current source state. It must not
        be forced through the applied-patch contract, whose old_text is the
        removed eager property.
        """

        lower = (goal or "").lower()
        if not (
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
        ):
            return None

        normalized_states: List[Dict[str, str]] = []
        for state in source_states:
            if not isinstance(state, dict):
                continue
            relative_path = str(
                state.get("relative_path", "")
            ).strip().replace("\\", "/")
            content = str(
                state.get("content", state.get("new_text", ""))
            )
            if relative_path and content:
                normalized_states.append(
                    {
                        "relative_path": relative_path,
                        "content": content,
                    }
                )

        findings: List[CodeReviewFinding] = []
        screens_states = [
            state
            for state in normalized_states
            if state["relative_path"].endswith(
                "app/src/main/kotlin/com/music/echo/ui/screens/Screens.kt"
            )
        ]
        unexpected_paths = [
            state["relative_path"]
            for state in normalized_states
            if state not in screens_states
        ]

        if unexpected_paths:
            findings.append(
                CodeReviewFinding(
                    severity="HIGH",
                    requirement=(
                        "Review only the approved Screens.kt verification target."
                    ),
                    evidence=", ".join(unexpected_paths),
                    recommendation=(
                        "Remove unrelated source states from the verification-only "
                        "code-review task."
                    ),
                )
            )

        if len(screens_states) != 1:
            findings.append(
                CodeReviewFinding(
                    severity="HIGH",
                    requirement=(
                        "Supply exactly one current Screens.kt source state."
                    ),
                    evidence=f"Screens.kt state count: {len(screens_states)}",
                    recommendation=(
                        "Read and supply the exact current Screens.kt file once."
                    ),
                )
            )
        else:
            content = screens_states[0]["content"]
            safe_pattern = re.compile(
                r"val\s+MainScreens\s*:\s*"
                r"List\s*<\s*Screens\s*>\s*"
                r"get\s*\(\s*\)\s*=\s*"
                r"listOf\s*\(\s*Home\s*,\s*Search\s*,\s*"
                r"ListenTogether\s*,\s*Library\s*\)",
                re.DOTALL,
            )
            eager_pattern = re.compile(
                r"val\s+MainScreens\s*=\s*"
                r"listOf\s*\(\s*Home\s*,\s*Search\s*,\s*"
                r"ListenTogether\s*,\s*Library\s*\)",
                re.DOTALL,
            )
            safe_matches = list(safe_pattern.finditer(content))

            if len(safe_matches) != 1:
                findings.append(
                    CodeReviewFinding(
                        severity="HIGH",
                        requirement=(
                            "Preserve exactly one typed computed MainScreens getter."
                        ),
                        evidence=(
                            "Typed computed getter count: "
                            f"{len(safe_matches)}"
                        ),
                        recommendation=(
                            "Use exactly `val MainScreens: List<Screens>` with "
                            "`get() = listOf(Home, Search, ListenTogether, Library)`."
                        ),
                    )
                )
            if eager_pattern.search(content):
                findings.append(
                    CodeReviewFinding(
                        severity="HIGH",
                        requirement=(
                            "Do not retain the eager MainScreens companion snapshot."
                        ),
                        evidence=(
                            "The eager `val MainScreens = listOf(...)` property "
                            "is still present."
                        ),
                        recommendation=(
                            "Keep only the typed computed MainScreens getter."
                        ),
                    )
                )

        if findings:
            return CodeReviewResult(
                approved=False,
                status="BLOCKED",
                summary=(
                    "The verification-only MainScreens source state does not "
                    "satisfy the exact initialization-cycle correction."
                ),
                findings=findings,
                model=(
                    "deterministic-main-screens-init-current-state-review"
                ),
                attempts=0,
            )

        return CodeReviewResult(
            approved=True,
            status="APPROVED",
            summary=(
                "The current Screens.kt source contains exactly one typed "
                "computed MainScreens getter, no eager snapshot, and preserves "
                "the approved Home, Search, ListenTogether, Library order."
            ),
            findings=[],
            model="deterministic-main-screens-init-current-state-review",
            attempts=0,
        )


    @classmethod
    def _phase7_current_state_review(
        cls,
        goal: str,
        source_states: Sequence[Dict[str, Any]],
    ) -> Optional[CodeReviewResult]:
        """Deterministically review the already-fixed Phase 7 source state.

        Verification-only execution must never require a local model to approve
        source that is already fully constrained by exact owner-approved anchors.
        """

        goal_lower = (goal or "").lower()
        if not (
            "collector mode" in goal_lower
            and "online home" in goal_lower
            and "live-disable" in goal_lower
        ):
            return None

        by_path: Dict[str, str] = {}
        for state in source_states:
            if not isinstance(state, dict):
                continue
            relative_path = str(
                state.get("relative_path", "")
            ).strip().replace("\\", "/")
            content = str(state.get("content", state.get("new_text", "")))
            if relative_path and content:
                by_path[relative_path] = content

        def content_for(suffix: str) -> str:
            for path, content in by_path.items():
                if path.endswith(suffix):
                    return content
            return ""

        main = content_for(
            "app/src/main/kotlin/com/music/echo/MainActivity.kt"
        )
        preferences = content_for(
            "app/src/main/kotlin/com/music/echo/constants/PreferenceKeys.kt"
        )
        settings = content_for(
            "app/src/main/kotlin/com/music/echo/ui/screens/settings/ContentSettings.kt"
        )

        findings: List[CodeReviewFinding] = []

        required_main = {
            "remembered previous mode": (
                "val previousCollectorMode = remember { mutableStateOf(collectorMode) }"
            ),
            "live preference observation": (
                "rememberPreference(CollectorModeKey, defaultValue = false)"
            ),
            "effect key": "LaunchedEffect(collectorMode, currentRoute)",
            "enabled redirect guard": (
                "if (collectorMode && (currentRoute == Screens.Home.route || "
                "currentRoute == Screens.ListenTogether.route))"
            ),
            "enabled Library navigation": (
                "navController.navigate(Screens.Library.route)"
            ),
            "disabled transition guard": (
                "else if (previousCollectorMode.value && !collectorMode)"
            ),
            "disabled Home navigation": (
                "navController.navigate(Screens.Home.route)"
            ),
            "bounded top-level pop": (
                "popUpTo(navController.graph.startDestinationId)"
            ),
            "single-top navigation": "launchSingleTop = true",
            "atomic previous-mode update": (
                "previousCollectorMode.value = collectorMode"
            ),
        }
        if not main:
            findings.append(
                CodeReviewFinding(
                    severity="HIGH",
                    requirement="Review the exact MainActivity navigation owner.",
                    evidence="MainActivity.kt was not supplied to current-state review.",
                    recommendation="Include MainActivity.kt in the verification-only target set.",
                )
            )
        else:
            missing = [
                name for name, token in required_main.items()
                if token not in main
            ]
            if missing:
                findings.append(
                    CodeReviewFinding(
                        severity="HIGH",
                        requirement=(
                            "Preserve the exact bounded Collector Mode enabled and "
                            "true-to-false navigation contract."
                        ),
                        evidence="Missing exact source anchors: " + ", ".join(missing),
                        recommendation=(
                            "Do not approve verification-only execution until the "
                            "missing source anchors are restored."
                        ),
                    )
                )
            if main.count(
                "else if (previousCollectorMode.value && !collectorMode)"
            ) != 1:
                findings.append(
                    CodeReviewFinding(
                        severity="HIGH",
                        requirement="Keep exactly one live true-to-false transition guard.",
                        evidence=(
                            "Guard count: "
                            + str(main.count(
                                "else if (previousCollectorMode.value && !collectorMode)"
                            ))
                        ),
                        recommendation="Keep one guarded disabled-state branch only.",
                    )
                )
            if main.count("previousCollectorMode.value = collectorMode") != 1:
                findings.append(
                    CodeReviewFinding(
                        severity="HIGH",
                        requirement="Update the remembered mode exactly once per effect run.",
                        evidence=(
                            "State-update count: "
                            + str(main.count(
                                "previousCollectorMode.value = collectorMode"
                            ))
                        ),
                        recommendation=(
                            "Keep one previousCollectorMode assignment at the end "
                            "of the LaunchedEffect body."
                        ),
                    )
                )
            if "else if (!collectorMode)" in main:
                findings.append(
                    CodeReviewFinding(
                        severity="HIGH",
                        requirement="Do not navigate on initial false composition.",
                        evidence="else if (!collectorMode)",
                        recommendation=(
                            "Guard the disabled branch with previousCollectorMode.value "
                            "&& !collectorMode."
                        ),
                    )
                )

        preference_anchor = (
            'val CollectorModeKey = booleanPreferencesKey("collectorMode")'
        )
        if preference_anchor not in preferences:
            findings.append(
                CodeReviewFinding(
                    severity="HIGH",
                    requirement="Preserve the persisted Collector Mode key.",
                    evidence=(
                        "PreferenceKeys.kt missing exact CollectorModeKey declaration."
                    ),
                    recommendation=(
                        "Restore val CollectorModeKey = "
                        'booleanPreferencesKey("collectorMode").'
                    ),
                )
            )

        if "onCollectorModeChange(!collectorMode)" not in settings:
            findings.append(
                CodeReviewFinding(
                    severity="HIGH",
                    requirement="Preserve the live settings-toggle write path.",
                    evidence=(
                        "ContentSettings.kt missing onCollectorModeChange(!collectorMode)."
                    ),
                    recommendation=(
                        "Restore the exact Collector Mode toggle callback before "
                        "runtime verification."
                    ),
                )
            )

        if findings:
            return CodeReviewResult(
                approved=False,
                status="BLOCKED",
                summary=(
                    "The verification-only Phase 7 source state does not satisfy "
                    "the exact deterministic transition contract."
                ),
                findings=findings,
                model="deterministic-phase7-current-state-review",
                attempts=0,
            )

        return CodeReviewResult(
            approved=True,
            status="APPROVED",
            summary=(
                "The current Phase 7 source state deterministically preserves the "
                "Collector Mode preference declaration, live toggle write path, "
                "enabled Library redirect, and guarded true-to-false Home transition."
            ),
            findings=[],
            model="deterministic-phase7-current-state-review",
            attempts=0,
        )

    def review_existing_state(
        self,
        *,
        goal: str,
        task_description: str,
        source_states: Sequence[Dict[str, Any]],
    ) -> CodeReviewResult:
        """Review current source without pretending that a patch was applied."""

        main_screens_result = (
            self._main_screens_initialization_current_state_review(
                goal,
                source_states,
            )
        )
        if main_screens_result is not None:
            return main_screens_result

        phase7_result = self._phase7_current_state_review(goal, source_states)
        if phase7_result is not None:
            return phase7_result

        synthetic_changes: List[Dict[str, str]] = []
        for state in source_states:
            if not isinstance(state, dict):
                continue
            relative_path = str(
                state.get("relative_path", "")
            ).strip().replace("\\", "/")
            content = str(
                state.get("content", state.get("new_text", ""))
            )
            if not relative_path or not content:
                continue
            synthetic_changes.append(
                {
                    "relative_path": relative_path,
                    "old_text": "<CURRENT_SOURCE_STATE>",
                    "new_text": content,
                }
            )

        return self.review(
            goal=goal,
            task_description=task_description,
            applied_changes=synthetic_changes,
        )

    @staticmethod
    def _build_prompt(
        goal: str,
        task_description: str,
        changes: Sequence[Dict[str, str]],
        feedback: Sequence[str],
    ) -> str:
        return f"""
You are the post-implementation Code Review Engine in an AI engineering
workspace. Review the actual applied patch against the Project Owner's goal,
constraints, and the implementation task.

PROJECT OWNER GOAL AND CONSTRAINTS
{goal}

IMPLEMENTATION TASK
{task_description}

ACTUAL APPLIED CHANGES
{json.dumps(list(changes), ensure_ascii=False, indent=2)}

PREVIOUS VALIDATION FEEDBACK
{json.dumps(list(feedback), ensure_ascii=False, indent=2)}

Return exactly one JSON object with:
- status: APPROVED or BLOCKED
- summary: concise conclusion
- findings: zero or more objects with severity, requirement, evidence, and
  recommendation

Rules:
- Review actual code semantics, not merely whether text was inserted.
- Verify API call signatures and framework usage.
- Verify every explicit tag, message, privacy, scope, and behavior constraint.
- Reject changes that compile but do not perform the requested behavior.
- Reject unrelated edits or invented APIs.
- APPROVED requires no HIGH or MEDIUM finding.
- Evidence must quote exact changed code from ACTUAL APPLIED CHANGES.
- Return JSON only.
""".strip()

    @staticmethod
    def _validate_response(
        response: Dict[str, Any],
        changes: Sequence[Dict[str, str]],
    ) -> List[str]:
        errors: List[str] = []
        status = str(response.get("status", "")).strip().upper()
        if status not in {"APPROVED", "BLOCKED"}:
            errors.append("status must be APPROVED or BLOCKED.")

        if not str(response.get("summary", "")).strip():
            errors.append("summary is missing.")

        findings = response.get("findings")
        if not isinstance(findings, list):
            errors.append("findings must be an array.")
            findings = []

        changed_corpus = "\n".join(
            change["new_text"] for change in changes
        )
        blocking = False

        for index, finding in enumerate(findings, start=1):
            if not isinstance(finding, dict):
                errors.append(f"finding {index} is not an object.")
                continue
            severity = str(
                finding.get("severity", "")
            ).strip().upper()
            if severity not in {"LOW", "MEDIUM", "HIGH"}:
                errors.append(f"finding {index} has invalid severity.")
            if severity in {"MEDIUM", "HIGH"}:
                blocking = True
            for key in ("requirement", "evidence", "recommendation"):
                value = str(finding.get(key, "")).strip()
                if not value:
                    errors.append(f"finding {index} is missing {key}.")
            evidence = str(finding.get("evidence", "")).strip()
            if evidence and evidence not in changed_corpus:
                errors.append(
                    f"finding {index} evidence is not exact changed code."
                )

        if status == "APPROVED" and blocking:
            errors.append("APPROVED contradicts blocking findings.")
        if status == "BLOCKED" and not findings:
            errors.append("BLOCKED requires at least one finding.")

        return errors

    def _write_log(
        self,
        *,
        attempt: int,
        model: str,
        response: Dict[str, Any],
        errors: Sequence[str],
    ) -> str:
        timestamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        path = self.logs_dir / (
            f"{timestamp}-code-review-attempt-{attempt}.json"
        )
        path.write_text(
            json.dumps(
                {
                    "attempt": attempt,
                    "model": model,
                    "response": response,
                    "validation_errors": list(errors),
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        return str(path)

    @staticmethod
    def _result_from_response(
        response: Dict[str, Any],
        *,
        model: str,
        attempts: int,
        log_path: str,
    ) -> CodeReviewResult:
        findings = [
            CodeReviewFinding(
                severity=str(item["severity"]).strip().upper(),
                requirement=str(item["requirement"]).strip(),
                evidence=str(item["evidence"]).strip(),
                recommendation=str(item["recommendation"]).strip(),
            )
            for item in response.get("findings", [])
        ]
        status = str(response["status"]).strip().upper()
        return CodeReviewResult(
            approved=status == "APPROVED",
            status=status,
            summary=str(response["summary"]).strip(),
            findings=findings,
            model=model,
            attempts=attempts,
            log_path=log_path,
        )


    @classmethod
    def _main_screens_initialization_review(
        cls,
        goal: str,
        changes: Sequence[Dict[str, str]],
    ) -> Optional[CodeReviewResult]:
        lower = (goal or "").lower()
        if not (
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
        ):
            return None
        if len(changes) != 1:
            return CodeReviewResult(
                approved=False,
                status="BLOCKED",
                summary="The proven MainScreens initialization crash permits exactly one source change.",
                findings=[
                    CodeReviewFinding(
                        severity="HIGH",
                        requirement="Change only the Screens.MainScreens property.",
                        evidence=f"Applied change count: {len(changes)}",
                        recommendation="Rollback and apply only the computed MainScreens getter.",
                    )
                ],
                model="deterministic-main-screens-init-code-review",
                attempts=0,
            )
        change = changes[0]
        if not change["relative_path"].replace("\\", "/").endswith(
            "app/src/main/kotlin/com/music/echo/ui/screens/Screens.kt"
        ):
            return CodeReviewResult(
                approved=False,
                status="BLOCKED",
                summary="The proven initialization-cycle fix targeted an unapproved file.",
                findings=[
                    CodeReviewFinding(
                        severity="HIGH",
                        requirement="Modify Screens.kt only.",
                        evidence=change["relative_path"],
                        recommendation="Rollback every non-Screens.kt change.",
                    )
                ],
                model="deterministic-main-screens-init-code-review",
                attempts=0,
            )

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
        findings: List[CodeReviewFinding] = []
        if old_pattern.fullmatch(change["old_text"].strip()) is None:
            findings.append(
                CodeReviewFinding(
                    severity="HIGH",
                    requirement="Replace the exact eager Screens.MainScreens property.",
                    evidence=change["old_text"][:500],
                    recommendation="Use the exact eager MainScreens list property as old_text.",
                )
            )
        if re.sub(r"\s+", "", change["new_text"]) != re.sub(r"\s+", "", safe):
            findings.append(
                CodeReviewFinding(
                    severity="HIGH",
                    requirement="Use the exact typed computed MainScreens getter.",
                    evidence=change["new_text"][:500],
                    recommendation="Use `val MainScreens: List<Screens>` with the exact listOf getter.",
                )
            )
        if old_pattern.search(change["new_text"]):
            findings.append(
                CodeReviewFinding(
                    severity="HIGH",
                    requirement="Do not retain the eager companion snapshot.",
                    evidence=change["new_text"][:500],
                    recommendation="Remove the eager MainScreens initializer entirely.",
                )
            )
        if findings:
            return CodeReviewResult(
                approved=False,
                status="BLOCKED",
                summary="The exact MainScreens initialization-cycle correction was not satisfied.",
                findings=findings,
                model="deterministic-main-screens-init-code-review",
                attempts=0,
            )
        return CodeReviewResult(
            approved=True,
            status="APPROVED",
            summary=(
                "The one-property Screens.kt patch defers nested Screens object lookup "
                "until after class initialization and preserves exact route ordering."
            ),
            findings=[],
            model="deterministic-main-screens-init-code-review",
            attempts=0,
        )

    @classmethod
    def _runtime_crash_guard_review(
        cls,
        goal: str,
        changes: Sequence[Dict[str, str]],
    ) -> Optional[CodeReviewResult]:
        lower = (goal or "").lower()
        runtime_crash_goal = (
            "runtime crash" in lower
            or "nullpointerexception" in lower
            or "screens.getroute" in lower
            or "mainactivity.kt:627" in lower
        )
        if not (runtime_crash_goal and "collector mode" in lower):
            return None
        if len(changes) != 1:
            return CodeReviewResult(
                approved=False,
                status="BLOCKED",
                summary="The proven runtime crash permits exactly one source change.",
                findings=[
                    CodeReviewFinding(
                        severity="HIGH",
                        requirement="Change only one MainActivity expression.",
                        evidence=f"Applied change count: {len(changes)}",
                        recommendation="Rollback and apply only the exact null-safe route expression.",
                    )
                ],
                model="deterministic-runtime-crash-code-review",
                attempts=0,
            )
        change = changes[0]
        if not change["relative_path"].replace("\\", "/").endswith(
            "app/src/main/kotlin/com/music/echo/MainActivity.kt"
        ):
            return CodeReviewResult(
                approved=False,
                status="BLOCKED",
                summary="The proven crash fix targeted an unapproved file.",
                findings=[
                    CodeReviewFinding(
                        severity="HIGH",
                        requirement="Modify MainActivity.kt only.",
                        evidence=change["relative_path"],
                        recommendation="Rollback every non-MainActivity change.",
                    )
                ],
                model="deterministic-runtime-crash-code-review",
                attempts=0,
            )

        contracts = [
            {
                "unsafe": re.compile(
                    r"navigationItems\s*\.\s*map\s*\{\s*"
                    r"it\s*\.\s*route\s*\}\s*\.\s*toSet\s*\(\s*\)",
                    re.DOTALL,
                ),
                "safe": "navigationItems.mapNotNull { it?.route }.toSet()",
                "recommendation": (
                    "Use mapNotNull with it?.route and preserve the existing toSet()."
                ),
                "summary": (
                    "The one-expression MainActivity patch filters the captured "
                    "null Screens entry before reading route and preserves route-set behavior."
                ),
            },
            {
                "unsafe": re.compile(
                    r"navigationItems\s*\.\s*firstOrNull\s*\{\s*"
                    r"it\s*\.\s*route\s*==\s*currentRoute\s*\}\s*"
                    r"!!\s*\.\s*route",
                    re.DOTALL,
                ),
                "safe": (
                    "navigationItems.firstOrNull { it.route == currentRoute }?.route "
                    "?: navigationItems.firstOrNull()?.route ?: Screens.Home.route"
                ),
                "recommendation": (
                    "Use matching route, first available route, then Screens.Home.route."
                ),
                "summary": (
                    "The one-expression MainActivity patch removes the captured "
                    "forced route dereference and adds a bounded top-level fallback."
                ),
            },
        ]

        old_text = change["old_text"]
        new_text = change["new_text"]
        matched = [contract for contract in contracts if contract["unsafe"].fullmatch(old_text.strip())]
        findings: List[CodeReviewFinding] = []
        if len(matched) != 1:
            findings.append(
                CodeReviewFinding(
                    severity="HIGH",
                    requirement="Remove one exact supported Screens.getRoute null-dereference expression.",
                    evidence=old_text[:500],
                    recommendation="Rollback and replace only the exact expression at MainActivity.kt:627.",
                )
            )
            contract = None
        else:
            contract = matched[0]

        if contract is not None:
            normalized_new = re.sub(r"\s+", "", new_text)
            normalized_safe = re.sub(r"\s+", "", contract["safe"])
            if normalized_new != normalized_safe:
                findings.append(
                    CodeReviewFinding(
                        severity="HIGH",
                        requirement="Use the exact bounded null-safe replacement.",
                        evidence=new_text[:500],
                        recommendation=contract["recommendation"],
                    )
                )
            if any(item["unsafe"].search(new_text) for item in contracts):
                findings.append(
                    CodeReviewFinding(
                        severity="HIGH",
                        requirement="The replacement must not retain a supported null-producing expression.",
                        evidence=new_text[:500],
                        recommendation=contract["recommendation"],
                    )
                )

        if findings:
            return CodeReviewResult(
                approved=False,
                status="BLOCKED",
                summary="The exact runtime-crash correction contract was not satisfied.",
                findings=findings,
                model="deterministic-runtime-crash-code-review",
                attempts=0,
            )
        return CodeReviewResult(
            approved=True,
            status="APPROVED",
            summary=contract["summary"],
            findings=[],
            model="deterministic-runtime-crash-code-review",
            attempts=0,
        )

    @classmethod
    def _phase7_transition_review(
        cls,
        goal: str,
        changes: Sequence[Dict[str, str]],
    ) -> Optional[CodeReviewResult]:
        goal_lower = (goal or "").lower()
        if not (
            "collector mode" in goal_lower
            and "online home" in goal_lower
            and "live-disable" in goal_lower
        ):
            return None
        if len(changes) != 1:
            return None
        change = changes[0]
        if not change["relative_path"].replace("\\", "/").endswith(
            "app/src/main/kotlin/com/music/echo/MainActivity.kt"
        ):
            return None

        new_text = change["new_text"]
        old_text = change["old_text"]
        required = {
            "previous state": (
                "val previousCollectorMode = remember { mutableStateOf(collectorMode) }"
            ),
            "effect key": "LaunchedEffect(collectorMode, currentRoute)",
            "enabled redirect": (
                "if (collectorMode && (currentRoute == Screens.Home.route || "
                "currentRoute == Screens.ListenTogether.route))"
            ),
            "disabled transition guard": (
                "else if (previousCollectorMode.value && !collectorMode)"
            ),
            "Home navigation": "navController.navigate(Screens.Home.route)",
            "bounded back stack": (
                "popUpTo(navController.graph.startDestinationId)"
            ),
            "single top": "launchSingleTop = true",
            "state update": "previousCollectorMode.value = collectorMode",
        }
        missing = [name for name, token in required.items() if token not in new_text]
        findings: List[CodeReviewFinding] = []
        if missing:
            findings.append(
                CodeReviewFinding(
                    severity="HIGH",
                    requirement=(
                        "Implement the exact guarded Collector Mode true-to-false "
                        "transition contract."
                    ),
                    evidence=new_text[:500] or "No changed source",
                    recommendation="Add missing elements: " + ", ".join(missing),
                )
            )
        if "previousCollectorMode" in old_text:
            # The broad deterministic T004 replacement intentionally includes
            # the state added by T003 in its old context. This is allowed.
            pass
        if new_text.count("previousCollectorMode.value && !collectorMode") != 1:
            findings.append(
                CodeReviewFinding(
                    severity="HIGH",
                    requirement="Add exactly one live-disable transition guard.",
                    evidence=(
                        "previousCollectorMode.value && !collectorMode"
                        if "previousCollectorMode.value && !collectorMode" in new_text
                        else new_text[:500]
                    ),
                    recommendation="Keep one guarded true-to-false branch only.",
                )
            )
        if new_text.count("previousCollectorMode.value = collectorMode") != 1:
            findings.append(
                CodeReviewFinding(
                    severity="HIGH",
                    requirement="Update the remembered mode exactly once per effect run.",
                    evidence=(
                        "previousCollectorMode.value = collectorMode"
                        if "previousCollectorMode.value = collectorMode" in new_text
                        else new_text[:500]
                    ),
                    recommendation=(
                        "Place one previousCollectorMode.value assignment at the end "
                        "of the LaunchedEffect body."
                    ),
                )
            )
        if "else if (!collectorMode)" in new_text:
            findings.append(
                CodeReviewFinding(
                    severity="HIGH",
                    requirement="Do not navigate on initial false composition.",
                    evidence="else if (!collectorMode)",
                    recommendation=(
                        "Guard the disabled branch with previousCollectorMode.value "
                        "&& !collectorMode."
                    ),
                )
            )

        if findings:
            return CodeReviewResult(
                approved=False,
                status="BLOCKED",
                summary=(
                    "The deterministic Phase 7 implementation contract is incomplete."
                ),
                findings=findings,
                model="deterministic-phase7-code-review",
                attempts=0,
            )
        return CodeReviewResult(
            approved=True,
            status="APPROVED",
            summary=(
                "The applied MainActivity patch exactly implements the bounded "
                "Collector Mode true-to-false transition and preserves the "
                "existing enabled redirect."
            ),
            findings=[],
            model="deterministic-phase7-code-review",
            attempts=0,
        )

    @classmethod
    def _owner_contract_review(
        cls,
        goal: str,
        changes: Sequence[Dict[str, str]],
    ) -> Optional[CodeReviewResult]:
        if not is_owner_approved_contract(goal):
            return None
        try:
            scope = parse_owner_contract_scope(goal)
        except Exception as error:
            return CodeReviewResult(
                approved=False,
                status="BLOCKED",
                summary="Owner-contract review could not parse the exact scope.",
                findings=[
                    CodeReviewFinding(
                        severity="HIGH",
                        requirement="Preserve a parseable exact owner target scope.",
                        evidence=str(error),
                        recommendation="Repair the owner contract before execution.",
                    )
                ],
                model="deterministic-owner-contract-review",
                attempts=0,
            )

        expected = {path: operation for operation, path in scope}
        actual = {change["relative_path"]: change for change in changes}
        findings: List[CodeReviewFinding] = []
        unexpected = sorted(set(actual) - set(expected))
        missing = sorted(set(expected) - set(actual))
        if unexpected:
            findings.append(
                CodeReviewFinding(
                    severity="HIGH",
                    requirement="Do not change files outside the exact owner scope.",
                    evidence=", ".join(unexpected),
                    recommendation="Rollback every unauthorized source change.",
                )
            )
        if missing:
            findings.append(
                CodeReviewFinding(
                    severity="HIGH",
                    requirement="Apply every exact owner-approved target operation.",
                    evidence=", ".join(missing),
                    recommendation="Complete the missing target operations before build.",
                )
            )
        for path, operation in expected.items():
            change = actual.get(path)
            if not change:
                continue
            if operation == "add" and change.get("old_text"):
                findings.append(
                    CodeReviewFinding(
                        severity="HIGH",
                        requirement=f"Create {path} as a new file.",
                        evidence="ADD target contains non-empty prior source.",
                        recommendation="Stop because the owner-approved ADD precondition drifted.",
                    )
                )
            if operation == "modify" and not change.get("old_text"):
                findings.append(
                    CodeReviewFinding(
                        severity="HIGH",
                        requirement=f"Modify the existing file {path}.",
                        evidence="MODIFY target has no recorded prior source.",
                        recommendation="Record and review the exact existing source change.",
                    )
                )
            if not str(change.get("new_text", "")).strip():
                findings.append(
                    CodeReviewFinding(
                        severity="HIGH",
                        requirement=f"Produce non-empty source for {path}.",
                        evidence="Resulting source is empty.",
                        recommendation="Regenerate the bounded implementation.",
                    )
                )

        if findings:
            return CodeReviewResult(
                approved=False,
                status="BLOCKED",
                summary="The applied source does not satisfy the exact owner scope.",
                findings=findings,
                model="deterministic-owner-contract-review",
                attempts=0,
            )
        return CodeReviewResult(
            approved=True,
            status="APPROVED",
            summary=(
                "All exact owner-approved ADD and MODIFY targets were applied "
                "with no source-scope expansion. Build and grouped runtime "
                "verification remain mandatory."
            ),
            findings=[],
            model="deterministic-owner-contract-review",
            attempts=0,
        )

    def review(
        self,
        *,
        goal: str,
        task_description: str,
        applied_changes: Sequence[Dict[str, Any]],
    ) -> CodeReviewResult:
        changes = self._normalized_changes(applied_changes)
        if not changes:
            return CodeReviewResult(
                approved=False,
                status="BLOCKED",
                summary="No applied source changes were available for review.",
                findings=[
                    CodeReviewFinding(
                        severity="HIGH",
                        requirement="Review actual applied code.",
                        evidence="No applied changes",
                        recommendation="Record structured applied changes first.",
                    )
                ],
                model="deterministic-contract-review",
                attempts=0,
            )

        owner_result = self._owner_contract_review(goal, changes)
        if owner_result is not None:
            return owner_result

        main_screens_result = self._main_screens_initialization_review(
            goal,
            changes,
        )
        if main_screens_result is not None:
            return main_screens_result

        runtime_result = self._runtime_crash_guard_review(goal, changes)
        if runtime_result is not None:
            return runtime_result

        phase7_result = self._phase7_transition_review(goal, changes)
        if phase7_result is not None:
            return phase7_result

        strict_contract = deterministic_implementation_contract(
            goal,
            [change["relative_path"] for change in changes],
        )
        if strict_contract is not None:
            message = fail_closed_message("CODE_REVIEW", strict_contract)
            return CodeReviewResult(
                approved=False,
                status="BLOCKED",
                summary=message,
                findings=[
                    CodeReviewFinding(
                        severity="HIGH",
                        requirement=(
                            "A recognized deterministic patch must be reviewed by "
                            "its exact deterministic semantic reviewer."
                        ),
                        evidence=changes[0]["new_text"][:500],
                        recommendation=(
                            "Stop and repair the deterministic review contract; do "
                            "not route this patch to a model."
                        ),
                    )
                ],
                model="strict-policy-no-model-fallback",
                attempts=0,
            )

        deterministic_findings = self._deterministic_contract_findings(
            goal,
            changes,
        )
        if deterministic_findings:
            return CodeReviewResult(
                approved=False,
                status="BLOCKED",
                summary=(
                    "The applied patch violates an explicit deterministic "
                    "owner constraint."
                ),
                findings=deterministic_findings,
                model="deterministic-contract-review",
                attempts=0,
            )

        model = self.model_router.resolve("code_review", prompt=goal)
        feedback: List[str] = []
        last_log = ""
        last_errors: List[str] = []

        for attempt in range(1, self.max_attempts + 1):
            prompt = self._build_prompt(
                goal,
                task_description,
                changes,
                feedback,
            )
            try:
                raw = self.client.structured_chat(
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
                response = self._extract_json_object(raw)
            except Exception as error:
                response = {}
                last_errors = [str(error)]
            else:
                last_errors = self._validate_response(response, changes)

            last_log = self._write_log(
                attempt=attempt,
                model=model,
                response=response,
                errors=last_errors,
            )

            if not last_errors:
                return self._result_from_response(
                    response,
                    model=model,
                    attempts=attempt,
                    log_path=last_log,
                )

            feedback = list(last_errors)

        return CodeReviewResult(
            approved=False,
            status="BLOCKED",
            summary="Code review could not produce a verified approval.",
            findings=[
                CodeReviewFinding(
                    severity="HIGH",
                    requirement="Obtain a validated semantic code review.",
                    evidence="; ".join(last_errors) or "No valid response",
                    recommendation=(
                        "Regenerate the patch or inspect the review log: "
                        + last_log
                    ),
                )
            ],
            model=model,
            attempts=self.max_attempts,
            log_path=last_log,
        )

    @staticmethod
    def generate_report(result: CodeReviewResult) -> str:
        lines = [
            "=" * 70,
            "POST-IMPLEMENTATION CODE REVIEW",
            "=" * 70,
            f"Status   : {result.status}",
            f"Model    : {result.model}",
            f"Attempts : {result.attempts}",
            "",
            result.summary,
        ]
        if result.findings:
            lines.extend(["", "FINDINGS", "-" * 70])
            for finding in result.findings:
                lines.extend(
                    [
                        f"[{finding.severity}] {finding.requirement}",
                        f"Evidence: {finding.evidence}",
                        f"Fix: {finding.recommendation}",
                    ]
                )
        if result.log_path:
            lines.extend(["", f"Review log: {result.log_path}"])
        return "\n".join(lines)
