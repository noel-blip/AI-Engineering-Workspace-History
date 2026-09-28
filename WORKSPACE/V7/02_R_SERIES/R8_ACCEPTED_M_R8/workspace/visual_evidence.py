"""Native multimodal visual evidence for Workspace V7.

Screenshot pixels are model semantic evidence, never deterministic ground truth.
Deterministic device facts remain separate and are preserved alongside the model
observation for later evaluation.
"""

from __future__ import annotations

import random
import struct
import zlib
from pathlib import Path
from typing import Any, Dict, Mapping, Optional

from .configuration import build_provider_router, load_workspace_config
from .device_verify import RealADBTransport, _validate_png, device_inventory, find_adb, select_device
from .errors import ProviderProtocolError, VerificationError
from .io_utils import atomic_write_bytes, atomic_write_json, sha256_bytes, utc_now
from .providers import OllamaProvider


VISUAL_OBSERVATION_CONTRACT: Dict[str, Any] = {
    "required": ["summary", "visible_text", "visible_elements", "uncertainties", "confidence"],
    "allowed": ["summary", "visible_text", "visible_elements", "uncertainties", "confidence"],
    "types": {
        "summary": "string",
        "visible_text": "array",
        "visible_elements": "array",
        "uncertainties": "array",
        "confidence": "integer",
    },
    "string_max_lengths": {"summary": 120},
    "array_items": {
        "visible_text": {"type": "string", "min_length": 1, "max_length": 64},
        "visible_elements": {"type": "string", "min_length": 1, "max_length": 72},
        "uncertainties": {"type": "string", "min_length": 1, "max_length": 72},
    },
    "array_max_items": {
        "visible_text": 4,
        "visible_elements": 4,
        "uncertainties": 2,
    },
}


def validate_visual_payload(payload: Mapping[str, Any]) -> Dict[str, Any]:
    required = set(VISUAL_OBSERVATION_CONTRACT["required"])
    if set(payload) != required:
        raise ProviderProtocolError(
            "Visual observation contains missing or unsupported root keys.",
            details={"expected": sorted(required), "actual": sorted(payload)},
        )
    if not isinstance(payload.get("summary"), str) or not payload["summary"].strip() or len(payload["summary"]) > 120:
        raise ProviderProtocolError("Visual observation summary must be non-blank text no longer than 120 characters.")
    limits = {
        "visible_text": (4, 64),
        "visible_elements": (4, 72),
        "uncertainties": (2, 72),
    }
    for key, (maximum_items, maximum_length) in limits.items():
        value = payload.get(key)
        if not isinstance(value, list) or len(value) > maximum_items:
            raise ProviderProtocolError(f"Visual observation {key} must be a bounded array.")
        if any(not isinstance(item, str) or not item.strip() or len(item) > maximum_length for item in value):
            raise ProviderProtocolError(f"Visual observation {key} contains invalid text items.")
    confidence = payload.get("confidence")
    if not isinstance(confidence, int) or isinstance(confidence, bool) or not 0 <= confidence <= 100:
        raise ProviderProtocolError("Visual observation confidence must be an integer from 0 through 100.")
    return dict(payload)


def _visual_provider(config_path: Path | str) -> OllamaProvider:
    config = load_workspace_config(config_path)
    router = build_provider_router(config)
    route = router.routes.get("visual") or []
    if len(route) != 1:
        raise ProviderProtocolError("Native visual evidence requires exactly one configured visual route.")
    provider = router.providers[route[0]]
    if not isinstance(provider, OllamaProvider):
        raise ProviderProtocolError("Native visual evidence requires a local Ollama provider.")
    return provider


