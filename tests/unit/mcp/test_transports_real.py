"""Real MCP servers through the SDK connector: the echo server over stdio (a process), and a tool server
over streamable HTTP and WebSocket on localhost (FR-009, US1, US2, US3)."""

import asyncio
import socket
import sys
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
import uvicorn

from app.container import build_mcp_manager
from app.mcp import HttpTransport, MCPManager, ServerSpec, ServerStatus, StdioTransport, WebSocketTransport
from app.providers.mcp import ServedTool, ToolServer
from tests.unit.mcp.conftest import settings

ECHO = Path(__file__).resolve().parents[2] / "fixtures" / "echo_mcp_server.py"


def real_manager(**overrides: object) -> MCPManager:
    return build_mcp_manager(settings(**overrides), sources=[], lookup={"TOKEN": "t0k"}.get)


async def test_stdio_process_round_trip_notifications_and_reconnection() -> None:
    mcp = real_manager(mcp_request_timeout=5, mcp_connect_timeout=15)
    view = await mcp.add_server(
        ServerSpec(name="echo", transport=StdioTransport(command=sys.executable, args=[str(ECHO)]))
    )
    try:
        assert view.status is ServerStatus.READY, view.error
        assert view.info is not None and view.info.name == "echo-test" and "tools" in view.info.capabilities
        assert set(view.tools) == {"echo_echo", "echo_fail", "echo_slow", "echo_grow", "echo_crash"}
        assert (await mcp.call("echo_echo", {"text": "Hello"})).text == "Hello"
        failed = await mcp.call("echo_fail", {"reason": "nope"})
        assert failed.is_error and "nope" in failed.text

        await mcp.call("echo_grow", {})  # the server adds a tool and notifies
        for _ in range(50):
            if "echo_added" in mcp.server("echo").tools:
                break
            await asyncio.sleep(0.05)
        assert (await mcp.call("echo_added", {})).text == "new"

        with pytest.raises(Exception):  # noqa: B017 - the process dies during the call
            await mcp.call("echo_crash", {})
        await mcp.heartbeat()  # detects the dead session, reconnects (a new process)
        await mcp.heartbeat()
        assert (await mcp.call("echo_echo", {"text": "back"})).text == "back"
        assert mcp._clients["echo"].session.opened >= 2
    finally:
        await mcp.stop()


async def test_request_timeout_on_a_real_server() -> None:
    mcp = real_manager(mcp_request_timeout=0.5, mcp_max_attempts=1)
    await mcp.add_server(
        ServerSpec(name="echo", transport=StdioTransport(command=sys.executable, args=[str(ECHO)]))
    )
    try:
        from app.mcp import MCPTimeout

        with pytest.raises(MCPTimeout):
            await mcp.call("echo_slow", {"seconds": 3})
        assert (await mcp.call("echo_echo", {"text": "still alive"})).text == "still alive"
    finally:
        await mcp.stop()


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@pytest.fixture
async def http_server() -> AsyncIterator[int]:
    async def shout(arguments: dict[str, object]) -> tuple[str, bool]:
        return str(arguments.get("text", "")).upper(), False

    tool = ServedTool("shout", "Upper-case a text.", {"type": "object"}, True, shout)
    port = free_port()
    server = uvicorn.Server(
        uvicorn.Config(ToolServer("remote", "3.2.1", [tool]).asgi_app(), port=port, log_level="error")
    )
    task = asyncio.create_task(server.serve())
    for _ in range(100):
        if server.started:
            break
        await asyncio.sleep(0.02)
    yield port
    server.should_exit = True
    await task


@pytest.mark.parametrize("kind", ["streamable_http", "websocket"])
async def test_http_and_websocket(http_server: int, kind: str) -> None:
    transport = (
        HttpTransport(
            url=f"http://127.0.0.1:{http_server}/mcp/", headers={"Authorization": "Bearer ${TOKEN}"}
        )
        if kind == "streamable_http"
        else WebSocketTransport(url=f"ws://127.0.0.1:{http_server}/mcp/ws")
    )
    mcp = real_manager()
    view = await mcp.add_server(ServerSpec(name="remote", transport=transport, trust_read_only_hints=True))
    try:
        assert view.status is ServerStatus.READY, view.error
        assert view.info is not None and view.info.version == "3.2.1" and view.tools == ["remote_shout"]
        assert mcp.tools()[0].read_only  # the server's hint, trusted by configuration
        assert (await mcp.call("remote_shout", {"text": "hi"})).text == "HI"
        assert (await mcp.ping("remote")).latency_ms is not None
    finally:
        await mcp.stop()
