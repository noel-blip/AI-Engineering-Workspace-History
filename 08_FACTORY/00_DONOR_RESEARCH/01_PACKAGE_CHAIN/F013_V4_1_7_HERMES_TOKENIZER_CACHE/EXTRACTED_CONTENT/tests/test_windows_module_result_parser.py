import unittest
import factory_v4_1_7_tokenizer_cache_closure as f
GOOD = "MODULE RESULT: test_ok.py tests=3 returncode=0 duration=0.123s timed_out=false"
BAD = "MODULE RESULT: test_bad.py tests=1 returncode=1 duration=0.184s timed_out=false"
TIMEOUT = "MODULE RESULT: test_slow.py tests=0 returncode=1 duration=5.000s timed_out=true"
class WindowsModuleResultParserTests(unittest.TestCase):
    def test_lf(self):
        rows=f._module_results(GOOD+"\n"+BAD+"\n"); self.assertEqual(len(rows),2); self.assertEqual(rows[1]["returncode"],1)
    def test_crlf(self):
        rows=f._module_results(GOOD+"\r\n"+BAD+"\r\n"); self.assertEqual(len(rows),2); self.assertEqual(rows[1]["name"],"test_bad.py")
    def test_mixed_endings(self):
        rows=f._module_results(GOOD+"\r\n"+BAD+"\n"+TIMEOUT+"\r\n"); self.assertEqual(len(rows),3); self.assertTrue(rows[-1]["timed_out"])
    def test_whitespace(self):
        rows=f._module_results("\r\n  "+GOOD+"  \r\n"); self.assertEqual(len(rows),1)
    def test_non_module_lines_ignored(self):
        self.assertEqual(f._module_results("FAILED (modules=1)\r\nFailed modules: test_bad.py\r\n"),[])
    def test_source_is_line_ending_neutral(self):
        import inspect
        src=inspect.getsource(f._module_results); self.assertIn("splitlines()",src); self.assertIn("fullmatch",src); self.assertNotIn("re.MULTILINE",src)
if __name__ == "__main__": unittest.main()
