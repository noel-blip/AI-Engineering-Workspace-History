from __future__ import annotations

import ast
import inspect
import io
import json
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from PIL import Image

from workspace.android_media_probe import (
    AndroidMediaSourceProbe,
    SOURCE_ABSENT,
    SOURCE_AMBIGUOUS,
    SOURCE_PRESENT,
    SOURCE_UNSUPPORTED,
    SourceMediaFacts,
    SourcePropertyExpectation,
    discover_android_toolchain,
    expected_app_behavior,
    _host_argv,
)
from workspace.constants import ECHO_AUTONOMOUS_BASELINE_DEVICE_CRITERION
from workspace.echo_device_verify import (
    ArtworkObservation,
    EchoAutonomousVerifier,
    LocalModelEchoNavigationPlanner,
    EchoSongRecord,
    UINode,
    _visual_is_artwork,
    bounds_center,
    classify_verification_failure,
    crop_png,
    hamming_hex,
    image_metrics,
    local_artwork_coverage_details,
    merge_observation_sequence,
    navigation_action_candidates,
    compact_navigation_model_payload,
    navigation_model_payload_bytes,
    navigation_semantic_fingerprint,
    MODEL_NAVIGATION_USER_PAYLOAD_MAX_BYTES,
    parse_bounds,
    parse_media_session_position,
    parse_ui_nodes,
    read_local_songs_from_sqlite,
    select_label_node,
    target_fatal_markers,
    validate_navigation_decision,
)
from workspace.errors import VerificationError
from workspace.io_utils import sha256_bytes


def png_bytes(image: Image.Image) -> bytes:
    stream = io.BytesIO()
    image.save(stream, format="PNG")
    return stream.getvalue()


def node(
    *,
    text: str = "",
    desc: str = "",
    bounds: str = "[0,0][100,100]",
    clickable: bool = False,
    checkable: bool = False,
    checked: bool = False,
) -> UINode:
    return UINode(
        text=text,
        content_desc=desc,
        class_name="android.view.View",
        bounds=bounds,
        clickable=clickable,
        checkable=checkable,
        checked=checked,
        scrollable=False,
    )


class ScriptedNavigationPlanner:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def plan(self, *, goal, state, history, call_dir):
        self.calls.append({
            "goal": dict(goal),
            "state": dict(state),
            "history": [dict(item) for item in history],
            "call_dir": str(call_dir),
        })
        if not self.responses:
            raise AssertionError("No scripted navigation response remains")
        response = dict(self.responses.pop(0))
        status = str(response.get("status", "CONTINUE"))
        response.setdefault("strategy_status", "COMPLETE" if status == "GOAL_REACHED" else "BLOCKED" if status == "BLOCKED" else "PROGRESSING")
        response.setdefault("target_match", "GOAL_CONFIRMED" if status == "GOAL_REACHED" else "NONE")
        response.setdefault("observed_target_name", str(goal.get("target_name", "")) if status == "GOAL_REACHED" else "")
        response.setdefault("observed_target_kind", str(goal.get("target_kind", "")) if status == "GOAL_REACHED" else "")
        response.setdefault("observed_target_state", str(goal.get("target_state", "")) if status == "GOAL_REACHED" else "")
        return response



class SemanticRepairRouter:
    def __init__(self, payloads):
        self.payloads = list(payloads)
        self.calls = []

    def call_json(self, **kwargs):
        self.calls.append(kwargs)
        payload = dict(self.payloads.pop(0))
        return SimpleNamespace(
            provider_id="ollama-implementation",
            requested_model="qwen3.5:9b-q4_K_M",
            actual_model="qwen3.5:9b-q4_K_M",
            purpose=kwargs.get("purpose", ""),
            raw_sha256="a" * 64,
            created_utc="2026-08-09T00:00:00+00:00",
            payload=payload,
        )


def observation(title: str, dhash: str, page: int = 0) -> ArtworkObservation:
    return ArtworkObservation(
        title=title,
        page_index=page,
        tap_x=10,
        tap_y=10,
        crop_bounds=(0, 0, 64, 64),
        dhash=dhash,
        entropy=5.0,
        grayscale_stddev=20.0,
        edge_density=0.1,
        crop_path="crop.png",
        screenshot_path="screen.png",
        ui_path="ui.xml",
    )


