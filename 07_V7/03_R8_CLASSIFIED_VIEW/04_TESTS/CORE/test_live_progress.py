from __future__ import annotations

import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from workspace.live_progress import event, model_stream


class LiveProgressTests(unittest.TestCase):
    def test_live_view_is_silent_by_default(self):
        output = io.StringIO()
        with patch.dict(os.environ, {}, clear=True), redirect_stdout(output):
            event("DECIDE", "phase active", "task=test")
        self.assertEqual(output.getvalue(), "")

    def test_live_view_prints_truthful_event_and_writes_jsonl(self):
        with tempfile.TemporaryDirectory() as temp:
            log = Path(temp) / "live.jsonl"
            output = io.StringIO()
            with patch.dict(
                os.environ,
                {"WORKSPACE_LIVE_VIEW": "1", "WORKSPACE_LIVE_LOG": str(log)},
                clear=True,
            ), redirect_stdout(output):
                event(
                    "DECIDE",
                    "bounded evidence loaded",
                    "49 checkpoints; 207 facts; no source mutation",
                    data={"checkpointed_chunks": 49, "fact_count": 207},
                )
                model_stream(
                    purpose="decision",
                    model="qwen2.5-coder:14b",
                    elapsed_seconds=65.0,
                    response_bytes=4096,
                    event_count=120,
                )

            text = output.getvalue()
            self.assertIn("DECIDE", text)
            self.assertIn("49 checkpoints; 207 facts", text)
            self.assertIn("model stream active", text)
            self.assertIn("120 streamed events", text)
            records = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
            self.assertEqual(len(records), 2)
            self.assertEqual(records[0]["data"]["fact_count"], 207)
            self.assertEqual(records[1]["data"]["model"], "qwen2.5-coder:14b")

    def test_live_view_never_requires_or_exposes_hidden_reasoning(self):
        output = io.StringIO()
        with patch.dict(os.environ, {"WORKSPACE_LIVE_VIEW": "1"}, clear=True), redirect_stdout(output):
            event("LOCAL MODEL", "request started", "qwen3.5 / implementation; bounded line edit")
        text = output.getvalue().casefold()
        self.assertNotIn("chain of thought", text)
        self.assertNotIn("hidden reasoning", text)
        self.assertIn("bounded line edit", text)

    def test_construction_view_hides_model_telemetry_and_shows_physical_work(self):
        output = io.StringIO()
        with patch.dict(
            os.environ,
            {"WORKSPACE_LIVE_VIEW": "1", "WORKSPACE_LIVE_STYLE": "construction"},
            clear=True,
        ), patch("workspace.live_progress._LAST_CONSTRUCTION_STAGE", ""), redirect_stdout(output):
            event(
                "DECIDE",
                "bounded evidence loaded",
                "reusing 49 checkpoints and 207 facts",
                data={"checkpointed_chunks": 49, "all_fact_count": 207},
            )
            model_stream(
                purpose="decision",
                model="qwen2.5-coder:14b",
                elapsed_seconds=65.0,
                response_bytes=4096,
                event_count=120,
            )
        text = output.getvalue()
        self.assertIn("DRAWING THE SMALLEST REPAIR PLAN", text)
        self.assertIn("49 saved checkpoints and 207 verified facts", text)
        self.assertIn("matching the verified notes", text)
        self.assertNotIn("qwen2.5", text)
        self.assertNotIn("KiB", text)
        self.assertNotIn("streamed events", text)

    def test_construction_view_explains_real_capacity_stop_in_plain_language(self):
        output = io.StringIO()
        with patch.dict(
            os.environ,
            {"WORKSPACE_LIVE_VIEW": "1", "WORKSPACE_LIVE_STYLE": "construction"},
            clear=True,
        ), redirect_stdout(output):
            event(
                "DECIDE",
                "blocked safely",
                "PROVIDER_PROTOCOL: Provider request exceeds the configured byte boundary.",
                data={
                    "verdict": "BLOCKED_PROVIDER_PROTOCOL",
                    "code": "PROVIDER_PROTOCOL",
                    "details": {
                        "kind": "request_too_large",
                        "request_bytes": 14851,
                        "max_request_bytes": 14336,
                    },
                },
            )
        text = output.getvalue()
        self.assertIn("515 bytes larger", text)
        self.assertIn("Echo Music is untouched", text)
        self.assertNotIn("PROVIDER_PROTOCOL", text)


    def test_construction_view_prints_exact_independent_review_finding(self):
        output = io.StringIO()
        with patch.dict(
            os.environ,
            {"WORKSPACE_LIVE_VIEW": "1", "WORKSPACE_LIVE_STYLE": "construction"},
            clear=True,
        ), redirect_stdout(output):
            event(
                "DECIDE",
                "blocked safely",
                "DESKTOP_VERIFICATION: Independent review blocked the candidate.",
                data={
                    "verdict": "FAILED_DESKTOP_VERIFICATION",
                    "code": "DESKTOP_VERIFICATION",
                    "details": {
                        "findings": [{
                            "code": "UNSAFE_STATE_CHANGE",
                            "path": "app/src/main/kotlin/com/music/echo/utils/EmbeddedArtworkFetcher.kt",
                            "description": "A hypothetical risk was reported without an observed defect.",
                            "fact_id": "82fac14678daeedc6ef5",
                        }],
                    },
                },
            )
        text = output.getvalue()
        self.assertIn("Inspector finding(s):", text)
        self.assertIn("UNSAFE_STATE_CHANGE", text)
        self.assertIn("EmbeddedArtworkFetcher.kt", text)
        self.assertIn("hypothetical risk", text)
        self.assertIn("Echo Music is untouched", text)

    def test_construction_view_explains_speculative_review_archival(self):
        output = io.StringIO()
        with patch.dict(
            os.environ,
            {"WORKSPACE_LIVE_VIEW": "1", "WORKSPACE_LIVE_STYLE": "construction"},
            clear=True,
        ), redirect_stdout(output):
            event(
                "REVIEW",
                "speculative review archived",
                "exact hypothetical review preserved",
                data={"checkpointed_chunks": 49, "fact_count": 207},
            )
        text = output.getvalue()
        self.assertIn("hypothetical risk claim was archived", text)
        self.assertIn("checkpoints", text)

    def test_construction_view_explains_candidate_only_review_surface(self):
        output = io.StringIO()
        with patch.dict(
            os.environ,
            {"WORKSPACE_LIVE_VIEW": "1", "WORKSPACE_LIVE_STYLE": "construction"},
            clear=True,
        ), redirect_stdout(output):
            event(
                "REVIEW",
                "review surface sealed",
                "candidate-only review surface",
                data={
                    "semantic_review_paths": ["app/src/main/kotlin/com/music/echo/MainActivity.kt"],
                    "adopted_context_paths": [
                        "app/src/main/kotlin/com/music/echo/App.kt",
                        "app/src/main/kotlin/com/music/echo/eq/audio/CustomEqualizerAudioProcessor.kt",
                        "app/src/main/kotlin/com/music/echo/utils/EmbeddedArtworkFetcher.kt",
                    ],
                },
            )
        text = output.getvalue()
        self.assertIn("1 candidate-authored repair piece", text)
        self.assertIn("3 KEEP piece", text)
        self.assertIn("cannot be re-litigated", text)

    def test_construction_view_explains_repeated_speculative_review_archival(self):
        output = io.StringIO()
        with patch.dict(
            os.environ,
            {"WORKSPACE_LIVE_VIEW": "1", "WORKSPACE_LIVE_STYLE": "construction"},
            clear=True,
        ), redirect_stdout(output):
            event(
                "REVIEW",
                "repeated speculative review archived",
                "both invalid responses archived",
                data={"checkpointed_chunks": 49, "fact_count": 207},
            )
        text = output.getvalue()
        self.assertIn("Both hypothetical inspector drafts", text)
        self.assertIn("49 checkpoints", text)
        self.assertIn("207 facts", text)

    def test_construction_view_shows_four_piece_checklist_and_real_checkpoint_count(self):
        output = io.StringIO()
        required = [
            "app/App.kt",
            "app/MainActivity.kt",
            "app/CustomEqualizerAudioProcessor.kt",
            "app/EmbeddedArtworkFetcher.kt",
        ]
        with patch.dict(
            os.environ,
            {"WORKSPACE_LIVE_VIEW": "1", "WORKSPACE_LIVE_STYLE": "construction"},
            clear=True,
        ), patch("workspace.live_progress._LAST_CONSTRUCTION_STAGE", ""), redirect_stdout(output):
            event(
                "DECIDE",
                "bounded evidence loaded",
                "reusing durable evidence",
                data={"checkpointed_chunks": 49, "all_fact_count": 207},
            )
            event(
                "DECIDE",
                "target plan validated",
                "four exact targets",
                data={
                    "target_paths": required,
                    "required_target_paths": required,
                    "adopt_paths": [required[0], required[2], required[3]],
                    "modify_paths": [required[1]],
                },
            )
        text = output.getvalue()
        self.assertIn("49 saved checkpoints and 207 verified facts", text)
        self.assertIn("4/4 owner-mandated app pieces", text)
        self.assertIn("[REPAIR] MainActivity.kt", text)
        self.assertIn("[KEEP] EmbeddedArtworkFetcher.kt", text)

    def test_construction_stream_is_throttled_and_rotates_plain_work_messages(self):
        output = io.StringIO()
        with patch.dict(
            os.environ,
            {"WORKSPACE_LIVE_VIEW": "1", "WORKSPACE_LIVE_STYLE": "construction"},
            clear=True,
        ), patch("workspace.live_progress._CONSTRUCTION_STREAM_LAST", {}), patch(
            "workspace.live_progress._CONSTRUCTION_STREAM_TICK", {}
        ), redirect_stdout(output):
            model_stream(
                purpose="decision", model="qwen", elapsed_seconds=5,
                response_bytes=100, event_count=2,
            )
            model_stream(
                purpose="decision", model="qwen", elapsed_seconds=10,
                response_bytes=200, event_count=4,
            )
            model_stream(
                purpose="decision", model="qwen", elapsed_seconds=36,
                response_bytes=300, event_count=6,
            )
        text = output.getvalue()
        self.assertEqual(text.count("elapsed)"), 2)
        self.assertIn("matching the verified notes", text)
        self.assertIn("MainActivity.kt receives only", text)
        self.assertNotIn("streamed events", text)
        self.assertNotIn("qwen", text)


if __name__ == "__main__":
    unittest.main()
