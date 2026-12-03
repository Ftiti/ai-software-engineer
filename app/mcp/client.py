"""One MCP server, as the rest of the layer uses it: connect (with version check and tool discovery),
call tools with timeouts and safe retries, ping, and track health."""

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable
from typing import Any, TypeVar

from packaging.version import InvalidVersion, Version

from app.mcp.exceptions import (
    AuthenticationError,
    IncompatibleServer,
    InvalidServerConfig,
    MCPError,
    MCPTimeout,
    ServerUnavailable,
    ToolCallError,
)
from app.mcp.health import HealthTracker, RetryPolicy
from app.mcp.schemas import (
    CallOutcome,
    HealthReport,
    MCPTool,
    ServerInfo,
    ServerSpec,
    ServerStatus,
    qualified_name,
)
from app.mcp.serializer import check_arguments, result_text
from app.mcp.session import MCPSession
from app.providers.mcp import ProtocolFailure, RequestTimeout, SessionClosed

logger = logging.getLogger(__name__)
T = TypeVar("T")
NOT_RETRYABLE = (AuthenticationError, IncompatibleServer, InvalidServerConfig, ToolCallError)


class MCPServerClient:
    def __init__(
        self,
        spec: ServerSpec,
        session: MCPSession,
        *,
        request_timeout: float = 25.0,
        retry: RetryPolicy | None = None,
        tracker: HealthTracker | None = None,
        max_tools: int = 128,
        max_result_chars: int = 20000,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self.spec = spec
        self.session = session
        self._timeout = request_timeout
        self._retry = retry or RetryPolicy()
        self.tracker = tracker or HealthTracker()
        self._max_tools = max_tools
        self._max_chars = max_result_chars
        self._sleep = sleep
        self._state: ServerStatus | None = ServerStatus.DISCOVERED
        self.info: ServerInfo | None = None
        self.tools: list[MCPTool] = []
        self.warnings: list[str] = []
        self.error: str | None = None

    # -- state -----------------------------------------------------------------------------------

    @property
    def status(self) -> ServerStatus:
        if self.spec.role == "exposed":
            return ServerStatus.EXPOSED
        if not self.spec.enabled:
            return ServerStatus.DISABLED
        if self._state is not None:
            return self._state
        if not self.session.is_open:
            return ServerStatus.UNAVAILABLE
        return self.tracker.status()

    def health(self) -> HealthReport:
        return self.tracker.report(self.status)

    # -- connection ------------------------------------------------------------------------------

    async def connect(self) -> None:
        """Open the session, check the version, list the tools; retried with backoff."""
        self._state = ServerStatus.CONNECTING
        error: MCPError = ServerUnavailable(f"MCP server {self.spec.name!r} was not reached")
        for attempt in range(1, self._retry.max_attempts + 1):
            started = time.perf_counter()
            try:
                self.info = await self.session.open()
                self._check_version(self.info)
                self.tools = await self.list_tools()
            except NOT_RETRYABLE as exc:
                await self._give_up(exc)
                raise
            except MCPError as exc:
                error = exc
                self.tracker.failure(str(exc))
                await self.session.close()
                if attempt < self._retry.max_attempts:
                    await self._sleep(self._retry.delay(attempt))
                continue
            self.tracker.success((time.perf_counter() - started) * 1000)
            self._state, self.error = None, None
            return
        await self._give_up(error)
        raise error

    async def _give_up(self, error: Exception) -> None:
        self.error = str(error)
        self._state = ServerStatus.UNAVAILABLE
        await self.session.close()

    def _check_version(self, info: ServerInfo) -> None:
        minimum = self.spec.min_version
        if not minimum:
            return
        try:
            too_old = Version(info.version) < Version(minimum)
        except InvalidVersion:
            too_old = True
        if too_old:
            raise IncompatibleServer(
                f"MCP server {self.spec.name!r} is version {info.version}; at least {minimum} is required"
            )

    async def list_tools(self) -> list[MCPTool]:
        """Every tool of the server (all pages), up to ``max_tools``."""
        protocol = self.session.protocol()
        found: list[MCPTool] = []
        cursor: str | None = None
        self.warnings = [w for w in self.warnings if not w.startswith("Only the first")]
        while True:
            page = await self._request(protocol.list_tools(cursor))
            for raw in page.tools:
                if len(found) == self._max_tools:
                    self.warnings.append(f"Only the first {self._max_tools} tools are used (maxTools)")
                    return found
                trusted = self.spec.trust_read_only_hints and raw.annotations.get("readOnlyHint") is True
                found.append(
                    MCPTool(
                        server=self.spec.name,
                        name=raw.name,
                        qualified_name=qualified_name(self.spec.name, raw.name),
                        description=raw.description,
                        input_schema=raw.input_schema or {"type": "object"},
                        read_only=trusted,
                        annotations=raw.annotations,
                    )
                )
            cursor = page.next_cursor
            if not cursor:
                return found

    async def close(self) -> None:
        await self.session.close()
        self._state = ServerStatus.CLOSED

    # -- requests --------------------------------------------------------------------------------

    async def call(self, tool: MCPTool, arguments: dict[str, Any] | None) -> CallOutcome:
        """Call a tool. Retried only when safe: the request was not sent, or the tool is read-only."""
        values = check_arguments(arguments)
        started = time.perf_counter()
        attempt = 0
        while True:
            attempt += 1
            if not self.session.is_open:
                await self.connect()  # nothing was sent yet; connect() has its own retries
            sent = False
            try:
                protocol = self.session.protocol()
                sent = True
                raw = await self._request(protocol.call_tool(tool.name, values, self._timeout))
            except MCPError as exc:
                self.tracker.failure(str(exc))
                if isinstance(exc, ServerUnavailable):
                    await self.session.close()
                retry = attempt < self._retry.max_attempts and self._retry.retryable_call(
                    sent=sent, read_only=tool.read_only
                )
                if not retry or isinstance(exc, NOT_RETRYABLE):
                    raise
                await self._sleep(self._retry.delay(attempt))
                continue
            duration = (time.perf_counter() - started) * 1000
            self.tracker.success(duration)
            return CallOutcome(
                text=result_text(raw.content, raw.structured, self._max_chars),
                is_error=raw.is_error,
                structured=raw.structured,
                attempts=attempt,
                duration_ms=int(duration),
            )

    async def ping(self) -> float:
        """Latency of a ping, in milliseconds."""
        started = time.perf_counter()
        try:
            await self._request(self.session.protocol().ping(self._timeout))
        except MCPError as exc:
            self.tracker.failure(str(exc))
            if isinstance(exc, ServerUnavailable):
                await self.session.close()
            raise
        latency = (time.perf_counter() - started) * 1000
        self.tracker.success(latency)
        return latency

    async def _request(self, request: Awaitable[T]) -> T:
        try:
            return await request
        except RequestTimeout as exc:
            raise MCPTimeout(f"MCP server {self.spec.name!r}: {exc}") from exc
        except SessionClosed as exc:
            raise ServerUnavailable(f"MCP server {self.spec.name!r}: {exc}") from exc
        except ProtocolFailure as exc:
            raise ToolCallError(f"MCP server {self.spec.name!r}: {exc}") from exc