class GeometryAndUITests(unittest.TestCase):
    def test_parse_bounds_and_center(self):
        self.assertEqual(parse_bounds("[10,20][110,220]"), (10, 20, 110, 220))
        self.assertEqual(bounds_center("[10,20][110,220]"), (60, 120))

    def test_parse_bounds_rejects_invalid_geometry(self):
        with self.assertRaises(VerificationError):
            parse_bounds("[10,20][10,220]")
        with self.assertRaises(VerificationError):
            parse_bounds("not-bounds")

    def test_parse_ui_nodes_requires_hierarchy_and_nodes(self):
        xml = (
            '<hierarchy><node text="Library" content-desc="" class="android.view.View" '
            'bounds="[0,0][100,100]" clickable="true" checkable="false" checked="false" '
            'scrollable="false" /></hierarchy>'
        )
        parsed = parse_ui_nodes(xml)
        self.assertEqual(len(parsed), 1)
        self.assertEqual(parsed[0].text, "Library")
        with self.assertRaises(VerificationError):
            parse_ui_nodes("<root />")

    def test_select_label_prefers_clickable_match(self):
        selected = select_label_node([
            node(text="Local", bounds="[0,100][100,200]"),
            node(text="Local", bounds="[100,100][200,200]", clickable=True),
        ], "Local")
        self.assertIsNotNone(selected)
        self.assertTrue(selected.clickable)

    def test_select_label_can_prefer_lower_runtime_target(self):
        selected = select_label_node([
            node(text="Local", bounds="[0,100][100,200]", clickable=True),
            node(text="Local", bounds="[0,900][100,1000]", clickable=True),
        ], "Local", prefer_lower=True)
        self.assertEqual(selected.bounds, "[0,900][100,1000]")

    def test_library_root_requires_all_five_categories(self):
        complete = [node(text=value) for value in ("Playlists", "Songs", "Albums", "Artists", "Local")]
        self.assertTrue(EchoAutonomousVerifier._is_library_root(complete))
        self.assertFalse(EchoAutonomousVerifier._is_library_root(complete[:-1]))

    def test_collector_switch_uses_nearest_checkable_node(self):
        nodes = [
            node(text="Collector Mode", bounds="[200,1000][600,1080]"),
            node(checkable=True, checked=True, bounds="[950,1040][1100,1180]", clickable=True),
            node(checkable=True, checked=False, bounds="[950,1700][1100,1840]", clickable=True),
        ]
        selected = EchoAutonomousVerifier._collector_switch(nodes)
        self.assertTrue(selected.checked)

    def test_bottom_navigation_filter_ignores_toolbar_description(self):
        nodes = [
            node(desc="Together", bounds="[0,100][100,200]"),
            node(desc="Library", bounds="[400,2500][600,2650]"),
            node(desc="Search", bounds="[700,2500][900,2650]"),
        ]
        self.assertEqual(
            EchoAutonomousVerifier._bottom_navigation_descriptions(nodes),
            {"Library", "Search"},
        )


    def test_unexpected_verifier_exception_never_becomes_app_defect(self):
        result = classify_verification_failure(
            "CROSS_SURFACE",
            AttributeError("missing verifier method"),
        )
        self.assertEqual(result["category"], "VERIFIER_OR_EVIDENCE_BLOCKER")
        self.assertFalse(result["app_defect_conclusion"])

    def test_every_called_private_verifier_method_exists(self):
        tree = ast.parse(inspect.getsource(EchoAutonomousVerifier))
        class_node = next(
            item for item in tree.body if isinstance(item, ast.ClassDef)
        )
        methods = {
            item.name
            for item in class_node.body
            if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef))
        }
        allowed_callable_fields = {"_required_runner", "_required_bytes_runner"}
        called = {
            item.func.attr
            for item in ast.walk(class_node)
            if isinstance(item, ast.Call)
            and isinstance(item.func, ast.Attribute)
            and isinstance(item.func.value, ast.Name)
            and item.func.value.id == "self"
            and item.func.attr.startswith("_")
        }
        self.assertEqual(sorted(called - methods - allowed_callable_fields), [])

        # Package-build regression: every direct test reference such as
        # EchoAutonomousVerifier._method must also name a real class method.
        # This catches stale test references before the 403-test owner run.
        test_tree = ast.parse(Path(__file__).read_text(encoding="utf-8"))
        test_references = {
            item.attr
            for item in ast.walk(test_tree)
            if isinstance(item, ast.Attribute)
            and isinstance(item.value, ast.Name)
            and item.value.id == "EchoAutonomousVerifier"
            and item.attr.startswith("_")
        }
        self.assertEqual(sorted(test_references - methods), [])

    def test_exact_artwork_bounds_use_semantics_square_not_guessed_margin(self):
        title = node(
            text="One Of The Girls",
            bounds="[312,989][663,1045]",
        )
        scrollable = UINode(
            text="",
            content_desc="",
            class_name="android.view.View",
            bounds="[0,576][1220,2496]",
            clickable=False,
            checkable=False,
            checked=False,
            scrollable=True,
        )
        nodes = [
            scrollable,
            node(bounds="[132,969][276,1113]"),
            node(bounds="[104,959][288,1143]"),
            title,
        ]
        selected = EchoAutonomousVerifier._artwork_bounds_for_title_node(
            nodes,
            title,
            screen_width=1220,
            screen_height=2712,
            content_region=(0, 576, 1220, 2496),
        )
        self.assertEqual(selected, (132, 969, 276, 1113))



    def test_navigation_candidates_expose_blank_overflow_with_row_context(self):
        candidates, action_nodes = navigation_action_candidates([
            node(text="Too Late", bounds="[200,900][600,980]"),
            node(
                bounds="[1000,880][1150,1020]",
                clickable=True,
            ),
        ])
        self.assertEqual(len(candidates), 1)
        self.assertEqual(len(action_nodes), 1)
        overflow = candidates[0]
        self.assertEqual(overflow["text"], "")
        self.assertTrue(overflow["clickable"])
        self.assertIn("Too Late", overflow["row_context"])

    def test_navigation_model_projection_is_bounded_and_preserves_goal_relevant_actions(self):
        raw_candidates = []
        for index in range(96):
            raw_candidates.append({
                "node_id": index,
                "text": "" if index == 95 else f"Button {index}",
                "content_desc": "",
                "class_name": "android.view.View",
                "bounds": f"[0,{index}][100,{index + 1}]",
                "clickable": True,
                "checkable": False,
                "checked": False,
                "scrollable": False,
                "row_context": [
                    f"Row {index}",
                    f"1:{index % 60:02d}",
                    "Too Late" if index == 95 else f"Other {index}",
                ],
            })
        state = {
            "step": 10,
            "state_fingerprint": "a" * 64,
            "screen_facts": {
                "is_library_root": False,
                "local_entry_visible": False,
                "local_page_visible": True,
                "view_artist_visible": False,
                "target_name_occurrence_count": 0,
                "target_name_occurrences": [],
                "online_album_empty_state_visible": False,
                "visible_labels": [
                    *[f"Label {index} 1:{index % 60:02d}" for index in range(120)],
                    "Too Late",
                    "After Hours",
                    "View artist",
                    "Local",
                ],
            },
            "action_candidates": raw_candidates,
            "ui_evidence": "do-not-send-ui-path",
            "screenshot_evidence": "do-not-send-screenshot-path",
            "screenshot_sha256": "f" * 64,
        }
        history = [
            {
                "step": index,
                "state_fingerprint": "b" * 64,
                "screen_domain": "LOCAL_MEDIA",
                "status": "CONTINUE",
                "action": "TAP_NODE",
                "node_id": index,
                "reason": "long reason " * 100,
                "state_evidence": "do-not-send-state-path",
                "decision_evidence": "do-not-send-decision-path",
                "selected_candidate": raw_candidates[index],
            }
            for index in range(10)
        ]
        payload = compact_navigation_model_payload(
            goal={
                "goal_id": "open-local-album-detail",
                "description": "Open the exact local album detail.",
                "source_domain": "LOCAL_MEDIA",
                "target_name": "After Hours",
                "target_kind": "album",
                "target_state": "detail",
                "anchor_names": ["Too Late", "After Hours", "View artist", "Local"],
                "known_architecture": [
                    "Downloaded/local media is reached through Library > Local.",
                ],
                "forbidden_library_root_labels": ["Songs", "Albums", "Artists"],
                "allowed_actions": [
                    "TAP_NODE", "PRESS_BACK", "SCROLL_DOWN",
                    "SCROLL_UP", "WAIT", "NONE",
                ],
            },
            state=state,
            history=history,
        )
        self.assertLessEqual(
            navigation_model_payload_bytes(payload),
            MODEL_NAVIGATION_USER_PAYLOAD_MAX_BYTES,
        )
        sent_ids = {
            item["node_id"]
            for item in payload["current_state"]["action_candidates"]
        }
        self.assertIn(95, sent_ids)
        serialized = json.dumps(payload, sort_keys=True)
        self.assertNotIn("do-not-send-ui-path", serialized)
        self.assertNotIn("do-not-send-screenshot-path", serialized)
        self.assertNotIn("do-not-send-state-path", serialized)
        self.assertNotIn("do-not-send-decision-path", serialized)

    def test_navigation_semantic_fingerprint_ignores_playback_clock_pixels(self):
        base = {
            "is_library_root": False,
            "local_entry_visible": False,
            "local_page_visible": True,
            "view_artist_visible": False,
            "target_name_occurrence_count": 0,
                "target_name_occurrences": [],
            "online_album_empty_state_visible": False,
        }
        first = {
            **base,
            "visible_labels": ["Alone Again", "The Weeknd", "1:20"],
        }
        second = {
            **base,
            "visible_labels": ["Alone Again", "The Weeknd", "1:21"],
        }
        first_candidates = [{
            "node_id": 0,
            "text": "Play",
            "content_desc": "",
            "row_context": ["Alone Again", "1:20"],
            "checkable": False,
            "checked": False,
            "scrollable": False,
        }]
        second_candidates = [{
            **first_candidates[0],
            "row_context": ["Alone Again", "1:21"],
        }]
        self.assertEqual(
            navigation_semantic_fingerprint(first, first_candidates),
            navigation_semantic_fingerprint(second, second_candidates),
        )

    def test_navigation_semantic_fingerprint_changes_when_route_semantics_change(self):
        first = {
            "is_library_root": False,
            "local_entry_visible": False,
            "local_page_visible": True,
            "view_artist_visible": False,
            "target_name_occurrence_count": 0,
                "target_name_occurrences": [],
            "online_album_empty_state_visible": False,
            "visible_labels": ["Too Late", "The Weeknd"],
        }
        second = {
            **first,
            "view_artist_visible": True,
            "visible_labels": ["View artist", "The Weeknd"],
        }
        candidates = [{
            "node_id": 0,
            "text": "",
            "content_desc": "",
            "row_context": ["Too Late"],
            "checkable": False,
            "checked": False,
            "scrollable": False,
        }]
        self.assertNotEqual(
            navigation_semantic_fingerprint(first, candidates),
            navigation_semantic_fingerprint(second, candidates),
        )

    def test_generic_goal_semantics_reject_same_name_wrong_kind_or_state(self):
        base={"status":"GOAL_REACHED","screen_domain":"ANY_FUTURE_SCREEN","action":"NONE","node_id":-1,"reason":"I see the requested name.","confidence":"HIGH","strategy_status":"COMPLETE","target_match":"GOAL_CONFIRMED"}
        goal={"target_name":"After Hours","target_kind":"album","target_state":"detail"}
        for kind,state in (("song","detail"),("album","listing"),("artist","detail"),("plain text","visible")):
            with self.subTest(kind=kind,state=state):
                with self.assertRaisesRegex(VerificationError,"do not match the requested generic target"):
                    validate_navigation_decision({**base,"observed_target_name":"After Hours","observed_target_kind":kind,"observed_target_state":state},candidate_count=0,goal=goal)
        accepted=validate_navigation_decision({**base,"observed_target_name":"After Hours","observed_target_kind":"album","observed_target_state":"detail"},candidate_count=0,goal=goal)
        self.assertEqual(accepted["observed_target_kind"],"album")

    def test_generic_goal_semantics_accept_future_non_music_kind_and_free_screen_domain(self):
        goal={"target_name":"Developer options","target_kind":"system setting","target_state":"enabled"}
        accepted=validate_navigation_decision({"status":"GOAL_REACHED","screen_domain":"ANDROID_SETTINGS_DEVELOPER_OPTIONS","action":"NONE","node_id":-1,"reason":"The setting is enabled.","confidence":"HIGH","strategy_status":"COMPLETE","target_match":"GOAL_CONFIRMED","observed_target_name":"Developer options","observed_target_kind":"system setting","observed_target_state":"enabled"},candidate_count=0,goal=goal)
        self.assertEqual(accepted["screen_domain"],"ANDROID_SETTINGS_DEVELOPER_OPTIONS")

    def test_target_name_occurrence_is_structural_observation_not_entity_classification(self):
        facts=EchoAutonomousVerifier._navigation_screen_facts([node(text="After Hours",bounds="[100,800][500,880]"),node(text="3:20",bounds="[600,800][750,880]")],target_name="After Hours")
        self.assertEqual(facts["target_name_occurrence_count"],1)
        occurrence=facts["target_name_occurrences"][0]
        self.assertEqual(occurrence["text"],"After Hours")
        self.assertIn("3:20",occurrence["row_context"])
        serialized=json.dumps(facts,sort_keys=True).casefold()
        self.assertNotIn('"entity_type"',serialized)
        self.assertNotIn('"target_kind"',serialized)

    def test_navigation_candidates_separate_direct_row_and_nearby_without_assigning_meaning(self):
        candidates,_=navigation_action_candidates([node(text="Alone Again",bounds="[200,900][600,980]"),node(bounds="[1000,880][1150,1020]",clickable=True),node(text="After Hours",bounds="[150,1100][550,1180]")])
        self.assertEqual(len(candidates),1); candidate=candidates[0]
        self.assertIn("Alone Again",candidate["row_context"])
        self.assertNotIn("After Hours",candidate["row_context"])
        self.assertIn("After Hours",candidate["nearby_context"])
        self.assertEqual(candidate["text"],"")

    def test_navigation_has_no_deterministic_repeat_or_semantic_visit_stop_and_limit_is_optional(self):
        source=inspect.getsource(EchoAutonomousVerifier._model_guided_navigation)
        signature=inspect.signature(EchoAutonomousVerifier._model_guided_navigation)
        self.assertIsNone(signature.parameters["max_steps"].default)
        self.assertNotIn("repeated_actions",source)
        self.assertNotIn("MAX_MODEL_NAVIGATION_SEMANTIC_STATE_VISITS",source)
        self.assertNotIn("revisited the same semantic UI state too many times",source)
        self.assertIn("recurrence is deliberately only evidence",source.casefold())

    def test_navigation_decision_rejects_invented_node_id(self):
        with self.assertRaisesRegex(VerificationError, "unavailable node_id"):
            validate_navigation_decision(
                {
                    "status": "CONTINUE",
                    "screen_domain": "LOCAL_MEDIA",
                    "action": "TAP_NODE",
                    "node_id": 99,
                    "reason": "Tap a visible row control.",
                    "confidence": "HIGH",
                    "strategy_status": "PROGRESSING",
                    "target_match": "NONE",
                    "observed_target_name": "",
                    "observed_target_kind": "",
                    "observed_target_state": "",
                },
                candidate_count=2,
                goal={"target_name": "After Hours", "target_kind": "album", "target_state": "detail"},
            )

    def test_navigation_blocker_never_becomes_app_defect(self):
        error = VerificationError(
            "No grounded route remains.",
            device=True,
            details={
                "failure_category": "VERIFIER_OR_EVIDENCE_BLOCKER",
                "app_defect_conclusion": False,
            },
        )
        result = classify_verification_failure("NAVIGATION", error)
        self.assertEqual(
            result["category"],
            "VERIFIER_OR_EVIDENCE_BLOCKER",
        )
        self.assertFalse(result["app_defect_conclusion"])

    def test_mini_player_uses_inner_artwork_semantics_node(self):
        screenshot = png_bytes(Image.new("RGB", (1220, 2712), (0, 0, 0)))
        title = node(text="Too Late", bounds="[352,2520][537,2592]")
        selected = EchoAutonomousVerifier._mini_player_artwork_bounds(
            [
                node(bounds="[160,2520][304,2664]"),
                node(bounds="[172,2532][292,2652]"),
                title,
            ],
            title,
            screenshot,
        )
        self.assertEqual(selected, (172, 2532, 292, 2652))

    def test_required_artwork_bounds_uses_exact_square_node(self):
        title = node(text="Track", bounds="[312,989][663,1045]")
        scrollable = UINode(
            text="",
            content_desc="",
            class_name="android.view.View",
            bounds="[0,576][1220,2496]",
            clickable=False,
            checkable=False,
            checked=False,
            scrollable=True,
        )
        screenshot = png_bytes(Image.new("RGB", (1220, 2712), (0, 0, 0)))
        selected = EchoAutonomousVerifier._required_artwork_bounds(
            [scrollable, node(bounds="[132,969][276,1113]"), title],
            title,
            screenshot,
            surface="local-row",
            prefer_scrollable_region=True,
        )
        self.assertEqual(selected, (132, 969, 276, 1113))


