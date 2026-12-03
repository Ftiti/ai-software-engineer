"""The manager: discovery to tools, events, tool-system sync, dynamic servers, health (US1-US4)."""

import json
from pathlib import Path

import pytest

from app.mcp import (
    DirectorySource,
    MCPEvent,
    ServerStatus,
    ToolNotFound,
    ToolRegistrySync,
)
from app.tools import ToolManager, ToolRegistry, ToolRequest
from app.tools.adapters import LocalToolAdapter
from app.tools.local.echo import EchoTool
from tests.unit.mcp.conftest import FakeConnector, FakeServer, StaticSource, manager, spec


def record(mcp) -> list[str]:  # type: ignore[no-untyped-def]
    seen: list[str] = []

    async def keep(event: MCPEvent) -> None:
        seen.append(f"{event.type}:{event.server}")

    mcp.events.subscribe(MCPEvent, keep)
    return seen


async def test_start_connects_every_server_and_one_down_does_not_matter() -> None:
    docs = FakeServer("docs").add("search", lambda a: f"found {a['q']}")
    wiki = FakeServer("wiki").add("page")
    broken = FakeServer("broken", down=True).add("x")
    source = StaticSource(
        spec("docs", capability="knowledge"),
        spec("wiki"),
        spec("broken"),
        spec("off", enabled=False),
        spec("exposed", role="exposed"),
        warnings=["a warning"],
    )
    mcp = manager(FakeConnector(docs, wiki, broken), source)
    events = record(mcp)
    report = await mcp.start()
    assert report.added == ["broken", "docs", "exposed", "off", "wiki"] and report.warnings == ["a warning"]
    status = {v.name: v.status for v in mcp.servers()}
    assert status == {
        "broken": "unavailable",
        "docs": "ready",
        "exposed": "exposed",
        "off": "disabled",
        "wiki": "ready",
    }
    assert [t.qualified_name for t in mcp.tools()] == ["docs_search", "wiki_page"]
    assert mcp.capabilities() == {"knowledge": ["docs_search"], "mcp": ["wiki_page"]}
    assert (await mcp.call("docs_search", {"q": "auth"})).text == "found auth"  # SC-002
    assert "ServerConnected:docs" in events and "ServerConnectionFailed:broken" in events
    assert "ToolsChanged:docs" in events and events.count("ServerDiscovered:docs") == 1
    with pytest.raises(ToolNotFound):
        await mcp.call("broken_x", {})
    await mcp.stop()
    assert all(v.status in ("closed", "exposed", "disabled", "unavailable") for v in mcp.servers())


async def test_tool_system_follows_servers() -> None:
    docs = FakeServer("docs").add("search", lambda a: "result").add("echo")
    mcp = manager(FakeConnector(docs), StaticSource(spec("docs")))
    registry = ToolRegistry([LocalToolAdapter(EchoTool())])
    await mcp.start()
    ToolRegistrySync(mcp, registry).attach()
    tools = ToolManager(registry)
    assert sorted(registry.names()) == ["docs_echo", "docs_search", "echo"]
    spec_ = next(s for s in tools.list_tools() if s.name == "docs_search")
    assert spec_.source == "mcp" and not spec_.read_only and spec_.description.startswith("[MCP server docs]")
    assert (await tools.execute(ToolRequest(tool_name="docs_search", arguments={}))).output == "result"

    docs.add("new")
    await docs.notify("tools/list_changed")  # the server announces a change
    assert "docs_new" in registry.names()
    await mcp.remove_server("docs")
    assert registry.names() == ["echo"]


async def test_errors_reach_the_model_as_tool_errors() -> None:
    docs = FakeServer("docs").add("boom", lambda a: (_ for _ in ()).throw(ValueError("bad input")))
    mcp = manager(FakeConnector(docs), StaticSource(spec("docs")))
    registry = ToolRegistry()
    await mcp.start()
    ToolRegistrySync(mcp, registry).attach()
    result = await ToolManager(registry).execute(ToolRequest(tool_name="docs_boom"))
    assert not result.ok and result.error == "bad input"
    docs.down = True
    result = await ToolManager(registry).execute(ToolRequest(tool_name="docs_boom"))
    assert not result.ok and "connection" in (result.error or "")


