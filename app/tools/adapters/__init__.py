"""Adapters giving every tool source the same :class:`ToolAdapter` interface. Local tools are adapted here;
MCP tools are adapted by the MCP layer (``app/mcp/tools.py``), so the tool system knows no protocol."""

from app.tools.adapters.local import LocalToolAdapter

__all__ = ["LocalToolAdapter"]
