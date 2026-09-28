
import json
import unittest
from pathlib import Path


class V416ConstructionReceiptTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = Path(__file__).resolve().parents[1]
        cls.data = json.loads((cls.root / "EXACT_V416_REPLAY_VALIDATION.json").read_text(encoding="utf-8"))

    def test_exact_v416_zip_hash_is_sealed(self):
        self.assertEqual(
            self.data["source_zip_sha256"],
            "5ad3385b6cd246d5d578232c11965583e678cfe40c95664ba01ee76dbabb6396",
        )

    def test_exact_blocker_is_tokenizer_cache_miss(self):
        self.assertEqual(
            self.data["hermes_preserved_blocker"],
            "tiktoken_o200k_base_cache_miss_after_offline_network_boundary",
        )
        self.assertEqual(self.data["model_calls"], 0)

    def test_cline_runtime_and_workspace_are_preserved(self):
        self.assertEqual(self.data["cline_builtin_spawn"], "RUNTIME_PASS_PRESERVED_EVIDENCE")
        self.assertEqual(self.data["workspace_tests"], 439)
        self.assertTrue(self.data["protected_unchanged"])
        self.assertFalse(self.data["runtime_rerun"])

    def test_tiktoken_contract_is_exact(self):
        t = self.data["tiktoken"]
        self.assertEqual(t["version"], "0.14.0")
        self.assertEqual(
            t["expected_sha256"],
            "446a9538cb6c348e3516120d7c08b09f57c36495e2acfffe59a5bf8b0cfb1a2d",
        )
        self.assertEqual(t["cache_key_sha1_url"], "fb374d419588a4632f3f557e76b4b70aebbca790")


if __name__ == "__main__":
    unittest.main()
