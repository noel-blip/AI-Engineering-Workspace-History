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
        self.assertIn("local worker is still active", text)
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



if __name__ == "__main__":
    unittest.main()
