"""Opens MCP protocol sessions: the only code (with ``server.py``) that uses the ``mcp`` SDK.

An :class:`Endpoint` says how to reach a server (built by the MCP layer from its transport configuration
and credentials). :meth:`SdkConnector.open` turns it into SDK streams (a stdio process, streamable HTTP,
SSE or WebSocket), runs the protocol handshake and yields a :class:`ProtocolSession` exposing plain data.
The context manager must be entered and left in the same task (anyio); the MCP layer's session owns it.
"""

import asyncio
from abc import ABC, abstractmethod
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any, Protocol, TypeVar

import anyio
import httpx
import mcp.types as types
from mcp import ClientSession
from mcp.client.sse import sse_client
from mcp.client.stdio import StdioServerParameters, stdio_client
from mcp.client.streamable_http import streamable_http_client
from mcp.shared._httpx_utils import create_mcp_http_client
from mcp.shared.exceptions import McpError
from mcp.shared.message import SessionMessage
from pydantic import ValidationError
from websockets.asyncio.client import connect as ws_connect
from websockets.typing import Subprotocol

Notify = Callable[[str], Awaitable[None]]
T = TypeVar("T")


class ConnectorError(Exception):
    """Base of the provider's errors (messages are readable)."""


class ConnectionFailed(ConnectorError):
    """The session could not be opened: nothing was sent to the server."""


class SessionClosed(ConnectorError):
    """The session was closed or lost; the request may not have reached the server."""


class RequestTimeout(ConnectorError):
    """No answer in time; the server may still be processing the request."""


class ProtocolFailure(ConnectorError):
    """The server answered with a protocol error."""


@dataclass(frozen=True)
class Endpoint:
    transport: str  # stdio | streamable_http | sse | websocket
    command: str | None = None
    args: tuple[str, ...] = ()
    env: Mapping[str, str] | None = None
    cwd: str | None = None
    url: str | None = None
    headers: Mapping[str, str] = field(default_factory=dict)

    def __repr__(self) -> str:  # credentials never appear in logs
        target = self.url or " ".join([self.command or "", *self.args])
        names = f"headers={sorted(self.headers)}, env={sorted(self.env or {})}"
        return f"Endpoint({self.transport}, {target}, {names})"


@dataclass(frozen=True)
class RawServerInfo:
    name: str
    version: str
    protocol_version: str
    capabilities: tuple[str, ...]
    instructions: str | None = None


@dataclass(frozen=True)
class RawTool:
    name: str
    description: str
    input_schema: dict[str, Any]
    annotations: dict[str, Any]


@dataclass(frozen=True)
class RawToolPage:
    tools: tuple[RawTool, ...]
    next_cursor: str | None


@dataclass(frozen=True)
class RawResult:
    content: tuple[dict[str, Any], ...]
    structured: dict[str, Any] | None
    is_error: bool


class ProtocolSession(Protocol):
    async def initialize(self) -> RawServerInfo: ...

    async def list_tools(self, cursor: str | None = None) -> RawToolPage: ...

    async def call_tool(self, name: str, arguments: dict[str, Any], timeout: float) -> RawResult: ...

    async def ping(self, timeout: float) -> None: ...


class Connector(ABC):
    @abstractmethod
    def open(
        self, endpoint: Endpoint, *, timeout: float, on_notification: Notify | None = None
    ) -> AbstractAsyncContextManager[ProtocolSession]:
        """Open a session (transport + handshake) within ``timeout`` seconds."""


class SdkConnector(Connector):
    def open(
        self, endpoint: Endpoint, *, timeout: float, on_notification: Notify | None = None
    ) -> AbstractAsyncContextManager[ProtocolSession]:
        return self._open(endpoint, timeout, on_notification)

    @asynccontextmanager
    async def _open(
        self, endpoint: Endpoint, timeout: float, on_notification: Notify | None
    ) -> AsyncIterator[ProtocolSession]:
        pending: set[asyncio.Future[None]] = set()

        async def handler(message: Any) -> None:
            if on_notification is None or not isinstance(message, types.ServerNotification):
                return
            if isinstance(message.root, types.ToolListChangedNotification):
                # Not awaited here: the callback sends requests (list tools) whose answers this very
                # receive loop must read; awaiting it would deadlock the session.
                task: asyncio.Future[None] = asyncio.ensure_future(on_notification("tools/list_changed"))
                pending.add(task)
                task.add_done_callback(pending.discard)

        try:
            streams = _streams(endpoint, timeout)
            async with (
                streams as (read, write),
                ClientSession(read, write, message_handler=handler) as session,
            ):
                yield _SdkSession(session)
        except ConnectorError:
            raise
        except (OSError, McpError, anyio.BrokenResourceError, anyio.ClosedResourceError) as exc:
            raise ConnectionFailed(f"{type(exc).__name__}: {exc}") from exc


