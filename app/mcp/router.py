"""Routing: a qualified tool name (``<server>_<tool>``) goes to its server's client."""

from collections.abc import Mapping
from typing import Any

from app.mcp.client import MCPServerClient
from app.mcp.exceptions import ServerNotFound, ServerUnavailable
from app.mcp.registry import MCPRegistry
from app.mcp.schemas import CallOutcome, MCPTool, ServerStatus


class MCPRouter:
    def __init__(self, registry: MCPRegistry, clients: Mapping[str, MCPServerClient]) -> None:
        self._registry = registry
        self._clients = clients

    def resolve(self, qualified: str) -> tuple[MCPServerClient, MCPTool]:
        tool = self._registry.resolve(qualified)
        client = self._clients.get(tool.server)
        if client is None:
            raise ServerNotFound(f"No MCP server named {tool.server!r}")
        if client.status in (ServerStatus.DISABLED, ServerStatus.EXPOSED, ServerStatus.CLOSED):
            raise ServerUnavailable(f"MCP server {tool.server!r} is {client.status}")
        return client, tool

    async def route(self, qualified: str, arguments: dict[str, Any] | None) -> CallOutcome:
        client, tool = self.resolve(qualified)
        return await client.call(tool, arguments)