class DeterministicImageTests(unittest.TestCase):

    def test_v4_clipped_overlap_and_final_duplicate_reconcile_exactly(self):
        expected_records = [
            EchoSongRecord("1", "Dhurandhar", "", "a", "A", 1, "", ""),
            EchoSongRecord(
                "2", "They Don't Care About Us", "", "b", "B", 1, "", ""
            ),
            EchoSongRecord(
                "3", "19 Downtown City B", "", "c", "C", 1, "", ""
            ),
            EchoSongRecord(
                "4", "19 Downtown City B", "", "d", "D", 1, "", ""
            ),
        ]
        first = [
            observation("Dhurandhar", "1" * 16),
            observation("They Don't Care About Us", "2" * 16),
        ]
        second = [
            observation("Dhurandhar", "9" * 16),
            observation("They Don't Care About Us", "2" * 16),
            observation("19 Downtown City B", "0" * 16),
            observation("19 Downtown City B", "0" * 16),
        ]
        merged = merge_observation_sequence(first, second)
        details = local_artwork_coverage_details(
            expected_records,
            merged,
            4,
        )
        self.assertTrue(details["complete"], details)
        self.assertEqual(details["observed_count"], 4)
        self.assertEqual(details["missing_titles"], [])
        self.assertEqual(details["unexpected_titles"], [])


    def test_inner_circular_mini_art_remains_close_to_square_source(self):
        source = Image.new("RGB", (240, 240))
        pixels = source.load()
        for y in range(240):
            for x in range(240):
                pixels[x, y] = (
                    (x * 5 + y * 3) % 256,
                    (x * 2 + 40) % 256,
                    (y * 7 + 20) % 256,
                )
        source_bytes = png_bytes(source)
        mini = source.resize((120, 120))
        mask = Image.new("L", (120, 120), 0)
        from PIL import ImageDraw
        ImageDraw.Draw(mask).ellipse((0, 0, 119, 119), fill=255)
        rendered = Image.composite(
            mini,
            Image.new("RGB", (120, 120), (0, 0, 0)),
            mask,
        )
        distance = hamming_hex(
            image_metrics(source_bytes)["dhash"],
            image_metrics(png_bytes(rendered))["dhash"],
        )
        self.assertLessEqual(distance, 12)

    def test_blank_image_is_rejected_as_artwork(self):
        data = png_bytes(Image.new("RGB", (128, 128), (40, 40, 40)))
        metrics = image_metrics(data)
        self.assertFalse(_visual_is_artwork(metrics))
        self.assertEqual(metrics["dhash"], "0000000000000000")

    def test_deterministic_pattern_is_accepted_as_artwork(self):
        image = Image.new("RGB", (128, 128))
        pixels = image.load()
        for y in range(128):
            for x in range(128):
                pixels[x, y] = ((x * 7 + y * 3) % 256, (x * 13) % 256, (y * 17) % 256)
        metrics = image_metrics(png_bytes(image))
        self.assertTrue(_visual_is_artwork(metrics), metrics)

    def test_crop_png_clamps_to_screenshot(self):
        image = Image.new("RGB", (100, 100), (255, 0, 0))
        cropped = crop_png(png_bytes(image), (-20, -20, 80, 80))
        decoded = Image.open(io.BytesIO(cropped))
        self.assertEqual(decoded.size, (80, 80))

    def test_hamming_hex_counts_bit_differences(self):
        self.assertEqual(hamming_hex("0000000000000000", "000000000000000f"), 4)
        self.assertEqual(hamming_hex("ffffffffffffffff", "ffffffffffffffff"), 0)

    def test_merge_sequence_preserves_duplicate_rows(self):
        first = [
            observation("Duplicate", "1" * 16),
            observation("Duplicate", "2" * 16),
        ]
        second = [
            observation("Duplicate", "9" * 16),
            observation("Duplicate", "2" * 16),
            observation("Next", "3" * 16),
        ]
        merged = merge_observation_sequence(first, second)
        self.assertEqual(
            [item.title for item in merged],
            ["Duplicate", "Duplicate", "Next"],
        )


