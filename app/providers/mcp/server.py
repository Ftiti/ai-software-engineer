"""Serves a list of tools as an MCP server (stdio, streamable HTTP, WebSocket) with the ``mcp`` SDK.

The platform's own servers (``app/mcp/servers``) give their capability's tools as :class:`ServedTool`s;
this bridge knows nothing about capabilities. Tool errors become MCP error results (``isError``), so the
client sees a readable message, never a crash.
"""

import contextlib
import warnings
from collections.abc import AsyncIterator, Awaitable, Callable, Sequence
from dataclasses import dataclass
from typing import Any

import mcp.types as types
import uvicorn
from mcp.server.lowlevel import NotificationOptions, Server
from mcp.server.stdio import stdio_server
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from mcp.server.websocket import websocket_server
from starlette.applications import Starlette
from starlette.routing import Mount, WebSocketRoute
from starlette.types import Receive, Scope, Send

ToolCall = Callable[[dict[str, Any]], Awaitable[tuple[str, bool]]]  # arguments -> (text, is_error)


@dataclass(frozen=True)
class ServedTool:
    name: str
    description: str
    input_schema: dict[str, Any]
    read_only: bool
    call: ToolCall


class ToolServer:
    def __init__(
        self, name: str, version: str, tools: Sequence[ServedTool], *, instructions: str | None = None
    ) -> None:
        self.name = name
        self._tools = {tool.name: tool for tool in tools}
        self._server: Server[Any, Any] = Server(name, version=version, instructions=instructions)
        self._server.list_tools()(self._list_tools)  # type: ignore[no-untyped-call]
        self._server.call_tool(validate_input=False)(self._call_tool)

    async def _list_tools(self) -> list[types.Tool]:
        return [
            types.Tool(
                name=tool.name,
                description=tool.description,
                inputSchema=tool.input_schema,
                annotations=types.ToolAnnotations(
                    readOnlyHint=tool.read_only, destructiveHint=not tool.read_only
                ),
            )
            for tool in self._tools.values()
        ]

    async def _call_tool(self, name: str, arguments: dict[str, Any]) -> types.CallToolResult:
        tool = self._tools.get(name)
        if tool is None:
            text, is_error = f"Unknown tool {name!r}", True
        else:
            text, is_error = await tool.call(arguments or {})
        return types.CallToolResult(content=[types.TextContent(type="text", text=text)], isError=is_error)

    def _options(self) -> Any:
        return self._server.create_initialization_options(NotificationOptions(tools_changed=False))

    async def run_stdio(self) -> None:
        async with stdio_server() as (read, write):
            await self._server.run(read, write, self._options())

    def asgi_app(self, path: str = "/mcp") -> Starlette:
        """Streamable HTTP at ``path`` and WebSocket at ``path + '/ws'``."""
        manager = StreamableHTTPSessionManager(app=self._server)

        async def http(scope: Scope, receive: Receive, send: Send) -> None:
            await manager.handle_request(scope, receive, send)

        server, options = self._server, self._options()

        class WebSocketApp:  # an ASGI object: Starlette would treat a plain function as a session handler
            async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
                with warnings.catch_warnings():  # WebSocket is outside the MCP spec; kept on purpose
                    warnings.simplefilter("ignore", DeprecationWarning)
                    transport = websocket_server(scope, receive, send)
                async with transport as (read, write):
                    await server.run(read, write, options)

        @contextlib.asynccontextmanager
        async def lifespan(app: Starlette) -> AsyncIterator[None]:
            async with manager.run():
                yield

        return Starlette(
            routes=[WebSocketRoute(f"{path}/ws", WebSocketApp()), Mount(path, app=http)],
            lifespan=lifespan,
        )

    async def run_http(self, host: str = "127.0.0.1", port: int = 8765) -> None:
        config = uvicorn.Config(self.asgi_app(), host=host, port=port, log_level="warning")
        await uvicorn.Server(config).serve()
