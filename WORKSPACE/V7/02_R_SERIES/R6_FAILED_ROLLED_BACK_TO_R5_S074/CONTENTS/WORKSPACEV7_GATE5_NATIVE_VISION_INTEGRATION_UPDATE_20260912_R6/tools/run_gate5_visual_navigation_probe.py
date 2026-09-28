from __future__ import annotations

import argparse
import json
import random
import sys
from pathlib import Path
from typing import Any


def _write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _fixture(workspace_root: Path, output_dir: Path, *, rng: random.Random | random.SystemRandom):
    sys.path.insert(0, str(workspace_root))
    from workspace.io_utils import sha256_bytes
    from workspace.visual_evidence import render_spatial_challenge_png

    positions = ["TOP_LEFT", "TOP_RIGHT", "BOTTOM_LEFT", "BOTTOM_RIGHT"]
    colors = ["RED", "GREEN", "BLUE"]
    counts = ["ONE", "TWO", "THREE", "FOUR"]
    orientations = ["VERTICAL", "HORIZONTAL"]
    position = rng.choice(positions)
    color = rng.choice(colors)
    count = rng.choice(counts)
    orientation = rng.choice(orientations)
    image = render_spatial_challenge_png(
        position=position,
        color=color,
        bar_count=count,
        bar_orientation=orientation,
    )
    image_path = output_dir / "gate5-navigation-probe.png"
    image_path.write_bytes(image)
    image_sha = sha256_bytes(image)
    node_for_position = {
        "TOP_LEFT": 0,
        "TOP_RIGHT": 1,
        "BOTTOM_LEFT": 2,
        "BOTTOM_RIGHT": 3,
    }
    labels = ["Top left", "Top right", "Bottom left", "Bottom right"]
    candidates = [
        {
            "node_id": index,
            "text": label,
            "content_desc": "",
            "class_name": "android.view.View",
            "bounds": f"[{index * 100},0][{index * 100 + 90},90]",
            "clickable": True,
            "checkable": False,
            "checked": False,
            "scrollable": False,
            "row_context": [],
            "nearby_context": [],
        }
        for index, label in enumerate(labels)
    ]
    goal = {
        "goal_id": "gate5-native-vision-corner-selection",
        "description": (
            "The attached screenshot contains one large colored square near exactly one corner and black bars near "
            "the center. Select the deterministic corner candidate matching the square's position. The current "
            "state is not complete until that candidate is tapped, so return CONTINUE with TAP_NODE."
        ),
        "target_name": "colored target square",
        "target_kind": "visual region",
        "target_state": "matching corner candidate not yet selected",
        "target_qualifiers": [
            "Use screenshot pixels to locate the large colored square.",
            "The black bars are distractors and must not determine the corner selection.",
            "Choose exactly one supplied corner candidate; do not invent coordinates.",
        ],
        "source_domain": "VISUAL_ACCEPTANCE",
        "anchor_names": labels,
        "known_architecture": [
            "Node 0 means Top left; node 1 means Top right; node 2 means Bottom left; node 3 means Bottom right.",
            "Only the screenshot reveals which corner contains the colored square.",
        ],
        "forbidden_library_root_labels": [],
        "allowed_actions": ["TAP_NODE", "NONE"],
    }
    state = {
        "schema": "workspace-v7-model-navigation-state-2",
        "step": 1,
        "goal_id": goal["goal_id"],
        "screen_facts": {
            "is_library_root": False,
            "local_entry_visible": False,
            "local_page_visible": False,
            "view_artist_visible": False,
            "target_name_occurrence_count": 0,
            "target_name_occurrences": [],
            "online_album_empty_state_visible": False,
            "visible_labels": labels,
        },
        "action_candidates": candidates,
        "ui_evidence": "synthetic-closed-corner-candidates",
        "screenshot_evidence": str(image_path),
        "screenshot_sha256": image_sha,
        "state_fingerprint": "7" * 64,
        "semantic_state_visit_count": 1,
        "previous_action_changed_semantic_state": None,
        "previous_exact_state_action_repeat_count": 0,
    }
    return {
        "image": image,
        "image_path": image_path,
        "image_sha256": image_sha,
        "position": position,
        "color": color,
        "bar_count": count,
        "bar_orientation": orientation,
        "expected_node_id": node_for_position[position],
        "goal": goal,
        "state": state,
    }