def build_visual_observation(
    *,
    provider: OllamaProvider,
    image_bytes: bytes,
    screenshot_sha256: str,
    width: int,
    height: int,
    deterministic_context: Mapping[str, Any],
    call_dir: Path,
) -> Dict[str, Any]:
    if not image_bytes:
        raise VerificationError("Visual observation requires non-empty screenshot bytes.", device=True)
    actual_sha = sha256_bytes(image_bytes)
    if actual_sha != screenshot_sha256:
        raise VerificationError("Screenshot SHA-256 changed before visual-model input.", device=True)
    if width <= 0 or height <= 0:
        raise VerificationError("Screenshot dimensions must be positive.", device=True)

    response = provider.call_json(
        purpose="visual",
        system_prompt=(
            "Inspect the attached screenshot pixels. Describe only what is visually supported. "
            "Be extremely concise: summary <=120 characters, at most four short visible_text items, "
            "at most four short visible_elements items, and at most two short uncertainties. "
            "Do not infer audio state, hidden application state, database state, source-code correctness, or user intent."
        ),
        user_payload={
            "instruction": "Return a compact visual observation only; do not exhaustively transcribe the screen.",
            "screenshot_sha256": screenshot_sha256,
            "dimensions": {"width": width, "height": height},
            "deterministic_context": dict(deterministic_context),
            "semantic_evidence_rule": "model_output_is_not_deterministic_ground_truth",
        },
        response_contract=VISUAL_OBSERVATION_CONTRACT,
        call_dir=call_dir,
        images=[image_bytes],
    )
    observation = validate_visual_payload(response.payload)
    envelope = {
        "schema": "workspace-v7-native-visual-observation-1",
        "created_utc": utc_now(),
        "screenshot_sha256": screenshot_sha256,
        "dimensions": {"width": width, "height": height},
        "deterministic_context": dict(deterministic_context),
        "provider_id": response.provider_id,
        "requested_model": response.requested_model,
        "actual_model": response.actual_model,
        "response_sha256": response.raw_sha256,
        "observation": observation,
        "deterministic_ground_truth": False,
        "semantic_evidence": True,
    }
    atomic_write_json(call_dir / "visual-observation.json", envelope)
    return envelope


VISUAL_CHALLENGE_CONTRACT: Dict[str, Any] = {
    "required": ["target_position", "target_color", "bar_count", "bar_orientation", "confidence"],
    "allowed": ["target_position", "target_color", "bar_count", "bar_orientation", "confidence"],
    "types": {
        "target_position": "string",
        "target_color": "string",
        "bar_count": "string",
        "bar_orientation": "string",
        "confidence": "integer",
    },
    "string_enums": {
        "target_position": ["TOP_LEFT", "TOP_RIGHT", "BOTTOM_LEFT", "BOTTOM_RIGHT"],
        "target_color": ["RED", "GREEN", "BLUE"],
        "bar_count": ["ONE", "TWO", "THREE", "FOUR"],
        "bar_orientation": ["VERTICAL", "HORIZONTAL"],
    },
}


_CHALLENGE_COLORS = {
    "RED": (220, 40, 40),
    "GREEN": (30, 170, 80),
    "BLUE": (32, 96, 224),
}
_CHALLENGE_COUNTS = {"ONE": 1, "TWO": 2, "THREE": 3, "FOUR": 4}
_CHALLENGE_POSITIONS = {
    "TOP_LEFT": (70, 70),
    "TOP_RIGHT": (610, 70),
    "BOTTOM_LEFT": (70, 330),
    "BOTTOM_RIGHT": (610, 330),
}


def _png_chunk(kind: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)


def _paint_rect(
    pixels: bytearray,
    *,
    canvas_width: int,
    x: int,
    y: int,
    width: int,
    height: int,
    rgb: tuple[int, int, int],
) -> None:
    row = bytes(rgb) * width
    for yy in range(y, y + height):
        start = (yy * canvas_width + x) * 3
        pixels[start:start + len(row)] = row


