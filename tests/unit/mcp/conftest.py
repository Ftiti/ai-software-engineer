"""Fakes for the MCP layer: a connector serving scripted servers, a static discovery source, a factory."""

import asyncio
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass, field
from typing import Any

from app.config import Settings
from app.container import build_mcp_manager
from app.mcp import Discovered, HttpTransport, MCPManager, ServerSpec
from app.providers.mcp import (
    ConnectionFailed,
    Connector,
    Endpoint,
    Notify,
    RawResult,
    RawServerInfo,
    RawTool,
    RawToolPage,
    RequestTimeout,
    SessionClosed,
)
from tests.conftest import make_settings

Handler = Callable[[dict[str, Any]], Any]


@dataclass
class FakeServer:
    """A scripted MCP server: its info, tools (with handlers) and injected failures."""

    name: str
    version: str = "1.0.0"
    tools: dict[str, Handler] = field(default_factory=dict)
    read_only: set[str] = field(default_factory=set)
    page_size: int = 2
    down: bool = False  # opening fails (nothing is sent)
    open_delay: float = 0.0
    fail_calls: list[str] = field(default_factory=list)  # "closed" | "timeout" for the next calls
    calls: list[tuple[str, dict[str, Any]]] = field(default_factory=list)
    opens: int = 0
    pings: int = 0
    endpoints: list[Endpoint] = field(default_factory=list)
    notify: Notify | None = None

    def add(self, name: str, handler: Handler | None = None, *, read_only: bool = False) -> "FakeServer":
        self.tools[name] = handler or (lambda args, n=name: f"{n}:{args}")
        if read_only:
            self.read_only.add(name)
        return self


class FakeProtocol:
    def __init__(self, server: FakeServer) -> None:
        self.server = server

    async def initialize(self) -> RawServerInfo:
        return RawServerInfo(self.server.name, self.server.version, "2025-06-18", ("tools",), "be nice")

    async def list_tools(self, cursor: str | None = None) -> RawToolPage:
        names = sorted(self.server.tools)
        start = int(cursor or 0)
        page = names[start : start + self.server.page_size]
        more = start + self.server.page_size < len(names)
        return RawToolPage(
            tools=tuple(
                RawTool(
                    name=n,
                    description=f"tool {n}",
                    input_schema={"type": "object"},
                    annotations={"readOnlyHint": n in self.server.read_only},
                )
                for n in page
            ),
            next_cursor=str(start + self.server.page_size) if more else None,
        )

    async def call_tool(self, name: str, arguments: dict[str, Any], timeout: float) -> RawResult:
        if self.server.down:
            raise SessionClosed("connection lost")
        if self.server.fail_calls:
            kind = self.server.fail_calls.pop(0)
            if kind == "timeout":
                raise RequestTimeout(f"No answer within {timeout:g}s")
            self.server.down = kind == "closed-for-good"
            raise SessionClosed("connection lost")
        self.server.calls.append((name, arguments))
        try:
            result = self.server.tools[name](arguments)
        except Exception as exc:
            return RawResult(({"type": "text", "text": str(exc)},), None, True)
        if isinstance(result, RawResult):
            return result
        return RawResult(({"type": "text", "text": str(result)},), None, False)

    async def ping(self, timeout: float) -> None:
        if self.server.down:
            raise SessionClosed("connection lost")
        self.server.pings += 1


class FakeConnector(Connector):
    """Serves the :class:`FakeServer` whose name is the host of the endpoint's url."""

    def __init__(self, *servers: FakeServer) -> None:
        self.servers = {s.name: s for s in servers}

    def open(
        self, endpoint: Endpoint, *, timeout: float, on_notification: Notify | None = None
    ) -> AbstractAsyncContextManager[FakeProtocol]:
        return self._open(endpoint, on_notification)

    @asynccontextmanager
    async def _open(self, endpoint: Endpoint, on_notification: Notify | None) -> AsyncIterator[FakeProtocol]:
        host = (endpoint.url or "").split("//")[-1].split(".")[0]
        server = self.servers.get(host)
        if server is None or server.down:
            raise ConnectionFailed(f"connection refused: {host}")
        if server.open_delay:
            await asyncio.sleep(server.open_delay)
        server.opens += 1
        server.endpoints.append(endpoint)
        server.notify = on_notification
        yield FakeProtocol(server)


def spec(name: str, **options: Any) -> ServerSpec:
    transport = options.pop("transport", None) or HttpTransport(url=f"http://{name}.test/mcp")
    return ServerSpec(name=name, transport=transport, fingerprint=options.pop("fingerprint", name), **options)


class StaticSource:
    name = "static"

    def __init__(self, *specs: ServerSpec, warnings: list[str] | None = None) -> None:
        self.specs = list(specs)
        self.warnings = warnings or []

    async def discover(self) -> Discovered:
        return Discovered(specs=list(self.specs), warnings=list(self.warnings))


def settings(**overrides: Any) -> Settings:
    defaults: dict[str, Any] = {
        "mcp_retry_backoff": 0.0,
        "mcp_heartbeat_interval": 0.0,
        "mcp_connect_timeout": 2.0,
        "mcp_request_timeout": 2.0,
    }
    return make_settings(**{**defaults, **overrides})


def manager(
    connector: Connector, *sources: Any, environ: dict[str, str] | None = None, **overrides: Any
) -> MCPManager:
    return build_mcp_manager(
        settings(**overrides), connector=connector, sources=list(sources), lookup=(environ or {}).get
    )
