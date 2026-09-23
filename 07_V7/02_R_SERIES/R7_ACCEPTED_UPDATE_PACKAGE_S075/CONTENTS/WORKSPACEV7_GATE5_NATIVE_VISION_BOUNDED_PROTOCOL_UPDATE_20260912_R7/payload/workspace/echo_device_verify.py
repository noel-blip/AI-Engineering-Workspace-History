"""Model-led, evidence-grounded Echo Music device verification.

The local LLM interprets live device evidence and selects bounded navigation actions.
This module remains the deterministic body: it captures screenshots/UI semantics,
validates model actions, executes one safe action, records evidence, performs pixel and
media checks, and guarantees cleanup. It must not independently invent product meaning
or promote an unproven navigation failure into an Echo Music defect.
"""

from __future__ import annotations

import collections
import hashlib
import io
import itertools
import json
import math
import re
import sqlite3
import tempfile
import time
import xml.etree.ElementTree as ET
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Mapping, Optional, Protocol, Sequence, Tuple

from .android_media_probe import (
    AndroidMediaSourceProbe,
    SOURCE_ABSENT,
    SOURCE_AMBIGUOUS,
    SOURCE_PRESENT,
    SOURCE_UNSUPPORTED,
    SourceMediaFacts,
    expected_app_behavior,
)
from .constants import SUPPORTED_ECHO_AUTONOMOUS_DEVICE_CRITERIA
from .errors import VerificationError
from .io_utils import atomic_write_bytes, atomic_write_json, sha256_bytes, sha256_file, utc_now


MAX_DATABASE_BYTES = 256 * 1024 * 1024
MAX_SCREEN_PAGES = 128
MAX_UI_BYTES = 8 * 1024 * 1024
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
ECHO_PACKAGE = "iad1tya.echo.music.debug"
MODEL_NAVIGATION_USER_PAYLOAD_MAX_BYTES = 8 * 1024
MODEL_NAVIGATION_BASE_PAYLOAD_MAX_BYTES = 7 * 1024
MAX_MODEL_NAVIGATION_VISIBLE_LABELS = 32
MAX_MODEL_NAVIGATION_CANDIDATES = 48
MAX_MODEL_NAVIGATION_HISTORY = 6
MODEL_NAVIGATION_ACTIONS = {
    "TAP_NODE",
    "PRESS_BACK",
    "SCROLL_DOWN",
    "SCROLL_UP",
    "WAIT",
    "NONE",
}
MODEL_NAVIGATION_STATUSES = {"CONTINUE", "GOAL_REACHED", "BLOCKED"}
MODEL_NAVIGATION_STRATEGY_STATUSES = {
    "PROGRESSING",
    "INTENTIONAL_RETRY",
    "RECOVERING",
    "WAITING",
    "UNCERTAIN",
    "COMPLETE",
    "BLOCKED",
}
MODEL_NAVIGATION_TARGET_MATCHES = {
    "NONE",
    "NAME_ONLY",
    "POSSIBLE",
    "GOAL_CONFIRMED",
    "UNCERTAIN",
}
MAX_MODEL_NAVIGATION_TARGET_OCCURRENCES = 8



class EchoADB(Protocol):
    def run(self, args: Sequence[str], *, timeout: float = 60):
        ...

    def run_bytes(self, args: Sequence[str], *, timeout: float = 60) -> bytes:
        ...


class EchoNavigationPlanner(Protocol):
    """Local-model brain interface for one bounded navigation decision."""

    def plan(
        self,
        *,
        goal: Mapping[str, Any],
        state: Mapping[str, Any],
        history: Sequence[Mapping[str, Any]],
        call_dir: Path,
    ) -> Mapping[str, Any]:
        ...


@dataclass(frozen=True)
class EchoSongRecord:
    id: str
    title: str
    thumbnail_url: str
    album_id: str
    album_name: str
    duration_seconds: int
    mime_type: str
    codecs: str

    @property
    def source_uri(self) -> str:
        for candidate in (self.id, self.thumbnail_url):
            if re.fullmatch(r"content://media/external/audio/media/\d+", str(candidate)):
                return str(candidate)
        return ""

    @property
    def is_eac3(self) -> bool:
        """Database hint only; source-probe facts are authoritative for verdicts."""
        probe = f"{self.mime_type} {self.codecs}".casefold()
        markers = ("eac3", "e-ac-3", "ec-3", "ec3", "joc")
        return any(marker in probe for marker in markers)


@dataclass(frozen=True)
class UINode:
    text: str
    content_desc: str
    class_name: str
    bounds: str
    clickable: bool
    checkable: bool
    checked: bool
    scrollable: bool

    @property
    def center(self) -> Tuple[int, int]:
        return bounds_center(self.bounds)

    @property
    def geometry(self) -> Tuple[int, int, int, int]:
        return parse_bounds(self.bounds)


@dataclass
class ArtworkObservation:
    title: str
    page_index: int
    tap_x: int
    tap_y: int
    crop_bounds: Tuple[int, int, int, int]
    dhash: str
    entropy: float
    grayscale_stddev: float
    edge_density: float
    crop_path: str
    screenshot_path: str
    ui_path: str
    record_id: str = ""
    source_status: str = SOURCE_AMBIGUOUS
    source_artwork_sha256: Optional[str] = None
    source_dhash: Optional[str] = None
    expected_behavior: str = "block_without_app_defect_conclusion"
    comparison_distance: Optional[int] = None
    verdict: str = "PENDING"

    @property
    def identity(self) -> Tuple[str, str]:
        return self.title, self.dhash


@dataclass
class EchoAutonomousResult:
    success: bool
    criteria: List[str]
    checks: List[Dict[str, Any]] = field(default_factory=list)
    failures: List[str] = field(default_factory=list)
    evidence_paths: List[str] = field(default_factory=list)
    local_song_count: int = 0
    observed_song_count: int = 0
    eac3_song_count: int = 0
    collector_mode_restored: bool = False
    source_probe_restored: bool = False
    source_inventoried_count: int = 0
    outcome_classification: str = "PENDING"
    source_or_applicability_blockers: List[Dict[str, Any]] = field(default_factory=list)
    verifier_or_evidence_blockers: List[Dict[str, Any]] = field(default_factory=list)
    app_defect_candidates: List[Dict[str, Any]] = field(default_factory=list)
    verifier_owned_state_restored: bool = False
    playback_cleanup_restored: bool = False
    created_utc: str = ""


def classify_verification_failure(stage: str, error: Exception) -> Dict[str, Any]:
    details = getattr(error, "details", None)
    details = dict(details) if isinstance(details, Mapping) else {}
    explicit_no_app_defect = details.get("app_defect_conclusion") is False
    explicit_category = str(details.get("failure_category", "")).strip()
    source_classification = str(details.get("classification", ""))
    source_statuses = {SOURCE_ABSENT, SOURCE_AMBIGUOUS, SOURCE_UNSUPPORTED}
    allowed_categories = {
        "SOURCE_OR_APPLICABILITY_BLOCKER",
        "VERIFIER_OR_EVIDENCE_BLOCKER",
        "APP_DEFECT_CANDIDATE",
    }
    # Programming errors, missing methods, model protocol failures, unproven
    # navigation routes, and other unexpected verifier exceptions are defects in
    # the evidence system. They can never be promoted into an Echo Music defect.
    if explicit_category in allowed_categories:
        category = explicit_category
    elif not isinstance(error, VerificationError):
        category = "VERIFIER_OR_EVIDENCE_BLOCKER"
    elif source_classification in source_statuses:
        category = "SOURCE_OR_APPLICABILITY_BLOCKER"
    elif explicit_no_app_defect or stage in {
        "CONTRACT",
        "DATABASE",
        "SOURCE_INVENTORY",
        "UI_COLLECTION",
        "MODEL_PLANNING",
        "NAVIGATION",
    }:
        category = "VERIFIER_OR_EVIDENCE_BLOCKER"
    else:
        category = "APP_DEFECT_CANDIDATE"
    return {
        "stage": stage,
        "category": category,
        "message": str(error),
        "error_type": type(error).__name__,
        "code": getattr(error, "code", None),
        "verdict": getattr(error, "verdict", None),
        "details": details,
        "app_defect_conclusion": category == "APP_DEFECT_CANDIDATE",
    }


def parse_bounds(value: str) -> Tuple[int, int, int, int]:
    match = re.fullmatch(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]", str(value))
    if not match:
        raise VerificationError(f"Invalid UIAutomator bounds: {value}", device=True)
    left, top, right, bottom = map(int, match.groups())
    if right <= left or bottom <= top:
        raise VerificationError(f"Invalid UIAutomator bounds geometry: {value}", device=True)
    return left, top, right, bottom


def bounds_center(value: str) -> Tuple[int, int]:
    left, top, right, bottom = parse_bounds(value)
    return (left + right) // 2, (top + bottom) // 2


def parse_ui_nodes(xml: str) -> List[UINode]:
    try:
        root = ET.fromstring(xml)
    except ET.ParseError as exc:
        raise VerificationError("UIAutomator returned invalid XML.", device=True) from exc
    if root.tag != "hierarchy":
        raise VerificationError("UIAutomator XML root is not hierarchy.", device=True)
    nodes: List[UINode] = []
    for raw in root.iter("node"):
        attrs = raw.attrib
        bounds = attrs.get("bounds", "")
        if not bounds:
            continue
        parse_bounds(bounds)
        nodes.append(UINode(
            text=attrs.get("text", ""),
            content_desc=attrs.get("content-desc", ""),
            class_name=attrs.get("class", ""),
            bounds=bounds,
            clickable=attrs.get("clickable") == "true",
            checkable=attrs.get("checkable") == "true",
            checked=attrs.get("checked") == "true",
            scrollable=attrs.get("scrollable") == "true",
        ))
    if not nodes:
        raise VerificationError("UIAutomator hierarchy contains no nodes.", device=True)
    return nodes


def select_label_node(
    nodes: Sequence[UINode],
    label: str,
    *,
    exact: bool = True,
    prefer_lower: bool = False,
    minimum_y: Optional[int] = None,
    maximum_y: Optional[int] = None,
) -> Optional[UINode]:
    needle = label.casefold()
    candidates: List[UINode] = []
    for node in nodes:
        values = [node.text, node.content_desc]
        matched = False
        for value in values:
            folded = value.casefold()
            if exact and folded == needle:
                matched = True
            elif not exact and needle in folded:
                matched = True
        if not matched:
            continue
        _, top, _, bottom = node.geometry
        center_y = (top + bottom) // 2
        if minimum_y is not None and center_y < minimum_y:
            continue
        if maximum_y is not None and center_y > maximum_y:
            continue
        candidates.append(node)
    if not candidates:
        return None

    def score(node: UINode) -> Tuple[int, int, int]:
        left, top, right, bottom = node.geometry
        area = (right - left) * (bottom - top)
        center_y = (top + bottom) // 2
        y_score = -center_y if prefer_lower else center_y
        return (0 if node.clickable else 1, y_score, -area)

    return sorted(candidates, key=score)[0]


def _structural_label_context(
    visible_labels: Sequence[Tuple[str, Tuple[int, int, int, int]]],
    bounds: Tuple[int, int, int, int],
    *,
    excluded_bounds: Optional[Tuple[int, int, int, int]] = None,
) -> Tuple[List[str], List[str]]:
    """Return geometry-only row and nearby label context without assigning meaning."""
    left, top, right, bottom = bounds
    center_y = (top + bottom) // 2
    height = max(1, bottom - top)
    row_band = max(90, int(height * 0.8))
    nearby_band = max(180, int(height * 1.8))
    row_context: List[str] = []
    nearby_context: List[str] = []
    for label, other in visible_labels:
        if excluded_bounds is not None and other == excluded_bounds:
            continue
        o_left, o_top, o_right, o_bottom = other
        other_center_y = (o_top + o_bottom) // 2
        horizontal_gap = max(0, left - o_right, o_left - right)
        if abs(other_center_y - center_y) <= row_band and horizontal_gap <= 560:
            if label not in row_context:
                row_context.append(label)
        elif abs(other_center_y - center_y) <= nearby_band and horizontal_gap <= 1000:
            if label not in nearby_context:
                nearby_context.append(label)
    return row_context, nearby_context


def _normalize_goal_semantic_value(value: Any) -> str:
    return " ".join(str(value or "").split()).casefold()

def navigation_action_candidates(
    nodes: Sequence[UINode],
    *,
    maximum: int = 96,
) -> Tuple[List[Dict[str, Any]], List[UINode]]:
    """Expose actionable nodes plus structural context; Python assigns no product meaning."""
    visible_labels: List[Tuple[str, Tuple[int, int, int, int]]] = []
    for item in nodes:
        label=(item.text or item.content_desc).strip()
        if label:
            visible_labels.append((label,item.geometry))

    records: List[Dict[str, Any]]=[]
    action_nodes: List[UINode]=[]
    seen: set[Tuple[str,str,str,bool,bool]]=set()
    for item in nodes:
        if not (item.clickable or item.checkable):
            continue
        key=(item.text,item.content_desc,item.bounds,item.clickable,item.checkable)
        if key in seen:
            continue
        seen.add(key)
        row_context, nearby_context = _structural_label_context(
            visible_labels,
            item.geometry,
            excluded_bounds=item.geometry,
        )
        node_id=len(action_nodes)
        action_nodes.append(item)
        records.append({
            "node_id":node_id,
            "text":item.text,
            "content_desc":item.content_desc,
            "class_name":item.class_name,
            "bounds":item.bounds,
            "clickable":item.clickable,
            "checkable":item.checkable,
            "checked":item.checked,
            "scrollable":item.scrollable,
            "row_context":row_context[:6],
            "nearby_context":nearby_context[:6],
        })
        if len(records)>=maximum:
            break
    return records, action_nodes


