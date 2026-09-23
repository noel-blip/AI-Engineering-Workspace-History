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
    "array_items": {
        "visible_text": {"type": "string", "min_length": 1, "max_length": 256},
        "visible_elements": {"type": "string", "min_length": 1, "max_length": 256},
        "uncertainties": {"type": "string", "min_length": 1, "max_length": 256},
    },
    "array_max_items": {
        "visible_text": 64,
        "visible_elements": 64,
        "uncertainties": 32,
    },
}


def validate_visual_payload(payload: Mapping[str, Any]) -> Dict[str, Any]:
    required = set(VISUAL_OBSERVATION_CONTRACT["required"])
    if set(payload) != required:
        raise ProviderProtocolError(
            "Visual observation contains missing or unsupported root keys.",
            details={"expected": sorted(required), "actual": sorted(payload)},
        )
    if not isinstance(payload.get("summary"), str) or not payload["summary"].strip():
        raise ProviderProtocolError("Visual observation summary must be non-blank text.")
    for key, maximum in (("visible_text", 64), ("visible_elements", 64), ("uncertainties", 32)):
        value = payload.get(key)
        if not isinstance(value, list) or len(value) > maximum:
            raise ProviderProtocolError(f"Visual observation {key} must be a bounded array.")
        if any(not isinstance(item, str) or not item.strip() or len(item) > 256 for item in value):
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
            "Do not infer audio state, hidden application state, database state, source-code correctness, or user intent. "
            "Put unreadable or ambiguous details in uncertainties."
        ),
        user_payload={
            "instruction": "Return a bounded visual observation of the attached screenshot.",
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


_DIGITS = {
    "0": ("111", "101", "101", "101", "111"),
    "1": ("010", "110", "010", "010", "111"),
    "2": ("111", "001", "111", "100", "111"),
    "3": ("111", "001", "111", "001", "111"),
    "4": ("101", "101", "111", "001", "001"),
    "5": ("111", "100", "111", "001", "111"),
    "6": ("111", "100", "111", "101", "111"),
    "7": ("111", "001", "001", "001", "001"),
    "8": ("111", "101", "111", "101", "111"),
    "9": ("111", "101", "111", "001", "111"),
}


def _png_chunk(kind: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)


def render_digit_challenge_png(code: str, *, width: int = 720, height: int = 220) -> bytes:
    if len(code) != 6 or not code.isdigit():
        raise ValueError("Vision challenge code must be exactly six digits.")
    if width < 600 or height < 180:
        raise ValueError("Vision challenge canvas is too small.")
    pixels = bytearray([255] * (width * height * 3))
    scale = 26
    digit_w = 3 * scale
    digit_h = 5 * scale
    gap = 18
    total_w = 6 * digit_w + 5 * gap
    x0 = (width - total_w) // 2
    y0 = (height - digit_h) // 2
    for digit_index, digit in enumerate(code):
        pattern = _DIGITS[digit]
        dx = x0 + digit_index * (digit_w + gap)
        for row, line in enumerate(pattern):
            for col, bit in enumerate(line):
                if bit != "1":
                    continue
                for yy in range(y0 + row * scale, y0 + (row + 1) * scale):
                    start = (yy * width + dx + col * scale) * 3
                    end = (yy * width + dx + (col + 1) * scale) * 3
                    pixels[start:end] = b"\x00" * (end - start)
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
    code = f"{random.SystemRandom().randrange(0, 1_000_000):06d}"
    image = render_digit_challenge_png(code)
    width, height = _validate_png(image)
    image_sha = sha256_bytes(image)
    atomic_write_bytes(output_root / "challenge.png", image)
    provider = _visual_provider(config_path)
    response = provider.call_json(
        purpose="visual",
        system_prompt=(
            "Read the attached image. It contains one large six-digit code. "
            "Return the code as the only item in visible_text. Describe the image briefly and do not guess."
        ),
        user_payload={
            "instruction": "Read the six-digit code from the attached pixels. The code is not present in this text payload.",
            "image_sha256": image_sha,
            "dimensions": {"width": width, "height": height},
        },
        response_contract=VISUAL_OBSERVATION_CONTRACT,
        call_dir=output_root / "model-call",
        images=[image],
    )
    payload = validate_visual_payload(response.payload)
    visible = [item.strip() for item in payload["visible_text"]]
    if visible != [code]:
        raise ProviderProtocolError(
            "Randomized image-only vision challenge failed.",
            details={"expected_code": code, "visible_text": visible, "image_sha256": image_sha},
        )
    result = {
        "schema": "workspace-v7-native-vision-challenge-1",
        "created_utc": utc_now(),
        "status": "PASS",
        "image_sha256": image_sha,
        "image_dimensions": {"width": width, "height": height},
        "model": response.actual_model,
        "response_sha256": response.raw_sha256,
        "code_verified_from_pixels": True,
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
        "deterministic_ground_truth": False,
        "semantic_evidence": True,
    }
    atomic_write_json(output_root / "device-probe-result.json", result)
    return result
