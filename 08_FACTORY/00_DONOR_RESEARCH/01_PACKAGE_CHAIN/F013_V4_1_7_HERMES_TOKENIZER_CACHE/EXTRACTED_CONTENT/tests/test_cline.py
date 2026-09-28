
import tempfile
import unittest
from pathlib import Path

import factory_v4_1_7_tokenizer_cache_closure as f


PLUGIN_SNIPPET = """before
								providerId,
								modelId,
								cwd,
after
"""


def make_cline_contract(root: Path, agent_block: str):
    shared = root / "sdk/packages/shared/src"
    team = root / "sdk/packages/core/src/extensions/tools/team"
    shared.mkdir(parents=True)
    team.mkdir(parents=True)
    (shared / "agent.ts").write_text(agent_block, encoding="utf-8")
    (team / "spawn-agent-tool.ts").write_text(
        "export function createSpawnAgentTool(){} createDelegatedAgent subAgentTools await subAgent.run(input.task)",
        encoding="utf-8",
    )
    (team / "delegated-agent.ts").write_text(
        "export function createDelegatedAgentConfigProvider(){} export function createDelegatedAgent(){} providerId modelId baseUrl",
        encoding="utf-8",
    )


class ClineTests(unittest.TestCase):
    def test_result_shape_accepts_output_text_and_spawn_contract(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            make_cline_contract(
                root,
                "export interface AgentRunResult {\n outputText: string;\n iterations: number;\n}\n",
            )
            self.assertEqual(
                f.cline_result_shape_audit(root)["classification"],
                "SOURCE_CONTRACT_PASS",
            )

    def test_result_shape_rejects_text_field_only(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            make_cline_contract(
                root,
                "export interface AgentRunResult {\n text: string;\n}\n",
            )
            self.assertEqual(
                f.cline_result_shape_audit(root)["classification"],
                "SOURCE_CONTRACT_FAIL",
            )

    def test_result_shape_rejects_both_fields(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            make_cline_contract(
                root,
                "export interface AgentRunResult {\n outputText: string;\n text: string;\n}\n",
            )
            self.assertEqual(
                f.cline_result_shape_audit(root)["classification"],
                "SOURCE_CONTRACT_FAIL",
            )

    def test_result_shape_rejects_missing_spawn_contract(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            shared = root / "sdk/packages/shared/src"
            team = root / "sdk/packages/core/src/extensions/tools/team"
            shared.mkdir(parents=True)
            team.mkdir(parents=True)
            (shared / "agent.ts").write_text(
                "export interface AgentRunResult {\n outputText: string;\n}\n",
                encoding="utf-8",
            )
            (team / "spawn-agent-tool.ts").write_text("missing", encoding="utf-8")
            (team / "delegated-agent.ts").write_text(
                "export function createDelegatedAgentConfigProvider(){} export function createDelegatedAgent(){} providerId modelId baseUrl",
                encoding="utf-8",
            )
            self.assertEqual(
                f.cline_result_shape_audit(root)["classification"],
                "SOURCE_CONTRACT_FAIL",
            )

    def test_patch_adds_exact_two_lines(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            src = td / "src"
            dst = td / "dst"
            src.mkdir()
            (src / "index.ts").write_text(PLUGIN_SNIPPET)
            e = td / "patch.diff"
            r = f.patch_cline_plugin(src, dst, e)
            self.assertTrue(r["exact_two_line_adapter"])
            self.assertEqual(len(r["added_lines"]), 2)

    def test_patch_preserves_donor(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            src = td / "src"
            dst = td / "dst"
            src.mkdir()
            p = src / "index.ts"
            p.write_text(PLUGIN_SNIPPET)
            before = p.read_bytes()
            f.patch_cline_plugin(src, dst, td / "p.diff")
            self.assertEqual(p.read_bytes(), before)

    def test_patch_rejects_missing_anchor(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            src = td / "src"
            dst = td / "dst"
            src.mkdir()
            (src / "index.ts").write_text("no anchor")
            with self.assertRaises(RuntimeError):
                f.patch_cline_plugin(src, dst, td / "p.diff")

    def test_cline_required_paths_include_agent_contract(self):
        self.assertIn("sdk/packages/shared/src/agent.ts", f.CLINE_REQUIRED_PATHS)

    def test_cline_required_paths_include_agents_squad(self):
        self.assertIn("sdk/examples/plugins/agents-squad/index.ts", f.CLINE_REQUIRED_PATHS)

    def test_cline_required_paths_include_builtin_spawn(self):
        self.assertIn(
            "sdk/packages/core/src/extensions/tools/team/spawn-agent-tool.ts",
            f.CLINE_REQUIRED_PATHS,
        )

    def test_cline_required_paths_include_delegated_agent(self):
        self.assertIn(
            "sdk/packages/core/src/extensions/tools/team/delegated-agent.ts",
            f.CLINE_REQUIRED_PATHS,
        )

    def test_basic_canary_and_built_in_spawn_are_not_rerun_in_main_policy(self):
        src = Path(f.__file__).read_text(encoding="utf-8")
        main = src.split("def main()", 1)[1]
        self.assertNotIn("def cline_canary(", src)
        self.assertNotIn("cline_subagent_probe(", main)
        self.assertIn("certify_preserved_v416", main)

    def test_builtin_spawn_probe_is_focused(self):
        src = Path(f.__file__).read_text(encoding="utf-8")
        section = src.split("def cline_subagent_probe", 1)[1].split("def ", 1)[0]
        self.assertIn("createSpawnAgentTool", section)
        self.assertIn('tool_surface": ["read_probe"]', section)
        self.assertIn("maxIterations: 4", section)

    def test_agents_squad_background_runtime_not_rerun(self):
        src = Path(f.__file__).read_text(encoding="utf-8")
        main = src.split("def main()", 1)[1]
        self.assertNotIn("patch_cline_plugin(", main)
        self.assertNotIn("cline_subagent_probe(", main)
        self.assertIn("RUNTIME_PASS_PRESERVED_EVIDENCE", main)

    def test_builtin_spawn_goal_requires_real_child_tool_and_secret(self):
        src = Path(f.__file__).read_text(encoding="utf-8")
        section = src.split("def cline_subagent_probe", 1)[1].split("def ", 1)[0]
        self.assertIn("tool_exec", section)
        self.assertIn("result_secret", section)
        self.assertIn("child_started", section)
        self.assertIn("child_ended", section)


if __name__ == "__main__":
    unittest.main()
