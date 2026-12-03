"""MCP tools in the tool system.

:class:`MCPToolAdapter` is a :class:`~app.tools.ToolAdapter`: the runtime, the planner and future agents
call MCP tools through ``ToolManager`` exactly like local tools. :class:`ToolRegistrySync` subscribes to the
manager's events and keeps the :class:`~app.tools.ToolRegistry` in sync (servers coming and going, tool
lists changing), so the manager never writes into the tool system itself.
"""

import logging
from collections.abc import Awaitable, Callable
from typing import Any

from app.mcp.events import MCPEvent, ServerRemoved, ToolsChanged
from app.mcp.exceptions import MCPError
from app.mcp.manager import MCPManager
from app.mcp.schemas import CallOutcome, MCPTool
from app.tools import ToolRegistry
from app.tools.interfaces import ToolAdapter, ToolExecutionError, ToolSpec

logger = logging.getLogger(__name__)
Caller = Callable[[str, dict[str, Any]], Awaitable[CallOutcome]]


class MCPToolAdapter(ToolAdapter):
    def __init__(self, tool: MCPTool, call: Caller) -> None:
        self.tool = tool
        self._call = call
        self._spec = ToolSpec(
            name=tool.qualified_name,
            description=f"[MCP server {tool.server}] {tool.description}".strip(),
            input_schema=tool.input_schema,
            source="mcp",
            read_only=tool.read_only,
        )

    @property
    def spec(self) -> ToolSpec:
        return self._spec

    async def execute(self, arguments: dict[str, Any]) -> Any:
        try:
            outcome = await self._call(self.tool.qualified_name, arguments)
        except MCPError as exc:
            raise ToolExecutionError(str(exc)) from exc
        if outcome.is_error:
            raise ToolExecutionError(outcome.text or f"MCP tool {self.tool.qualified_name!r} failed")
        return outcome.text


class ToolRegistrySync:
    def __init__(self, manager: MCPManager, registry: ToolRegistry) -> None:
        self._manager = manager
        self._registry = registry
        self._owned: dict[str, set[str]] = {}
        self.warnings: list[str] = []

    def attach(self) -> "ToolRegistrySync":
        """Register the tools known now, then follow the manager's events."""
        self._manager.events.subscribe(ToolsChanged, self._on_event)
        self._manager.events.subscribe(ServerRemoved, self._on_event)
        for view in self._manager.servers():
            self.sync(view.name)
        return self

    async def _on_event(self, event: MCPEvent) -> None:
        self.sync(event.server)

    def sync(self, server: str) -> None:
        try:
            wanted = {t.qualified_name: t for t in self._manager.tools(server)}
        except MCPError:  # the server was removed
            wanted = {}
        owned = self._owned.get(server, set())
        for name in owned - set(wanted):
            if name in self._registry:
                self._registry.unregister(name)
        kept: set[str] = set()
        for name, tool in wanted.items():
            if name in self._registry and name not in owned:
                warning = f"MCP tool {name!r} is not registered: a local tool has the same name"
                if warning not in self.warnings:
                    self.warnings.append(warning)
                    logger.warning(warning)
                continue
            self._registry.register(MCPToolAdapter(tool, self._manager.call), replace=True)
            kept.add(name)
        self._owned[server] = kept
