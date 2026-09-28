import tempfile
import unittest
from pathlib import Path

from qualifier.resources import ResourceSampler


class ResourceSummaryTests(unittest.TestCase):
    def test_ollama_vram_allocation_is_summarized_when_ps_reports_it(self):
        with tempfile.TemporaryDirectory() as td:
            sampler = ResourceSampler(Path(td)/"r.jsonl", Path(td))
            sampler.samples = [
                {"memory":{"load_percent":50,"avail_phys":4_000_000_000},"cpu_percent":20,"ollama_ps":{"models":[{"size_vram":123456789}]}},
                {"memory":{"load_percent":55,"avail_phys":3_500_000_000},"cpu_percent":30,"ollama_ps":{"models":[{"size_vram":234567890}]}},
            ]
            out = sampler.stop()
        self.assertTrue(out["ollama_gpu_allocation_observed"])
        self.assertEqual(out["max_ollama_size_vram_bytes"], 234567890)


if __name__ == "__main__": unittest.main()
