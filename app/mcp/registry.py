"""The MCP registry: what is known about each server (pure data and queries, no I/O).

Servers are added and removed while the platform runs. Tools are indexed by qualified name
(``<server>_<tool>``); a name already used by another server is skipped with a warning.
"""

from collections import defaultdict
from dataclasses import dataclass, field

from app.mcp.exceptions import ServerNotFound, ToolNotFound
from app.mcp.schemas import MCPTool, ServerInfo, ServerSpec


@dataclass
class ServerEntry:
    spec: ServerSpec
    info: ServerInfo | None = None
    tools: list[MCPTool] = field(default_factory=list)
    error: str | None = None
    warnings: list[str] = field(default_factory=list)


class MCPRegistry:
    def __init__(self) -> None:
        self._entries: dict[str, ServerEntry] = {}
        self._tools: dict[str, MCPTool] = {}  # qualified name -> tool

    def put(self, spec: ServerSpec) -> ServerEntry:
        """Register (or replace) a server; a replaced server's tools are dropped."""
        if spec.name in self._entries:
            self.remove(spec.name)
        entry = self._entries[spec.name] = ServerEntry(spec)
        return entry

    def remove(self, name: str) -> ServerEntry:
        entry = self.entry(name)
        for tool in entry.tools:
            self._tools.pop(tool.qualified_name, None)
        del self._entries[name]
        return entry

    def entry(self, name: str) -> ServerEntry:
        try:
            return self._entries[name]
        except KeyError:
            raise ServerNotFound(f"No MCP server named {name!r} (known: {self.names()})") from None

    def __contains__(self, name: object) -> bool:
        return name in self._entries

    def names(self) -> list[str]:
        return sorted(self._entries)

    def entries(self) -> list[ServerEntry]:
        return [self._entries[name] for name in self.names()]

    def set_tools(self, name: str, tools: list[MCPTool]) -> tuple[list[str], list[str]]:
        """Replace a server's tools; returns the qualified names added and removed."""
        entry = self.entry(name)
        before = {t.qualified_name for t in entry.tools}
        for qualified in before:
            self._tools.pop(qualified, None)
        kept: list[MCPTool] = []
        entry.warnings = [w for w in entry.warnings if not w.startswith("Tool name conflict")]
        for tool in tools:
            owner = self._tools.get(tool.qualified_name)
            if owner is not None or tool.qualified_name in {t.qualified_name for t in kept}:
                entry.warnings.append(
                    f"Tool name conflict: {tool.qualified_name!r} already exists"
                    + (f" (server {owner.server!r})" if owner else "")
                    + "; skipped"
                )
                continue
            kept.append(tool)
            self._tools[tool.qualified_name] = tool
        entry.tools = kept
        after = {t.qualified_name for t in kept}
        return sorted(after - before), sorted(before - after)

    def tools(self, server: str | None = None) -> list[MCPTool]:
        if server is not None:
            return list(self.entry(server).tools)
        return [tool for entry in self.entries() for tool in entry.tools]

    def resolve(self, qualified: str) -> MCPTool:
        tool = self._tools.get(qualified)
        if tool is None:
            raise ToolNotFound(f"No MCP tool named {qualified!r}")
        return tool

    def capabilities(self) -> dict[str, list[str]]:
        """Platform capability -> qualified names of the MCP tools that extend it."""
        grouped: dict[str, list[str]] = defaultdict(list)
        for entry in self.entries():
            grouped[entry.spec.capability].extend(t.qualified_name for t in entry.tools)
        return dict(grouped)
