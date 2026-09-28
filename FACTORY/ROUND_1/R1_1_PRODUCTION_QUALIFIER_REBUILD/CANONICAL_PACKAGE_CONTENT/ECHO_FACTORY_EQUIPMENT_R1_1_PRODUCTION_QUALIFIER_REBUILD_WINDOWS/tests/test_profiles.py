import json
import unittest
from pathlib import Path


class ProfileTests(unittest.TestCase):
    def test_simple_profiles_explicitly_disable_thinking(self):
        root=Path(__file__).resolve().parents[1]
        profiles=json.loads((root/"config"/"profiles.json").read_text())
        for name in ["FAST_TINY","FAST_STRUCTURED","TOOL_QUICK","REVIEW","VISION","CONTEXT","COEXIST"]:
            self.assertIs(profiles[name]["think"],False,name)

    def test_fast_profiles_have_bounded_outputs(self):
        root=Path(__file__).resolve().parents[1]
        profiles=json.loads((root/"config"/"profiles.json").read_text())
        self.assertLessEqual(profiles["FAST_TINY"]["num_predict"],32)
        self.assertLessEqual(profiles["FAST_STRUCTURED"]["num_predict"],128)
        self.assertLess(profiles["FAST_TINY"]["soft_limit_seconds"],profiles["FAST_TINY"]["hard_timeout_seconds"])

if __name__ == "__main__": unittest.main()
