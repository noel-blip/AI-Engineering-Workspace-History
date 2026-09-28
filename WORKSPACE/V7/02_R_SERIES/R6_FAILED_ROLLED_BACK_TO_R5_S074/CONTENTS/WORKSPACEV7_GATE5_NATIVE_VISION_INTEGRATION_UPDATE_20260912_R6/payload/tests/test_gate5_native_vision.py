import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from workspace.echo_device_verify import LocalModelEchoNavigationPlanner
from workspace.errors import VerificationError
from workspace.io_utils import sha256_bytes
from workspace.visual_evidence import render_spatial_challenge_png


VALID_DECISION = {
    "status": "CONTINUE",
    "screen_domain": "LOCAL_MEDIA",
    "action": "TAP_NODE",
    "node_id": 0,
    "reason": "The deterministic evidence exposes one safe candidate aligned with the requested local target.",
    "confidence": "HIGH",
    "strategy_status": "PROGRESSING",
    "target_match": "NONE",
    "observed_target_name": "",
    "observed_target_kind": "",
    "observed_target_state": "",
}


class CapturingRouter:
    def __init__(self):
        self.calls = []

    def call_json(self, **kwargs):
        self.calls.append(kwargs)
        return SimpleNamespace(
            provider_id="ollama-implementation",
            requested_model="qwen3.5:9b-q4_K_M",
            actual_model="qwen3.5:9b-q4_K_M",
            purpose=kwargs["purpose"],
            raw_sha256="a" * 64,
            created_utc="2026-09-12T00:00:00+00:00",
            payload=dict(VALID_DECISION),
        )


def navigation_state(image_path: Path, image_sha256: str):
    return {
        "schema": "workspace-v7-model-navigation-state-2",
        "step": 1,
        "state_fingerprint": "1" * 64,
        "semantic_state_visit_count": 1,
        "previous_action_changed_semantic_state": None,
        "previous_exact_state_action_repeat_count": 0,
        "screen_facts": {
            "is_library_root": False,
            "local_entry_visible": False,
            "local_page_visible": True,
            "view_artist_visible": False,
            "target_name_occurrence_count": 0,
            "target_name_occurrences": [],
            "online_album_empty_state_visible": False,
            "visible_labels": ["Local", "Too Late", "The Weeknd"],
        },
        "action_candidates": [
            {
                "node_id": 0,
                "text": "",
                "content_desc": "",
                "class_name": "android.view.View",
                "bounds": "[1000,880][1150,1020]",
                "clickable": True,
                "checkable": False,
                "checked": False,
                "scrollable": False,
                "row_context": ["Too Late", "The Weeknd"],
                "nearby_context": [],
            }
        ],
        "ui_evidence": "ui.xml",
        "screenshot_evidence": str(image_path),
        "screenshot_sha256": image_sha256,
    }


class Gate5NativeVisionPlannerTests(unittest.TestCase):
    def test_navigation_planner_sends_exact_screenshot_bytes_through_visual_route(self):
        image = render_spatial_challenge_png(
            position="TOP_LEFT",
            color="GREEN",
            bar_count="TWO",
            bar_orientation="VERTICAL",
        )
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            image_path = root / "screen.png"
            image_path.write_bytes(image)
            router = CapturingRouter()
            planner = LocalModelEchoNavigationPlanner(router)
            decision = planner.plan(
                goal={"target_name": "After Hours", "target_kind": "album", "target_state": "detail"},
                state=navigation_state(image_path, sha256_bytes(image)),
                history=[],
                call_dir=root / "call",
            )

            self.assertEqual(decision["action"], "TAP_NODE")
            self.assertEqual(len(router.calls), 1)
            self.assertEqual(router.calls[0]["purpose"], "visual")
            self.assertEqual(router.calls[0]["images"], [image])

    def test_navigation_planner_blocks_screenshot_hash_mismatch_before_provider_call(self):
        image = render_spatial_challenge_png(
            position="BOTTOM_RIGHT",
            color="BLUE",
            bar_count="THREE",
            bar_orientation="HORIZONTAL",
        )
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            image_path = root / "screen.png"
            image_path.write_bytes(image)
            router = CapturingRouter()
            planner = LocalModelEchoNavigationPlanner(router)
            with self.assertRaisesRegex(VerificationError, "screenshot.*SHA-256|SHA-256.*screenshot"):
                planner.plan(
                    goal={"target_name": "After Hours", "target_kind": "album", "target_state": "detail"},
                    state=navigation_state(image_path, "0" * 64),
                    history=[],
                    call_dir=root / "call",
                )
            self.assertEqual(router.calls, [])


if __name__ == "__main__":
    unittest.main()
