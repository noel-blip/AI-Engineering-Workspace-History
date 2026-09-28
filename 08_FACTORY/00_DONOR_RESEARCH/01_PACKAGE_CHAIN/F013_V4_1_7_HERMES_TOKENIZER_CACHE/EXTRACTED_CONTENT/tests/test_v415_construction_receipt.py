import json
import unittest
from pathlib import Path


class V415ConstructionReceiptTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = Path(__file__).resolve().parents[1]
        cls.data = json.loads((cls.root / "EXACT_V415_REPLAY_VALIDATION.json").read_text(encoding="utf-8"))

    def test_exact_v415_zip_hash_is_sealed(self):
        self.assertEqual(self.data["source_zip_sha256"], "0d271555a968228ef51aec8ff2289fa601789ba4bf5c74b8bbdd0cfbb212612f")

    def test_cline_runtime_is_preserved_pass(self):
        self.assertEqual(self.data["cline_builtin_spawn"], "RUNTIME_PASS_PRESERVED_EVIDENCE")
        self.assertFalse(self.data["runtime_rerun"])

    def test_construction_adapter_is_syntax_valid(self):
        a = self.data["construction_adapter"]
        self.assertTrue(a["donor_unchanged"])
        self.assertFalse(a["literal_backslash_n_in_inserted_block"])
        self.assertTrue(a["ast_parse_pass"])
        self.assertTrue(a["py_compile_pass"])

if __name__ == "__main__":
    unittest.main()
