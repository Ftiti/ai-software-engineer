"""A persistent session with one MCP server: open, close, reconnect.

The provider's context manager (transport + protocol) must be entered and left in one task (anyio), so a
background *owner* task holds it open until :meth:`MCPSession.close`; requests from any task share the
protocol session. Opening is bounded by the connect timeout; credentials are resolved at each opening.
"""

import asyncio
import contextlib
import logging

from app.mcp.authentication import AuthenticationLayer
from app.mcp.exceptions import MCPTimeout, ServerUnavailable
from app.mcp.schemas import ServerInfo, ServerSpec
from app.mcp.transport import Transport
from app.providers.mcp import Connector, ConnectorError, Notify, ProtocolSession

logger = logging.getLogger(__name__)
CLOSE_TIMEOUT = 5.0


class MCPSession:
    def __init__(
        self,
        spec: ServerSpec,
        connector: Connector,
        auth: AuthenticationLayer,
        *,
        connect_timeout: float = 20.0,
        on_notification: Notify | None = None,
    ) -> None:
        self.spec = spec
        self._connector = connector
        self._auth = auth
        self._connect_timeout = connect_timeout
        self._on_notification = on_notification
        self._protocol: ProtocolSession | None = None
        self._task: asyncio.Future[None] | None = None  # the owner task
        self._closing: asyncio.Event | None = None
        self.info: ServerInfo | None = None
        self.opened = 0  # how many times the session was opened (reconnections + 1)

    @property
    def is_open(self) -> bool:
        return self._protocol is not None and self._task is not None and not self._task.done()

    def protocol(self) -> ProtocolSession:
        if not self.is_open or self._protocol is None:
            raise ServerUnavailable(f"MCP server {self.spec.name!r} is not connected")
        return self._protocol

    async def open(self) -> ServerInfo:
        """Open (or re-open) the session and run the handshake; returns what the server says it is."""
        if self.is_open and self.info is not None:
            return self.info
        await self.close()
        transport: Transport = self.spec.transport  # sessions know only the transport abstraction
        credentials = await self._auth.credentials(self.spec.auth, stdio=transport.is_stdio)
        endpoint = transport.endpoint(credentials, self._auth.lookup)
        ready: asyncio.Future[ProtocolSession] = asyncio.get_running_loop().create_future()
        closing = asyncio.Event()

        async def owner() -> None:
            try:
                async with self._connector.open(
                    endpoint, timeout=self._connect_timeout, on_notification=self._on_notification
                ) as protocol:
                    if not ready.done():
                        ready.set_result(protocol)
                    await closing.wait()
            except Exception as exc:
                if not ready.done():
                    ready.set_exception(exc)
                else:
                    logger.debug("MCP session %s ended: %s", self.spec.name, exc)
            finally:
                self._protocol = None

        task = asyncio.create_task(owner(), name=f"mcp-session-{self.spec.name}")
        try:
            async with asyncio.timeout(self._connect_timeout):
                protocol = await asyncio.shield(ready)
                raw = await protocol.initialize()
        except TimeoutError as exc:
            await self._stop(task, closing)
            raise MCPTimeout(
                f"MCP server {self.spec.name!r} did not open within {self._connect_timeout:g}s"
            ) from exc
        except ConnectorError as exc:
            await self._stop(task, closing)
            raise ServerUnavailable(f"MCP server {self.spec.name!r} cannot be reached: {exc}") from exc
        except BaseException:
            await self._stop(task, closing)
            raise
        self._protocol, self._task, self._closing = protocol, task, closing
        self.opened += 1
        self.info = ServerInfo(
            name=raw.name,
            version=raw.version,
            protocol_version=raw.protocol_version,
            capabilities=list(raw.capabilities),
            instructions=raw.instructions,
        )
        return self.info

    async def close(self) -> None:
        task, closing = self._task, self._closing
        self._task = self._closing = None
        self._protocol = None
        if task is not None and closing is not None:
            await self._stop(task, closing)

    async def reconnect(self) -> ServerInfo:
        await self.close()
        return await self.open()

    @staticmethod
    async def _stop(task: asyncio.Future[None], closing: asyncio.Event) -> None:
        closing.set()
        try:
            await asyncio.wait_for(asyncio.shield(task), CLOSE_TIMEOUT)
        except (TimeoutError, Exception):
            task.cancel()
            with contextlib.suppress(BaseException):
                await task
