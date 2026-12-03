"""The registry: servers, tools, qualified names, conflicts, capabilities, versions (FR-002)."""

import pytest

from app.mcp import MCPRegistry, MCPTool, ServerNotFound, ToolNotFound
from app.mcp.schemas import qualified_name
from tests.unit.mcp.conftest import spec


def tool(server: str, name: str) -> MCPTool:
    return MCPTool(server=server, name=name, qualified_name=qualified_name(server, name))


def test_servers_and_tools() -> None:
    registry = MCPRegistry()
    registry.put(spec("docs", capability="knowledge"))
    registry.put(spec("git2"))
    assert registry.set_tools("docs", [tool("docs", "search"), tool("docs", "read")]) == (
        ["docs_read", "docs_search"],
        [],
    )
    assert registry.set_tools("docs", [tool("docs", "search")]) == ([], ["docs_read"])
    assert registry.resolve("docs_search").name == "search" and registry.names() == ["docs", "git2"]
    assert registry.capabilities() == {"knowledge": ["docs_search"], "mcp": []}
    with pytest.raises(ToolNotFound):
        registry.resolve("docs_read")
    registry.remove("docs")
    with pytest.raises(ToolNotFound):
        registry.resolve("docs_search")
    with pytest.raises(ServerNotFound, match="known: \\['git2'\\]"):
        registry.entry("docs")


def test_conflicting_qualified_names_are_skipped() -> None:
    registry = MCPRegistry()
    registry.put(spec("a"))
    registry.put(spec("a_b"))
    registry.set_tools("a", [tool("a", "b_c")])  # a_b_c
    added, _ = registry.set_tools("a_b", [tool("a_b", "c"), tool("a_b", "d")])
    assert added == ["a_b_d"] and "a_b_c" in registry.entry("a_b").warnings[0]


def test_qualified_names_are_valid_for_every_llm_api() -> None:
    assert qualified_name("my.server", "do it!") == "my_server_do_it_"
    assert len(qualified_name("s" * 40, "t" * 40)) == 64