def source_facts(
    uri: str,
    *,
    artwork_status: str,
    artwork_dhash: str | None = None,
    artwork_sha256: str | None = None,
    audio_status: str = SOURCE_PRESENT,
    tracks: list[dict] | None = None,
) -> SourceMediaFacts:
    artwork = {
        "status": artwork_status,
        "sha256": artwork_sha256,
        "dhash": artwork_dhash,
    }
    return SourceMediaFacts(
        uri=uri,
        probe_status=SOURCE_PRESENT,
        artwork=artwork,
        metadata={},
        audio={"status": audio_status, "tracks": tracks or [{"mime": "audio/mpeg"}]},
        lyrics={
            "status": SOURCE_AMBIGUOUS,
            "reason": "No deterministic lyrics extractor configured.",
        },
        raw_result_path="result.json",
        artwork_path=None,
    )


class AndroidToolchainDiscoveryTests(unittest.TestCase):
    def test_decimal_and_extension_platform_names_use_base_api(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            sdk = root / "Android" / "Sdk"
            platform_tools = sdk / "platform-tools"
            platforms = sdk / "platforms"
            build_tools = sdk / "build-tools" / "36.0.0"
            jdk_bin = root / "jdk" / "bin"
            for directory in (
                platform_tools,
                platforms,
                build_tools,
                jdk_bin,
            ):
                directory.mkdir(parents=True, exist_ok=True)

            executable_suffix = ".exe" if os.name == "nt" else ""
            batch_suffix = ".bat" if os.name == "nt" else ""

            adb = platform_tools / f"adb{executable_suffix}"
            adb.write_bytes(b"adb")

            for platform_name in (
                "android-Baklava",
                "android-35-ext14",
                "android-36",
                "android-36.1",
            ):
                platform = platforms / platform_name
                platform.mkdir()
                (platform / "android.jar").write_bytes(
                    platform_name.encode("ascii")
                )

            for name in (
                f"aapt2{executable_suffix}",
                f"zipalign{executable_suffix}",
                f"apksigner{batch_suffix}",
                f"d8{batch_suffix}",
            ):
                (build_tools / name).write_bytes(name.encode("ascii"))

            for name in (
                f"javac{executable_suffix}",
                f"keytool{executable_suffix}",
            ):
                (jdk_bin / name).write_bytes(name.encode("ascii"))

            with patch.dict(
                os.environ,
                {"JAVA_HOME": str(jdk_bin.parent)},
                clear=False,
            ):
                toolchain = discover_android_toolchain(adb)

        self.assertEqual(toolchain.platform_api, 36)
        self.assertEqual(
            Path(toolchain.android_jar).parent.name,
            "android-36.1",
        )


    def test_navigation_planner_repairs_schema_valid_cross_field_mismatch_once(self):
        invalid = {
            "status": "BLOCKED",
            "screen_domain": "LOCAL_MEDIA",
            "action": "TAP_NODE",
            "node_id": 0,
            "reason": "The menu control is visible but I am uncertain.",
            "confidence": "LOW",
            "strategy_status": "BLOCKED",
            "target_match": "UNCERTAIN",
            "observed_target_name": "",
            "observed_target_kind": "",
            "observed_target_state": "",
        }
        valid = {
            "status": "CONTINUE",
            "screen_domain": "LOCAL_MEDIA",
            "action": "TAP_NODE",
            "node_id": 0,
            "reason": "The only actionable control is adjacent to Too Late.",
            "confidence": "HIGH",
            "strategy_status": "PROGRESSING",
            "target_match": "NONE",
            "observed_target_name": "",
            "observed_target_kind": "",
            "observed_target_state": "",
        }
        router = SemanticRepairRouter([invalid, valid])
        planner = LocalModelEchoNavigationPlanner(router)
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            screenshot = png_bytes(Image.new("RGB", (64, 64), (10, 20, 30)))
            screenshot_path = root / "navigation.png"
            screenshot_path.write_bytes(screenshot)
            decision = planner.plan(
                goal={"target_name": "After Hours", "target_kind": "album", "target_state": "detail"},
                state={
                    "action_candidates": [{"node_id": 0}],
                    "screenshot_evidence": str(screenshot_path),
                    "screenshot_sha256": sha256_bytes(screenshot),
                },
                history=[],
                call_dir=root,
            )
            self.assertEqual(decision["status"], "CONTINUE")
            self.assertEqual(decision["action"], "TAP_NODE")
            self.assertEqual(decision["node_id"], 0)
            self.assertEqual(len(router.calls), 2)
            self.assertTrue(all(call["purpose"] == "visual" for call in router.calls))
            self.assertTrue(all(call["images"] == [screenshot] for call in router.calls))
            repair_payload = router.calls[1]["user_payload"]["semantic_repair"]
            self.assertIn("terminal status must use action NONE", repair_payload["validator_error"])

    def test_normal_orchestrator_wires_local_model_brain_into_echo_device_verifier(self):
        from workspace.orchestrator import WorkspaceOrchestrator

        source = inspect.getsource(WorkspaceOrchestrator)
        tree = ast.parse(source)
        methods = [
            item
            for item in ast.walk(tree)
            if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef))
            and item.name == "_build_and_verify"
        ]
        self.assertEqual(len(methods), 1)
        keywords = [
            keyword.arg
            for item in ast.walk(methods[0])
            if isinstance(item, ast.Call)
            for keyword in item.keywords
        ]
        self.assertIn("echo_navigation_planner", keywords)
        self.assertIn("LocalModelEchoNavigationPlanner", source)


