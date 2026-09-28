import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from qualifier.console import OperatorConsole
from qualifier.ollama import OllamaClient


class MemoryStabilityTests(unittest.TestCase):
    def test_one_shot_83_percent_does_not_pass_and_three_clean_samples_are_required(self):
        gib = 1024**3
        samples = [
            {"load_percent": 83, "avail_phys": int(2.8*gib)},
            {"load_percent": 74, "avail_phys": int(4.0*gib)},
            {"load_percent": 74, "avail_phys": int(4.1*gib)},
            {"load_percent": 74, "avail_phys": int(4.2*gib)},
        ]
        with tempfile.TemporaryDirectory() as td:
            client = OllamaClient("http://127.0.0.1:11434", OperatorConsole(), Path(td))
            with patch("qualifier.ollama.memory_snapshot", side_effect=samples), patch("qualifier.ollama.time.sleep", return_value=None):
                result = client.wait_memory_stable(
                    max_load_percent=75,
                    min_available_bytes=int(3.5*gib),
                    stable_samples=3,
                    sample_interval_s=0.001,
                    timeout_s=5,
                )
        self.assertTrue(result["recovered"])
        self.assertEqual(len(result["samples"]), 4)
        self.assertEqual(result["samples"][0]["load_percent"], 83)
        self.assertEqual(result["memory"]["load_percent"], 74)


if __name__ == "__main__":
    unittest.main()
