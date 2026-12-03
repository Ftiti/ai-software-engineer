"""Turns tool arguments and MCP results into what the tool system and the models read.

Results become one text: the content parts (text as is; images, audio and resources described, since a
model cannot read their bytes), or the structured content as compact JSON when the server sent no part.
Long results are cut.
"""

import json
from collections.abc import Mapping, Sequence
from typing import Any

from app.mcp.exceptions import InvalidArguments


def check_arguments(arguments: Mapping[str, Any] | None) -> dict[str, Any]:
    values = dict(arguments or {})
    try:
        json.dumps(values)
    except (TypeError, ValueError) as exc:
        raise InvalidArguments(f"Tool arguments must be JSON values: {exc}") from exc
    return values


def result_text(
    content: Sequence[Mapping[str, Any]], structured: Mapping[str, Any] | None, max_chars: int
) -> str:
    text = "\n".join(filter(None, (_part(part) for part in content)))
    if not text and structured:
        text = json.dumps(structured, ensure_ascii=False, separators=(",", ":"), default=str)
    if len(text) > max_chars:
        return text[:max_chars] + f"\n… [truncated: {len(text) - max_chars} more characters]"
    return text


def _part(part: Mapping[str, Any]) -> str:
    kind = part.get("type")
    if kind == "text":
        return str(part.get("text", ""))
    if kind in ("image", "audio"):
        size = len(str(part.get("data", ""))) * 3 // 4  # base64
        return f"[{part.get('mimeType', kind)}, {size / 1024:.1f} KB]"
    if kind == "resource":
        resource = part.get("resource") or {}
        text = resource.get("text")
        return f"[resource: {resource.get('uri', '?')}]" + (f"\n{text}" if text else "")
    if kind == "resource_link":
        return f"[resource: {part.get('uri', '?')}]"
    return f"[{kind} content]"