class SourceExpectationTests(unittest.TestCase):
    def _verifier(self, root: Path) -> EchoAutonomousVerifier:
        class NoADB:
            def run(self, args, *, timeout=60):
                raise AssertionError(f"ADB must not run: {args}")
            def run_bytes(self, args, *, timeout=60):
                raise AssertionError(f"ADB must not run: {args}")

        return EchoAutonomousVerifier(
            NoADB(),
            serial="serial",
            package_name="iad1tya.echo.music.debug",
            launcher_component=(
                "iad1tya.echo.music.debug/"
                "iad1tya.echo.music.MainActivityAlias"
            ),
            log_dir=root,
            heartbeat=lambda _: None,
            sleep_fn=lambda _: None,
        )

    @staticmethod
    def _record(identifier: str, title: str = "Track") -> EchoSongRecord:
        return EchoSongRecord(
            identifier,
            title,
            identifier,
            "album",
            "Album",
            180,
            "audio/mpeg",
            "mp3",
        )


    def test_verifier_owned_playback_cleanup_pauses_force_stops_and_verifies(self):
        calls = []
        class Result:
            success = True
            returncode = 0
            stderr = ""
            stdout = ""
        def run_required(args, label, timeout):
            calls.append(tuple(args))
            return Result()
        with tempfile.TemporaryDirectory() as temp:
            verifier = EchoAutonomousVerifier(
                self._verifier(Path(temp)).adb,
                serial="serial",
                package_name="iad1tya.echo.music.debug",
                launcher_component=(
                    "iad1tya.echo.music.debug/"
                    "iad1tya.echo.music.MainActivityAlias"
                ),
                log_dir=Path(temp),
                heartbeat=lambda _: None,
                sleep_fn=lambda _: None,
                run_required=run_required,
            )
            verifier.playback_started_by_verifier = True
            verifier.playback_titles = ["Too Late"]
            receipt = verifier._stop_verifier_playback("test")
        self.assertEqual(receipt["status"], "PASS")
        self.assertIn(
            ("shell", "input", "keyevent", "KEYCODE_MEDIA_PAUSE"),
            calls,
        )
        self.assertIn(
            ("shell", "am", "force-stop", "iad1tya.echo.music.debug"),
            calls,
        )
        self.assertTrue(verifier.playback_cleanup_restored)

    def test_playback_cleanup_blocks_if_target_session_is_still_playing(self):
        class Result:
            success = True
            returncode = 0
            stderr = ""
            stdout = (
                "session package=iad1tya.echo.music.debug\n"
                "state=STATE_PLAYING position=9000\n"
            )
        def run_required(args, label, timeout):
            return Result()
        with tempfile.TemporaryDirectory() as temp:
            verifier = EchoAutonomousVerifier(
                self._verifier(Path(temp)).adb,
                serial="serial",
                package_name="iad1tya.echo.music.debug",
                launcher_component=(
                    "iad1tya.echo.music.debug/"
                    "iad1tya.echo.music.MainActivityAlias"
                ),
                log_dir=Path(temp),
                heartbeat=lambda _: None,
                sleep_fn=lambda _: None,
                run_required=run_required,
            )
            verifier.playback_started_by_verifier = True
            with self.assertRaisesRegex(
                VerificationError,
                "did not stop deterministically",
            ):
                verifier._stop_verifier_playback("test-failure")
        self.assertFalse(verifier.playback_cleanup_restored)

    def test_model_guided_navigation_uses_brain_then_validated_executor(self):
        screen = png_bytes(Image.new("RGB", (1220, 2712), (20, 30, 40)))
        states = [
            [
                node(text="Too Late", bounds="[200,900][600,980]"),
                node(bounds="[1000,880][1150,1020]", clickable=True),
            ],
            [
                node(text="View artist", bounds="[100,1200][900,1320]", clickable=True),
                node(text="The Weeknd", bounds="[100,1330][700,1400]"),
            ],
            [
                node(text="Albums", bounds="[50,500][300,580]"),
                node(text="After Hours", bounds="[800,1100][1160,1190]", clickable=True),
            ],
            [
                node(text="After Hours", bounds="[200,300][900,430]"),
                node(text="The Weeknd", bounds="[200,450][700,520]"),
            ],
        ]
        planner = ScriptedNavigationPlanner([
            {
                "status": "CONTINUE",
                "screen_domain": "LOCAL_MEDIA",
                "action": "TAP_NODE",
                "node_id": 0,
                "reason": "Open the overflow control adjacent to Too Late.",
                "confidence": "HIGH",
            },
            {
                "status": "CONTINUE",
                "screen_domain": "LOCAL_MEDIA",
                "action": "TAP_NODE",
                "node_id": 0,
                "reason": "Follow the visible View artist relationship.",
                "confidence": "HIGH",
            },
            {
                "status": "CONTINUE",
                "screen_domain": "LOCAL_MEDIA",
                "action": "TAP_NODE",
                "node_id": 0,
                "reason": "Open the exact After Hours album card.",
                "confidence": "HIGH",
            },
            {
                "status": "GOAL_REACHED",
                "screen_domain": "LOCAL_MEDIA",
                "action": "NONE",
                "node_id": -1,
                "reason": "The exact After Hours album detail screen is open.",
                "confidence": "HIGH",
            },
        ])
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            verifier = EchoAutonomousVerifier(
                self._verifier(root).adb,
                serial="serial",
                package_name="iad1tya.echo.music.debug",
                launcher_component=(
                    "iad1tya.echo.music.debug/"
                    "iad1tya.echo.music.MainActivityAlias"
                ),
                log_dir=root,
                heartbeat=lambda _: None,
                sleep_fn=lambda _: None,
                navigation_planner=planner,
            )
            captures = []
            for index, current_nodes in enumerate(states, start=1):
                ui = root / f"ui-{index}.xml"
                screenshot = root / f"screen-{index}.png"
                ui.write_text("<hierarchy />", encoding="utf-8")
                screenshot.write_bytes(screen)
                captures.append((current_nodes, ui, screen, screenshot))
            verifier._capture = Mock(side_effect=captures)
            taps = []
            verifier._tap_node = lambda selected, label: taps.append((selected, label))
            _, _, _, _, receipt = verifier._model_guided_navigation(
                goal={
                    "goal_id": "open-local-album-detail",
                    "source_domain": "LOCAL_MEDIA",
                    "target_name": "After Hours",
                    "target_kind": "album",
                    "target_state": "detail",
                    "forbidden_library_root_labels": ["Songs", "Albums", "Artists"],
                }
            )
        self.assertEqual(len(planner.calls), 4)
        self.assertEqual(len(taps), 3)
        self.assertEqual(receipt["status"], "PASS")
        self.assertTrue(receipt["brain_used"])
        self.assertEqual(receipt["executor_policy"], "closed-actions-explicit-permissions-and-resource-limits-only")

    def test_model_guided_navigation_allows_repeated_action_when_model_intentionally_retries(self):
        states=[
            [node(text="Alone Again",bounds="[200,2200][600,2280]"),node(text="Play",bounds="[900,2200][1100,2350]",clickable=True)],
            [node(text="Alone Again",bounds="[200,2200][600,2280]"),node(text="Play",bounds="[900,2200][1100,2350]",clickable=True)],
            [node(text="Alone Again",bounds="[200,2200][600,2280]"),node(text="Play",bounds="[900,2200][1100,2350]",clickable=True)],
            [node(text="After Hours",bounds="[200,300][900,430]"),node(text="The Weeknd",bounds="[200,450][700,520]")],
        ]
        planner=ScriptedNavigationPlanner([
            {"status":"CONTINUE","screen_domain":"LOCAL_MEDIA","action":"TAP_NODE","node_id":0,"reason":"First attempt.","confidence":"MEDIUM","strategy_status":"PROGRESSING"},
            {"status":"CONTINUE","screen_domain":"LOCAL_MEDIA","action":"TAP_NODE","node_id":0,"reason":"Retry because the first physical tap may not have registered.","confidence":"MEDIUM","strategy_status":"INTENTIONAL_RETRY"},
            {"status":"CONTINUE","screen_domain":"LOCAL_MEDIA","action":"TAP_NODE","node_id":0,"reason":"The process intentionally requires another identical interaction.","confidence":"LOW","strategy_status":"INTENTIONAL_RETRY"},
            {"status":"GOAL_REACHED","screen_domain":"ALBUM_DETAIL","action":"NONE","node_id":-1,"reason":"The requested album detail is now open.","confidence":"HIGH"},
        ])
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp); verifier=EchoAutonomousVerifier(self._verifier(root).adb,serial="serial",package_name="iad1tya.echo.music.debug",launcher_component="iad1tya.echo.music.debug/iad1tya.echo.music.MainActivityAlias",log_dir=root,heartbeat=lambda _:None,sleep_fn=lambda _:None,navigation_planner=planner)
            captures=[]
            for index,current_nodes in enumerate(states,start=1):
                screen=png_bytes(Image.new("RGB",(1220,2712),(index*10,30,40))); ui=root/f"ui-{index}.xml"; screenshot=root/f"screen-{index}.png"; ui.write_text("<hierarchy />",encoding="utf-8"); screenshot.write_bytes(screen); captures.append((current_nodes,ui,screen,screenshot))
            verifier._capture=Mock(side_effect=captures); verifier._tap_node=lambda selected,label:None
            _,_,_,_,receipt=verifier._model_guided_navigation(goal={"goal_id":"open-local-album-detail","source_domain":"LOCAL_MEDIA","target_name":"After Hours","target_kind":"album","target_state":"detail","require_target_name_visible":True,"forbidden_library_root_labels":["Songs","Albums","Artists"]})
        self.assertEqual(len(planner.calls),4)
        self.assertEqual(receipt["status"],"PASS")
        self.assertEqual(receipt["history"][2]["exact_state_action_repeat_count"],3)

    def test_model_guided_navigation_blocks_online_library_route_for_local_goal(self):
        root_nodes = [
            node(text=value, bounds=f"[{index * 150},200][{index * 150 + 140},300]", clickable=True)
            for index, value in enumerate(("Playlists", "Songs", "Albums", "Artists", "Local"))
        ]
        planner = ScriptedNavigationPlanner([{
            "status": "CONTINUE",
            "screen_domain": "MIXED",
            "action": "TAP_NODE",
            "node_id": 2,
            "reason": "Try Albums.",
            "confidence": "LOW",
        }])
        screen = png_bytes(Image.new("RGB", (1220, 2712), (0, 0, 0)))
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            ui = root / "ui.xml"
            screenshot = root / "screen.png"
            ui.write_text("<hierarchy />", encoding="utf-8")
            screenshot.write_bytes(screen)
            verifier = EchoAutonomousVerifier(
                self._verifier(root).adb,
                serial="serial",
                package_name="iad1tya.echo.music.debug",
                launcher_component=(
                    "iad1tya.echo.music.debug/"
                    "iad1tya.echo.music.MainActivityAlias"
                ),
                log_dir=root,
                heartbeat=lambda _: None,
                sleep_fn=lambda _: None,
                navigation_planner=planner,
            )
            verifier._capture = Mock(
                return_value=(root_nodes, ui, screen, screenshot)
            )
            with self.assertRaisesRegex(
                VerificationError,
                "known online-library route",
            ) as raised:
                verifier._model_guided_navigation(
                    goal={
                        "goal_id": "open-local-album-detail",
                        "source_domain": "LOCAL_MEDIA",
                        "target_name": "After Hours",
                        "target_kind": "album",
                        "target_state": "detail",
                        "forbidden_library_root_labels": ["Songs", "Albums", "Artists"],
                    }
                )
        self.assertFalse(raised.exception.details["app_defect_conclusion"])

    def test_model_guided_navigation_requires_planner_instead_of_hardcoded_fallback(self):
        with tempfile.TemporaryDirectory() as temp:
            verifier = self._verifier(Path(temp))
            with self.assertRaisesRegex(
                VerificationError,
                "no local-model planner",
            ):
                verifier._model_guided_navigation(
                    goal={
                        "goal_id": "open-local-album-detail",
                        "source_domain": "LOCAL_MEDIA",
                        "target_name": "After Hours",
                        "target_kind": "album",
                        "target_state": "detail",
                    }
                )

    def test_cross_surface_album_navigation_has_no_hardcoded_album_loop(self):
        source = inspect.getsource(
            EchoAutonomousVerifier._verify_representative_surfaces
        )
        self.assertNotIn("for page in range(30)", source)
        self.assertNotIn('self._tap_label(nodes, "Albums"', source)
        self.assertIn("_model_guided_navigation", source)

    def test_combined_representative_eac3_path_avoids_second_start_contract(self):
        source = inspect.getsource(
            EchoAutonomousVerifier._verify_representative_surfaces
        )
        self.assertIn('"playback_start_count": 1', source)
        self.assertEqual(source.count("_start_verifier_playback("), 1)

    def test_source_status_model_maps_to_expected_app_behavior(self):
        self.assertEqual(
            expected_app_behavior("artwork", SOURCE_PRESENT),
            "render_or_handle_source_artwork",
        )
        self.assertEqual(
            expected_app_behavior("artwork", SOURCE_ABSENT),
            "render_or_handle_approved_artwork_fallback",
        )
        self.assertEqual(
            expected_app_behavior("artwork", SOURCE_UNSUPPORTED),
            "criterion_not_applicable",
        )
        self.assertEqual(
            expected_app_behavior("artwork", SOURCE_AMBIGUOUS),
            "block_without_app_defect_conclusion",
        )
        self.assertTrue(
            SourcePropertyExpectation("artwork", SOURCE_PRESENT).app_behavior_required
        )
        self.assertTrue(
            SourcePropertyExpectation("artwork", SOURCE_ABSENT).fallback_behavior_required
        )
        self.assertTrue(
            SourcePropertyExpectation("artwork", SOURCE_AMBIGUOUS).blocks_verdict
        )

    def test_source_fact_matrix_classifies_metadata_audio_artwork_and_lyrics(self):
        facts = SourceMediaFacts(
            uri="content://media/external/audio/media/99",
            probe_status=SOURCE_PRESENT,
            artwork={"status": SOURCE_ABSENT},
            metadata={
                "title": {"status": SOURCE_PRESENT, "value": "Track"},
                "genre": {"status": SOURCE_ABSENT, "value": None},
            },
            audio={"status": SOURCE_PRESENT, "tracks": [{"mime": "audio/flac"}]},
            lyrics={
                "status": SOURCE_AMBIGUOUS,
                "reason": "No deterministic lyrics extractor configured.",
            },
            raw_result_path="result.json",
        )
        matrix = facts.expectation_matrix()
        self.assertEqual(matrix["embedded_artwork"].status, SOURCE_ABSENT)
        self.assertEqual(matrix["audio_stream"].status, SOURCE_PRESENT)
        self.assertEqual(matrix["eac3_joc"].status, SOURCE_ABSENT)
        self.assertEqual(matrix["metadata.title"].status, SOURCE_PRESENT)
        self.assertEqual(matrix["metadata.genre"].status, SOURCE_ABSENT)
        self.assertEqual(matrix["lyrics"].status, SOURCE_AMBIGUOUS)
        self.assertEqual(
            facts.expected_app_behaviors()["lyrics"],
            "block_without_app_defect_conclusion",
        )

    def test_failure_classification_never_calls_source_absence_an_app_defect(self):
        source_error = VerificationError(
            "Source property absent.",
            device=True,
            details={
                "classification": SOURCE_ABSENT,
                "app_defect_conclusion": False,
            },
        )
        source_record = classify_verification_failure("AUDIO", source_error)
        self.assertEqual(
            source_record["category"],
            "SOURCE_OR_APPLICABILITY_BLOCKER",
        )
        self.assertFalse(source_record["app_defect_conclusion"])

        app_error = VerificationError(
            "Source artwork is present but Echo rendered a fallback.",
            device=True,
            details={"source_status": SOURCE_PRESENT},
        )
        app_record = classify_verification_failure(
            "ARTWORK_COMPARISON", app_error
        )
        self.assertEqual(app_record["category"], "APP_DEFECT_CANDIDATE")
        self.assertTrue(app_record["app_defect_conclusion"])

    def test_song_source_uri_is_exact_media_identity(self):
        uri = "content://media/external/audio/media/42"
        record = self._record(uri)
        self.assertEqual(record.source_uri, uri)
        ambiguous = EchoSongRecord(
            "not-a-media-uri", "Track", "", "album", "Album", 1, "audio/mpeg", "mp3"
        )
        self.assertEqual(ambiguous.source_uri, "")

    def test_source_present_matching_artwork_passes(self):
        uri = "content://media/external/audio/media/1"
        record = self._record(uri)
        view = observation(record.title, "0123456789abcdef")
        # Exact source/UI matching is authoritative even when the artwork is
        # intentionally simple and would fail generic entropy heuristics.
        view.entropy = 0.2
        view.grayscale_stddev = 4.0
        view.edge_density = 0.0
        facts = source_facts(
            uri,
            artwork_status=SOURCE_PRESENT,
            artwork_dhash="0123456789abcdef",
            artwork_sha256="a" * 64,
        )
        with tempfile.TemporaryDirectory() as temp:
            receipt = self._verifier(Path(temp))._validate_artwork_expectations(
                [record], [view], {record.id: facts}
            )
        self.assertEqual(receipt["status"], "PASS")
        self.assertEqual(view.verdict, "PASS_PRESENT_MATCH")
        self.assertEqual(view.comparison_distance, 0)

    def test_source_absent_legitimate_placeholder_passes(self):
        uri = "content://media/external/audio/media/2"
        record = self._record(uri, "No Artwork")
        view = observation(record.title, "0000000000000000")
        view.entropy = 0.0
        view.grayscale_stddev = 0.0
        view.edge_density = 0.0
        facts = source_facts(uri, artwork_status=SOURCE_ABSENT)
        with tempfile.TemporaryDirectory() as temp:
            receipt = self._verifier(Path(temp))._validate_artwork_expectations(
                [record], [view], {record.id: facts}
            )
        self.assertEqual(receipt["status"], "PASS")
        self.assertEqual(view.verdict, "PASS_APPROVED_FALLBACK_OR_ABSENCE")

    def test_source_absent_reused_present_artwork_fails(self):
        absent_uri = "content://media/external/audio/media/3"
        present_uri = "content://media/external/audio/media/4"
        absent = self._record(absent_uri, "No Artwork")
        present = self._record(present_uri, "Has Artwork")
        present_hash = "f0f0f0f0f0f0f0f0"
        facts = {
            absent.id: source_facts(absent_uri, artwork_status=SOURCE_ABSENT),
            present.id: source_facts(
                present_uri,
                artwork_status=SOURCE_PRESENT,
                artwork_dhash=present_hash,
                artwork_sha256="b" * 64,
            ),
        }
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaisesRegex(VerificationError, "ABSENT_BY_SOURCE"):
                self._verifier(Path(temp))._validate_artwork_expectations(
                    [absent, present],
                    [observation(absent.title, present_hash)],
                    facts,
                )

    def test_ambiguous_source_blocks_without_app_defect_conclusion(self):
        uri = "content://media/external/audio/media/5"
        record = self._record(uri)
        facts = source_facts(uri, artwork_status=SOURCE_AMBIGUOUS)
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaises(VerificationError) as caught:
                self._verifier(Path(temp))._validate_artwork_expectations(
                    [record], [observation(record.title, "0" * 16)], {record.id: facts}
                )
        self.assertIn("no Echo defect conclusion", str(caught.exception))


    def test_duplicate_present_artwork_is_matched_one_to_one(self):
        first_uri = "content://media/external/audio/media/84"
        second_uri = "content://media/external/audio/media/85"
        first = self._record(first_uri, "One Of The Girls")
        second = self._record(second_uri, "One Of The Girls")
        first_hash = "ac8d86cae8c24744"
        second_hash = "1f7bddcfd6933717"
        facts = {
            first.id: source_facts(
                first_uri,
                artwork_status=SOURCE_PRESENT,
                artwork_dhash=first_hash,
                artwork_sha256="a" * 64,
            ),
            second.id: source_facts(
                second_uri,
                artwork_status=SOURCE_PRESENT,
                artwork_dhash=second_hash,
                artwork_sha256="b" * 64,
            ),
        }
        first_view = observation("One Of The Girls", second_hash)
        second_view = observation("One Of The Girls", first_hash)
        with tempfile.TemporaryDirectory() as temp:
            receipt = self._verifier(
                Path(temp)
            )._validate_artwork_expectations(
                [first, second],
                [first_view, second_view],
                facts,
            )
        self.assertEqual(receipt["status"], "PASS")
        self.assertEqual(first_view.record_id, second_uri)
        self.assertEqual(second_view.record_id, first_uri)
        self.assertEqual(first_view.comparison_distance, 0)
        self.assertEqual(second_view.comparison_distance, 0)

    def test_duplicate_title_with_different_source_expectations_blocks(self):
        first_uri = "content://media/external/audio/media/6"
        second_uri = "content://media/external/audio/media/7"
        first = self._record(first_uri, "Duplicate")
        second = self._record(second_uri, "Duplicate")
        facts = {
            first.id: source_facts(first_uri, artwork_status=SOURCE_ABSENT),
            second.id: source_facts(
                second_uri,
                artwork_status=SOURCE_PRESENT,
                artwork_dhash="1" * 16,
                artwork_sha256="c" * 64,
            ),
        }
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaisesRegex(VerificationError, "cannot disambiguate"):
                self._verifier(Path(temp))._validate_artwork_expectations(
                    [first, second],
                    [
                        observation("Duplicate", "0" * 16),
                        observation("Duplicate", "1" * 16),
                    ],
                    facts,
                )

    def test_eac3_status_comes_from_source_tracks_not_database_hint(self):
        uri = "content://media/external/audio/media/8"
        record = EchoSongRecord(
            uri, "Track", uri, "album", "Album", 1, "audio/flac", "flac"
        )
        facts = source_facts(
            uri,
            artwork_status=SOURCE_ABSENT,
            tracks=[{"mime": "audio/eac3", "profile": 18}],
        )
        self.assertFalse(record.is_eac3)
        self.assertEqual(facts.eac3_status, SOURCE_PRESENT)

    def test_android_batch_tools_use_cmd_call_tokens_on_windows(self):
        with patch("workspace.android_media_probe.os.name", "nt"):
            self.assertEqual(
                _host_argv([r"C:\Android\build-tools\d8.bat", "--version"]),
                [
                    "cmd.exe", "/d", "/s", "/c", "call",
                    r"C:\Android\build-tools\d8.bat", "--version",
                ],
            )
        self.assertEqual(_host_argv(["python", "-V"]), ["python", "-V"])

    def test_source_probe_prepare_failure_uninstalls_temporary_helper(self):
        class FakeADB:
            adb_path = Path("C:/Android/platform-tools/adb.exe")
            def __init__(self):
                self.calls = []
            def run(self, args, *, timeout=60):
                self.calls.append(list(args))
                if args[:3] == ["shell", "pm", "path"]:
                    return SimpleNamespace(success=False, stdout="", stderr="not found", returncode=1)
                if args[0] == "install":
                    return SimpleNamespace(success=True, stdout="Success", stderr="", returncode=0)
                if args[:3] == ["shell", "pm", "grant"]:
                    return SimpleNamespace(success=False, stdout="", stderr="permission denied", returncode=1)
                if args[0] == "uninstall":
                    return SimpleNamespace(success=True, stdout="Success", stderr="", returncode=0)
                raise AssertionError(args)
            def run_bytes(self, args, *, timeout=60):
                raise AssertionError(args)

        with tempfile.TemporaryDirectory() as temp:
            temp_path = Path(temp)
            apk = temp_path / "helper.apk"
            apk.write_bytes(b"apk")
            transport = FakeADB()
            probe = AndroidMediaSourceProbe(transport, log_dir=temp_path / "log")
            with patch(
                "workspace.android_media_probe.build_source_probe_apk",
                return_value={
                    "apk": {"path": str(apk), "sha256": "d" * 64, "size_bytes": 3},
                    "toolchain": {"platform_api": 36},
                },
            ):
                with self.assertRaisesRegex(VerificationError, "media permission"):
                    probe.prepare()
        self.assertFalse(probe.installed)
        self.assertTrue(any(call[0] == "uninstall" for call in transport.calls))