def validate_navigation_decision(
    decision: Mapping[str, Any],
    *,
    candidate_count: int,
    goal: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    """Validate protocol/safety invariants, not the model's domain interpretation."""
    required={
        "status","screen_domain","action","node_id","reason","confidence",
        "strategy_status","target_match","observed_target_name",
        "observed_target_kind","observed_target_state",
    }
    missing=sorted(required.difference(decision))
    unexpected=sorted(set(decision).difference(required))
    if missing or unexpected:
        raise VerificationError(
            "Navigation model response violated the closed action contract.",
            device=True,
            details={"missing_keys":missing,"unexpected_keys":unexpected,
                     "failure_category":"VERIFIER_OR_EVIDENCE_BLOCKER","app_defect_conclusion":False},
        )
    normalized={key:decision[key] for key in required}
    status=str(normalized["status"])
    domain=" ".join(str(normalized["screen_domain"]).split())
    action=str(normalized["action"])
    confidence=str(normalized["confidence"])
    reason=" ".join(str(normalized["reason"]).split())
    strategy_status=str(normalized["strategy_status"])
    target_match=str(normalized["target_match"])
    observed_name=" ".join(str(normalized["observed_target_name"]).split())
    observed_kind=" ".join(str(normalized["observed_target_kind"]).split())
    observed_state=" ".join(str(normalized["observed_target_state"]).split())
    node_id=normalized["node_id"]

    if status not in MODEL_NAVIGATION_STATUSES:
        raise VerificationError(f"Navigation model returned unsupported status: {status}",device=True)
    if not domain or len(domain)>120:
        raise VerificationError("Navigation model screen_domain must be a non-blank bounded description.",device=True)
    if action not in MODEL_NAVIGATION_ACTIONS:
        raise VerificationError(f"Navigation model returned unsupported action: {action}",device=True)
    if confidence not in {"HIGH","MEDIUM","LOW"} or not reason:
        raise VerificationError("Navigation model response lacks a grounded confidence/reason.",device=True)
    if strategy_status not in MODEL_NAVIGATION_STRATEGY_STATUSES:
        raise VerificationError(f"Navigation model returned unsupported strategy_status: {strategy_status}",device=True)
    if target_match not in MODEL_NAVIGATION_TARGET_MATCHES:
        raise VerificationError(f"Navigation model returned unsupported target_match: {target_match}",device=True)
    if not isinstance(node_id,int) or isinstance(node_id,bool):
        raise VerificationError("Navigation model node_id must be an integer.",device=True)

    if status=="CONTINUE":
        if action=="NONE":
            raise VerificationError("Navigation model cannot continue without selecting an action.",device=True)
        if strategy_status in {"COMPLETE","BLOCKED"}:
            raise VerificationError("Navigation model CONTINUE status cannot claim COMPLETE or BLOCKED strategy state.",device=True)
    if status in {"GOAL_REACHED","BLOCKED"} and action!="NONE":
        raise VerificationError("Navigation model terminal status must use action NONE.",device=True)
    if status=="GOAL_REACHED" and strategy_status!="COMPLETE":
        raise VerificationError("Navigation model GOAL_REACHED must use strategy_status COMPLETE.",device=True)
    if status=="BLOCKED" and strategy_status!="BLOCKED":
        raise VerificationError("Navigation model BLOCKED must use strategy_status BLOCKED.",device=True)
    if action=="TAP_NODE":
        if node_id<0 or node_id>=candidate_count:
            raise VerificationError(f"Navigation model selected an unavailable node_id: {node_id}",device=True,
                                    details={"candidate_count":candidate_count,"failure_category":"VERIFIER_OR_EVIDENCE_BLOCKER","app_defect_conclusion":False})
    elif node_id!=-1:
        raise VerificationError("Navigation model must use node_id=-1 for non-node actions.",device=True)

    if status=="GOAL_REACHED":
        if target_match!="GOAL_CONFIRMED":
            raise VerificationError("Navigation model GOAL_REACHED must explicitly confirm the generic goal semantics.",device=True)
        current_goal=goal or {}
        expected={
            "name":_normalize_goal_semantic_value(current_goal.get("target_name","")),
            "kind":_normalize_goal_semantic_value(current_goal.get("target_kind","")),
            "state":_normalize_goal_semantic_value(current_goal.get("target_state","")),
        }
        actual={
            "name":_normalize_goal_semantic_value(observed_name),
            "kind":_normalize_goal_semantic_value(observed_kind),
            "state":_normalize_goal_semantic_value(observed_state),
        }
        if not all(expected.values()):
            raise VerificationError("Navigation goal omitted generic target name/kind/state semantics.",device=True)
        if actual!=expected:
            raise VerificationError(
                "Navigation model GOAL_REACHED semantics do not match the requested generic target name/kind/state.",
                device=True,
                details={"expected":expected,"observed":actual,"failure_category":"VERIFIER_OR_EVIDENCE_BLOCKER","app_defect_conclusion":False},
            )
    return {
        "status":status,"screen_domain":domain,"action":action,"node_id":node_id,
        "reason":reason,"confidence":confidence,"strategy_status":strategy_status,
        "target_match":target_match,"observed_target_name":observed_name,
        "observed_target_kind":observed_kind,"observed_target_state":observed_state,
    }




def _compact_navigation_text(value: Any, *, maximum: int = 120) -> str:
    text = " ".join(str(value or "").split())
    if len(text) <= maximum:
        return text
    return text[: max(0, maximum - 1)] + "…"


def _normalize_navigation_semantic_text(value: Any) -> str:
    """Normalize volatile presentation counters without erasing product labels."""
    text = _compact_navigation_text(value, maximum=160).casefold()
    text = re.sub(r"\b\d{1,3}:\d{2}(?::\d{2})?\b", "<time>", text)
    text = re.sub(r"\b\d{1,3}%\b", "<percent>", text)
    return text


def navigation_semantic_fingerprint(
    screen_facts: Mapping[str, Any],
    candidates: Sequence[Mapping[str, Any]],
) -> str:
    """Hash stable structural observations; recurrence is evidence, never a strategy verdict."""
    labels=[]; seen=set()
    for value in screen_facts.get("visible_labels",[]):
        normalized=_normalize_navigation_semantic_text(value)
        if normalized and normalized not in seen:
            seen.add(normalized); labels.append(normalized)
    candidate_signals=[]
    for item in candidates:
        direct=_normalize_navigation_semantic_text(str(item.get("text","")) or str(item.get("content_desc","")))
        def norm(values, limit):
            out=[]
            for value in values:
                x=_normalize_navigation_semantic_text(value)
                if x and x not in out: out.append(x)
            return out[:limit]
        candidate_signals.append({
            "node_id":int(item.get("node_id",-1)),"label":direct,
            "row_context":norm(item.get("row_context",[]),4),
            "nearby_context":norm(item.get("nearby_context",[]),3),
            "checkable":bool(item.get("checkable",False)),"checked":bool(item.get("checked",False)),
            "scrollable":bool(item.get("scrollable",False)),
        })
    occurrences=[]
    for item in screen_facts.get("target_name_occurrences",[]):
        if not isinstance(item,Mapping): continue
        occurrences.append({
            "text":_normalize_navigation_semantic_text(item.get("text","")),
            "row_context":[_normalize_navigation_semantic_text(v) for v in item.get("row_context",[])[:4]],
            "nearby_context":[_normalize_navigation_semantic_text(v) for v in item.get("nearby_context",[])[:3]],
        })
    semantic={
        "is_library_root":bool(screen_facts.get("is_library_root",False)),
        "local_entry_visible":bool(screen_facts.get("local_entry_visible",False)),
        "local_page_visible":bool(screen_facts.get("local_page_visible",False)),
        "view_artist_visible":bool(screen_facts.get("view_artist_visible",False)),
        "target_name_occurrence_count":int(screen_facts.get("target_name_occurrence_count",0)),
        "target_name_occurrences":occurrences[:MAX_MODEL_NAVIGATION_TARGET_OCCURRENCES],
        "online_album_empty_state_visible":bool(screen_facts.get("online_album_empty_state_visible",False)),
        "visible_labels":labels,"action_candidates":candidate_signals,
    }
    return sha256_bytes(json.dumps(semantic,ensure_ascii=False,sort_keys=True,separators=(",",":")).encode("utf-8"))


def _navigation_model_candidate_projection(item: Mapping[str, Any]) -> Dict[str, Any]:
    direct=_compact_navigation_text(str(item.get("text","")) or str(item.get("content_desc","")),maximum=96)
    row=[]
    for value in item.get("row_context",[]):
        x=_compact_navigation_text(value,maximum=72)
        if x and x not in row: row.append(x)
    nearby=[]
    for value in item.get("nearby_context",[]):
        x=_compact_navigation_text(value,maximum=72)
        if x and x not in nearby: nearby.append(x)
    record: Dict[str,Any]={"node_id":int(item.get("node_id",-1))}
    if direct: record["label"]=direct
    ui_class=_compact_navigation_text(str(item.get("class_name","")),maximum=64)
    if ui_class: record["ui_class"]=ui_class.rsplit(".",1)[-1]
    if row: record["row_context"]=row[:3]
    if nearby: record["nearby_context"]=nearby[:2]
    if bool(item.get("checkable",False)):
        record["checkable"]=True; record["checked"]=bool(item.get("checked",False))
    if bool(item.get("scrollable",False)): record["scrollable"]=True
    return record


def compact_navigation_model_payload(
    *, goal: Mapping[str, Any], state: Mapping[str, Any], history: Sequence[Mapping[str, Any]],
) -> Dict[str, Any]:
    """Bound the brain's working context while preserving complete raw evidence out of band."""
    raw_screen=state.get("screen_facts"); raw_screen=raw_screen if isinstance(raw_screen,Mapping) else {}
    raw_candidates=state.get("action_candidates"); raw_candidates=list(raw_candidates) if isinstance(raw_candidates,list) else []
    goal_projection={
        "goal_id":_compact_navigation_text(goal.get("goal_id","navigation-goal"),maximum=80),
        "description":_compact_navigation_text(goal.get("description",""),maximum=300),
        "target_name":_compact_navigation_text(goal.get("target_name",""),maximum=120),
        "target_kind":_compact_navigation_text(goal.get("target_kind",""),maximum=100),
        "target_state":_compact_navigation_text(goal.get("target_state",""),maximum=100),
        "target_qualifiers":[_compact_navigation_text(x,maximum=150) for x in list(goal.get("target_qualifiers",[]))[:6]],
        "source_domain":_compact_navigation_text(goal.get("source_domain",""),maximum=60),
        "anchor_names":[_compact_navigation_text(x,maximum=80) for x in list(goal.get("anchor_names",[]))[:8]],
        "known_architecture":[_compact_navigation_text(x,maximum=160) for x in list(goal.get("known_architecture",[]))[:6]],
        "forbidden_library_root_labels":[_compact_navigation_text(x,maximum=60) for x in list(goal.get("forbidden_library_root_labels",[]))[:8]],
        "allowed_actions":[_compact_navigation_text(x,maximum=40) for x in list(goal.get("allowed_actions",[]))[:12]],
    }
    visible=[]
    for value in raw_screen.get("visible_labels",[]):
        x=_compact_navigation_text(value,maximum=90)
        if x and x not in visible: visible.append(x)
    pinned_terms={x.casefold() for x in [goal_projection["target_name"],*goal_projection["anchor_names"]] if x}
    indexed=list(enumerate(visible)); indexed.sort(key=lambda pair:(0 if any(term==pair[1].casefold() or term in pair[1].casefold() for term in pinned_terms) else 1,pair[0]))
    model_labels=[label for _,label in indexed[:MAX_MODEL_NAVIGATION_VISIBLE_LABELS]]
    projected=[_navigation_model_candidate_projection(x) for x in raw_candidates]
    def priority(item):
        signals=[str(item.get("label","")),*[str(v) for v in item.get("row_context",[])],*[str(v) for v in item.get("nearby_context",[])]]
        folded=" | ".join(signals).casefold()
        return (0 if any(term and term in folded for term in pinned_terms) else 1,int(item.get("node_id",1_000_000)))
    projected.sort(key=priority)
    occurrences=[]
    for item in list(raw_screen.get("target_name_occurrences",[]))[:MAX_MODEL_NAVIGATION_TARGET_OCCURRENCES]:
        if not isinstance(item,Mapping): continue
        occurrences.append({
            "text":_compact_navigation_text(item.get("text",""),maximum=100),
            "bounds":_compact_navigation_text(item.get("bounds",""),maximum=40),
            "clickable":bool(item.get("clickable",False)),
            "row_context":[_compact_navigation_text(v,maximum=70) for v in item.get("row_context",[])[:4]],
            "nearby_context":[_compact_navigation_text(v,maximum=70) for v in item.get("nearby_context",[])[:2]],
        })
    screen_projection={
        "is_library_root":bool(raw_screen.get("is_library_root",False)),
        "local_entry_visible":bool(raw_screen.get("local_entry_visible",False)),
        "local_page_visible":bool(raw_screen.get("local_page_visible",False)),
        "view_artist_visible":bool(raw_screen.get("view_artist_visible",False)),
        "target_name_occurrence_count":int(raw_screen.get("target_name_occurrence_count",0)),
        "target_name_occurrences":occurrences,
        "online_album_empty_state_visible":bool(raw_screen.get("online_album_empty_state_visible",False)),
        "visible_labels":model_labels,
    }
    compact_history=[]
    for item in history[-MAX_MODEL_NAVIGATION_HISTORY:]:
        selected=item.get("selected_candidate")
        compact_history.append({
            "step":int(item.get("step",0)),
            "semantic_state":_compact_navigation_text(item.get("state_fingerprint",""),maximum=20),
            "screen_domain":_compact_navigation_text(item.get("screen_domain",""),maximum=50),
            "status":_compact_navigation_text(item.get("status",""),maximum=20),
            "strategy_status":_compact_navigation_text(item.get("strategy_status",""),maximum=24),
            "target_match":_compact_navigation_text(item.get("target_match",""),maximum=24),
            "action":_compact_navigation_text(item.get("action",""),maximum=24),
            "node_id":int(item.get("node_id",-1)),
            "reason":_compact_navigation_text(item.get("reason",""),maximum=80),
            "observed_target":{
                "name":_compact_navigation_text(item.get("observed_target_name",""),maximum=80),
                "kind":_compact_navigation_text(item.get("observed_target_kind",""),maximum=70),
                "state":_compact_navigation_text(item.get("observed_target_state",""),maximum=70),
            },
            "selected":_navigation_model_candidate_projection(selected) if isinstance(selected,Mapping) else None,
        })
    payload={
        "goal":goal_projection,
        "current_state":{
            "step":int(state.get("step",0)),
            "semantic_state":_compact_navigation_text(state.get("state_fingerprint",""),maximum=20),
            "screen":screen_projection,
            "trajectory_facts":{
                "semantic_state_visit_count":int(state.get("semantic_state_visit_count",1)),
                "previous_action_changed_semantic_state":state.get("previous_action_changed_semantic_state"),
                "previous_exact_state_action_repeat_count":int(state.get("previous_exact_state_action_repeat_count",0)),
                "recurrence_is_observation_not_failure":True,
            },
            "action_candidates":[],
        },
        "navigation_history":compact_history,
        "observation_projection":{
            "raw_visible_label_count":len(visible),"raw_action_candidate_count":len(raw_candidates),"raw_history_count":len(history),
            "raw_evidence_preserved_out_of_band":True,
        },
        "execution_rule":"Reason over arbitrary target kinds/states. Choose one supplied action/node. Structural row/nearby context is evidence, not ownership or product meaning.",
    }
    for candidate in projected[:MAX_MODEL_NAVIGATION_CANDIDATES]:
        trial=json.loads(json.dumps(payload)); trial["current_state"]["action_candidates"].append(candidate)
        if navigation_model_payload_bytes(trial)>MODEL_NAVIGATION_BASE_PAYLOAD_MAX_BYTES: break
        payload=trial
    payload["observation_projection"]["sent_visible_label_count"]=len(model_labels)
    payload["observation_projection"]["sent_action_candidate_count"]=len(payload["current_state"]["action_candidates"])
    return payload


def navigation_model_payload_bytes(payload: Mapping[str, Any]) -> int:
    return len(
        json.dumps(
            payload,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    )


class LocalModelEchoNavigationPlanner:
    """Use the existing local-model router as the reasoning brain for live UI navigation."""

    RESPONSE_CONTRACT = {
        "required": [
            "status","screen_domain","action","node_id","reason","confidence",
            "strategy_status","target_match","observed_target_name",
            "observed_target_kind","observed_target_state",
        ],
        "allowed": [
            "status","screen_domain","action","node_id","reason","confidence",
            "strategy_status","target_match","observed_target_name",
            "observed_target_kind","observed_target_state",
        ],
        "types": {
            "status":"string","screen_domain":"string","action":"string","node_id":"integer",
            "reason":"string","confidence":"string","strategy_status":"string","target_match":"string",
            "observed_target_name":"string","observed_target_kind":"string","observed_target_state":"string",
        },
        "string_enums": {
            "status":["CONTINUE","GOAL_REACHED","BLOCKED"],
            "action":["TAP_NODE","PRESS_BACK","SCROLL_DOWN","SCROLL_UP","WAIT","NONE"],
            "confidence":["HIGH","MEDIUM","LOW"],
            "strategy_status":["PROGRESSING","INTENTIONAL_RETRY","RECOVERING","WAITING","UNCERTAIN","COMPLETE","BLOCKED"],
            "target_match":["NONE","NAME_ONLY","POSSIBLE","GOAL_CONFIRMED","UNCERTAIN"],
        },
    }

    SYSTEM_PROMPT = """
You are the reasoning brain of a local AI Engineering Workspace controlling one live verification step.
The goal uses GENERIC semantics: target_name, target_kind, target_state, and optional qualifiers. These are arbitrary task strings, not a fixed music ontology. A future task might target an album/detail, artist/detail, playlist/detail, system setting/enabled, file/open, class/modified, dialog/closed, device/connected, or a kind/state not imagined by the harness.

Interpret the attached screenshot pixels together with the current structural UI evidence and trajectory. The screenshot is semantic evidence, not deterministic ground truth. Use it to understand visible layout, grouping, icons, emphasis, dialogs, artwork, and other pixels that the structural tree may omit. Never infer audio state, hidden database state, source-code correctness, or an application defect from pixels alone. The same visible words can refer to different things or be plain text. For example, a name may simultaneously be a song title, album title, artist label, button text, breadcrumb, or unrelated text. Matching words alone never prove target kind/state.

Structural evidence rules:
- candidate label is the node's own text/description;
- row_context is geometry-only tight same-row context and does NOT prove ownership;
- nearby_context is weaker proximity context and does NOT prove ownership;
- target_name_occurrences only prove exact words are visible at locations; they do NOT classify the occurrence;
- screen_domain is your own concise free-form description of the current surface, not a closed enum.

Trajectory rules:
- recurrence facts are observations, not automatic failure. Repeating an action, revisiting a state, waiting, retrying, or backtracking can be correct when the process requires it;
- strategy_status is YOUR self-assessment. Use INTENTIONAL_RETRY when deliberately repeating, RECOVERING when backtracking/correcting, WAITING when the environment needs time, UNCERTAIN when evidence is insufficient, PROGRESSING otherwise;
- if your strategy is not working, change it yourself. Deterministic code does not judge strategy quality for you.

Action/safety contract:
- CONTINUE selects exactly one real action; TAP_NODE uses a supplied node_id; other actions use node_id=-1;
- GOAL_REACHED/BLOCKED are terminal and use action=NONE,node_id=-1;
- GOAL_REACHED requires strategy_status=COMPLETE and target_match=GOAL_CONFIRMED;
- only claim GOAL_REACHED when the current evidence genuinely matches the goal's target_name + target_kind + target_state. Copy those goal semantics into observed_target_* only after you have reasoned that they are actually true;
- BLOCKED requires strategy_status=BLOCKED when no grounded safe path remains;
- never invent coordinates, nodes, evidence, tool results, product defects, or target semantics.

Return only the closed JSON object.
""".strip()

    def __init__(self, router: Any):
        self.router=router

    @staticmethod
    def _identity(response: Any) -> Tuple[str,str,str]:
        return (str(response.provider_id),str(response.requested_model),str(response.actual_model))

    def plan(self, *, goal: Mapping[str,Any], state: Mapping[str,Any], history: Sequence[Mapping[str,Any]], call_dir: Path) -> Mapping[str,Any]:
        call_dir.mkdir(parents=True,exist_ok=True)
        candidates=state.get("action_candidates"); candidate_count=len(candidates) if isinstance(candidates,list) else 0
        screenshot_path_text=" ".join(str(state.get("screenshot_evidence","")).split())
        expected_screenshot_sha=" ".join(str(state.get("screenshot_sha256","")).split()).casefold()
        if not screenshot_path_text:
            raise VerificationError("Model-led navigation requires persisted screenshot evidence.",device=True,
                details={"failure_category":"VERIFIER_OR_EVIDENCE_BLOCKER","app_defect_conclusion":False})
        if not re.fullmatch(r"[0-9a-f]{64}",expected_screenshot_sha):
            raise VerificationError("Model-led navigation screenshot SHA-256 is missing or invalid.",device=True,
                details={"failure_category":"VERIFIER_OR_EVIDENCE_BLOCKER","app_defect_conclusion":False})
        screenshot_path=Path(screenshot_path_text)
        if not screenshot_path.is_file():
            raise VerificationError("Model-led navigation screenshot evidence file is missing.",device=True,
                details={"screenshot_evidence":str(screenshot_path),"failure_category":"VERIFIER_OR_EVIDENCE_BLOCKER","app_defect_conclusion":False})
        screenshot_bytes=screenshot_path.read_bytes()
        if not screenshot_bytes.startswith(PNG_SIGNATURE):
            raise VerificationError("Model-led navigation screenshot evidence is not PNG.",device=True,
                details={"screenshot_evidence":str(screenshot_path),"failure_category":"VERIFIER_OR_EVIDENCE_BLOCKER","app_defect_conclusion":False})
        actual_screenshot_sha=sha256_bytes(screenshot_bytes)
        if actual_screenshot_sha!=expected_screenshot_sha:
            raise VerificationError("Model-led navigation screenshot SHA-256 changed before visual-model input.",device=True,
                details={"expected_screenshot_sha256":expected_screenshot_sha,"actual_screenshot_sha256":actual_screenshot_sha,"failure_category":"VERIFIER_OR_EVIDENCE_BLOCKER","app_defect_conclusion":False})
        base_payload=compact_navigation_model_payload(goal=goal,state=state,history=history)
        first_identity: Optional[Tuple[str,str,str]]=None
        prior_error=""
        for semantic_attempt in (1,2):
            user_payload=dict(base_payload)
            if semantic_attempt==2:
                user_payload["semantic_repair"]={
                    "validator_error":prior_error,
                    "instruction":"Return a corrected decision for the exact same evidence. Do not invent observations. Fix only the protocol/cross-field inconsistency while preserving your own semantic reasoning.",
                }
            request_projection_bytes=navigation_model_payload_bytes(user_payload)
            if request_projection_bytes>MODEL_NAVIGATION_USER_PAYLOAD_MAX_BYTES:
                raise VerificationError("Compacted navigation observation exceeded its model-input byte budget.",device=True,
                    details={"request_projection_bytes":request_projection_bytes,"request_projection_max_bytes":MODEL_NAVIGATION_USER_PAYLOAD_MAX_BYTES,"failure_category":"VERIFIER_OR_EVIDENCE_BLOCKER","app_defect_conclusion":False})
            atomic_write_json(call_dir/f"MODEL_NAVIGATION_INPUT_ATTEMPT_{semantic_attempt:02d}.json",{
                "schema":"gate5-model-navigation-visual-input-projection-1","semantic_attempt":semantic_attempt,
                "request_projection_bytes":request_projection_bytes,"request_projection_max_bytes":MODEL_NAVIGATION_USER_PAYLOAD_MAX_BYTES,"payload":user_payload,
                "visual_evidence":{"attached":True,"screenshot_evidence":str(screenshot_path),"screenshot_sha256":actual_screenshot_sha,"image_bytes":len(screenshot_bytes),"deterministic_ground_truth":False,"semantic_evidence":True},
            })
            response=self.router.call_json(purpose="visual",system_prompt=self.SYSTEM_PROMPT,user_payload=user_payload,response_contract=self.RESPONSE_CONTRACT,call_dir=call_dir/f"semantic-attempt-{semantic_attempt:02d}",images=[screenshot_bytes])
            identity=self._identity(response)
            if first_identity is None: first_identity=identity
            elif identity!=first_identity:
                raise VerificationError("Navigation semantic repair switched provider/model identity.",device=True,
                    details={"first_identity":first_identity,"repair_identity":identity,"failure_category":"VERIFIER_OR_EVIDENCE_BLOCKER","app_defect_conclusion":False})
            payload=dict(response.payload)
            atomic_write_json(call_dir/f"MODEL_NAVIGATION_DECISION_ATTEMPT_{semantic_attempt:02d}.json",{
                "schema":"gate5-live-model-navigation-decision-attempt-2","semantic_attempt":semantic_attempt,
                "provider_id":response.provider_id,"requested_model":response.requested_model,"actual_model":response.actual_model,
                "purpose":response.purpose,"raw_sha256":response.raw_sha256,"created_utc":response.created_utc,"payload":payload,
            })
            try:
                validated=validate_navigation_decision(payload,candidate_count=candidate_count,goal=goal)
            except VerificationError as exc:
                prior_error=str(exc)
                atomic_write_json(call_dir/f"MODEL_NAVIGATION_SEMANTIC_FAILURE_ATTEMPT_{semantic_attempt:02d}.json",{
                    "schema":"gate5-live-model-navigation-semantic-failure-2","semantic_attempt":semantic_attempt,"validator_error":prior_error,"payload":payload,
                })
                if semantic_attempt==1: continue
                raise VerificationError("Navigation model repeated invalid action semantics after one bounded same-model repair: "+prior_error,device=True,
                    details={"failure_category":"VERIFIER_OR_EVIDENCE_BLOCKER","app_defect_conclusion":False,"semantic_repair_used":True}) from exc
            atomic_write_json(call_dir/'MODEL_NAVIGATION_DECISION.json',{
                "schema":"gate5-live-visual-model-navigation-decision-1","semantic_repair_used":semantic_attempt==2,
                "provider_id":response.provider_id,"requested_model":response.requested_model,"actual_model":response.actual_model,
                "purpose":response.purpose,"raw_sha256":response.raw_sha256,"created_utc":response.created_utc,
                "visual_evidence":{"attached":True,"screenshot_evidence":str(screenshot_path),"screenshot_sha256":actual_screenshot_sha,"image_bytes":len(screenshot_bytes),"deterministic_ground_truth":False,"semantic_evidence":True},
                "payload":validated,
            })
            return validated
        raise VerificationError("Navigation model semantic repair ended without a validated decision.",device=True,
            details={"failure_category":"VERIFIER_OR_EVIDENCE_BLOCKER","app_defect_conclusion":False})

def _require_visual_dependencies():
    try:
        import cv2  # type: ignore
        import numpy as np  # type: ignore
        from PIL import Image  # type: ignore
    except Exception as exc:
        raise VerificationError(
            "Autonomous visual verification requires Pillow, NumPy, and OpenCV.",
            device=True,
        ) from exc
    return Image, np, cv2


def image_metrics(data: bytes) -> Dict[str, Any]:
    Image, np, cv2 = _require_visual_dependencies()
    try:
        image = Image.open(io.BytesIO(data)).convert("RGB")
    except Exception as exc:
        raise VerificationError("Captured artwork crop is not a decodable image.", device=True) from exc
    array = np.asarray(image)
    if array.size == 0:
        raise VerificationError("Captured artwork crop is empty.", device=True)
    gray = cv2.cvtColor(array, cv2.COLOR_RGB2GRAY)
    histogram = np.bincount(gray.reshape(-1), minlength=256).astype("float64")
    probabilities = histogram / max(float(histogram.sum()), 1.0)
    nonzero = probabilities[probabilities > 0]
    entropy = float(-(nonzero * np.log2(nonzero)).sum())
    stddev = float(gray.std())
    edges = cv2.Canny(gray, 40, 120)
    edge_density = float((edges > 0).mean())
    resized = cv2.resize(gray, (9, 8), interpolation=cv2.INTER_AREA)
    bits = resized[:, 1:] > resized[:, :-1]
    bit_string = "".join("1" if bool(value) else "0" for value in bits.reshape(-1))
    dhash = f"{int(bit_string, 2):016x}"
    return {
        "width": int(image.width),
        "height": int(image.height),
        "entropy": entropy,
        "grayscale_stddev": stddev,
        "edge_density": edge_density,
        "dhash": dhash,
    }


def crop_png(data: bytes, bounds: Tuple[int, int, int, int]) -> bytes:
    Image, _, _ = _require_visual_dependencies()
    try:
        image = Image.open(io.BytesIO(data)).convert("RGB")
    except Exception as exc:
        raise VerificationError("Screenshot is not decodable by Pillow.", device=True) from exc
    left, top, right, bottom = bounds
    left = max(0, min(left, image.width))
    right = max(0, min(right, image.width))
    top = max(0, min(top, image.height))
    bottom = max(0, min(bottom, image.height))
    if right - left < 32 or bottom - top < 32:
        raise VerificationError(f"Artwork crop is too small after clamping: {bounds}", device=True)
    crop = image.crop((left, top, right, bottom))
    stream = io.BytesIO()
    crop.save(stream, format="PNG")
    return stream.getvalue()


def hamming_hex(left: str, right: str) -> int:
    return (int(left, 16) ^ int(right, 16)).bit_count()


def merge_observation_sequence(
    accumulated: Sequence[ArtworkObservation],
    viewport: Sequence[ArtworkObservation],
) -> List[ArtworkObservation]:
    """Merge ordered viewports without trusting crop-hash stability."""
    result = list(accumulated)
    current = list(viewport)
    if not current:
        return result
    maximum = min(len(result), len(current))
    overlap = 0
    for size in range(maximum, 0, -1):
        if [item.title for item in result[-size:]] == [
            item.title for item in current[:size]
        ]:
            overlap = size
            break
    result.extend(current[overlap:])
    return result


def local_artwork_coverage_details(
    records: Sequence[EchoSongRecord],
    observations: Sequence[ArtworkObservation],
    ui_count: Optional[int],
) -> Dict[str, Any]:
    expected_counter = collections.Counter(item.title for item in records)
    observed_counter = collections.Counter(item.title for item in observations)
    missing_titles = sorted((expected_counter - observed_counter).elements())
    unexpected_titles = sorted((observed_counter - expected_counter).elements())
    target_count = ui_count if ui_count is not None else len(records)
    complete = (
        target_count == len(observations)
        and not missing_titles
        and not unexpected_titles
    )
    return {
        "complete": complete,
        "database_count": len(records),
        "ui_count": ui_count,
        "target_count": target_count,
        "observed_count": len(observations),
        "missing_titles": missing_titles,
        "unexpected_titles": unexpected_titles,
    }


def _quote_sql_identifier(value: str) -> str:
    return '"' + value.replace('"', '""') + '"'


def read_local_songs_from_sqlite(
    database_path: Path,
) -> List[EchoSongRecord]:
    uri = f"file:{database_path.as_posix()}?mode=ro"
    connection: Optional[sqlite3.Connection] = None
    try:
        connection = sqlite3.connect(uri, uri=True)
        connection.row_factory = sqlite3.Row
        table_names = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )
        }
        if "song" not in table_names:
            raise VerificationError("Echo private database has no song table.", device=True)
        song_columns = {
            row[1]
            for row in connection.execute('PRAGMA table_info("song")')
        }
        required = {"id", "title", "thumbnailUrl", "albumId", "albumName", "duration", "isLocal"}
        missing = sorted(required.difference(song_columns))
        if missing:
            raise VerificationError(
                f"Echo song table is missing required columns: {missing}",
                device=True,
            )
        has_format = "format" in table_names
        query = """
            SELECT
                s.id AS id,
                s.title AS title,
                COALESCE(s.thumbnailUrl, '') AS thumbnailUrl,
                COALESCE(s.albumId, '') AS albumId,
                COALESCE(s.albumName, '') AS albumName,
                COALESCE(s.duration, 0) AS duration,
                %s AS mimeType,
                %s AS codecs
            FROM song s
            %s
            WHERE s.isLocal = 1
            ORDER BY s.rowid
        """ % (
            "COALESCE(f.mimeType, '')" if has_format else "''",
            "COALESCE(f.codecs, '')" if has_format else "''",
            "LEFT JOIN format f ON f.id = s.id" if has_format else "",
        )
        records = [
            EchoSongRecord(
                id=str(row["id"]),
                title=str(row["title"]),
                thumbnail_url=str(row["thumbnailUrl"]),
                album_id=str(row["albumId"]),
                album_name=str(row["albumName"]),
                duration_seconds=int(row["duration"] or 0),
                mime_type=str(row["mimeType"]),
                codecs=str(row["codecs"]),
            )
            for row in connection.execute(query)
        ]
    except VerificationError:
        raise
    except Exception as exc:
        raise VerificationError(f"Echo private database could not be read: {exc}", device=True) from exc
    finally:
        if connection is not None:
            connection.close()
    if not records:
        raise VerificationError("Echo private database contains no local songs.", device=True)
    return records


