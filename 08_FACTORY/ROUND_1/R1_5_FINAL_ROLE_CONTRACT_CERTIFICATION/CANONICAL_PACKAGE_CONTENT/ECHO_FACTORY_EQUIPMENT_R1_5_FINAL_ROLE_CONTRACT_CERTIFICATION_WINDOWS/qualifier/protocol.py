from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any


@dataclass
class ParsedToolCall:
    name: str
    arguments: dict[str, Any]
    source: str
    raw: Any


class ToolProtocolError(ValueError):
    pass


def _validate_call(name: Any, arguments: Any, allowed: set[str]) -> ParsedToolCall:
    if not isinstance(name, str) or not name:
        raise ToolProtocolError("tool name is missing")
    if name not in allowed:
        raise ToolProtocolError(f"unknown tool: {name}")
    if arguments is None:
        arguments = {}
    if isinstance(arguments, str):
        try:
            arguments = json.loads(arguments)
        except Exception as exc:
            raise ToolProtocolError(f"arguments are not valid JSON: {exc}") from exc
    if not isinstance(arguments, dict):
        raise ToolProtocolError("tool arguments must be a JSON object")
    return ParsedToolCall(name=name, arguments=arguments, source="unknown", raw=None)


def _native_calls(message: dict[str, Any], allowed: set[str]) -> list[ParsedToolCall]:
    out: list[ParsedToolCall] = []
    for item in message.get("tool_calls") or []:
        fn = item.get("function") or {}
        parsed = _validate_call(fn.get("name"), fn.get("arguments"), allowed)
        parsed.source = "native"
        parsed.raw = item
        out.append(parsed)
    return out


def _decode_json_from(text: str, pos: int) -> tuple[Any, int] | None:
    decoder = json.JSONDecoder()
    while pos < len(text) and text[pos].isspace():
        pos += 1
    try:
        obj, end = decoder.raw_decode(text[pos:])
        return obj, pos + end
    except Exception:
        return None


def _qwen_xml_calls(text: str, allowed: set[str]) -> list[ParsedToolCall]:
    out: list[ParsedToolCall] = []
    for match in re.finditer(r"<tool_call>\s*(.*?)\s*</tool_call>", text, flags=re.S | re.I):
        body = match.group(1).strip()
        try:
            obj = json.loads(body)
        except Exception as exc:
            raise ToolProtocolError(f"invalid <tool_call> JSON: {exc}") from exc
        parsed = _validate_call(obj.get("name"), obj.get("arguments"), allowed)
        parsed.source = "qwen_xml"
        parsed.raw = body
        out.append(parsed)
    return out


def _mistral_calls(text: str, allowed: set[str]) -> list[ParsedToolCall]:
    cleaned = text.strip()
    if cleaned.startswith("[TOOL_CALLS]"):
        cleaned = cleaned[len("[TOOL_CALLS]"):]
    out: list[ParsedToolCall] = []
    pos = 0
    pattern = re.compile(r"([A-Za-z_][A-Za-z0-9_]*)\[ARGS\]")
    while True:
        m = pattern.search(cleaned, pos)
        if not m:
            break
        decoded = _decode_json_from(cleaned, m.end())
        if decoded is None:
            raise ToolProtocolError(f"invalid JSON arguments after {m.group(1)}[ARGS]")
        args, end = decoded
        parsed = _validate_call(m.group(1), args, allowed)
        parsed.source = "mistral_args"
        parsed.raw = cleaned[m.start():end]
        out.append(parsed)
        pos = end
    return out



def _fenced_json_call(text: str, allowed: set[str]) -> list[ParsedToolCall]:
    """Accept one exact Markdown JSON code fence containing a single tool-call object.

    This is intentionally strict: no prose before/after the fence and no fuzzy JSON
    extraction. It closes the Qwen2.5-Coder dialect observed in R1.1 without turning
    arbitrary assistant text into executable commands.
    """
    stripped = text.strip()
    m = re.fullmatch(r"```(?:json)?\s*(\{.*\})\s*```", stripped, flags=re.S | re.I)
    if not m:
        return []
    try:
        obj = json.loads(m.group(1))
    except Exception as exc:
        raise ToolProtocolError(f"invalid fenced tool-call JSON: {exc}") from exc
    if not isinstance(obj, dict) or "name" not in obj or "arguments" not in obj:
        return []
    parsed = _validate_call(obj.get("name"), obj.get("arguments"), allowed)
    parsed.source = "fenced_json"
    parsed.raw = obj
    return [parsed]

def _bare_json_call(text: str, allowed: set[str]) -> list[ParsedToolCall]:
    stripped = text.strip()
    if not stripped.startswith("{"):
        return []
    try:
        obj = json.loads(stripped)
    except Exception:
        return []
    if not isinstance(obj, dict) or "name" not in obj or "arguments" not in obj:
        return []
    parsed = _validate_call(obj.get("name"), obj.get("arguments"), allowed)
    parsed.source = "bare_json"
    parsed.raw = obj
    return [parsed]


def parse_tool_calls(message: dict[str, Any], allowed_tools: set[str]) -> tuple[list[ParsedToolCall], dict[str, Any]]:
    """
    Normalize tool calls without fuzzy execution.

    Order:
      1) Ollama-native message.tool_calls
      2) Qwen <tool_call>{...}</tool_call>
      3) Mistral name[ARGS]{...}
      4) exact fenced JSON tool-call object
      5) exact bare {"name":...,"arguments":...}

    Unknown tools and malformed arguments are rejected rather than guessed.
    """
    native = _native_calls(message, allowed_tools)
    if native:
        return native, {"adapter": "native", "fallback_used": False}

    content = message.get("content") or ""
    if not isinstance(content, str):
        content = str(content)

    for adapter_name, parser in [
        ("qwen_xml", _qwen_xml_calls),
        ("mistral_args", _mistral_calls),
        ("fenced_json", _fenced_json_call),
        ("bare_json", _bare_json_call),
    ]:
        calls = parser(content, allowed_tools)
        if calls:
            return calls, {"adapter": adapter_name, "fallback_used": True}

    marker = None
    for candidate in ["<tool_call>", "[TOOL_CALLS]", "[ARGS]"]:
        if candidate.lower() in content.lower():
            marker = candidate
            break
    return [], {
        "adapter": None,
        "fallback_used": False,
        "unrecognized_tool_marker": marker,
        "content_preview": content[:500],
    }


def normalized_assistant_message(calls: list[ParsedToolCall]) -> dict[str, Any]:
    return {
        "role": "assistant",
        "content": "",
        "tool_calls": [
            {
                "type": "function",
                "function": {"name": c.name, "arguments": c.arguments},
            }
            for c in calls
        ],
    }
