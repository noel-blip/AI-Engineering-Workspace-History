import tempfile
import unittest
from pathlib import Path

import factory_v4_1_3_resume as f


PLUGIN_SNIPPET = '''before\n\t\t\t\t\t\t\t\tproviderId,\n\t\t\t\t\t\t\t\tmodelId,\n\t\t\t\t\t\t\t\tcwd,\nafter\n'''


class ClineTests(unittest.TestCase):
    def test_result_shape_accepts_output_text(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td); p = root/'sdk/packages/shared/src'; p.mkdir(parents=True)
            (p/'agent.ts').write_text('export interface AgentRunResult {\n outputText: string;\n iterations: number;\n}\n')
            self.assertEqual(f.cline_result_shape_audit(root)['classification'], 'SOURCE_CONTRACT_PASS')

    def test_result_shape_rejects_text_field_only(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td); p = root/'sdk/packages/shared/src'; p.mkdir(parents=True)
            (p/'agent.ts').write_text('export interface AgentRunResult {\n text: string;\n}\n')
            self.assertEqual(f.cline_result_shape_audit(root)['classification'], 'SOURCE_CONTRACT_FAIL')

    def test_result_shape_rejects_both_fields(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td); p = root/'sdk/packages/shared/src'; p.mkdir(parents=True)
            (p/'agent.ts').write_text('export interface AgentRunResult {\n outputText: string;\n text: string;\n}\n')
            self.assertEqual(f.cline_result_shape_audit(root)['classification'], 'SOURCE_CONTRACT_FAIL')

    def test_patch_adds_exact_two_lines(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td); src=td/'src'; dst=td/'dst'; src.mkdir(); (src/'index.ts').write_text(PLUGIN_SNIPPET)
            e=td/'patch.diff'
            r=f.patch_cline_plugin(src,dst,e)
            self.assertTrue(r['exact_two_line_adapter'])
            self.assertEqual(len(r['added_lines']),2)

    def test_patch_preserves_donor(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td); src=td/'src'; dst=td/'dst'; src.mkdir(); p=src/'index.ts'; p.write_text(PLUGIN_SNIPPET)
            before=p.read_bytes(); f.patch_cline_plugin(src,dst,td/'p.diff')
            self.assertEqual(p.read_bytes(), before)

    def test_patch_rejects_missing_anchor(self):
        with tempfile.TemporaryDirectory() as td:
            td=Path(td); src=td/'src'; dst=td/'dst'; src.mkdir(); (src/'index.ts').write_text('no anchor')
            with self.assertRaises(RuntimeError):
                f.patch_cline_plugin(src,dst,td/'p.diff')

    def test_patch_rejects_duplicate_anchor(self):
        with tempfile.TemporaryDirectory() as td:
            td=Path(td); src=td/'src'; dst=td/'dst'; src.mkdir(); (src/'index.ts').write_text(PLUGIN_SNIPPET+PLUGIN_SNIPPET)
            with self.assertRaises(RuntimeError):
                f.patch_cline_plugin(src,dst,td/'p.diff')

    def test_cline_required_paths_include_agent_contract(self):
        self.assertIn('sdk/packages/shared/src/agent.ts', f.CLINE_REQUIRED_PATHS)

    def test_cline_required_paths_include_agents_squad(self):
        self.assertIn('sdk/examples/plugins/agents-squad/index.ts', f.CLINE_REQUIRED_PATHS)

    def test_basic_canary_is_not_rerun_in_main_policy(self):
        src=Path(f.__file__).read_text(encoding='utf-8')
        self.assertIn('no Cline basic canary rerun', src)
        self.assertNotIn('def cline_canary(', src)


if __name__ == '__main__':
    unittest.main()