def parse_media_session_position(
    output: str,
    package_name: str,
    expected_title: Optional[str] = None,
) -> Optional[int]:
    """Return the playing position for the exact target package/session.

    Android 16 / Media3 on the owner Poco reports playback as:
      state=PlaybackState {state=PLAYING(3), position=...}
    Earlier fixtures used state=3(PLAYING) or STATE_PLAYING.  Accept all
    production-observed forms, but only inside an exact ``package=...``
    session block.  When ``expected_title`` is supplied, require the exact
    metadata description prefix so a stale or unrelated target session cannot
    satisfy playback identity.
    """
    lines = output.splitlines()
    package_pattern = re.compile(
        rf"\bpackage={re.escape(package_name)}\b",
        re.I,
    )
    state_pattern = re.compile(
        r"\bstate=(?:PLAYING\(3\)|3\(PLAYING\)|STATE_PLAYING|3)"
        r"(?=[,\s}]|$)",
        re.I,
    )
    position_pattern = re.compile(
        r"\bposition=(\d+)(?=[,\s}]|$)",
        re.I,
    )
    title_pattern = (
        re.compile(
            rf"\bdescription={re.escape(expected_title)}(?=,|\s*$)",
            re.I,
        )
        if expected_title
        else None
    )

    positions: List[int] = []
    package_indices = [
        index
        for index, line in enumerate(lines)
        if package_pattern.search(line)
    ]
    for ordinal, index in enumerate(package_indices):
        next_package = (
            package_indices[ordinal + 1]
            if ordinal + 1 < len(package_indices)
            else len(lines)
        )
        end = min(next_package, index + 120)
        for boundary in range(index + 1, end):
            if re.match(
                r"^\s*Sessions Stack - have \d+ sessions:",
                lines[boundary],
                re.I,
            ):
                end = boundary
                break
        block_lines = lines[index:end]
        block = "\n".join(block_lines)
        if title_pattern is not None and title_pattern.search(block) is None:
            continue
        for line in block_lines:
            if state_pattern.search(line) is None:
                continue
            position_match = position_pattern.search(line)
            if position_match is not None:
                positions.append(int(position_match.group(1)))
                break
    return max(positions) if positions else None


def target_fatal_markers(logcat: str, package_name: str, pids: Sequence[str]) -> List[str]:
    target_pids = {str(pid) for pid in pids if str(pid).isdigit()}
    lines = logcat.splitlines()
    markers: List[str] = []
    for index, line in enumerate(lines):
        folded = line.casefold()
        exact_package = package_name.casefold() in folded
        exact_pid = any(re.search(rf"(?<!\d){re.escape(pid)}(?!\d)", line) for pid in target_pids)
        if re.search(rf"\bANR in\s+{re.escape(package_name)}\b", line, re.I):
            markers.append(line.strip())
            continue
        if ("am_crash" in folded or "am_anr" in folded) and exact_package:
            markers.append(line.strip())
            continue
        if "process:" in folded and exact_package:
            window = "\n".join(lines[max(0, index - 6):index + 8])
            if re.search(r"FATAL EXCEPTION|AndroidRuntime|Abort message", window, re.I):
                markers.append(line.strip())
            continue
        if re.search(r"Fatal signal\s+\d+|>>>\s*.+\s*<<<|tombstoned", line, re.I):
            window = "\n".join(lines[max(0, index - 8):index + 12])
            if package_name.casefold() in window.casefold() and (
                exact_pid or any(
                    re.search(rf"(?<!\d){re.escape(pid)}(?!\d)", window)
                    for pid in target_pids
                )
            ):
                markers.append(line.strip())
    return list(dict.fromkeys(markers))


def _visual_is_artwork(metrics: Mapping[str, Any]) -> bool:
    return (
        float(metrics["entropy"]) >= 3.25
        and float(metrics["grayscale_stddev"]) >= 10.0
        and float(metrics["edge_density"]) >= 0.008
    )