def _streams(endpoint: Endpoint, timeout: float) -> AbstractAsyncContextManager[tuple[Any, Any]]:
    if endpoint.transport == "stdio":
        if not endpoint.command:
            raise ConnectionFailed("A stdio server needs a command")
        params = StdioServerParameters(
            command=endpoint.command,
            args=list(endpoint.args),
            env=dict(endpoint.env) if endpoint.env is not None else None,  # merged with a safe default
            cwd=endpoint.cwd,
        )
        return stdio_client(params)
    if not endpoint.url:
        raise ConnectionFailed(f"A {endpoint.transport} server needs a url")
    headers = dict(endpoint.headers) or None
    if endpoint.transport == "streamable_http":
        return _streamable_http(endpoint.url, headers, timeout)
    if endpoint.transport == "sse":
        return sse_client(endpoint.url, headers=headers, timeout=timeout)
    if endpoint.transport == "websocket":
        return _websocket(endpoint.url, headers, timeout)
    raise ConnectionFailed(f"Unknown transport {endpoint.transport!r}")


@asynccontextmanager
async def _streamable_http(
    url: str, headers: dict[str, str] | None, timeout: float
) -> AsyncIterator[tuple[Any, Any]]:
    client = create_mcp_http_client(headers=headers, timeout=httpx.Timeout(timeout, read=300.0))
    async with client, streamable_http_client(url, http_client=client) as (read, write, _session_id):
        yield read, write


@asynccontextmanager
async def _websocket(
    url: str, headers: dict[str, str] | None, timeout: float
) -> AsyncIterator[tuple[Any, Any]]:
    """MCP over WebSocket (``mcp`` subprotocol), with headers (the SDK's client accepts none)."""
    read_writer, read_stream = anyio.create_memory_object_stream[SessionMessage | Exception](0)
    write_stream, write_reader = anyio.create_memory_object_stream[SessionMessage](0)
    async with ws_connect(
        url, subprotocols=[Subprotocol("mcp")], additional_headers=headers, open_timeout=timeout
    ) as ws:

        async def reader() -> None:
            async with read_writer:
                async for raw in ws:
                    try:
                        message = types.JSONRPCMessage.model_validate_json(raw)
                    except ValidationError as exc:
                        await read_writer.send(exc)
                        continue
                    await read_writer.send(SessionMessage(message))

        async def writer() -> None:
            async with write_reader:
                async for session_message in write_reader:
                    await ws.send(session_message.message.model_dump_json(by_alias=True, exclude_none=True))

        async with anyio.create_task_group() as group:
            group.start_soon(reader)
            group.start_soon(writer)
            try:
                yield read_stream, write_stream
            finally:
                group.cancel_scope.cancel()


class _SdkSession:
    def __init__(self, session: ClientSession) -> None:
        self._session = session

    async def initialize(self) -> RawServerInfo:
        result = await self._call(self._session.initialize())
        capabilities = result.capabilities
        names = ("tools", "resources", "prompts", "logging", "completions")
        return RawServerInfo(
            name=result.serverInfo.name,
            version=result.serverInfo.version,
            protocol_version=str(result.protocolVersion),
            capabilities=tuple(n for n in names if getattr(capabilities, n, None) is not None),
            instructions=result.instructions,
        )

    async def list_tools(self, cursor: str | None = None) -> RawToolPage:
        page = await self._call(self._session.list_tools(cursor))
        return RawToolPage(
            tools=tuple(
                RawTool(
                    name=t.name,
                    description=t.description or t.title or "",
                    input_schema=t.inputSchema,
                    annotations=t.annotations.model_dump(exclude_none=True) if t.annotations else {},
                )
                for t in page.tools
            ),
            next_cursor=page.nextCursor,
        )

    async def call_tool(self, name: str, arguments: dict[str, Any], timeout: float) -> RawResult:
        result = await self._call(
            self._session.call_tool(name, arguments, read_timeout_seconds=timedelta(seconds=timeout)),
            timeout,
        )
        return RawResult(
            content=tuple(c.model_dump(mode="json", exclude_none=True) for c in result.content),
            structured=result.structuredContent,
            is_error=bool(result.isError),
        )

    async def ping(self, timeout: float) -> None:
        await self._call(self._session.send_ping(), timeout)

    @staticmethod
    async def _call(request: Awaitable[T], timeout: float | None = None) -> T:
        try:
            async with asyncio.timeout(timeout):
                return await request
        except TimeoutError as exc:
            raise RequestTimeout(f"No answer within {timeout:g}s") from exc
        except McpError as exc:
            if "Timed out" in str(exc):
                raise RequestTimeout(str(exc)) from exc
            raise ProtocolFailure(str(exc)) from exc
        except (anyio.ClosedResourceError, anyio.BrokenResourceError, anyio.EndOfStream) as exc:
            raise SessionClosed("The connection to the server is closed") from exc