def render_spatial_challenge_png(
    *,
    position: str,
    color: str,
    bar_count: str,
    bar_orientation: str,
    width: int = 800,
    height: int = 520,
) -> bytes:
    """Render a high-signal visual challenge without embedding any answer text.

    The challenge deliberately tests simple spatial/color/count perception rather
    than OCR quality. That proves the image channel is semantically active while
    avoiding false failures caused by stylized-font recognition.
    """

    if (width, height) != (800, 520):
        raise ValueError("Vision challenge canvas must remain exactly 800x520.")
    if position not in _CHALLENGE_POSITIONS:
        raise ValueError("Unsupported visual challenge position.")
    if color not in _CHALLENGE_COLORS:
        raise ValueError("Unsupported visual challenge color.")
    if bar_count not in _CHALLENGE_COUNTS:
        raise ValueError("Unsupported visual challenge bar count.")
    if bar_orientation not in {"VERTICAL", "HORIZONTAL"}:
        raise ValueError("Unsupported visual challenge bar orientation.")

    pixels = bytearray([255] * (width * height * 3))

    square_x, square_y = _CHALLENGE_POSITIONS[position]
    _paint_rect(
        pixels,
        canvas_width=width,
        x=square_x,
        y=square_y,
        width=120,
        height=120,
        rgb=_CHALLENGE_COLORS[color],
    )

    count = _CHALLENGE_COUNTS[bar_count]
    if bar_orientation == "VERTICAL":
        bar_width, bar_height, gap = 24, 140, 16
        total_width = count * bar_width + (count - 1) * gap
        x0 = (width - total_width) // 2
        y0 = (height - bar_height) // 2
        for index in range(count):
            _paint_rect(
                pixels,
                canvas_width=width,
                x=x0 + index * (bar_width + gap),
                y=y0,
                width=bar_width,
                height=bar_height,
                rgb=(0, 0, 0),
            )
    else:
        bar_width, bar_height, gap = 150, 24, 16
        total_height = count * bar_height + (count - 1) * gap
        x0 = (width - bar_width) // 2
        y0 = (height - total_height) // 2
        for index in range(count):
            _paint_rect(
                pixels,
                canvas_width=width,
                x=x0,
                y=y0 + index * (bar_height + gap),
                width=bar_width,
                height=bar_height,
                rgb=(0, 0, 0),
            )

    raw = bytearray()
    stride = width * 3
    for y in range(height):
        raw.append(0)
        raw.extend(pixels[y * stride:(y + 1) * stride])
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + _png_chunk(b"IHDR", ihdr) + _png_chunk(b"IDAT", zlib.compress(bytes(raw), 9)) + _png_chunk(b"IEND", b"")


def run_randomized_vision_challenge(config_path: Path | str, output_dir: Path | str) -> Dict[str, Any]:
    output_root = Path(output_dir).resolve()
    output_root.mkdir(parents=True, exist_ok=True)

    rng = random.SystemRandom()
    position = rng.choice(VISUAL_CHALLENGE_CONTRACT["string_enums"]["target_position"])
    color = rng.choice(VISUAL_CHALLENGE_CONTRACT["string_enums"]["target_color"])
    bar_count = rng.choice(VISUAL_CHALLENGE_CONTRACT["string_enums"]["bar_count"])
    bar_orientation = rng.choice(VISUAL_CHALLENGE_CONTRACT["string_enums"]["bar_orientation"])

    image = render_spatial_challenge_png(
        position=position,
        color=color,
        bar_count=bar_count,
        bar_orientation=bar_orientation,
    )
    width, height = _validate_png(image)
    image_sha = sha256_bytes(image)
    atomic_write_bytes(output_root / "challenge.png", image)

    provider = _visual_provider(config_path)
    response = provider.call_json(
        purpose="visual",
        system_prompt=(
            "Inspect only the attached image pixels. The image contains one large solid colored square near one "
            "corner and between one and four separate solid black bars near the center. Identify the square's "
            "canvas position and color, then the number and orientation of the black bars. Use only the exact "
            "enum labels permitted by the response schema. Do not guess from the text prompt."
        ),
        user_payload={
            "instruction": "Read the four requested visual attributes from the attached pixels. Their values are not present in this text payload.",
            "image_sha256": image_sha,
            "dimensions": {"width": width, "height": height},
            "semantic_evidence_rule": "challenge_answers_exist_only_in_pixels",
        },
        response_contract=VISUAL_CHALLENGE_CONTRACT,
        call_dir=output_root / "model-call",
        images=[image],
    )
    payload = dict(response.payload)
    confidence = payload.get("confidence")
    if not isinstance(confidence, int) or isinstance(confidence, bool) or not 0 <= confidence <= 100:
        raise ProviderProtocolError("Visual challenge confidence must be an integer from 0 through 100.")

    expected = {
        "target_position": position,
        "target_color": color,
        "bar_count": bar_count,
        "bar_orientation": bar_orientation,
    }
    actual = {key: payload.get(key) for key in expected}
    if actual != expected:
        raise ProviderProtocolError(
            "Randomized image-only spatial vision challenge failed.",
            details={"expected": expected, "actual": actual, "image_sha256": image_sha},
        )

    result = {
        "schema": "workspace-v7-native-vision-spatial-challenge-2",
        "created_utc": utc_now(),
        "status": "PASS",
        "image_sha256": image_sha,
        "image_dimensions": {"width": width, "height": height},
        "model": response.actual_model,
        "response_sha256": response.raw_sha256,
        "challenge_attributes": expected,
        "challenge_verified_from_pixels": True,
        "random_guess_space": 96,
    }
    atomic_write_json(output_root / "challenge-result.json", result)
    return result