async def test_local_tools_win_name_conflicts() -> None:
    server = FakeServer("x").add("y")
    mcp = manager(FakeConnector(server), StaticSource(spec("x")))
    await mcp.start()
    from app.tools.interfaces import ToolAdapter, ToolSpec

    class Local(ToolAdapter):
        @property
        def spec(self) -> ToolSpec:
            return ToolSpec(name="x_y", description="local", input_schema={}, source="local")

        async def execute(self, arguments):  # type: ignore[no-untyped-def]
            return "local"

    registry = ToolRegistry([Local()])
    sync = ToolRegistrySync(mcp, registry).attach()
    assert registry.get("x_y").spec.source == "local" and "same name" in sync.warnings[0]


async def test_servers_added_changed_removed_while_running(tmp_path: Path) -> None:
    folder = tmp_path / "mcp.d"
    folder.mkdir()
    servers = {n: FakeServer(n).add("t") for n in ("a", "b", "c")}
    mcp = manager(FakeConnector(*servers.values()), DirectorySource(folder))
    registry = ToolRegistry()
    await mcp.start()
    ToolRegistrySync(mcp, registry).attach()
    assert registry.names() == []
    for name in ("a", "b"):
        (folder / f"{name}.json").write_text(json.dumps({"url": f"http://{name}.test/mcp"}))
    assert (await mcp.refresh()).added == ["a", "b"] and sorted(registry.names()) == ["a_t", "b_t"]  # SC-001
    (folder / "a.json").write_text(json.dumps({"url": "http://a.test/mcp", "timeout": 3}))
    (folder / "b.json").unlink()
    (folder / "c.json").write_text(json.dumps({"url": "http://c.test/mcp"}))
    report = await mcp.refresh()
    assert (report.added, report.changed, report.removed) == (["c"], ["a"], ["b"])
    assert sorted(registry.names()) == ["a_t", "c_t"] and servers["a"].opens == 2


async def test_code_registration_and_version_updates() -> None:
    server = FakeServer("docs", version="1.0").add("t")
    mcp = manager(FakeConnector(server))
    events = record(mcp)
    view = await mcp.add_server(spec("docs"))
    assert view.origin == "code" and view.status is ServerStatus.READY
    server.version = "1.1"
    await mcp._clients["docs"].close()
    mcp._clients["docs"]._state = ServerStatus.UNAVAILABLE
    await mcp.heartbeat()
    assert "ServerUpdated:docs" in events and mcp.server("docs").info.version == "1.1"  # type: ignore[union-attr]


async def test_heartbeat_detects_failures_and_reconnects() -> None:
    server = FakeServer("docs").add("t")
    mcp = manager(FakeConnector(server), StaticSource(spec("docs")), mcp_max_failures=2)
    events = record(mcp)
    await mcp.start()
    await mcp.heartbeat()
    assert server.pings == 1 and mcp.server("docs").health.latency_ms is not None
    server.down = True
    await mcp.heartbeat()  # SC-003: detected at the next beat
    assert mcp.server("docs").status is ServerStatus.UNAVAILABLE
    assert "ServerHealthChanged:docs" in events
    await mcp.heartbeat()  # still down: reconnection fails, the server stays unavailable
    server.down = False
    await mcp.heartbeat()  # back: reconnected automatically
    assert mcp.server("docs").status is ServerStatus.READY and server.opens == 2


async def test_secrets_never_leak() -> None:
    """SC-004: an API key from the environment reaches the server, never views, events or logs."""
    server = FakeServer("docs").add("t")
    mcp = manager(
        FakeConnector(server),
        StaticSource(spec("docs", auth={"type": "api_key", "env": "DOCS_TOKEN"})),
        environ={"DOCS_TOKEN": "s3cr3t-value"},
    )
    seen: list[MCPEvent] = []

    async def keep(event: MCPEvent) -> None:
        seen.append(event)

    mcp.events.subscribe(MCPEvent, keep)
    await mcp.start()
    assert server.endpoints[0].headers == {"Authorization": "Bearer s3cr3t-value"}
    shown = (
        json.dumps([v.model_dump(mode="json") for v in mcp.servers()])
        + "".join(e.model_dump_json() for e in seen)
        + repr(server.endpoints[0])
    )
    assert "s3cr3t" not in shown

    missing = manager(
        FakeConnector(server), StaticSource(spec("docs", auth={"type": "api_key", "env": "NOPE"}))
    )
    await missing.start()
    view = missing.server("docs")
    assert view.status is ServerStatus.UNAVAILABLE and "NOPE is not set" in (view.error or "")
