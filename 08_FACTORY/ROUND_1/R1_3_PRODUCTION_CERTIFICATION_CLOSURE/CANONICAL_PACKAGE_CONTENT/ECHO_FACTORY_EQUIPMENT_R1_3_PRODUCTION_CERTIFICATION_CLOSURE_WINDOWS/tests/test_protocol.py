import unittest

from qualifier.protocol import ToolProtocolError, parse_tool_calls

ALLOWED = {"list_files", "read_file", "search_text", "write_file", "run_tests"}


class ProtocolTests(unittest.TestCase):
    def test_native(self):
        msg = {"tool_calls": [{"function": {"name": "list_files", "arguments": {}}}], "content": ""}
        calls, info = parse_tool_calls(msg, ALLOWED)
        self.assertEqual(calls[0].name, "list_files")
        self.assertEqual(info["adapter"], "native")

    def test_qwen_xml(self):
        msg = {"content": '<tool_call>{"name":"read_file","arguments":{"path":"src/a.py"}}</tool_call>'}
        calls, info = parse_tool_calls(msg, ALLOWED)
        self.assertEqual(calls[0].name, "read_file")
        self.assertEqual(info["adapter"], "qwen_xml")

    def test_qwen_bare_json(self):
        msg = {"content": '{"name":"search_text","arguments":{"query":"LOYALTY_RATE"}}'}
        calls, info = parse_tool_calls(msg, ALLOWED)
        self.assertEqual(calls[0].name, "search_text")
        self.assertEqual(info["adapter"], "bare_json")

    def test_qwen_fenced_json_closure(self):
        msg = {"content": '```json\n{"name":"read_file","arguments":{"path":"src/config.py"}}\n```'}
        calls, info = parse_tool_calls(msg, ALLOWED)
        self.assertEqual(calls[0].name, "read_file")
        self.assertEqual(calls[0].arguments["path"], "src/config.py")
        self.assertEqual(info["adapter"], "fenced_json")

    def test_fenced_json_with_prose_is_not_executed(self):
        msg = {"content": 'I suggest this:\n```json\n{"name":"read_file","arguments":{"path":"src/config.py"}}\n```'}
        calls, info = parse_tool_calls(msg, ALLOWED)
        self.assertEqual(calls, [])

    def test_mistral_args(self):
        msg = {"content": '[TOOL_CALLS]read_file[ARGS]{"path":"REQUIREMENTS.md"}'}
        calls, info = parse_tool_calls(msg, ALLOWED)
        self.assertEqual(calls[0].name, "read_file")
        self.assertEqual(info["adapter"], "mistral_args")

    def test_unknown_tool_is_rejected(self):
        msg = {"content": '{"name":"delete_everything","arguments":{}}'}
        with self.assertRaises(ToolProtocolError):
            parse_tool_calls(msg, ALLOWED)


if __name__ == "__main__":
    unittest.main()