def run_native_vision_device_probe(
    *,
    config_path: Path | str,
    output_dir: Path | str,
    adb_path: Optional[Path | str] = None,
    expected_serial: Optional[str] = None,
) -> Dict[str, Any]:
    output_root = Path(output_dir).resolve()
    output_root.mkdir(parents=True, exist_ok=True)
    resolved_adb = Path(adb_path).resolve() if adb_path is not None else find_adb()
    if not resolved_adb.is_file():
        raise VerificationError(f"ADB executable does not exist: {resolved_adb}", device=True)
    selection = select_device(device_inventory(resolved_adb), expected_serial=expected_serial)
    if not selection.ready or not selection.serial:
        raise VerificationError(selection.reason, device=True)
    serial = selection.serial
    transport = RealADBTransport(resolved_adb, serial, log_dir=output_root / "adb")

    print("PHONE READ-ONLY ADB CAPTURE START: leave the phone untouched for a few seconds; no taps will be performed.")
    screenshot = transport.run_bytes(["exec-out", "screencap", "-p"], timeout=60)
    width, height = _validate_png(screenshot)
    screenshot_sha = sha256_bytes(screenshot)
    screenshot_path = output_root / "device-screenshot.png"
    atomic_write_bytes(screenshot_path, screenshot)

    window_result = transport.run(["shell", "dumpsys", "window", "windows"], timeout=60)
    if not window_result.success:
        raise VerificationError("Could not capture deterministic foreground-window evidence.", device=True)
    window_path = output_root / "foreground-window.txt"
    atomic_write_bytes(window_path, window_result.stdout.encode("utf-8"))

    dump_result = transport.run(["shell", "uiautomator", "dump", "/sdcard/window.xml"], timeout=90)
    if not dump_result.success:
        raise VerificationError("Could not create deterministic UIAutomator evidence.", device=True)
    xml_result = transport.run(["shell", "cat", "/sdcard/window.xml"], timeout=60)
    if not xml_result.success or not xml_result.stdout.strip():
        raise VerificationError("Could not read deterministic UIAutomator evidence.", device=True)
    ui_path = output_root / "ui-hierarchy.xml"
    atomic_write_bytes(ui_path, xml_result.stdout.encode("utf-8"))
    print("PHONE READ-ONLY ADB CAPTURE COMPLETE: screenshot, window, and UI hierarchy saved. You may use the phone again while the model analyzes the saved screenshot.")

    provider = _visual_provider(config_path)
    observation = build_visual_observation(
        provider=provider,
        image_bytes=screenshot,
        screenshot_sha256=screenshot_sha,
        width=width,
        height=height,
        deterministic_context={
            "serial": serial,
            "foreground_window_sha256": sha256_bytes(window_result.stdout.encode("utf-8")),
            "ui_hierarchy_sha256": sha256_bytes(xml_result.stdout.encode("utf-8")),
        },
        call_dir=output_root / "model-call",
    )
    result = {
        "schema": "workspace-v7-native-vision-device-probe-1",
        "created_utc": utc_now(),
        "status": "PASS",
        "serial": serial,
        "screenshot_path": str(screenshot_path),
        "screenshot_sha256": screenshot_sha,
        "dimensions": {"width": width, "height": height},
        "foreground_window_path": str(window_path),
        "ui_hierarchy_path": str(ui_path),
        "visual_observation_path": str((output_root / "model-call" / "visual-observation.json")),
        "visual_model": observation["actual_model"],
        "phone_accessed_via_adb": True,
        "adb_access_mode": "READ_ONLY_CAPTURE",
        "visible_screen_change_expected": False,
        "deterministic_ground_truth": False,
        "semantic_evidence": True,
    }
    atomic_write_json(output_root / "device-probe-result.json", result)
    return result