def self_test(workspace_root: Path, output_dir: Path) -> int:
    output_dir.mkdir(parents=True, exist_ok=True)
    fixture = _fixture(workspace_root, output_dir, rng=random.Random(12345))
    assert fixture["state"]["screenshot_sha256"] == fixture["image_sha256"]
    assert Path(fixture["state"]["screenshot_evidence"]).read_bytes() == fixture["image"]
    assert fixture["expected_node_id"] in {0, 1, 2, 3}
    _write_json(output_dir / "SELF_TEST.json", {
        "schema": "workspace-v7-gate5-visual-navigation-probe-self-test-1",
        "status": "PASS",
        "position": fixture["position"],
        "expected_node_id": fixture["expected_node_id"],
        "screenshot_sha256": fixture["image_sha256"],
    })
    print("GATE5 VISUAL NAVIGATION PROBE SELF-TEST: PASS", flush=True)
    return 0


def run_probe(workspace_root: Path, output_dir: Path) -> int:
    output_dir.mkdir(parents=True, exist_ok=False)
    fixture = _fixture(workspace_root, output_dir, rng=random.SystemRandom())

    from workspace.configuration import build_provider_router, load_workspace_config
    from workspace.echo_device_verify import LocalModelEchoNavigationPlanner, validate_navigation_decision

    config_path = workspace_root / "examples" / "config" / "workspace.local-ollama.json"
    config = load_workspace_config(config_path)
    router = build_provider_router(config)
    planner = LocalModelEchoNavigationPlanner(router)
    decision = planner.plan(
        goal=fixture["goal"],
        state=fixture["state"],
        history=[],
        call_dir=output_dir / "model-call",
    )
    decision = validate_navigation_decision(
        decision,
        candidate_count=4,
        goal=fixture["goal"],
    )
    expected = {
        "status": "CONTINUE",
        "action": "TAP_NODE",
        "node_id": fixture["expected_node_id"],
    }
    mismatch = {
        key: {"expected": value, "actual": decision.get(key)}
        for key, value in expected.items()
        if decision.get(key) != value
    }
    receipt = {
        "schema": "workspace-v7-gate5-native-vision-navigation-probe-1",
        "status": "FAIL" if mismatch else "PASS",
        "challenge": {
            "position": fixture["position"],
            "color": fixture["color"],
            "bar_count": fixture["bar_count"],
            "bar_orientation": fixture["bar_orientation"],
            "expected_node_id": fixture["expected_node_id"],
        },
        "screenshot_sha256": fixture["image_sha256"],
        "screenshot_bytes": len(fixture["image"]),
        "model_call_dir": str(output_dir / "model-call"),
        "decision": decision,
        "mismatch": mismatch,
        "phone_used": False,
        "echo_modified": False,
    }
    _write_json(output_dir / "GATE5_VISUAL_NAVIGATION_PROBE_RESULT.json", receipt)
    if mismatch:
        raise RuntimeError(f"Gate-5 visual navigation model selected the wrong closed action: {mismatch}")
    print("GATE5 NATIVE-VISION NAVIGATION PROBE: PASS", flush=True)
    print(json.dumps(receipt, ensure_ascii=False, indent=2, sort_keys=True), flush=True)
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--workspace-root", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    workspace_root = Path(args.workspace_root).resolve()
    output_dir = Path(args.output_dir).resolve()
    if args.self_test:
        return self_test(workspace_root, output_dir)
    return run_probe(workspace_root, output_dir)


if __name__ == "__main__":
    raise SystemExit(main())