class DatabaseAndRuntimeEvidenceTests(unittest.TestCase):
    def test_sqlite_reader_uses_song_table_and_format_join(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "song.db"
            connection = sqlite3.connect(path)
            connection.executescript(
                """
                CREATE TABLE song (
                    id TEXT PRIMARY KEY, title TEXT, duration INTEGER, thumbnailUrl TEXT,
                    albumId TEXT, albumName TEXT, isLocal INTEGER
                );
                CREATE TABLE format (
                    id TEXT PRIMARY KEY, itag INTEGER, mimeType TEXT, codecs TEXT,
                    bitrate INTEGER, sampleRate INTEGER, contentLength INTEGER,
                    loudnessDb REAL, perceptualLoudnessDb REAL, playbackUrl TEXT
                );
                CREATE TABLE album (id TEXT PRIMARY KEY, title TEXT, thumbnailUrl TEXT, isLocal INTEGER);
                INSERT INTO song VALUES ('song-1','Atmos Track',245,'content://media/external/audio/media/42','album-1','Album',1);
                INSERT INTO song VALUES ('online','Online Track',100,'https://example.invalid/x','album-2','Online',0);
                INSERT INTO format VALUES ('song-1',1,'audio/eac3','ec-3+joc',768000,48000,1000,NULL,NULL,NULL);
                INSERT INTO album VALUES ('album-trap','Wrong Table','content://media/external/audio/media/99',1);
                """
            )
            connection.commit()
            connection.close()
            records = read_local_songs_from_sqlite(path)
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0].id, "song-1")
        self.assertTrue(records[0].is_eac3)

    def test_sqlite_reader_rejects_album_only_schema(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "song.db"
            connection = sqlite3.connect(path)
            connection.execute("CREATE TABLE album (id TEXT, title TEXT, thumbnailUrl TEXT, isLocal INTEGER)")
            connection.commit()
            connection.close()
            with self.assertRaises(VerificationError):
                read_local_songs_from_sqlite(path)

    def test_eac3_markers_cover_joc_and_ec3(self):
        records = [
            EchoSongRecord("1", "A", "u", "a", "A", 1, "audio/eac3", ""),
            EchoSongRecord("2", "B", "u", "b", "B", 1, "audio/mp4", "ec-3+joc"),
            EchoSongRecord("3", "C", "u", "c", "C", 1, "audio/flac", "flac"),
        ]
        self.assertEqual([item.is_eac3 for item in records], [True, True, False])

    def test_media_session_position_requires_playing_target(self):
        package = "iad1tya.echo.music.debug"
        playing = (
            "Session #1 package=iad1tya.echo.music.debug\n"
            "state=3(PLAYING), position=1200, speed=1.0\n"
        )
        paused = (
            "Session #1 package=iad1tya.echo.music.debug\n"
            "state=2(PAUSED), position=5000, speed=0.0\n"
        )
        state_playing_eol = (
            "session package=iad1tya.echo.music.debug\n"
            "state=STATE_PLAYING position=9000\n"
        )
        poco_android16_playing = (
            "  Sessions Stack - have 1 sessions:\n"
            "    androidx.media3.session.id. iad1tya.echo.music.debug/"
            "androidx.media3.session.id./28 (userId=0)\n"
            "      package=iad1tya.echo.music.debug\n"
            "      state=PlaybackState {state=PLAYING(3), position=40548, "
            "buffered position=98464, speed=1.0, updated=27124357, "
            "actions=7340027, active item id=2, error=null}\n"
            "      metadata: size=17, description=Too Late, The Weeknd, null\n"
            "  Sessions Stack - have 0 sessions:\n"
        )
        poco_android16_paused = poco_android16_playing.replace(
            "PLAYING(3), position=40548",
            "PAUSED(2), position=43069",
        ).replace("speed=1.0", "speed=0.0")
        stale_receiver_only = (
            "Last MediaButtonReceiver: MBR {componentName=ComponentInfo{"
            "iad1tya.echo.music.debug/androidx.media3.session.MediaButtonReceiver}, "
            "pkg=iad1tya.echo.music.debug}\n"
            "Sessions Stack - have 0 sessions:\n"
        )

        self.assertEqual(
            parse_media_session_position(playing, package),
            1200,
        )
        self.assertIsNone(
            parse_media_session_position(paused, package)
        )
        self.assertEqual(
            parse_media_session_position(state_playing_eol, package),
            9000,
        )
        self.assertEqual(
            parse_media_session_position(
                poco_android16_playing,
                package,
                expected_title="Too Late",
            ),
            40548,
        )
        self.assertIsNone(
            parse_media_session_position(
                poco_android16_playing,
                package,
                expected_title="Alone Again",
            )
        )
        self.assertIsNone(
            parse_media_session_position(
                poco_android16_paused,
                package,
                expected_title="Too Late",
            )
        )
        self.assertIsNone(
            parse_media_session_position(stale_receiver_only, package)
        )

        cross_surface_source = inspect.getsource(
            EchoAutonomousVerifier._verify_representative_surfaces
        )
        self.assertLess(
            cross_surface_source.index(
                "representative-media-before.txt"
            ),
            cross_surface_source.index(
                "before_position = parse_media_session_position"
            ),
        )

    def test_crash_attribution_ignores_unrelated_tombstone(self):
        logcat = (
            "Fatal signal 11 (SIGSEGV), code 1, fault addr 0x0 in tid 998\n"
            "pid: 998, tid: 998, name: instagram >>> com.instagram.android <<<\n"
            "iad1tya.echo.music.debug appeared in an unrelated status line\n"
        )
        self.assertEqual(target_fatal_markers(logcat, "iad1tya.echo.music.debug", ["1234"]), [])

    def test_crash_attribution_detects_java_and_native_target(self):
        java_log = "FATAL EXCEPTION: main\nProcess: iad1tya.echo.music.debug, PID: 1234\n"
        native_log = "Fatal signal 11 (SIGSEGV)\npid: 1234, tid: 1234, name: main >>> iad1tya.echo.music.debug <<<\n"
        self.assertTrue(target_fatal_markers(java_log, "iad1tya.echo.music.debug", ["1234"]))
        self.assertTrue(target_fatal_markers(native_log, "iad1tya.echo.music.debug", ["1234"]))

    def test_unsupported_owner_criterion_fails_before_adb(self):
        class NoADB:
            def run(self, args, *, timeout=60):
                raise AssertionError(f"ADB must not run: {args}")
            def run_bytes(self, args, *, timeout=60):
                raise AssertionError(f"ADB must not run: {args}")

        with tempfile.TemporaryDirectory() as temp:
            verifier = EchoAutonomousVerifier(
                NoADB(),
                serial="serial",
                package_name="iad1tya.echo.music.debug",
                launcher_component="iad1tya.echo.music.debug/iad1tya.echo.music.MainActivityAlias",
                log_dir=Path(temp),
                heartbeat=lambda _: (_ for _ in ()).throw(AssertionError("heartbeat must not run")),
                sleep_fn=lambda _: None,
            )
            result = verifier.verify(["Unsupported runtime criterion"])
        self.assertFalse(result.success)
        self.assertTrue(any("unsupported owner criteria" in item for item in result.failures))
        self.assertNotIn(ECHO_AUTONOMOUS_BASELINE_DEVICE_CRITERION, result.criteria)


if __name__ == "__main__":
    unittest.main()