class EchoAutonomousVerifier:
    """Autonomous, fail-closed verification of Echo's product-specific runtime contract."""

    def __init__(
        self,
        transport: EchoADB,
        *,
        serial: str,
        package_name: str,
        launcher_component: str,
        log_dir: Path,
        heartbeat: Callable[[str], None],
        sleep_fn: Callable[[float], None] = time.sleep,
        run_required: Optional[Callable[[Sequence[str], str, float], Any]] = None,
        run_bytes_required: Optional[Callable[[Sequence[str], str, float], bytes]] = None,
        source_probe: Optional[Any] = None,
        navigation_planner: Optional[EchoNavigationPlanner] = None,
    ):
        self.adb = transport
        self.serial = serial
        self.package_name = package_name
        self.launcher_component = launcher_component
        self.log_dir = Path(log_dir)
        self.heartbeat = heartbeat
        self.sleep_fn = sleep_fn
        self._required_runner = run_required
        self._required_bytes_runner = run_bytes_required
        self.counter = 0
        self.evidence_paths: List[str] = []
        self.original_collector_mode: Optional[bool] = None
        self.collector_mode_restored = False
        self.source_probe = source_probe
        self.navigation_planner = navigation_planner
        self.source_probe_prepared = False
        self.source_probe_restored = False
        self._source_facts: Dict[str, SourceMediaFacts] = {}
        self._song_records: List[EchoSongRecord] = []
        self.playback_started_by_verifier = False
        self.playback_cleanup_restored = False
        self.playback_titles: List[str] = []

    def _record_json(self, relative: str, payload: Any) -> Path:
        path = self.log_dir / relative
        atomic_write_json(path, payload)
        self.evidence_paths.append(str(path))
        return path

    def _record_bytes(self, relative: str, data: bytes) -> Path:
        path = self.log_dir / relative
        atomic_write_bytes(path, data)
        self.evidence_paths.append(str(path))
        return path

    def _device_detail(self, category: str, message: str, **details: Any) -> None:
        """Append detailed runtime truth without flooding the owner-facing terminal."""
        path = self.log_dir / "echo" / "DEVICE_VERIFICATION_DETAILED_TRACE.txt"
        path.parent.mkdir(parents=True, exist_ok=True)
        record = {
            "created_utc": utc_now(),
            "category": str(category),
            "message": str(message),
            "details": details,
        }
        with path.open("a", encoding="utf-8", newline="\n") as stream:
            stream.write(
                json.dumps(
                    record,
                    ensure_ascii=False,
                    sort_keys=True,
                    separators=(",", ":"),
                ) + "\n"
            )
        if str(path) not in self.evidence_paths:
            self.evidence_paths.append(str(path))

    def _manager(self, message: str) -> None:
        print(f"[PHONE] {message}", flush=True)

    @staticmethod
    def _format_position_ms(position_ms: Optional[int]) -> str:
        if position_ms is None:
            return "unknown"
        total_seconds = max(0, int(position_ms)) // 1000
        minutes, seconds = divmod(total_seconds, 60)
        return f"{minutes}:{seconds:02d}"

    @staticmethod
    def _navigation_screen_summary(goal: Mapping[str,Any], screen_facts: Mapping[str,Any]) -> str:
        target=_compact_navigation_text(goal.get("target_name",goal.get("target_text","")),maximum=80)
        representative=_compact_navigation_text((goal.get("anchor_names") or [""])[0] if isinstance(goal.get("anchor_names"),list) else "",maximum=80)
        occurrences=int(screen_facts.get("target_name_occurrence_count",0))
        if occurrences:
            return f'The name "{target}" is visible ({occurrences} occurrence(s)); its kind/state is still for the model to infer from context.'
        if bool(screen_facts.get("view_artist_visible",False)):
            return '"View artist" is visible as a grounded relationship action.'
        if bool(screen_facts.get("local_page_visible",False)):
            if representative: return f'Local songs are open; current anchor is "{representative}".'
            return 'Local songs are open; model is choosing the next grounded action.'
        if bool(screen_facts.get("is_library_root",False)):
            return 'Library root is open; model must respect the task\'s explicit local-media route constraints.'
        return 'Current Echo screen captured; model is interpreting the structural evidence.'

    @staticmethod
    def _navigation_action_summary(decision: Mapping[str,Any], selected_candidate: Optional[Mapping[str,Any]]) -> str:
        action=str(decision.get("action",""))
        if action=="TAP_NODE":
            candidate=selected_candidate or {}
            direct=_compact_navigation_text(str(candidate.get("text","")) or str(candidate.get("content_desc","")),maximum=70)
            row=[_compact_navigation_text(v,maximum=60) for v in candidate.get("row_context",[]) if _compact_navigation_text(v,maximum=60)]
            nearby=[_compact_navigation_text(v,maximum=60) for v in candidate.get("nearby_context",[]) if _compact_navigation_text(v,maximum=60)]
            if direct: return f'Opening/selecting "{direct}".'
            if row: return f'Using the model-selected control on the row containing "{row[0]}".'
            if nearby: return f'Using the model-selected unlabeled control near "{nearby[0]}".'
            return 'Using the model-selected grounded control.'
        if action=="PRESS_BACK": return 'Returning to the previous Echo screen.'
        if action=="SCROLL_DOWN": return 'Model selected one forward scroll.'
        if action=="SCROLL_UP": return 'Model selected one backward scroll.'
        if action=="WAIT": return 'Model intentionally selected a brief wait.'
        return 'No additional device action is required for this decision.'

    def _run_required(
        self,
        args: Sequence[str],
        label: str,
        *,
        timeout: float = 90,
    ):
        if self._required_runner is not None:
            return self._required_runner(args, label, timeout)
        result = self.adb.run(args, timeout=timeout)
        if not result.success:
            raise VerificationError(
                f"{label} failed: {(result.stderr or result.stdout).strip() or result.returncode}",
                device=True,
            )
        return result

    def _run_bytes_required(
        self,
        args: Sequence[str],
        label: str,
        *,
        timeout: float = 90,
    ) -> bytes:
        if self._required_bytes_runner is not None:
            return self._required_bytes_runner(args, label, timeout)
        try:
            return self.adb.run_bytes(args, timeout=timeout)
        except VerificationError:
            raise
        except Exception as exc:
            raise VerificationError(f"{label} failed: {exc}", device=True) from exc

    def _launch(self, *, clear_logcat: bool = False) -> None:
        self.heartbeat("echo-before-launch")
        self._run_required(["shell", "am", "force-stop", self.package_name], "Force-stop Echo")
        if clear_logcat:
            self._run_required(["logcat", "-c"], "Clear Echo verification logcat")
        launch = self._run_required(
            ["shell", "am", "start", "-W", "-n", self.launcher_component],
            "Launch Echo activity",
            timeout=120,
        )
        text = launch.stdout + "\n" + launch.stderr
        if re.search(r"Error:|SecurityException|does not exist", text, re.I):
            raise VerificationError(f"Echo activity launch reported failure: {text.strip()}", device=True)
        self.sleep_fn(5)
        self.heartbeat("echo-after-launch")

    def _dump_ui(self, label: str) -> Tuple[List[UINode], Path]:
        self.heartbeat(f"echo-ui-{label}")
        remote = f"/sdcard/echo-autonomous-{self.counter:03d}.xml"
        self.counter += 1
        self._run_required(
            ["shell", "uiautomator", "dump", remote],
            f"Dump Echo UI for {label}",
            timeout=120,
        )
        xml = self._run_required(
            ["shell", "cat", remote],
            f"Read Echo UI for {label}",
        ).stdout
        if len(xml.encode("utf-8")) > MAX_UI_BYTES:
            raise VerificationError("Echo UI XML exceeded the safety boundary.", device=True)
        nodes = parse_ui_nodes(xml)
        path = self._record_bytes(f"echo/ui/{label}.xml", xml.encode("utf-8"))
        self._record_json(
            f"echo/ui/{label}.nodes.json",
            [asdict(node) for node in nodes],
        )
        return nodes, path

    def _screenshot(self, label: str) -> Tuple[bytes, Path]:
        self.heartbeat(f"echo-screen-{label}")
        data = self._run_bytes_required(
            ["exec-out", "screencap", "-p"],
            f"Capture Echo screenshot for {label}",
            timeout=120,
        )
        if not data.startswith(PNG_SIGNATURE):
            raise VerificationError(f"Echo screenshot {label} is not PNG.", device=True)
        path = self._record_bytes(f"echo/screens/{label}.png", data)
        return data, path

    def _capture(self, label: str) -> Tuple[List[UINode], Path, bytes, Path]:
        nodes, ui_path = self._dump_ui(label)
        screen, screen_path = self._screenshot(label)
        return nodes, ui_path, screen, screen_path

    def _tap_node(self, node: UINode, label: str) -> None:
        x, y = node.center
        self._run_required(
            ["shell", "input", "tap", str(x), str(y)],
            f"Tap {label}",
        )
        self.sleep_fn(2)

    def _start_verifier_playback(self, node: UINode, title: str) -> None:
        # Ownership is marked before the tap so any partial failure still enters
        # mandatory playback cleanup.
        self.playback_started_by_verifier = True
        self.playback_cleanup_restored = False
        self.playback_titles.append(title)
        self._tap_node(node, f"play {title}")

    def _stop_verifier_playback(self, reason: str) -> Dict[str, Any]:
        receipt: Dict[str, Any] = {
            "schema": "workspace-v7-verifier-playback-cleanup-1",
            "created_utc": utc_now(),
            "reason": reason,
            "playback_was_started": self.playback_started_by_verifier,
            "titles_started": list(self.playback_titles),
            "commands": [],
            "status": "PENDING",
        }
        errors: List[str] = []
        if self.playback_started_by_verifier:
            try:
                self._run_required(
                    ["shell", "input", "keyevent", "KEYCODE_MEDIA_PAUSE"],
                    "Pause verifier-owned playback",
                )
                receipt["commands"].append("KEYCODE_MEDIA_PAUSE")
            except Exception as exc:
                errors.append(f"pause command failed: {exc}")
            try:
                self._run_required(
                    ["shell", "am", "force-stop", self.package_name],
                    "Force-stop Echo after verifier playback",
                )
                receipt["commands"].append("am force-stop")
            except Exception as exc:
                errors.append(f"force-stop failed: {exc}")
            self.sleep_fn(1)

        snapshots: List[Dict[str, Any]] = []
        for index in range(2):
            try:
                output = self._run_required(
                    ["shell", "dumpsys", "media_session"],
                    f"Verify playback stopped ({index + 1}/2)",
                ).stdout
                path = self._record_bytes(
                    f"echo/playback/cleanup-{reason}-{index + 1}.txt",
                    output.encode("utf-8"),
                )
                playing_position = parse_media_session_position(
                    output,
                    self.package_name,
                )
                snapshots.append({
                    "path": str(path),
                    "playing_position": playing_position,
                })
            except Exception as exc:
                errors.append(f"cleanup verification {index + 1} failed: {exc}")
            if index == 0:
                self.sleep_fn(1)

        stopped = bool(snapshots) and all(
            item["playing_position"] is None for item in snapshots
        )
        self.playback_cleanup_restored = stopped
        self.playback_started_by_verifier = False
        receipt["snapshots"] = snapshots
        receipt["errors"] = errors
        receipt["status"] = "PASS" if stopped else "FAIL"
        receipt_path = self._record_json(
            f"echo/playback/cleanup-{reason}.json",
            receipt,
        )
        receipt["receipt_path"] = str(receipt_path)
        if not stopped:
            raise VerificationError(
                "Verifier-owned playback did not stop deterministically.",
                device=True,
                details={
                    "reason": reason,
                    "snapshots": snapshots,
                    "errors": errors,
                    "app_defect_conclusion": False,
                },
            )
        return receipt

    def _tap_label(
        self,
        nodes: Sequence[UINode],
        label: str,
        *,
        exact: bool = True,
        prefer_lower: bool = False,
        minimum_y: Optional[int] = None,
        maximum_y: Optional[int] = None,
    ) -> None:
        node = select_label_node(
            nodes,
            label,
            exact=exact,
            prefer_lower=prefer_lower,
            minimum_y=minimum_y,
            maximum_y=maximum_y,
        )
        if node is None:
            raise VerificationError(f"Echo UI label was not found: {label}", device=True)
        self._tap_node(node, label)

    def _press_back(self) -> None:
        self._run_required(["shell", "input", "keyevent", "KEYCODE_BACK"], "Press Echo Back")
        self.sleep_fn(2)

    def _read_private_database(self) -> List[EchoSongRecord]:
        self._run_required(["shell", "am", "force-stop", self.package_name], "Stop Echo before DB snapshot")
        inventory = self._run_required(
            ["shell", "run-as", self.package_name, "find", ".", "-type", "f"],
            "Inventory Echo private files",
            timeout=180,
        ).stdout
        self._record_bytes("echo/database/private-file-inventory.txt", inventory.encode("utf-8"))
        candidates = [
            line.strip()
            for line in inventory.splitlines()
            if line.strip().replace("\\", "/").endswith("/databases/song.db")
            or line.strip() in {"./databases/song.db", "databases/song.db"}
        ]
        if not candidates:
            raise VerificationError("Echo private song.db was not found.", device=True)
        remote = sorted(candidates, key=len)[0]
        database = self._run_bytes_required(
            ["exec-out", "run-as", self.package_name, "cat", remote],
            "Read Echo private song.db",
            timeout=240,
        )
        if not database or len(database) > MAX_DATABASE_BYTES:
            raise VerificationError("Echo private song.db is empty or exceeds the safety boundary.", device=True)

        with tempfile.TemporaryDirectory(prefix="echo-autonomous-db-") as temp:
            root = Path(temp)
            local = root / "song.db"
            local.write_bytes(database)
            for suffix in ("-wal", "-shm"):
                try:
                    sidecar = self._run_bytes_required(
                        ["exec-out", "run-as", self.package_name, "cat", remote + suffix],
                        f"Read Echo private song.db{suffix}",
                        timeout=120,
                    )
                except Exception:
                    sidecar = b""
                if sidecar:
                    (root / ("song.db" + suffix)).write_bytes(sidecar)
            records = read_local_songs_from_sqlite(local)

        self._record_json(
            "echo/database/local-songs.json",
            {
                "schema": "workspace-v7-echo-local-song-inventory-1",
                "created_utc": utc_now(),
                "database_sha256": sha256_bytes(database),
                "count": len(records),
                "songs": [asdict(item) for item in records],
            },
        )
        self._song_records = records
        return records

    def _probe_source_expectations(
        self,
        records: Sequence[EchoSongRecord],
    ) -> Dict[str, SourceMediaFacts]:
        probe = self.source_probe
        if probe is None:
            probe = AndroidMediaSourceProbe(
                self.adb,
                log_dir=self.log_dir / "echo" / "source",
                sleep_fn=self.sleep_fn,
            )
            self.source_probe = probe
        # Cleanup ownership begins before preparation: build/install failures must
        # still invoke the source probe's idempotent close transaction.
        self.source_probe_prepared = True
        prepare_receipt = probe.prepare()
        inventory: List[Dict[str, Any]] = []
        facts_by_id: Dict[str, SourceMediaFacts] = {}
        for index, record in enumerate(records):
            self.heartbeat(f"echo-source-probe-{index:03d}")
            uri = record.source_uri
            if not uri:
                raise VerificationError(
                    f"Local source identity is unreadable or ambiguous for {record.title!r}.",
                    device=True,
                    details={"record": asdict(record)},
                )
            facts = probe.probe(uri, label=f"{index:03d}-{record.title}")
            if facts.uri != uri:
                raise VerificationError(
                    f"Source-probe URI drift for {record.title!r}.",
                    device=True,
                )
            if facts.artwork_status == SOURCE_PRESENT:
                if not facts.artwork_path:
                    raise VerificationError(
                        f"Source artwork bytes are missing for {record.title!r}.",
                        device=True,
                    )
                art_bytes = Path(facts.artwork_path).read_bytes()
                metrics = image_metrics(art_bytes)
                facts.artwork["metrics"] = metrics
                facts.artwork["dhash"] = str(metrics["dhash"])
            elif facts.artwork_status != SOURCE_ABSENT:
                raise VerificationError(
                    f"Embedded artwork source status is ambiguous for {record.title!r}.",
                    device=True,
                    details={"artwork": facts.artwork},
                )
            facts_by_id[record.id] = facts
            inventory.append({
                "record": asdict(record),
                "source_uri": uri,
                "probe_status": facts.probe_status,
                "artwork": facts.artwork,
                "audio": facts.audio,
                "metadata": facts.metadata,
                "lyrics": facts.lyrics,
                "source_classifications": {
                    name: {
                        "status": expectation.status,
                        "value": expectation.value,
                        "reason": expectation.reason,
                        "expected_app_behavior": expected_app_behavior(
                            name.replace(".", "_"), expectation.status
                        ),
                    }
                    for name, expectation in facts.expectation_matrix().items()
                },
                "non_gating_metadata_notes": self._metadata_source_notes(record, facts),
            })
        self._source_facts = facts_by_id
        self._record_json(
            "echo/source/SOURCE_EXPECTATION_INVENTORY.json",
            {
                "schema": "workspace-v7-echo-source-expectation-inventory-1",
                "created_utc": utc_now(),
                "status_model": [
                    SOURCE_PRESENT,
                    SOURCE_ABSENT,
                    SOURCE_UNSUPPORTED,
                    SOURCE_AMBIGUOUS,
                ],
                "rule": (
                    "Only PRESENT source properties may require matching app behavior; "
                    "ABSENT_BY_SOURCE requires the approved fallback/absence; "
                    "UNSUPPORTED_OR_INAPPLICABLE is not an app defect; "
                    "UNREADABLE_OR_AMBIGUOUS blocks without an app-defect conclusion."
                ),
                "probe_prepare": prepare_receipt,
                "song_count": len(records),
                "items": inventory,
                "status": "PASS",
            },
        )
        return facts_by_id

    @staticmethod
    def _metadata_source_notes(
        record: EchoSongRecord,
        facts: SourceMediaFacts,
    ) -> List[Dict[str, Any]]:
        notes: List[Dict[str, Any]] = []
        comparisons = {
            "title": record.title,
            "album": record.album_name,
            "durationMs": record.duration_seconds * 1000,
        }
        for key, database_value in comparisons.items():
            source = facts.metadata.get(key)
            if not isinstance(source, Mapping):
                notes.append({
                    "property": key,
                    "source_status": SOURCE_AMBIGUOUS,
                    "database_value": database_value,
                    "gating": False,
                })
                continue
            notes.append({
                "property": key,
                "source_status": str(source.get("status", SOURCE_AMBIGUOUS)),
                "source_value": source.get("value"),
                "database_value": database_value,
                "gating": False,
                "reason": (
                    "Inventory evidence only. A future exact criterion must define "
                    "normalization/tolerance before this property may gate an app verdict."
                ),
            })
        return notes

    @staticmethod
    def _source_artwork_assignments(
        records: Sequence[EchoSongRecord],
        observations: Sequence[ArtworkObservation],
        source_facts: Mapping[str, SourceMediaFacts],
    ) -> List[Tuple[EchoSongRecord, SourceMediaFacts]]:
        records_by_title: Dict[str, List[Tuple[EchoSongRecord, SourceMediaFacts]]] = (
            collections.defaultdict(list)
        )
        observations_by_title: Dict[str, List[ArtworkObservation]] = (
            collections.defaultdict(list)
        )

        for record in records:
            facts = source_facts.get(record.id)
            if facts is None:
                raise VerificationError(
                    f"Source facts are missing for {record.title!r}.",
                    device=True,
                )
            records_by_title[record.title].append((record, facts))
        for item in observations:
            observations_by_title[item.title].append(item)

        assigned: Dict[int, Tuple[EchoSongRecord, SourceMediaFacts]] = {}

        for title, title_observations in observations_by_title.items():
            candidates = records_by_title.get(title, [])
            if len(candidates) != len(title_observations):
                raise VerificationError(
                    f"UI/source duplicate count differs for {title!r}.",
                    device=True,
                    details={
                        "ui_count": len(title_observations),
                        "source_count": len(candidates),
                        "classification": SOURCE_AMBIGUOUS,
                        "app_defect_conclusion": False,
                    },
                )

            signatures = {
                (
                    facts.artwork_status,
                    str(facts.artwork.get("sha256") or ""),
                    str(facts.artwork.get("dhash") or ""),
                )
                for _, facts in candidates
            }
            if len(signatures) == 1:
                for item, pair in zip(title_observations, candidates):
                    assigned[id(item)] = pair
                continue

            statuses = {facts.artwork_status for _, facts in candidates}
            if statuses != {SOURCE_PRESENT}:
                raise VerificationError(
                    f"Duplicate title {title!r} has different source-art "
                    "expectations; the current UI evidence cannot disambiguate "
                    "mixed source statuses.",
                    device=True,
                    details={
                        "record_ids": [record.id for record, _ in candidates],
                        "signatures": sorted(signatures),
                        "classification": SOURCE_AMBIGUOUS,
                        "app_defect_conclusion": False,
                    },
                )

            if len(candidates) > 8:
                raise VerificationError(
                    f"Duplicate title {title!r} has more than eight distinct "
                    "embedded-artwork sources; bounded deterministic matching "
                    "is unavailable.",
                    device=True,
                    details={
                        "record_ids": [record.id for record, _ in candidates],
                        "classification": SOURCE_AMBIGUOUS,
                        "app_defect_conclusion": False,
                    },
                )
            if any(not facts.artwork.get("dhash") for _, facts in candidates):
                raise VerificationError(
                    f"Duplicate title {title!r} has PRESENT artwork without "
                    "complete source hashes.",
                    device=True,
                )

            best_total: Optional[int] = None
            best_permutations: List[Tuple[int, ...]] = []
            for permutation in itertools.permutations(range(len(candidates))):
                total = sum(
                    hamming_hex(
                        item.dhash,
                        str(candidates[permutation[index]][1].artwork["dhash"]),
                    )
                    for index, item in enumerate(title_observations)
                )
                if best_total is None or total < best_total:
                    best_total = total
                    best_permutations = [permutation]
                elif total == best_total:
                    best_permutations.append(permutation)

            if len(best_permutations) != 1:
                raise VerificationError(
                    f"Duplicate title {title!r} has no unique one-to-one "
                    "artwork assignment.",
                    device=True,
                    details={
                        "record_ids": [record.id for record, _ in candidates],
                        "minimum_total_distance": best_total,
                        "optimal_assignment_count": len(best_permutations),
                        "classification": SOURCE_AMBIGUOUS,
                        "app_defect_conclusion": False,
                    },
                )

            chosen = best_permutations[0]
            for index, item in enumerate(title_observations):
                assigned[id(item)] = candidates[chosen[index]]

        missing_assignments = [
            item.title for item in observations if id(item) not in assigned
        ]
        if missing_assignments:
            raise VerificationError(
                "Some UI artwork observations have no source assignment.",
                device=True,
                details={"missing_titles": missing_assignments},
            )
        return [assigned[id(item)] for item in observations]

    def _validate_artwork_expectations(
        self,
        records: Sequence[EchoSongRecord],
        observations: Sequence[ArtworkObservation],
        source_facts: Mapping[str, SourceMediaFacts],
    ) -> Dict[str, Any]:
        present_hashes = [
            str(facts.artwork.get("dhash"))
            for facts in source_facts.values()
            if facts.artwork_status == SOURCE_PRESENT and facts.artwork.get("dhash")
        ]
        present_album_sets: Dict[str, set[str]] = collections.defaultdict(set)
        validated: List[Dict[str, Any]] = []

        assignments = self._source_artwork_assignments(
            records,
            observations,
            source_facts,
        )

        for observation, (record, facts) in zip(
            observations,
            assignments,
        ):
            observation.record_id = record.id
            observation.source_status = facts.artwork_status
            observation.source_artwork_sha256 = (
                str(facts.artwork.get("sha256"))
                if facts.artwork.get("sha256")
                else None
            )
            observation.source_dhash = (
                str(facts.artwork.get("dhash"))
                if facts.artwork.get("dhash")
                else None
            )
            observation.expected_behavior = expected_app_behavior(
                "artwork",
                facts.artwork_status,
            )

            if facts.artwork_status == SOURCE_PRESENT:
                if not observation.source_dhash:
                    raise VerificationError(
                        f"Source artwork hash is absent for {record.title!r}.",
                        device=True,
                    )
                # Source artwork can legitimately be visually simple or
                # near-monochrome. Generic entropy/edge heuristics are not
                # authoritative when the exact source image is available.
                # The source/UI perceptual comparison is the gating fact.
                distance = hamming_hex(observation.source_dhash, observation.dhash)
                observation.comparison_distance = distance
                if distance > 24:
                    raise VerificationError(
                        f"Echo artwork does not match the PRESENT embedded source artwork "
                        f"for {record.title!r}: dHash distance {distance}.",
                        device=True,
                        details={
                            "source_status": SOURCE_PRESENT,
                            "source_sha256": observation.source_artwork_sha256,
                            "source_dhash": observation.source_dhash,
                            "ui_dhash": observation.dhash,
                        },
                    )
                observation.verdict = "PASS_PRESENT_MATCH"
                album_identity = record.album_id or record.album_name or record.id
                present_album_sets[observation.dhash].add(album_identity)
            elif facts.artwork_status == SOURCE_ABSENT:
                nearest = min(
                    (hamming_hex(observation.dhash, value) for value in present_hashes),
                    default=None,
                )
                observation.comparison_distance = nearest
                if nearest is not None and nearest <= 10:
                    raise VerificationError(
                        f"Embedded artwork is ABSENT_BY_SOURCE for {record.title!r}, but "
                        "Echo appears to reuse another song's embedded artwork.",
                        device=True,
                        details={
                            "source_status": SOURCE_ABSENT,
                            "nearest_present_artwork_distance": nearest,
                            "ui_dhash": observation.dhash,
                        },
                    )
                observation.verdict = "PASS_APPROVED_FALLBACK_OR_ABSENCE"
            else:
                raise VerificationError(
                    f"Embedded artwork source status is ambiguous for {record.title!r}; "
                    "no Echo defect conclusion is permitted.",
                    device=True,
                    details={
                        "source_status": facts.artwork_status,
                        "app_defect_conclusion": False,
                    },
                )
            validated.append(asdict(observation))

        distinct_present_albums = len({
            record.album_id or record.album_name or record.id
            for record in records
            if source_facts[record.id].artwork_status == SOURCE_PRESENT
        })
        threshold = max(8, math.ceil(distinct_present_albums * 0.35))
        suspicious = {
            key: sorted(value)
            for key, value in present_album_sets.items()
            if len(value) >= threshold and distinct_present_albums >= 10
        }
        if suspicious:
            raise VerificationError(
                "One rendered image is reused across too many unrelated albums whose "
                "source files each contain embedded artwork.",
                device=True,
                details={
                    "suspicious_hashes": suspicious,
                    "threshold": threshold,
                    "source_scope": SOURCE_PRESENT,
                },
            )

        receipt = {
            "schema": "workspace-v7-echo-source-first-artwork-verification-1",
            "created_utc": utc_now(),
            "song_count": len(records),
            "observation_count": len(observations),
            "source_present_count": sum(
                1 for facts in source_facts.values()
                if facts.artwork_status == SOURCE_PRESENT
            ),
            "source_absent_count": sum(
                1 for facts in source_facts.values()
                if facts.artwork_status == SOURCE_ABSENT
            ),
            "validated": validated,
            "present_artwork_cluster_threshold": threshold,
            "status": "PASS",
        }
        self._record_json(
            "echo/artwork/source-first-artwork-verification.json",
            receipt,
        )
        return receipt

    @staticmethod
    def _is_library_root(nodes: Sequence[UINode]) -> bool:
        labels = {node.text for node in nodes if node.text}
        required = {"Playlists", "Songs", "Albums", "Artists", "Local"}
        return required.issubset(labels)

    def _navigate_library_root(self) -> Tuple[List[UINode], Path, bytes, Path]:
        self._launch()
        nodes, ui_path, screen, screen_path = self._capture("library-root-initial")
        if self._is_library_root(nodes):
            return nodes, ui_path, screen, screen_path

        library = select_label_node(nodes, "Library", exact=True, prefer_lower=True)
        if library is None:
            raise VerificationError("Echo Library destination is unavailable.", device=True)
        self._tap_node(library, "Library")
        nodes, ui_path, screen, screen_path = self._capture("library-root-after-tab")
        if self._is_library_root(nodes):
            return nodes, ui_path, screen, screen_path

        # Echo restores nested Library routes after restart. Selecting the already-active
        # Library tab does not pop those routes, so unwind them deterministically.
        for index in range(6):
            self._press_back()
            nodes, ui_path, screen, screen_path = self._capture(
                f"library-root-after-back-{index:02d}"
            )
            if self._is_library_root(nodes):
                return nodes, ui_path, screen, screen_path
        raise VerificationError(
            "Echo Library root could not be reached from the persisted navigation state.",
            device=True,
        )

    def _navigate_local(self) -> Tuple[List[UINode], Path, bytes, Path]:
        nodes, _, _, _ = self._navigate_library_root()
        local = select_label_node(
            nodes,
            "Local",
            exact=True,
            prefer_lower=True,
            minimum_y=500,
            maximum_y=1700,
        )
        if local is None:
            local = select_label_node(nodes, "Local", exact=True, prefer_lower=True)
        if local is None:
            raise VerificationError("Echo Local library entry is unavailable.", device=True)
        self._tap_node(local, "Local library")
        return self._capture("local-page-000")

    @staticmethod
    def _scrollable_content_region(
        nodes: Sequence[UINode],
        screen_width: int,
        screen_height: int,
    ) -> Tuple[int, int, int, int]:
        candidates: List[Tuple[int, Tuple[int, int, int, int]]] = []
        for item in nodes:
            if not item.scrollable:
                continue
            left, top, right, bottom = item.geometry
            if right > screen_width or bottom > screen_height:
                continue
            area = (right - left) * (bottom - top)
            candidates.append((area, (left, top, right, bottom)))
        if not candidates:
            raise VerificationError(
                "Echo Local screen exposes no scrollable content region.",
                device=True,
            )
        return max(candidates, key=lambda item: item[0])[1]

    @staticmethod
    def _artwork_bounds_for_title_node(
        nodes: Sequence[UINode],
        title_node: UINode,
        *,
        screen_width: int,
        screen_height: int,
        content_region: Tuple[int, int, int, int],
    ) -> Optional[Tuple[int, int, int, int]]:
        title_left, title_top, _, title_bottom = title_node.geometry
        title_center_y = (title_top + title_bottom) // 2
        content_left, content_top, content_right, content_bottom = content_region
        candidates: List[Tuple[int, Tuple[int, int, int, int]]] = []
        seen: set[Tuple[int, int, int, int]] = set()

        for item in nodes:
            bounds = item.geometry
            if bounds in seen:
                continue
            seen.add(bounds)
            left, top, right, bottom = bounds
            width = right - left
            height = bottom - top
            if not (96 <= width <= 240 and 96 <= height <= 240):
                continue
            if abs(width - height) > 12:
                continue
            if right > title_left - 12:
                continue
            if (
                left < content_left
                or right > content_right
                or top < content_top
                or bottom > content_bottom
                or right > screen_width
                or bottom > screen_height
            ):
                continue
            center_y = (top + bottom) // 2
            if abs(center_y - title_center_y) > 140:
                continue
            score = (
                abs(center_y - (title_center_y + 24)) * 8
                + abs(right - (title_left - 36)) * 2
                + abs(width - 144)
            )
            candidates.append((score, bounds))

        return min(candidates, key=lambda item: item[0])[1] if candidates else None

    @classmethod
    def _required_artwork_bounds(
        cls,
        nodes: Sequence[UINode],
        title_node: UINode,
        screenshot: bytes,
        *,
        surface: str,
        prefer_scrollable_region: bool,
    ) -> Tuple[int, int, int, int]:
        """Resolve the exact square artwork semantics node for a visible title.

        This deliberately does not guess a rectangle from screen centimetres,
        density, title position, or a fixed margin. UIAutomator's real square
        node is selected and required to be fully visible before pixels are
        compared with source media evidence.
        """
        Image, _, _ = _require_visual_dependencies()
        image = Image.open(io.BytesIO(screenshot))
        if prefer_scrollable_region:
            content_region = cls._scrollable_content_region(
                nodes,
                image.width,
                image.height,
            )
        else:
            content_region = (0, 0, image.width, image.height)
        bounds = cls._artwork_bounds_for_title_node(
            nodes,
            title_node,
            screen_width=image.width,
            screen_height=image.height,
            content_region=content_region,
        )
        if bounds is None:
            raise VerificationError(
                f"Exact artwork semantics node is unavailable for {surface!r}.",
                device=True,
                details={
                    "surface": surface,
                    "title": title_node.text,
                    "classification": SOURCE_AMBIGUOUS,
                    "app_defect_conclusion": False,
                },
            )
        return bounds

    def _viewport_observations(
        self,
        *,
        page_index: int,
        nodes: Sequence[UINode],
        ui_path: Path,
        screenshot: bytes,
        screenshot_path: Path,
        expected_titles: Mapping[str, int],
    ) -> List[ArtworkObservation]:
        Image, _, _ = _require_visual_dependencies()
        image = Image.open(io.BytesIO(screenshot))
        content_region = self._scrollable_content_region(
            nodes,
            image.width,
            image.height,
        )
        _, content_top, _, content_bottom = content_region
        candidates: List[Tuple[int, UINode, Tuple[int, int, int, int]]] = []

        for item in nodes:
            if item.text not in expected_titles:
                continue
            left, top, _, bottom = item.geometry
            center_y = (top + bottom) // 2
            if center_y < content_top or center_y > content_bottom:
                continue
            if left < 170:
                continue
            artwork_bounds = self._artwork_bounds_for_title_node(
                nodes,
                item,
                screen_width=image.width,
                screen_height=image.height,
                content_region=content_region,
            )
            if artwork_bounds is None:
                continue
            candidates.append((center_y, item, artwork_bounds))

        candidates.sort(key=lambda item: item[0])
        observations: List[ArtworkObservation] = []
        seen_geometry: set[Tuple[str, str]] = set()
        for _, item, bounds in candidates:
            geometry_key = (item.text, item.bounds)
            if geometry_key in seen_geometry:
                continue
            seen_geometry.add(geometry_key)
            crop = crop_png(screenshot, bounds)
            metrics = image_metrics(crop)
            crop_path = self._record_bytes(
                f"echo/artwork/list/page-{page_index:03d}-{len(observations):03d}.png",
                crop,
            )
            tap_x, tap_y = item.center
            observations.append(
                ArtworkObservation(
                    title=item.text,
                    page_index=page_index,
                    tap_x=tap_x,
                    tap_y=tap_y,
                    crop_bounds=bounds,
                    dhash=str(metrics["dhash"]),
                    entropy=float(metrics["entropy"]),
                    grayscale_stddev=float(metrics["grayscale_stddev"]),
                    edge_density=float(metrics["edge_density"]),
                    crop_path=str(crop_path),
                    screenshot_path=str(screenshot_path),
                    ui_path=str(ui_path),
                )
            )
        return observations

    def _collect_all_local_artwork(
        self,
        records: Sequence[EchoSongRecord],
    ) -> List[ArtworkObservation]:
        expected_titles = collections.Counter(item.title for item in records)
        nodes, ui_path, screenshot, screenshot_path = self._navigate_local()
        accumulated: List[ArtworkObservation] = []
        no_growth = 0
        previous_view_hash = ""
        ui_count: Optional[int] = None
        page_receipts: List[Dict[str, Any]] = []

        for page_index in range(MAX_SCREEN_PAGES):
            if page_index:
                nodes, ui_path, screenshot, screenshot_path = self._capture(
                    f"local-page-{page_index:03d}"
                )
            for item in nodes:
                match = re.fullmatch(r"\s*(\d+)\s+songs?\s*", item.text, re.I)
                if match:
                    ui_count = int(match.group(1))
            viewport = self._viewport_observations(
                page_index=page_index,
                nodes=nodes,
                ui_path=ui_path,
                screenshot=screenshot,
                screenshot_path=screenshot_path,
                expected_titles=expected_titles,
            )
            before = len(accumulated)
            merged = merge_observation_sequence(accumulated, viewport)
            overlap_count = len(accumulated) + len(viewport) - len(merged)
            accumulated = merged
            growth = len(accumulated) - before
            no_growth = no_growth + 1 if growth == 0 else 0

            coverage = local_artwork_coverage_details(
                records,
                accumulated,
                ui_count,
            )
            page_receipts.append(
                {
                    "page_index": page_index,
                    "viewport_count": len(viewport),
                    "overlap_count": overlap_count,
                    "growth": growth,
                    "accumulated_count": len(accumulated),
                    "first_title": viewport[0].title if viewport else None,
                    "last_title": viewport[-1].title if viewport else None,
                    "coverage_complete": coverage["complete"],
                }
            )
            if coverage["complete"]:
                break

            view_hash = sha256_bytes(screenshot)
            repeated_view = view_hash == previous_view_hash and no_growth >= 1
            previous_view_hash = view_hash
            if repeated_view or no_growth >= 3:
                break

            self.heartbeat(f"echo-local-scroll-{page_index}")
            self._run_required(
                ["shell", "input", "swipe", "610", "1960", "610", "660", "550"],
                "Scroll Echo local songs",
            )
            self.sleep_fn(2)

        coverage = local_artwork_coverage_details(
            records,
            accumulated,
            ui_count,
        )
        coverage["pages"] = page_receipts
        coverage["observation_titles"] = [item.title for item in accumulated]
        coverage_path = self._record_json(
            "echo/artwork/local-list-coverage.json",
            {
                "schema": "workspace-v7-echo-local-list-coverage-3",
                "created_utc": utc_now(),
                **coverage,
                "status": "PASS" if coverage["complete"] else "FAIL",
            },
        )

        if not coverage["complete"]:
            raise VerificationError(
                "Autonomous local-artwork coverage is incomplete.",
                device=True,
                details={
                    "database_count": coverage["database_count"],
                    "ui_count": coverage["ui_count"],
                    "target_count": coverage["target_count"],
                    "observed_count": coverage["observed_count"],
                    "missing_titles": coverage["missing_titles"][:50],
                    "unexpected_titles": coverage["unexpected_titles"][:50],
                    "coverage_receipt": str(coverage_path),
                    "page_receipts": page_receipts,
                },
            )

        self._record_json(
            "echo/artwork/local-list-verification.json",
            {
                "schema": "workspace-v7-echo-all-local-row-image-collection-3",
                "created_utc": utc_now(),
                "database_count": len(records),
                "ui_count": ui_count,
                "observed_count": len(accumulated),
                "observations": [asdict(item) for item in accumulated],
                "source_comparison": "PENDING",
                "coverage_receipt": str(coverage_path),
                "status": "PASS",
            },
        )
        return accumulated

    def _navigate_to_observation(
        self,
        observation: ArtworkObservation,
        records: Sequence[EchoSongRecord],
    ) -> Tuple[List[UINode], Path, bytes, Path, UINode]:
        nodes, ui_path, screenshot, screenshot_path = self._navigate_local()
        for page in range(observation.page_index + 2):
            match = select_label_node(
                nodes,
                observation.title,
                exact=True,
                minimum_y=300,
                maximum_y=2200,
            )
            if match is not None:
                return nodes, ui_path, screenshot, screenshot_path, match
            self._run_required(
                ["shell", "input", "swipe", "610", "1960", "610", "660", "550"],
                "Scroll to representative Echo song",
            )
            self.sleep_fn(2)
            nodes, ui_path, screenshot, screenshot_path = self._capture(
                f"representative-search-{page:03d}"
            )
        raise VerificationError(
            f"Representative local song could not be revisited: {observation.title}",
            device=True,
        )

    @staticmethod
    def _mini_player_artwork_bounds(
        nodes: Sequence[UINode],
        title_node: UINode,
        screenshot: bytes,
    ) -> Tuple[int, int, int, int]:
        """Return the innermost square image semantics node beside mini title.

        Echo exposes both a 144 px outer container and a 120 px circular image
        node. Comparing the outer container with square source artwork creates a
        false mismatch. The inner node contains the actual rendered artwork.
        """
        Image, _, _ = _require_visual_dependencies()
        image = Image.open(io.BytesIO(screenshot))
        title_left, title_top, _, title_bottom = title_node.geometry
        title_center = (title_top + title_bottom) // 2
        candidates: List[Tuple[int, Tuple[int, int, int, int]]] = []
        seen: set[Tuple[int, int, int, int]] = set()
        for item in nodes:
            bounds = item.geometry
            if bounds in seen:
                continue
            seen.add(bounds)
            left, top, right, bottom = bounds
            width = right - left
            height = bottom - top
            if not (96 <= width <= 180 and 96 <= height <= 180):
                continue
            if abs(width - height) > 8 or right > title_left - 12:
                continue
            if left < 0 or top < 0 or right > image.width or bottom > image.height:
                continue
            center = (top + bottom) // 2
            if abs(center - title_center) > 120:
                continue
            score = abs(width - 120) * 10 + abs(center - title_center)
            candidates.append((score, bounds))
        if not candidates:
            raise VerificationError(
                "Exact mini-player artwork image node is unavailable.",
                device=True,
                details={
                    "title": title_node.text,
                    "classification": SOURCE_AMBIGUOUS,
                    "app_defect_conclusion": False,
                },
            )
        return min(candidates, key=lambda item: item[0])[1]

    def _stable_mini_player_artwork(
        self,
        *,
        title: str,
        expected_hash: str,
        frame_count: int = 3,
    ) -> Dict[str, Any]:
        frames: List[Dict[str, Any]] = []
        for index in range(frame_count):
            nodes, ui_path, screenshot, screenshot_path = self._capture(
                f"representative-mini-player-{index + 1:02d}"
            )
            title_node = select_label_node(
                nodes,
                title,
                exact=True,
                minimum_y=2300,
            )
            if title_node is None:
                raise VerificationError(
                    "Representative mini-player title is absent or not yet stable.",
                    device=True,
                    details={
                        "title": title,
                        "classification": SOURCE_AMBIGUOUS,
                        "app_defect_conclusion": False,
                    },
                )
            bounds = self._mini_player_artwork_bounds(
                nodes,
                title_node,
                screenshot,
            )
            crop = crop_png(screenshot, bounds)
            metrics = image_metrics(crop)
            crop_path = self._record_bytes(
                f"echo/artwork/representative-mini-player-{index + 1:02d}.png",
                crop,
            )
            frames.append({
                "index": index + 1,
                "title": title_node.text,
                "bounds": list(bounds),
                "dhash": str(metrics["dhash"]),
                "source_distance": hamming_hex(
                    expected_hash,
                    str(metrics["dhash"]),
                ),
                "ui": str(ui_path),
                "screenshot": str(screenshot_path),
                "crop": str(crop_path),
            })
            if index + 1 < frame_count:
                self.sleep_fn(2)

        pairwise = [
            hamming_hex(left["dhash"], right["dhash"])
            for offset, left in enumerate(frames)
            for right in frames[offset + 1:]
        ]
        maximum_pairwise = max(pairwise) if pairwise else 0
        maximum_source = max(item["source_distance"] for item in frames)
        if maximum_pairwise > 4:
            raise VerificationError(
                "Mini-player artwork did not settle into stable repeated frames.",
                device=True,
                details={
                    "frames": frames,
                    "maximum_pairwise_distance": maximum_pairwise,
                    "classification": SOURCE_AMBIGUOUS,
                    "app_defect_conclusion": False,
                },
            )
        if maximum_source > 12:
            raise VerificationError(
                f"Stable mini-player artwork mismatch for {title}: "
                f"maximum dHash distance {maximum_source}.",
                device=True,
                details={
                    "source_status": SOURCE_PRESENT,
                    "active_title": title,
                    "frames": frames,
                    "maximum_pairwise_distance": maximum_pairwise,
                    "maximum_source_distance": maximum_source,
                },
            )
        receipt = {
            "schema": "workspace-v7-stable-mini-player-artwork-1",
            "created_utc": utc_now(),
            "title": title,
            "frames": frames,
            "maximum_pairwise_distance": maximum_pairwise,
            "maximum_source_distance": maximum_source,
            "status": "PASS",
        }
        self._record_json(
            "echo/artwork/representative-mini-player-stable.json",
            receipt,
        )
        return receipt

    @staticmethod
    def _best_centered_artwork_match(
        screenshot: bytes,
        expected_hash: str,
    ) -> Dict[str, Any]:
        Image, _, _ = _require_visual_dependencies()
        image = Image.open(io.BytesIO(screenshot)).convert("RGB")
        best: Optional[Dict[str, Any]] = None
        maximum_size = min(image.width - 64, image.height - 500)
        sizes = sorted({
            max(240, int(maximum_size * ratio))
            for ratio in (0.45, 0.55, 0.65, 0.75, 0.85)
        })
        for size in sizes:
            if size <= 0 or size > image.width:
                continue
            left = (image.width - size) // 2
            for top in range(260, max(261, min(image.height - size - 260, 1500)) + 1, 48):
                crop = image.crop((left, top, left + size, top + size))
                stream = io.BytesIO()
                crop.save(stream, format="PNG")
                metrics = image_metrics(stream.getvalue())
                distance = hamming_hex(expected_hash, str(metrics["dhash"]))
                record = {
                    "distance": distance,
                    "bounds": [left, top, left + size, top + size],
                    "metrics": metrics,
                    "crop": stream.getvalue(),
                }
                if best is None or distance < int(best["distance"]):
                    best = record
        if best is None:
            raise VerificationError("No full-player artwork candidate region was available.", device=True)
        return best

    @classmethod
    def _navigation_screen_facts(cls, nodes: Sequence[UINode], *, target_name: str) -> Dict[str,Any]:
        visible=[((item.text or item.content_desc).strip(),item.geometry,item) for item in nodes if (item.text or item.content_desc).strip()]
        labels=[x[0] for x in visible]; folded={x.casefold() for x in labels}
        visible_geometry=[(label,bounds) for label,bounds,_ in visible]
        occurrences=[]
        target_folded=target_name.casefold()
        for label,bounds,item in visible:
            if label.casefold()!=target_folded: continue
            row,nearby=_structural_label_context(visible_geometry,bounds,excluded_bounds=bounds)
            occurrences.append({
                "text":label,"bounds":item.bounds,"clickable":bool(item.clickable),"checkable":bool(item.checkable),
                "row_context":row[:6],"nearby_context":nearby[:6],
            })
        return {
            "is_library_root":cls._is_library_root(nodes),
            "local_entry_visible":"local" in folded,
            "local_page_visible":"local" in folded and any(re.fullmatch(r"\d+\s+songs?",item,re.I) for item in labels),
            "view_artist_visible":"view artist" in folded,
            "target_name_occurrence_count":len(occurrences),
            "target_name_occurrences":occurrences[:MAX_MODEL_NAVIGATION_TARGET_OCCURRENCES],
            "online_album_empty_state_visible":any(re.fullmatch(r"0\s+albums?",item,re.I) for item in labels) or "library albums will show up here" in folded,
            "visible_labels":labels[:120],
        }

    def _model_guided_navigation(
        self, *, goal: Mapping[str,Any], max_steps: Optional[int]=None,
    ) -> Tuple[List[UINode],Path,bytes,Path,Dict[str,Any]]:
        """Model owns navigation strategy; Python enforces only objective execution boundaries."""
        if self.navigation_planner is None:
            raise VerificationError("Model-led device navigation is required but no local-model planner was supplied.",device=True,
                details={"failure_category":"VERIFIER_OR_EVIDENCE_BLOCKER","app_defect_conclusion":False})
        target_name=" ".join(str(goal.get("target_name","")).split())
        target_kind=" ".join(str(goal.get("target_kind","")).split())
        target_state=" ".join(str(goal.get("target_state","")).split())
        if not target_name or not target_kind or not target_state:
            raise VerificationError("Model-led navigation goal must define generic target_name, target_kind, and target_state.",device=True,
                details={"failure_category":"VERIFIER_OR_EVIDENCE_BLOCKER","app_defect_conclusion":False})
        if max_steps is not None and (not isinstance(max_steps,int) or isinstance(max_steps,bool) or max_steps<=0):
            raise VerificationError("Optional model-navigation max_steps must be a positive integer or None.",device=True)

        history: List[Dict[str,Any]]=[]
        semantic_state_visits: Dict[str,int]={}
        exact_state_action_counts: Dict[Tuple[str,str,int],int]={}
        previous_state_fingerprint: Optional[str]=None
        previous_action_changed: Optional[bool]=None
        last_exact_repeat_count=0
        final_capture: Optional[Tuple[List[UINode],Path,bytes,Path]]=None
        step=1
        while True:
            if max_steps is not None and step>max_steps:
                raise VerificationError("Model-led navigation reached the caller-configured resource limit before proving the goal.",device=True,
                    details={"max_steps":max_steps,"goal":dict(goal),"history":history,"failure_category":"VERIFIER_OR_EVIDENCE_BLOCKER","app_defect_conclusion":False})
            nodes,ui_path,screen,screen_path=self._capture(f"model-navigation-{step:02d}")
            final_capture=(nodes,ui_path,screen,screen_path)
            candidates,action_nodes=navigation_action_candidates(nodes)
            screen_facts=self._navigation_screen_facts(nodes,target_name=target_name)
            state_payload={
                "schema":"workspace-v7-model-navigation-state-2","step":step,"goal_id":str(goal.get("goal_id","navigation-goal")),
                "screen_facts":screen_facts,"action_candidates":candidates,"ui_evidence":str(ui_path),"screenshot_evidence":str(screen_path),
                "screenshot_sha256":sha256_bytes(screen),
            }
            fingerprint=navigation_semantic_fingerprint(screen_facts,candidates)
            state_payload["state_fingerprint"]=fingerprint
            semantic_state_visits[fingerprint]=semantic_state_visits.get(fingerprint,0)+1
            state_payload["semantic_state_visit_count"]=semantic_state_visits[fingerprint]
            if previous_state_fingerprint is not None:
                previous_action_changed=previous_state_fingerprint!=fingerprint
            state_payload["previous_action_changed_semantic_state"]=previous_action_changed
            state_payload["previous_exact_state_action_repeat_count"]=last_exact_repeat_count
            state_path=self._record_json(f"echo/navigation/state-{step:02d}.json",state_payload)
            if previous_state_fingerprint is not None:
                self._device_detail("NAVIGATION_RESULT","Semantic device-state comparison after the previous action.",step=step-1,
                    semantic_changed=previous_action_changed,previous_semantic_state=previous_state_fingerprint,current_semantic_state=fingerprint)
                if previous_action_changed: self._manager('The previous action changed the observed screen structure.')
            previous_state_fingerprint=fingerprint

            summary=self._navigation_screen_summary(goal,screen_facts)
            suffix=f"/{max_steps}" if max_steps is not None else ""
            self._manager(f"Navigation {step}{suffix}: {summary}")
            self._device_detail("NAVIGATION_OBSERVE",summary,step=step,max_steps=max_steps,semantic_state=fingerprint,
                semantic_visit=semantic_state_visits[fingerprint],screen_facts=screen_facts,action_candidate_count=len(candidates),
                ui_evidence=str(ui_path),screenshot_evidence=str(screen_path),screenshot_sha256=state_payload["screenshot_sha256"])

            self._manager('Local model is interpreting this evidence and choosing one grounded next action.')
            planning_started=time.monotonic()
            try:
                raw=self.navigation_planner.plan(goal=dict(goal),state=state_payload,history=history,
                    call_dir=self.log_dir/'echo'/'navigation'/'provider-calls'/f'step-{step:02d}')
            except Exception as exc:
                raise VerificationError(f"Local-model navigation planning failed: {exc}",device=True,
                    details={"step":step,"state_evidence":str(state_path),"failure_category":"VERIFIER_OR_EVIDENCE_BLOCKER","app_defect_conclusion":False}) from exc
            self._device_detail("MODEL_PLANNING_COMPLETE","Local navigation model returned to the verifier.",step=step,
                elapsed_seconds=round(time.monotonic()-planning_started,3),provider_evidence_dir=str(self.log_dir/'echo'/'navigation'/'provider-calls'/f'step-{step:02d}'))
            decision=validate_navigation_decision(raw,candidate_count=len(action_nodes),goal=goal)
            decision_record={"schema":"workspace-v7-model-navigation-decision-2","created_utc":utc_now(),"step":step,"state_fingerprint":fingerprint,**decision}
            decision_path=self._record_json(f"echo/navigation/decision-{step:02d}.json",decision_record)
            history_entry={
                "step":step,"state_fingerprint":fingerprint,"screen_domain":decision["screen_domain"],"status":decision["status"],
                "strategy_status":decision["strategy_status"],"target_match":decision["target_match"],"action":decision["action"],"node_id":decision["node_id"],
                "reason":decision["reason"],"confidence":decision["confidence"],"observed_target_name":decision["observed_target_name"],
                "observed_target_kind":decision["observed_target_kind"],"observed_target_state":decision["observed_target_state"],
                "semantic_state_visit_count":semantic_state_visits[fingerprint],"previous_action_changed_semantic_state":previous_action_changed,
                "state_evidence":str(state_path),"decision_evidence":str(decision_path),
            }
            self._device_detail("MODEL_DECISION","Validated model decision without deterministic strategy judgement.",step=step,**decision,decision_evidence=str(decision_path))

            if decision["status"]=="BLOCKED":
                history.append(history_entry)
                self._manager('The local model concluded that no grounded safe route remains from the available evidence.')
                raise VerificationError("The local-model brain could not ground a safe route to the verification goal.",device=True,
                    details={"goal":dict(goal),"history":history,"failure_category":"VERIFIER_OR_EVIDENCE_BLOCKER","app_defect_conclusion":False})
            if decision["status"]=="GOAL_REACHED":
                if bool(goal.get("require_target_name_visible",False)) and int(screen_facts.get("target_name_occurrence_count",0))<=0:
                    raise VerificationError("The task explicitly requires the target name to be visible, but the model claimed completion without that objective observation.",device=True,
                        details={"target_name":target_name,"history":history+[history_entry],"failure_category":"VERIFIER_OR_EVIDENCE_BLOCKER","app_defect_conclusion":False})
                history.append(history_entry)
                self._manager(f'The model confirmed the requested {target_kind} / {target_state} target "{target_name}"; protocol consistency checks passed.')
                receipt={"schema":"workspace-v7-model-led-navigation-2","created_utc":utc_now(),"goal":dict(goal),"step_count":step,"history":history,
                         "status":"PASS","brain_used":True,"executor_policy":"closed-actions-explicit-permissions-and-resource-limits-only"}
                receipt_path=self._record_json('echo/navigation/model-led-navigation.json',receipt); receipt["receipt_path"]=str(receipt_path)
                return nodes,ui_path,screen,screen_path,receipt

            action=decision["action"]; node_id=int(decision["node_id"])
            key=(fingerprint,action,node_id); exact_state_action_counts[key]=exact_state_action_counts.get(key,0)+1
            last_exact_repeat_count=exact_state_action_counts[key]
            history_entry["exact_state_action_repeat_count"]=last_exact_repeat_count
            # Recurrence is deliberately only evidence for the brain. No repeat/visit rule stops execution.
            if action=="TAP_NODE":
                candidate=candidates[node_id]
                direct_label=(str(candidate.get("text","")) or str(candidate.get("content_desc",""))).strip()
                forbidden={str(x).casefold() for x in goal.get("forbidden_library_root_labels",[])}
                if screen_facts["is_library_root"] and str(goal.get("source_domain",""))=="LOCAL_MEDIA" and direct_label.casefold() in forbidden:
                    raise VerificationError("The navigation model selected a known online-library route that this task explicitly forbids for a local-media goal.",device=True,
                        details={"selected_label":direct_label,"goal":dict(goal),"history":history+[history_entry],"failure_category":"VERIFIER_OR_EVIDENCE_BLOCKER","app_defect_conclusion":False})
                history_entry["selected_candidate"]=candidate; history.append(history_entry)
                action_summary=self._navigation_action_summary(decision,candidate); self._manager(action_summary)
                self._device_detail("NAVIGATION_ACTION",action_summary,step=step,action="TAP_NODE",node_id=node_id,selected_candidate=candidate,
                    model_reason=decision["reason"],strategy_status=decision["strategy_status"],exact_state_action_repeat_count=last_exact_repeat_count)
                self._tap_node(action_nodes[node_id],f"model-selected node {node_id}")
            elif action=="PRESS_BACK":
                history.append(history_entry); summary=self._navigation_action_summary(decision,None); self._manager(summary); self._device_detail("NAVIGATION_ACTION",summary,step=step,action=action,model_reason=decision["reason"],strategy_status=decision["strategy_status"]); self._press_back()
            elif action=="SCROLL_DOWN":
                history.append(history_entry); summary=self._navigation_action_summary(decision,None); self._manager(summary); self._device_detail("NAVIGATION_ACTION",summary,step=step,action=action,model_reason=decision["reason"],strategy_status=decision["strategy_status"]); self._run_required(["shell","input","swipe","610","1960","610","660","550"],"Model-selected scroll down"); self.sleep_fn(2)
            elif action=="SCROLL_UP":
                history.append(history_entry); summary=self._navigation_action_summary(decision,None); self._manager(summary); self._device_detail("NAVIGATION_ACTION",summary,step=step,action=action,model_reason=decision["reason"],strategy_status=decision["strategy_status"]); self._run_required(["shell","input","swipe","610","660","610","1960","550"],"Model-selected scroll up"); self.sleep_fn(2)
            elif action=="WAIT":
                history.append(history_entry); summary=self._navigation_action_summary(decision,None); self._manager(summary); self._device_detail("NAVIGATION_ACTION",summary,step=step,action=action,model_reason=decision["reason"],strategy_status=decision["strategy_status"]); self.sleep_fn(2)
            else:
                raise VerificationError(f"Navigation model action cannot be executed while continuing: {action}",device=True,
                    details={"failure_category":"VERIFIER_OR_EVIDENCE_BLOCKER","app_defect_conclusion":False})
            step+=1

    def _verify_representative_surfaces(
        self,
        records: Sequence[EchoSongRecord],
        observations: Sequence[ArtworkObservation],
        source_facts: Mapping[str, SourceMediaFacts],
    ) -> Dict[str, Any]:
        record_by_id = {record.id: record for record in records}
        candidates = [
            item for item in observations
            if item.source_status == SOURCE_PRESENT
            and item.source_dhash
            and item.record_id in record_by_id
            and len([record for record in records if record.title == item.title]) == 1
        ]
        candidates.sort(
            key=lambda item: (
                0 if source_facts[item.record_id].eac3_status == SOURCE_PRESENT else 1,
                item.page_index,
                item.title.casefold(),
            )
        )
        representative = candidates[0] if candidates else None
        if representative is None:
            raise VerificationError(
                "No unambiguous source-PRESENT artwork song is available for cross-surface verification.",
                device=True,
                details={
                    "classification": SOURCE_UNSUPPORTED,
                    "app_defect_conclusion": False,
                },
            )
        record = record_by_id[representative.record_id]
        expected_hash = str(representative.source_dhash)
        self._manager(
            f'Checking "{representative.title}" across list, mini-player, full player, '
            "restart and album surfaces."
        )
        self._device_detail(
            "CROSS_SURFACE_START",
            "Representative cross-surface verification started.",
            title=representative.title,
            album=record.album_name,
            eac3_source_status=source_facts[record.id].eac3_status,
        )
        list_nodes, _, list_screen, _, title_node = self._navigate_to_observation(
            representative,
            records,
        )
        current_bounds = self._required_artwork_bounds(
            list_nodes,
            title_node,
            list_screen,
            surface="representative-list-row",
            prefer_scrollable_region=True,
        )
        current_crop = crop_png(list_screen, current_bounds)
        current_metrics = image_metrics(current_crop)
        if hamming_hex(expected_hash, str(current_metrics["dhash"])) > 12:
            raise VerificationError(
                "Representative list artwork changed before playback.",
                device=True,
            )

        is_eac3 = source_facts[record.id].eac3_status == SOURCE_PRESENT
        if is_eac3:
            self._run_required(["logcat", "-c"], "Clear logcat before combined representative/EAC3 playback")

        self._manager(
            f'Playing "{representative.title}" once to verify playback-bound UI surfaces.'
        )
        self._start_verifier_playback(title_node, representative.title)
        self.sleep_fn(4)
        before_session = self._run_required(
            ["shell", "dumpsys", "media_session"],
            "Capture representative media session",
        ).stdout
        before_path = self._record_bytes(
            "echo/artwork/representative-media-before.txt",
            before_session.encode("utf-8"),
        )
        before_position = parse_media_session_position(
            before_session,
            self.package_name,
            expected_title=representative.title,
        )
        if before_position is None:
            raise VerificationError(
                "Representative playback identity/state was not proven by the target media session.",
                device=True,
                details={
                    "title": representative.title,
                    "media_session_evidence": str(before_path),
                    "classification": SOURCE_AMBIGUOUS,
                    "app_defect_conclusion": False,
                },
            )
        self._manager(
            f'Playback session confirmed for "{representative.title}" at '
            f"{self._format_position_ms(before_position)}; checking mini-player artwork."
        )
        self._device_detail(
            "PLAYBACK_CONFIRMED",
            "Representative playback session identity/state confirmed.",
            title=representative.title,
            position_ms=before_position,
            position_display=self._format_position_ms(before_position),
            media_session_evidence=str(before_path),
        )
        mini_receipt = self._stable_mini_player_artwork(
            title=representative.title,
            expected_hash=expected_hash,
        )

        nodes, _, _, _ = self._capture("representative-mini-player-open")
        mini_title = select_label_node(
            nodes,
            representative.title,
            exact=True,
            minimum_y=2300,
        )
        if mini_title is None:
            raise VerificationError(
                "Stable mini-player title disappeared before full-player navigation.",
                device=True,
                details={
                    "classification": SOURCE_AMBIGUOUS,
                    "app_defect_conclusion": False,
                },
            )
        self._tap_node(mini_title, "open full player")
        self.sleep_fn(3)
        _, full_ui, full_screen, full_screen_path = self._capture(
            "representative-full-player"
        )
        best = self._best_centered_artwork_match(full_screen, expected_hash)
        if int(best["distance"]) > 20:
            raise VerificationError(
                f"Full-player artwork mismatch for {representative.title}: "
                f"dHash distance {best['distance']}.",
                device=True,
            )
        full_crop_path = self._record_bytes(
            "echo/artwork/representative-full-player.png",
            best["crop"],
        )

        combined_eac3: Optional[Dict[str, Any]] = None
        if is_eac3:
            self.sleep_fn(8)
            self.heartbeat("echo-combined-eac3-progress")
            after_session = self._run_required(
                ["shell", "dumpsys", "media_session"],
                "Capture combined EAC3 media session after progression",
            ).stdout
            after_path = self._record_bytes(
                "echo/audio/eac3-media-after.txt",
                after_session.encode("utf-8"),
            )
            after_position = parse_media_session_position(
                after_session,
                self.package_name,
                expected_title=representative.title,
            )
            if after_position is None or after_position <= before_position + 1500:
                raise VerificationError(
                    "Combined EAC3 playback position did not advance deterministically.",
                    device=True,
                    details={
                        "before_position": before_position,
                        "after_position": after_position,
                        "before_evidence": str(before_path),
                        "after_evidence": str(after_path),
                    },
                )
            advanced_ms = after_position - before_position
            self._manager(
                f'"{representative.title}" progressed from '
                f"{self._format_position_ms(before_position)} to "
                f"{self._format_position_ms(after_position)} "
                f"(+{advanced_ms / 1000:.1f}s); playback progression is proven."
            )
            self._device_detail(
                "PLAYBACK_PROGRESS",
                "Representative EAC3/JOC playback progression proven.",
                title=representative.title,
                before_position_ms=before_position,
                after_position_ms=after_position,
                advanced_ms=advanced_ms,
                before_display=self._format_position_ms(before_position),
                after_display=self._format_position_ms(after_position),
            )
            logcat = self._run_required(
                ["logcat", "-d", "-v", "threadtime"],
                "Capture combined EAC3 logcat",
                timeout=120,
            ).stdout
            pids = self._pid_list()
            fatal = target_fatal_markers(logcat, self.package_name, pids)
            rejection_lines = [
                line.strip()
                for line in logcat.splitlines()
                if re.search(
                    r"equalizer|CustomEqualizerAudioProcessor|EAC3|JOC|channelCount|UnhandledAudioFormat",
                    line,
                    re.I,
                )
                and re.search(r"reject|unsupported|exception|error|failed", line, re.I)
                and (
                    self.package_name.casefold() in line.casefold()
                    or any(re.search(rf"(?<!\d){pid}(?!\d)", line) for pid in pids)
                )
            ]
            if fatal or rejection_lines:
                raise VerificationError(
                    "EAC3/JOC playback emitted a crash or the prior equalizer format rejection.",
                    device=True,
                    details={"fatal": fatal, "rejections": rejection_lines[:50]},
                )
            log_path = self._record_bytes(
                "echo/audio/eac3-logcat.txt",
                logcat.encode("utf-8"),
            )
            combined_eac3 = {
                "schema": "workspace-v7-echo-eac3-playback-2",
                "created_utc": utc_now(),
                "song": asdict(record),
                "source_audio": source_facts[record.id].audio,
                "source_eac3_status": source_facts[record.id].eac3_status,
                "before_position": before_position,
                "after_position": after_position,
                "advanced_ms": after_position - before_position,
                "fatal_markers": fatal,
                "equalizer_rejections": rejection_lines,
                "status": "PASS",
                "evidence": [str(before_path), str(after_path), str(log_path)],
                "playback_start_count": 1,
            }
            self._record_json(
                "echo/audio/eac3-verification.json",
                combined_eac3,
            )

        self._manager(
            f'Stopping verifier-owned playback for "{representative.title}" before continuing.'
        )
        playback_cleanup = self._stop_verifier_playback(
            "representative-cross-surface"
        )
        self._manager("Verifier-owned playback is stopped; continuing with restart persistence.")

        restarted_nodes, _, restarted_screen, _, restarted_node = self._navigate_to_observation(
            representative,
            records,
        )
        restarted_bounds = self._required_artwork_bounds(
            restarted_nodes,
            restarted_node,
            restarted_screen,
            surface="representative-list-after-restart",
            prefer_scrollable_region=True,
        )
        restarted_crop = crop_png(restarted_screen, restarted_bounds)
        restarted_metrics = image_metrics(restarted_crop)
        restart_distance = hamming_hex(
            expected_hash,
            str(restarted_metrics["dhash"]),
        )
        if restart_distance > 12:
            raise VerificationError(
                f"Artwork restart persistence failed for {representative.title}: "
                f"dHash distance {restart_distance}.",
                device=True,
            )
        restart_crop_path = self._record_bytes(
            "echo/artwork/representative-after-restart.png",
            restarted_crop,
        )

        album_distance: Optional[int] = None
        album_evidence: List[str] = []
        navigation_receipt: Optional[Dict[str, Any]] = None
        if record.album_name:
            self._manager(
                f'Opening local album "{record.album_name}" using the local model as the navigation brain.'
            )
            same_name_track_exists = any(
                other.title.casefold() == record.album_name.casefold()
                for other in records
            )
            qualifiers = [
                f"Requested object is the local album associated with representative local track {record.title!r}.",
                "A visible matching name alone is insufficient; confirm the requested kind and state from the current UI relationships.",
            ]
            if same_name_track_exists:
                qualifiers.append(
                    "Source inventory also contains a local track title with exactly the same display name as the target album; distinguish the current UI occurrence by context."
                )
            goal = {
                "goal_id": "open-local-album-detail",
                "description": "Open the requested local album detail surface using live UI evidence and model-led navigation.",
                "target_name": record.album_name,
                "target_kind": "album",
                "target_state": "detail",
                "target_qualifiers": qualifiers,
                "source_domain": "LOCAL_MEDIA",
                "anchor_names": [record.title, record.album_name, "View artist", "Local"],
                "require_target_name_visible": True,
                "known_architecture": [
                    "Downloaded/local media is reached through Library > Local.",
                    "Top-level Library Songs, Albums, and Artists are online-library surfaces.",
                    "A local song relationship action such as View artist may expose artist and local album surfaces.",
                    "A top-level 0 albums screen does not prove that a local album is missing.",
                    "The same visible words may represent different objects or plain text; the model must infer kind/state from context.",
                ],
                "forbidden_library_root_labels": ["Songs", "Albums", "Artists"],
                "allowed_actions": sorted(MODEL_NAVIGATION_ACTIONS),
            }
            (
                album_nodes,
                album_ui_path,
                album_screen,
                album_screen_path,
                navigation_receipt,
            ) = self._model_guided_navigation(goal=goal)

            # The model proves that the exact album detail screen was reached; the
            # deterministic visual tool then finds the closest source-backed artwork
            # region without letting the model invent pixels or a verdict.
            best_album = self._best_centered_artwork_match(
                album_screen,
                expected_hash,
            )
            album_distance = int(best_album["distance"])
            if album_distance > 20:
                raise VerificationError(
                    f"Album-detail artwork mismatch for {record.album_name}: "
                    f"dHash distance {album_distance}.",
                    device=True,
                )
            album_crop_path = self._record_bytes(
                "echo/artwork/representative-album.png",
                best_album["crop"],
            )
            album_evidence = [
                str(album_ui_path),
                str(album_screen_path),
                str(album_crop_path),
                str(navigation_receipt.get("receipt_path", "")),
            ]

        receipt = {
            "schema": "workspace-v7-echo-cross-surface-artwork-4",
            "created_utc": utc_now(),
            "title": representative.title,
            "record_id": representative.record_id,
            "source_status": representative.source_status,
            "source_dhash": expected_hash,
            "list_distance": hamming_hex(
                expected_hash,
                str(current_metrics["dhash"]),
            ),
            "mini_player": mini_receipt,
            "full_player_distance": int(best["distance"]),
            "restart_distance": restart_distance,
            "album_distance": album_distance,
            "model_led_navigation": navigation_receipt,
            "combined_eac3": combined_eac3,
            "playback_cleanup": playback_cleanup,
            "status": "PASS",
            "evidence": [
                str(full_ui),
                str(full_screen_path),
                str(full_crop_path),
                str(restart_crop_path),
                *album_evidence,
            ],
        }
        self._record_json(
            "echo/artwork/cross-surface-verification.json",
            receipt,
        )
        return receipt

    def _pid_list(self) -> List[str]:
        result = self._run_required(
            ["shell", "pidof", self.package_name],
            "Resolve Echo process ID",
            timeout=60,
        )
        pids = [item for item in result.stdout.split() if item.isdigit()]
        if not pids:
            raise VerificationError(
                "Echo process is not alive while runtime health evidence is required.",
                device=True,
            )
        return pids

    def _verify_eac3_playback(
        self,
        records: Sequence[EchoSongRecord],
        observations: Sequence[ArtworkObservation],
        source_facts: Mapping[str, SourceMediaFacts],
    ) -> Dict[str, Any]:
        ambiguous = [
            item for item in records
            if source_facts[item.id].eac3_status == SOURCE_AMBIGUOUS
        ]
        if ambiguous:
            raise VerificationError(
                "EAC3/JOC source format is unreadable or ambiguous; no Echo defect "
                "conclusion is permitted.",
                device=True,
                details={
                    "songs": [item.title for item in ambiguous],
                    "classification": SOURCE_AMBIGUOUS,
                    "app_defect_conclusion": False,
                },
            )
        eac3_records = [
            item for item in records
            if source_facts[item.id].eac3_status == SOURCE_PRESENT
        ]
        if not eac3_records:
            raise VerificationError(
                "The exact EAC3/EAC3-JOC runtime criterion is inapplicable because "
                "no source media file contains EAC3/JOC audio.",
                device=True,
                details={
                    "classification": SOURCE_UNSUPPORTED,
                    "app_defect_conclusion": False,
                },
            )
        record_by_id = {record.id: record for record in records}
        eligible_observations = [
            item
            for item in observations
            if item.record_id in record_by_id
            and record_by_id[item.record_id] in eac3_records
            and sum(1 for record in records if record.title == item.title) == 1
        ]
        if not eligible_observations:
            raise VerificationError(
                "EAC3/JOC source media exists, but no exact unambiguous UI row "
                "can be selected for deterministic playback.",
                device=True,
                details={
                    "classification": SOURCE_AMBIGUOUS,
                    "app_defect_conclusion": False,
                    "source_record_ids": [record.id for record in eac3_records],
                },
            )
        observation = eligible_observations[0]
        target = record_by_id[observation.record_id]
        self._run_required(["logcat", "-c"], "Clear logcat before EAC3 playback")
        _, _, _, _, node = self._navigate_to_observation(observation, records)
        self._start_verifier_playback(node, target.title)
        self.sleep_fn(4)
        before = self._run_required(
            ["shell", "dumpsys", "media_session"],
            "Capture EAC3 media session before progression",
        ).stdout
        before_path = self._record_bytes(
            "echo/audio/eac3-media-before.txt",
            before.encode("utf-8"),
        )
        before_position = parse_media_session_position(
            before,
            self.package_name,
            expected_title=target.title,
        )
        self.sleep_fn(8)
        self.heartbeat("echo-eac3-progress")
        after = self._run_required(
            ["shell", "dumpsys", "media_session"],
            "Capture EAC3 media session after progression",
        ).stdout
        after_path = self._record_bytes(
            "echo/audio/eac3-media-after.txt",
            after.encode("utf-8"),
        )
        after_position = parse_media_session_position(
            after,
            self.package_name,
            expected_title=target.title,
        )
        if before_position is None or after_position is None or after_position <= before_position + 1500:
            raise VerificationError(
                "EAC3 playback position did not advance deterministically.",
                device=True,
                details={
                    "before_position": before_position,
                    "after_position": after_position,
                    "before_evidence": str(before_path),
                    "after_evidence": str(after_path),
                },
            )
        logcat = self._run_required(
            ["logcat", "-d", "-v", "threadtime"],
            "Capture EAC3 logcat",
            timeout=120,
        ).stdout
        pids = self._pid_list()
        fatal = target_fatal_markers(logcat, self.package_name, pids)
        rejection_lines = [
            line.strip()
            for line in logcat.splitlines()
            if re.search(
                r"equalizer|CustomEqualizerAudioProcessor|EAC3|JOC|channelCount|UnhandledAudioFormat",
                line,
                re.I,
            )
            and re.search(r"reject|unsupported|exception|error|failed", line, re.I)
            and (
                self.package_name.casefold() in line.casefold()
                or any(re.search(rf"(?<!\d){pid}(?!\d)", line) for pid in pids)
            )
        ]
        if fatal or rejection_lines:
            raise VerificationError(
                "EAC3/JOC playback emitted a crash or the prior equalizer format rejection.",
                device=True,
                details={"fatal": fatal, "rejections": rejection_lines[:50]},
            )
        log_path = self._record_bytes("echo/audio/eac3-logcat.txt", logcat.encode("utf-8"))
        receipt = {
            "schema": "workspace-v7-echo-eac3-playback-1",
            "created_utc": utc_now(),
            "song": asdict(target),
            "source_audio": source_facts[target.id].audio,
            "source_eac3_status": source_facts[target.id].eac3_status,
            "before_position": before_position,
            "after_position": after_position,
            "advanced_ms": after_position - before_position,
            "fatal_markers": fatal,
            "equalizer_rejections": rejection_lines,
            "status": "PASS",
            "evidence": [str(before_path), str(after_path), str(log_path)],
        }
        self._record_json("echo/audio/eac3-verification.json", receipt)
        receipt["playback_cleanup"] = self._stop_verifier_playback(
            "standalone-eac3"
        )
        return receipt

    def _open_content_settings(self) -> Tuple[List[UINode], Path, bytes, Path]:
        self._launch()
        nodes, _, _, _ = self._capture("settings-navigation-root")
        more = select_label_node(nodes, "More", exact=True, prefer_lower=True)
        if more is None:
            raise VerificationError("Echo More destination is unavailable.", device=True)
        self._tap_node(more, "More")
        nodes, _, _, _ = self._capture("settings-more-menu")
        settings = select_label_node(nodes, "Settings", exact=True)
        if settings is None:
            raise VerificationError("Echo Settings action is unavailable.", device=True)
        self._tap_node(settings, "Settings")
        nodes, _, _, _ = self._capture("settings-page")
        content = select_label_node(nodes, "Content", exact=True)
        if content is None:
            raise VerificationError("Echo Content settings entry is unavailable.", device=True)
        self._tap_node(content, "Content")
        return self._capture("content-settings-page")

    @staticmethod
    def _collector_switch(nodes: Sequence[UINode]) -> UINode:
        label = select_label_node(nodes, "Collector Mode", exact=True)
        if label is None:
            raise VerificationError("Collector Mode label is absent.", device=True)
        _, label_top, _, label_bottom = label.geometry
        candidates = [
            node
            for node in nodes
            if node.checkable
            and abs(((node.geometry[1] + node.geometry[3]) // 2) - ((label_top + label_bottom) // 2)) <= 220
        ]
        if not candidates:
            raise VerificationError("Collector Mode switch node is absent.", device=True)
        return sorted(
            candidates,
            key=lambda node: abs(node.center[1] - label.center[1]),
        )[0]

    def _set_collector_mode(self, enabled: bool) -> bool:
        nodes, _, _, _ = self._open_content_settings()
        switch = self._collector_switch(nodes)
        current = switch.checked
        if current != enabled:
            self._tap_node(switch, f"Collector Mode {'on' if enabled else 'off'}")
            nodes, _, _, _ = self._capture(
                f"collector-mode-{'on' if enabled else 'off'}"
            )
            switch = self._collector_switch(nodes)
            current = switch.checked
        if current != enabled:
            raise VerificationError(
                f"Collector Mode did not become {'enabled' if enabled else 'disabled'}.",
                device=True,
            )
        return current

    @staticmethod
    def _bottom_navigation_descriptions(nodes: Sequence[UINode]) -> set[str]:
        descriptions: set[str] = set()
        maximum_bottom = max((node.geometry[3] for node in nodes), default=0)
        threshold = max(0, maximum_bottom - 360)
        for node in nodes:
            if node.center[1] >= threshold and node.content_desc:
                descriptions.add(node.content_desc)
        return descriptions

    def _verify_collector_and_online(self) -> Dict[str, Any]:
        nodes, _, _, _ = self._open_content_settings()
        original = self._collector_switch(nodes).checked
        self.original_collector_mode = original
        receipt: Dict[str, Any] = {
            "schema": "workspace-v7-echo-collector-online-1",
            "created_utc": utc_now(),
            "original_collector_mode": original,
            "collector_checks": {},
            "online_checks": {},
            "status": "PENDING",
        }
        try:
            self._set_collector_mode(True)
            self._launch()
            collector_nodes, collector_ui, collector_screen, collector_screen_path = self._capture(
                "collector-mode-restart"
            )
            collector_texts = {node.text for node in collector_nodes if node.text}
            collector_desc = {node.content_desc for node in collector_nodes if node.content_desc}
            bottom_desc = self._bottom_navigation_descriptions(collector_nodes)
            if "Library" not in collector_texts and "Library" not in collector_desc:
                raise VerificationError("Collector Mode did not reopen on Library.", device=True)
            if not self._is_library_root(collector_nodes):
                raise VerificationError("Collector Mode did not reopen on the Library root.", device=True)
            forbidden_bottom = sorted(
                value for value in bottom_desc
                if value.casefold() in {"home", "together", "listen together"}
            )
            if forbidden_bottom:
                raise VerificationError(
                    "Collector Mode still exposes forbidden bottom-navigation destinations: "
                    + ", ".join(forbidden_bottom),
                    device=True,
                )
            receipt["collector_checks"] = {
                "library_visible": True,
                "library_root_visible": True,
                "forbidden_bottom_navigation_absent": True,
                "bottom_navigation_descriptions": sorted(bottom_desc),
                "ui": str(collector_ui),
                "screenshot": str(collector_screen_path),
            }

            self._set_collector_mode(False)
            self._launch()
            online_nodes, online_ui, _, online_screen_path = self._capture(
                "online-home-restart"
            )
            online_texts = {node.text for node in online_nodes if node.text}
            online_desc = {node.content_desc for node in online_nodes if node.content_desc}
            online_home = (
                "Home" in online_texts
                or "Home" in online_desc
                or any("Quick picks" in value for value in online_texts)
            )
            if not online_home:
                raise VerificationError("Disabling Collector Mode did not restore Online Home.", device=True)
            receipt["online_checks"] = {
                "home_visible": True,
                "ui": str(online_ui),
                "screenshot": str(online_screen_path),
            }

            logcat = self._run_required(
                ["logcat", "-d", "-v", "threadtime"],
                "Capture Collector/Online logcat",
                timeout=120,
            ).stdout
            pids = self._pid_list()
            fatal = target_fatal_markers(logcat, self.package_name, pids)
            if fatal:
                raise VerificationError(
                    "Collector/Online switching emitted a target crash or ANR.",
                    device=True,
                    details={"fatal_markers": fatal},
                )
            log_path = self._record_bytes(
                "echo/collector/collector-online-logcat.txt",
                logcat.encode("utf-8"),
            )
            receipt["fatal_markers"] = fatal
            receipt["logcat"] = str(log_path)
            receipt["status"] = "PASS"
            return receipt
        finally:
            try:
                self._set_collector_mode(original)
                nodes, _, _, _ = self._open_content_settings()
                restored = self._collector_switch(nodes).checked == original
                self.collector_mode_restored = restored
                if not restored:
                    raise VerificationError("Collector Mode original state was not restored.", device=True)
            except Exception:
                self.collector_mode_restored = False
                raise

    def _final_runtime_health(self) -> Dict[str, Any]:
        logcat = self._run_required(
            ["logcat", "-d", "-v", "threadtime"],
            "Capture final Echo logcat",
            timeout=120,
        ).stdout
        pids = self._pid_list()
        fatal = target_fatal_markers(logcat, self.package_name, pids)
        path = self._record_bytes("echo/runtime/final-logcat.txt", logcat.encode("utf-8"))
        receipt = {
            "schema": "workspace-v7-echo-runtime-health-1",
            "created_utc": utc_now(),
            "package_name": self.package_name,
            "pids": pids,
            "fatal_markers": fatal,
            "logcat": str(path),
            "status": "PASS" if not fatal else "FAIL",
        }
        self._record_json("echo/runtime/final-health.json", receipt)
        if fatal:
            raise VerificationError(
                "Echo emitted a package-attributed fatal exception, ANR, or native crash.",
                device=True,
                details={"fatal_markers": fatal},
            )
        return receipt


    def verify(self, criteria: Sequence[str]) -> EchoAutonomousResult:
        self.log_dir.mkdir(parents=True, exist_ok=True)
        checks: List[Dict[str, Any]] = []
        failures: List[str] = []
        records: List[EchoSongRecord] = []
        observations: List[ArtworkObservation] = []
        source_facts: Dict[str, SourceMediaFacts] = {}
        verifier_owned_state_restored = False
        failure_records: List[Dict[str, Any]] = []
        stage = "CONTRACT"
        try:
            normalized_criteria = [str(item) for item in criteria if str(item).strip()]
            unsupported_criteria = [
                item
                for item in normalized_criteria
                if item not in SUPPORTED_ECHO_AUTONOMOUS_DEVICE_CRITERIA
            ]
            if not normalized_criteria:
                raise VerificationError(
                    "Echo autonomous verifier requires exact supported owner criteria.",
                    device=True,
                )
            if unsupported_criteria:
                raise VerificationError(
                    "Echo autonomous verifier received unsupported owner criteria: "
                    + "; ".join(unsupported_criteria),
                    device=True,
                )
            if self.package_name != ECHO_PACKAGE:
                raise VerificationError(
                    f"Echo autonomous verifier refuses unexpected package {self.package_name!r}.",
                    device=True,
                )
            if not self.launcher_component.strip():
                raise VerificationError(
                    "Echo autonomous verifier requires an exact launcher component.",
                    device=True,
                )

            self.heartbeat("echo-autonomous-start")
            stage = "DATABASE"
            records = self._read_private_database()
            checks.append({
                "name": "LOCAL_DATABASE_INVENTORY",
                "status": "PASS",
                "local_song_count": len(records),
            })

            stage = "SOURCE_INVENTORY"
            source_facts = self._probe_source_expectations(records)
            checks.append({
                "name": "SOURCE_EXPECTATION_INVENTORY",
                "status": "PASS",
                "source_inventoried_count": len(source_facts),
                "source_present_artwork_count": sum(
                    1 for facts in source_facts.values()
                    if facts.artwork_status == SOURCE_PRESENT
                ),
                "source_absent_artwork_count": sum(
                    1 for facts in source_facts.values()
                    if facts.artwork_status == SOURCE_ABSENT
                ),
            })

            stage = "UI_COLLECTION"
            observations = self._collect_all_local_artwork(records)
            checks.append({
                "name": "ALL_LOCAL_ROW_IMAGE_COLLECTION",
                "status": "PASS",
                "observed_song_count": len(observations),
            })

            stage = "ARTWORK_COMPARISON"
            artwork = self._validate_artwork_expectations(
                records,
                observations,
                source_facts,
            )
            checks.append({
                "name": "SOURCE_FIRST_ALL_LOCAL_ARTWORK",
                "status": "PASS",
                "detail": artwork,
            })

            stage = "CROSS_SURFACE"
            cross_surface = self._verify_representative_surfaces(
                records,
                observations,
                source_facts,
            )
            checks.append({
                "name": "SOURCE_PRESENT_LIST_ALBUM_PLAYER_RESTART_ARTWORK",
                "status": "PASS",
                "detail": cross_surface,
            })

            stage = "AUDIO"
            eac3 = cross_surface.get("combined_eac3")
            if eac3 is None:
                eac3 = self._verify_eac3_playback(
                    records,
                    observations,
                    source_facts,
                )
            checks.append({
                "name": "SOURCE_PRESENT_EAC3_EAC3_JOC_PLAYBACK",
                "status": "PASS",
                "detail": eac3,
            })

            stage = "COLLECTOR"
            collector = self._verify_collector_and_online()
            self._record_json(
                "echo/collector/collector-online-verification.json",
                collector,
            )
            checks.append({
                "name": "COLLECTOR_AND_ONLINE_HOME",
                "status": "PASS",
                "detail": collector,
            })

            stage = "HEALTH"
            health = self._final_runtime_health()
            checks.append({
                "name": "TARGET_RUNTIME_HEALTH",
                "status": "PASS",
                "detail": health,
            })
        except Exception as exc:
            failures.append(str(exc))
            failure_records.append(classify_verification_failure(stage, exc))
        finally:
            try:
                self._stop_verifier_playback("verification-finally")
            except Exception as exc:
                self.playback_cleanup_restored = False
                failures.append(f"Playback cleanup failed: {exc}")
                failure_records.append({
                    "stage": "RESTORATION",
                    "category": "VERIFIER_OR_EVIDENCE_BLOCKER",
                    "message": f"Playback cleanup failed: {exc}",
                    "error_type": type(exc).__name__,
                    "details": {},
                    "app_defect_conclusion": False,
                })
            if self.original_collector_mode is not None and not self.collector_mode_restored:
                try:
                    self._set_collector_mode(self.original_collector_mode)
                    self.collector_mode_restored = True
                except Exception as exc:
                    failures.append(f"Collector Mode restoration failed: {exc}")
                    failure_records.append({
                        "stage": "RESTORATION",
                        "category": "VERIFIER_OR_EVIDENCE_BLOCKER",
                        "message": f"Collector Mode restoration failed: {exc}",
                        "error_type": type(exc).__name__,
                        "details": {},
                        "app_defect_conclusion": False,
                    })
            if self.source_probe_prepared and self.source_probe is not None:
                try:
                    close_receipt = self.source_probe.close()
                    self.source_probe_restored = (
                        str(close_receipt.get("status")) == "PASS"
                    )
                except Exception as exc:
                    self.source_probe_restored = False
                    failures.append(f"Source-probe restoration failed: {exc}")
                    failure_records.append({
                        "stage": "RESTORATION",
                        "category": "VERIFIER_OR_EVIDENCE_BLOCKER",
                        "message": f"Source-probe restoration failed: {exc}",
                        "error_type": type(exc).__name__,
                        "details": {},
                        "app_defect_conclusion": False,
                    })
            else:
                self.source_probe_restored = True
            verifier_owned_state_restored = (
                (self.collector_mode_restored or self.original_collector_mode is None)
                and self.source_probe_restored
                and self.playback_cleanup_restored
            )

        source_blockers = [
            item for item in failure_records
            if item.get("category") == "SOURCE_OR_APPLICABILITY_BLOCKER"
        ]
        verifier_blockers = [
            item for item in failure_records
            if item.get("category") == "VERIFIER_OR_EVIDENCE_BLOCKER"
        ]
        app_defects = [
            item for item in failure_records
            if item.get("category") == "APP_DEFECT_CANDIDATE"
        ]
        if not failures and verifier_owned_state_restored:
            outcome_classification = "PASS"
        elif app_defects:
            outcome_classification = "APP_DEFECT_CANDIDATE"
        elif source_blockers:
            outcome_classification = "SOURCE_OR_APPLICABILITY_BLOCKED"
        else:
            outcome_classification = "VERIFIER_OR_EVIDENCE_BLOCKED"

        result = EchoAutonomousResult(
            success=not failures and verifier_owned_state_restored,
            criteria=[str(item) for item in criteria],
            checks=checks,
            failures=failures,
            evidence_paths=sorted(set(
                self.evidence_paths
                + (
                    list(getattr(self.source_probe, "evidence_paths", []))
                    if self.source_probe is not None
                    else []
                )
            )),
            local_song_count=len(records),
            observed_song_count=len(observations),
            eac3_song_count=sum(
                1 for item in records
                if item.id in source_facts
                and source_facts[item.id].eac3_status == SOURCE_PRESENT
            ),
            collector_mode_restored=self.collector_mode_restored,
            source_probe_restored=self.source_probe_restored,
            source_inventoried_count=len(source_facts),
            outcome_classification=outcome_classification,
            source_or_applicability_blockers=source_blockers,
            verifier_or_evidence_blockers=verifier_blockers,
            app_defect_candidates=app_defects,
            verifier_owned_state_restored=verifier_owned_state_restored,
            playback_cleanup_restored=self.playback_cleanup_restored,
            created_utc=utc_now(),
        )
        self._record_json(
            "echo/AUTONOMOUS_ECHO_VERIFICATION.json",
            {
                "schema": "workspace-v7-autonomous-echo-verification-2",
                **asdict(result),
            },
        )
        return result
