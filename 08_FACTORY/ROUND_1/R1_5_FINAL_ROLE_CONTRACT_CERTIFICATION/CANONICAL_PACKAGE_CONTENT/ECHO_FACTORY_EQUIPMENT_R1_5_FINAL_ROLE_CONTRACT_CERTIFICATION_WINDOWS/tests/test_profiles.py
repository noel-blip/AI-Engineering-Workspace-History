import json
import unittest
from pathlib import Path


class ProfileTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path(__file__).resolve().parents[1]
        cls.profiles = json.loads((root / "config" / "profiles.json").read_text())

    def test_fast_paths_explicitly_disable_thinking(self):
        for name in ["FAST_TINY", "FAST_STRUCTURED", "TOOL_QUICK", "INVESTIGATE", "BOUNDED_EDIT", "REVIEW", "VISION", "CONTEXT", "COEXIST"]:
            self.assertIs(self.profiles[name]["think"], False, name)

    def test_deep_tasks_preserve_thinking_capability(self):
        for name in ["INVESTIGATE", "BOUNDED_EDIT", "REVIEW"]:
            self.assertIs(self.profiles[name]["deep_think"], True, name)
            self.assertGreater(self.profiles[name]["deep_hard_timeout_seconds"], self.profiles[name]["deep_soft_limit_seconds"])

    def test_fast_profiles_have_bounded_outputs(self):
        self.assertLessEqual(self.profiles["FAST_TINY"]["num_predict"], 32)
        self.assertLessEqual(self.profiles["FAST_STRUCTURED"]["num_predict"], 128)
        self.assertLess(self.profiles["FAST_TINY"]["soft_limit_seconds"], self.profiles["FAST_TINY"]["hard_timeout_seconds"])

    def test_memory_pressure_is_production_bounded(self):
        for name, p in self.profiles.items():
            self.assertLessEqual(p["memory_abort_percent"], 95, name)
            self.assertGreaterEqual(p["memory_abort_min_available_bytes"], 512 * 1024**2, name)

    def test_context_tiers_do_not_fake_full_score(self):
        tiers = self.profiles["CONTEXT"]["tiers"]
        self.assertEqual([x["coverage_score"] for x in tiers], [33, 67, 100])


if __name__ == "__main__":
    unittest.main()
