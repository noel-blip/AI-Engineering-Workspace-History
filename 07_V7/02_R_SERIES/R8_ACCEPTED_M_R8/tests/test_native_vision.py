from __future__ import annotations

import base64
import json
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from workspace.providers import OllamaProvider


class _VisionFixtureHandler(BaseHTTPRequestHandler):
    response_model = "vision-model"
    response_payload = {
        "summary": "Echo Music screen",
        "visible_text": ["Echo"],
        "visible_elements": ["album artwork"],
        "uncertainties": [],
        "confidence": 92,
    }
    last_request = None

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        type(self).last_request = json.loads(self.rfile.read(length).decode("utf-8"))
        content = json.dumps(type(self).response_payload)
        events = [
            {
                "model": type(self).response_model,
                "done": True,
                "message": {"role": "assistant", "content": content},
                "prompt_eval_count": 1,
                "eval_count": 1,
            }
        ]
        body = b"".join((json.dumps(event) + "\n").encode("utf-8") for event in events)
        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format, *args):
        return


VISUAL_CONTRACT = {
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
    "array_max_items": {"visible_text": 64, "visible_elements": 64, "uncertainties": 32},
}


class NativeVisionProviderTests(unittest.TestCase):
    def _serve(self):
        _VisionFixtureHandler.last_request = None
        server = ThreadingHTTPServer(("127.0.0.1", 0), _VisionFixtureHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        return server

    def test_actual_png_bytes_are_base64_attached_to_user_message(self):
        server = self._serve()
        try:
            provider = OllamaProvider(
                "local", f"http://127.0.0.1:{server.server_port}", {"visual": "vision-model"}
            )
            image = b"\x89PNG\r\n\x1a\nactual-png-bytes"
            with tempfile.TemporaryDirectory() as temp:
                provider.call_json(
                    purpose="visual",
                    system_prompt="Observe the attached image.",
                    user_payload={"screenshot_sha256": "a" * 64},
                    response_contract=VISUAL_CONTRACT,
                    call_dir=Path(temp),
                    images=[image],
                )
            request = _VisionFixtureHandler.last_request
            user_message = request["messages"][1]
            self.assertEqual(user_message["images"], [base64.b64encode(image).decode("ascii")])
            self.assertEqual(request["options"]["num_ctx"], 8192)
            self.assertEqual(request["options"]["num_predict"], 384)
        finally:
            server.shutdown()
            server.server_close()

    def test_text_only_request_does_not_gain_images_field(self):
        server = self._serve()
        try:
            provider = OllamaProvider(
                "local", f"http://127.0.0.1:{server.server_port}", {"visual": "vision-model"}
            )
            with tempfile.TemporaryDirectory() as temp:
                provider.call_json(
                    purpose="visual",
                    system_prompt="Return the object.",
                    user_payload={},
                    response_contract=VISUAL_CONTRACT,
                    call_dir=Path(temp),
                )
            self.assertNotIn("images", _VisionFixtureHandler.last_request["messages"][1])
        finally:
            server.shutdown()
            server.server_close()

    def test_visual_request_records_image_manifest_without_changing_image_bytes(self):
        server = self._serve()
        try:
            provider = OllamaProvider(
                "local", f"http://127.0.0.1:{server.server_port}", {"visual": "vision-model"}
            )
            image = b"\x89PNG\r\n\x1a\nmanifest-test"
            with tempfile.TemporaryDirectory() as temp:
                call_dir = Path(temp)
                provider.call_json(
                    purpose="visual",
                    system_prompt="Observe.",
                    user_payload={},
                    response_contract=VISUAL_CONTRACT,
                    call_dir=call_dir,
                    images=[image],
                )
                manifest = json.loads((call_dir / "image-input-manifest.json").read_text("utf-8"))
            self.assertEqual(manifest["image_count"], 1)
            self.assertEqual(manifest["images"][0]["bytes"], len(image))
            self.assertEqual(
                base64.b64decode(_VisionFixtureHandler.last_request["messages"][1]["images"][0]),
                image,
            )
        finally:
            server.shutdown()
            server.server_close()


class VisualEvidenceModuleTests(unittest.TestCase):
    def test_visual_contract_is_closed_and_confidence_is_bounded(self):
        from workspace.visual_evidence import VISUAL_OBSERVATION_CONTRACT, validate_visual_payload

        self.assertEqual(set(VISUAL_OBSERVATION_CONTRACT["required"]), set(VISUAL_OBSERVATION_CONTRACT["allowed"]))
        valid = {
            "summary": "Player screen",
            "visible_text": ["Alone Again"],
            "visible_elements": ["cover artwork"],
            "uncertainties": [],
            "confidence": 88,
        }
        self.assertEqual(validate_visual_payload(valid), valid)
        for bad in (-1, 101):
            invalid = dict(valid, confidence=bad)
            with self.assertRaises(Exception):
                validate_visual_payload(invalid)


    def test_visual_observation_contract_is_small_enough_for_bounded_device_probe(self):
        from workspace.visual_evidence import VISUAL_OBSERVATION_CONTRACT

        self.assertEqual(VISUAL_OBSERVATION_CONTRACT["string_max_lengths"]["summary"], 120)
        self.assertEqual(VISUAL_OBSERVATION_CONTRACT["array_max_items"], {
            "visible_text": 4,
            "visible_elements": 4,
            "uncertainties": 2,
        })
        self.assertEqual(VISUAL_OBSERVATION_CONTRACT["array_items"]["visible_text"]["max_length"], 64)
        self.assertEqual(VISUAL_OBSERVATION_CONTRACT["array_items"]["visible_elements"]["max_length"], 72)
        self.assertEqual(VISUAL_OBSERVATION_CONTRACT["array_items"]["uncertainties"]["max_length"], 72)

    def test_compact_contract_root_string_maximum_is_enforced_in_schema_and_validation(self):
        from workspace.providers import _response_contract_json_schema, _validate_response_contract

        contract = {
            "required": ["summary"],
            "allowed": ["summary"],
            "types": {"summary": "string"},
            "string_max_lengths": {"summary": 5},
        }
        schema = _response_contract_json_schema(contract)
        self.assertEqual(schema["properties"]["summary"]["maxLength"], 5)
        _validate_response_contract({"summary": "12345"}, contract)
        with self.assertRaises(Exception):
            _validate_response_contract({"summary": "123456"}, contract)

    def test_rendered_spatial_challenge_png_is_valid_and_contains_no_answer_text(self):
        import struct
        import zlib

        from workspace.device_verify import _validate_png
        from workspace.visual_evidence import render_spatial_challenge_png

        png = render_spatial_challenge_png(
            position="TOP_RIGHT",
            color="BLUE",
            bar_count="THREE",
            bar_orientation="VERTICAL",
        )
        width, height = _validate_png(png)
        self.assertEqual((width, height), (800, 520))
        for secret in (b"TOP_RIGHT", b"BLUE", b"THREE", b"VERTICAL"):
            self.assertNotIn(secret, png)

        # The renderer intentionally uses filter type 0 on every row. Decode the
        # IDAT stream so this test proves the visual attributes exist in pixels.
        cursor = 8
        idat = bytearray()
        while cursor < len(png):
            length = struct.unpack(">I", png[cursor:cursor + 4])[0]
            kind = png[cursor + 4:cursor + 8]
            data = png[cursor + 8:cursor + 8 + length]
            cursor += 12 + length
            if kind == b"IDAT":
                idat.extend(data)
            if kind == b"IEND":
                break
        raw = zlib.decompress(bytes(idat))
        stride = width * 3 + 1
        def pixel(x, y):
            row = raw[y * stride:(y + 1) * stride]
            self.assertEqual(row[0], 0)
            start = 1 + x * 3
            return tuple(row[start:start + 3])

        self.assertEqual(pixel(670, 100), (32, 96, 224))  # blue target square
        self.assertEqual(pixel(100, 100), (255, 255, 255))
        self.assertEqual(pixel(360, 260), (0, 0, 0))      # first vertical bar
        self.assertEqual(pixel(400, 260), (0, 0, 0))      # second vertical bar
        self.assertEqual(pixel(440, 260), (0, 0, 0))      # third vertical bar
        self.assertEqual(pixel(480, 260), (255, 255, 255))

    def test_spatial_challenge_contract_is_closed_and_uses_only_visual_attributes(self):
        from workspace.visual_evidence import VISUAL_CHALLENGE_CONTRACT

        self.assertEqual(
            set(VISUAL_CHALLENGE_CONTRACT["required"]),
            set(VISUAL_CHALLENGE_CONTRACT["allowed"]),
        )
        self.assertEqual(
            VISUAL_CHALLENGE_CONTRACT["string_enums"]["target_position"],
            ["TOP_LEFT", "TOP_RIGHT", "BOTTOM_LEFT", "BOTTOM_RIGHT"],
        )
        self.assertEqual(
            VISUAL_CHALLENGE_CONTRACT["string_enums"]["target_color"],
            ["RED", "GREEN", "BLUE"],
        )
        self.assertEqual(
            VISUAL_CHALLENGE_CONTRACT["string_enums"]["bar_count"],
            ["ONE", "TWO", "THREE", "FOUR"],
        )
        self.assertEqual(
            VISUAL_CHALLENGE_CONTRACT["string_enums"]["bar_orientation"],
            ["VERTICAL", "HORIZONTAL"],
        )

    def test_structured_observation_preserves_screenshot_provenance(self):
        from workspace.visual_evidence import build_visual_observation

        class FakeProvider:
            def call_json(self, **kwargs):
                self.kwargs = kwargs
                class R:
                    provider_id = "fake"
                    requested_model = "vision"
                    actual_model = "vision"
                    raw_sha256 = "b" * 64
                    payload = {
                        "summary": "screen",
                        "visible_text": [],
                        "visible_elements": ["toolbar"],
                        "uncertainties": ["small text unclear"],
                        "confidence": 70,
                    }
                return R()

        provider = FakeProvider()
        image = b"image-bytes"
        with tempfile.TemporaryDirectory() as temp:
            result = build_visual_observation(
                provider=provider,
                image_bytes=image,
                screenshot_sha256=__import__("hashlib").sha256(image).hexdigest(),
                width=1080,
                height=2400,
                deterministic_context={"foreground": "iad1tya.echo.music.debug"},
                call_dir=Path(temp),
            )
        self.assertEqual(result["screenshot_sha256"], __import__("hashlib").sha256(image).hexdigest())
        self.assertEqual(result["dimensions"], {"width": 1080, "height": 2400})
        self.assertFalse(result["deterministic_ground_truth"])
        self.assertEqual(provider.kwargs["images"], [image])

    def test_visual_model_cannot_be_routed_to_non_ollama_provider(self):
        from workspace.configuration import build_provider_router

        config = {
            "providers": [{
                "id": "vision",
                "type": "ollama",
                "base_url": "http://127.0.0.1:11434",
                "models": {"visual": "qwen3.5:9b-q4_K_M"},
            }],
            "routes": {
                "selection": ["vision"],
                "facts": ["vision"],
                "decision": ["vision"],
                "implementation": ["vision"],
                "review": ["vision"],
                "visual": ["vision"],
            },
        }
        with self.assertRaises(Exception):
            build_provider_router(config)

    def test_optional_visual_route_is_accepted_without_breaking_legacy_required_routes(self):
        from workspace.configuration import build_provider_router

        config = {
            "providers": [
                {
                    "id": "analysis",
                    "type": "ollama",
                    "base_url": "http://127.0.0.1:11434",
                    "models": {
                        "selection": "analysis-model",
                        "facts": "analysis-model",
                        "decision": "analysis-model",
                        "review": "analysis-model",
                    },
                    "high_risk_allowed": True,
                    "allow_sensitive_payload": True,
                },
                {
                    "id": "implementation",
                    "type": "ollama",
                    "base_url": "http://127.0.0.1:11434",
                    "models": {
                        "implementation": "implementation-model",
                        "visual": "vision-model",
                    },
                    "high_risk_allowed": True,
                    "allow_sensitive_payload": True,
                },
            ],
            "routes": {
                "selection": ["analysis"],
                "facts": ["analysis"],
                "decision": ["analysis"],
                "implementation": ["implementation"],
                "review": ["analysis"],
                "visual": ["implementation"],
            },
        }
        router = build_provider_router(config)
        self.assertEqual(router.routes["visual"], ["implementation"])
        self.assertEqual(router.providers["implementation"].model_for("visual"), "vision-model")

    def test_device_probe_requires_exactly_one_authorized_device_before_image_call(self):
        from workspace.visual_evidence import run_native_vision_device_probe
        from workspace.errors import VerificationError

        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaises(VerificationError):
                run_native_vision_device_probe(
                    config_path=Path(temp) / "missing.json",
                    output_dir=Path(temp) / "out",
                    adb_path=Path(temp) / "missing-adb",
                )


if __name__ == "__main__":
    unittest.main()

class NativeVisionCliTests(unittest.TestCase):
    def test_cli_exposes_randomized_and_real_device_visual_probes(self):
        from workspace.cli import build_parser

        parser = build_parser()
        args = parser.parse_args(["validate-native-vision", "--config", "c.json", "--output-dir", "out"])
        self.assertEqual(args.command, "validate-native-vision")
        args = parser.parse_args(["native-vision-device-probe", "--config", "c.json", "--output-dir", "out"])
        self.assertEqual(args.command, "native-vision-device-probe")
