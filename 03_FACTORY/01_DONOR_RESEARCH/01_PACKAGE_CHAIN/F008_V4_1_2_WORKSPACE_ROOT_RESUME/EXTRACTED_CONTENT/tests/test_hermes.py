import tempfile
import unittest
from pathlib import Path

import factory_v4_1_2_resume as f


class HermesTests(unittest.TestCase):
    def test_sparse_patterns_include_root_python(self):
        self.assertIn('/*.py', f.HERMES_SPARSE_PATTERNS)

    def test_sparse_patterns_include_tools(self):
        self.assertIn('/tools/**', f.HERMES_SPARSE_PATTERNS)

    def test_sparse_patterns_include_agent(self):
        self.assertIn('/agent/**', f.HERMES_SPARSE_PATTERNS)

    def test_sparse_patterns_include_hermes_cli(self):
        self.assertIn('/hermes_cli/**', f.HERMES_SPARSE_PATTERNS)

    def test_sparse_patterns_include_probe(self):
        self.assertIn('/evals/delegation_group_schema/**', f.HERMES_SPARSE_PATTERNS)

    def test_required_paths_include_model_tools(self):
        self.assertIn('model_tools.py', f.HERMES_REQUIRED_PATHS)

    def test_required_paths_include_delegate_tool(self):
        self.assertIn('tools/delegate_tool.py', f.HERMES_REQUIRED_PATHS)

    def test_required_paths_include_probe(self):
        self.assertIn('evals/delegation_group_schema/probe.py', f.HERMES_REQUIRED_PATHS)

    def test_module_not_found_parser(self):
        s="Traceback\nModuleNotFoundError: No module named 'yaml'\n"
        self.assertEqual(f._module_not_found(s),'yaml')

    def test_module_not_found_parser_nested_returns_root(self):
        s="ModuleNotFoundError: No module named 'ruamel.yaml'"
        self.assertEqual(f._module_not_found(s),'ruamel')

    def test_unknown_dependency_not_allowlisted(self):
        self.assertNotIn('totally_unknown_package', f.HERMES_DEPENDENCY_ALLOWLIST)

    def test_allowlist_maps_yaml_exactly(self):
        self.assertEqual(f.HERMES_DEPENDENCY_ALLOWLIST['yaml'], 'pyyaml==6.0.3')

    def test_incomplete_checkout_detection(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td); (root/'model_tools.py').write_text('')
            self.assertFalse(f.paths_present(root, f.HERMES_REQUIRED_PATHS))


if __name__ == '__main__':
    unittest.main()
