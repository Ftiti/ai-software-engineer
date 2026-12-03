"""Sessions and server clients: connect, version, tools, calls, timeouts, safe retries (FR-004/6/7)."""

import asyncio

import pytest

from app.mcp import (
    IncompatibleServer,
    MCPTimeout,
    ServerStatus,
    ServerUnavailable,
)
from app.mcp.client import MCPServerClient
from app.providers.mcp import RawResult
from tests.unit.mcp.conftest import FakeConnector, FakeServer, manager, spec


async def client_for(server: FakeServer, **options: object) -> MCPServerClient:
    mcp = manager(FakeConnector(server), mcp_max_attempts=int(options.pop("attempts", 2)))  # type: ignore[call-overload]
    await mcp.add_server(spec(server.name, **options))
    return mcp._clients[server.name]


async def test_connect_reads_info_and_every_page_of_tools() -> None:
    server = FakeServer("docs", version="2.1.0").add("a").add("b", read_only=True).add("c").add("d")
    client = await client_for(server, trust_read_only_hints=True)
    assert client.status is ServerStatus.READY and client.session.opened == 1
    assert client.info is not None and (client.info.name, client.info.version, client.info.capabilities) == (
        "docs",
        "2.1.0",
        ["tools"],
    )
    assert [t.qualified_name for t in client.tools] == ["docs_a", "docs_b", "docs_c", "docs_d"]  # 2 pages
    assert [t.read_only for t in client.tools] == [False, True, False, False]


async def test_read_only_hints_are_ignored_unless_trusted_and_tools_are_capped() -> None:
    server = FakeServer("docs").add("a", read_only=True).add("b").add("c")
    client = await client_for(server, max_tools=2)
    assert [t.read_only for t in client.tools] == [False, False]
    assert len(client.tools) == 2 and client.warnings == ["Only the first 2 tools are used (maxTools)"]


async def test_version_constraint() -> None:
    old = FakeServer("docs", version="1.1.9").add("a")
    mcp = manager(FakeConnector(old))
    view = await mcp.add_server(spec("docs", min_version="1.2"))
    assert (
        view.status is ServerStatus.UNAVAILABLE and "at least 1.2" in (view.error or "") and view.tools == []
    )
    assert old.opens == 1  # an incompatible server is not retried
    client = mcp._clients["docs"]
    with pytest.raises(IncompatibleServer):
        await client.connect()


async def test_unreachable_server_is_retried_then_unavailable() -> None:
    down = FakeServer("docs", down=True).add("a")
    mcp = manager(FakeConnector(down), mcp_max_attempts=3)
    view = await mcp.add_server(spec("docs"))
    assert view.status is ServerStatus.UNAVAILABLE and "connection refused" in (view.error or "")
    assert view.health.consecutive_failures == 3 and view.health.availability == 0


async def test_slow_opening_times_out() -> None:
    slow = FakeServer("docs", open_delay=1).add("a")
    mcp = manager(FakeConnector(slow), mcp_connect_timeout=0.05, mcp_max_attempts=1)
    view = await mcp.add_server(spec("docs"))
    assert "did not open within 0.05s" in (view.error or "")


async def test_calls_and_results() -> None:
    server = FakeServer("docs").add("echo", lambda args: args["text"]).add("boom", lambda args: 1 / 0)
    server.add(
        "pic",
        lambda args: RawResult(
            ({"type": "image", "mimeType": "image/png", "data": "QUJD" * 512},), None, False
        ),
    )
    server.add("data", lambda args: RawResult((), {"rows": [1, 2]}, False))
    client = await client_for(server)
    tools = {t.name: t for t in client.tools}
    outcome = await client.call(tools["echo"], {"text": "hello"})
    assert (outcome.text, outcome.is_error, outcome.attempts) == ("hello", False, 1)
    assert (await client.call(tools["boom"], {})).is_error
    assert (await client.call(tools["pic"], {})).text == "[image/png, 1.5 KB]"
    assert (await client.call(tools["data"], {})).text == '{"rows":[1,2]}'
    from app.mcp import InvalidArguments

    with pytest.raises(InvalidArguments):
        await client.call(tools["echo"], {"when": object()})


async def test_lost_session_read_only_call_is_retried_after_reconnecting() -> None:
    server = (
        FakeServer("docs").add("read", lambda a: "content", read_only=True).add("write", lambda a: "done")
    )
    client = await client_for(server, trust_read_only_hints=True)
    tools = {t.name: t for t in client.tools}
    server.fail_calls = ["closed"]
    outcome = await client.call(tools["read"], {})
    assert (outcome.text, outcome.attempts, server.opens) == ("content", 2, 2)  # reconnected, then read again


async def test_writes_that_may_have_happened_are_never_repeated() -> None:
    server = FakeServer("docs").add("write", lambda a: "done")
    client = await client_for(server)
    write = client.tools[0]
    server.fail_calls = ["timeout"]
    with pytest.raises(MCPTimeout):
        await client.call(write, {})
    server.fail_calls = ["closed"]
    with pytest.raises(ServerUnavailable):
        await client.call(write, {})
    assert server.calls == []  # never executed twice (never executed at all here)
    assert (await client.call(write, {})).text == "done" and server.opens == 2  # reconnects first: not sent


async def test_ping_measures_latency() -> None:
    server = FakeServer("docs").add("a")
    client = await client_for(server)
    latency = await client.ping()
    assert latency >= 0 and server.pings == 1 and client.health().latency_ms is not None
    server.down = True
    with pytest.raises(ServerUnavailable):
        await client.ping()
    assert not client.session.is_open and client.status is ServerStatus.UNAVAILABLE


async def test_close() -> None:
    server = FakeServer("docs").add("a")
    client = await client_for(server)
    await client.close()
    assert client.status is ServerStatus.CLOSED and not client.session.is_open
    await asyncio.sleep(0)
