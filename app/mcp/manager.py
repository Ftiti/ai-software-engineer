"""The MCP manager: the one entry point of the MCP layer.

::

    start ─► discover (sources) ─► register ─► connect every server concurrently ─► tools ─► events
    call  ─► router ─► server client (session, timeout, safe retries) ─► CallOutcome
    heartbeat ─► ping ready servers; reconnect unavailable ones          refresh ─► added / changed / removed

It manages connected servers and their sessions, keeps the registry (servers, versions, capabilities,
tools, health) and publishes :mod:`app.mcp.events`; the tool system follows through
:class:`~app.mcp.tools.ToolRegistrySync`, so no consumer depends on MCP.
"""

import asyncio
import contextlib
import logging
from collections.abc import Callable, Sequence
from typing import Any

from app.mcp.client import MCPServerClient
from app.mcp.discovery import DiscoverySource, discover_all
from app.mcp.events import (
    MCPEvent,
    MCPEventBus,
    ServerConnected,
    ServerConnectionFailed,
    ServerDisconnected,
    ServerDiscovered,
    ServerHealthChanged,
    ServerRemoved,
    ServerUpdated,
    ToolsChanged,
)
from app.mcp.exceptions import MCPError
from app.mcp.health import HealthMonitor
from app.mcp.registry import MCPRegistry
from app.mcp.router import MCPRouter
from app.mcp.schemas import (
    USABLE,
    CallOutcome,
    HealthReport,
    MCPTool,
    RefreshReport,
    ServerOrigin,
    ServerSpec,
    ServerStatus,
    ServerView,
)
from app.providers.mcp import Notify

logger = logging.getLogger(__name__)
ClientFactory = Callable[[ServerSpec, Notify], MCPServerClient]


class MCPManager:
    def __init__(
        self,
        sources: Sequence[DiscoverySource],
        client_factory: ClientFactory,
        *,
        bus: MCPEventBus | None = None,
        heartbeat_interval: float = 30.0,
        concurrency: int = 8,
    ) -> None:
        self.events = bus or MCPEventBus()
        self._sources = list(sources)
        self._factory = client_factory
        self._registry = MCPRegistry()
        self._clients: dict[str, MCPServerClient] = {}
        self.router = MCPRouter(self._registry, self._clients)
        self._monitor = HealthMonitor(self.heartbeat, heartbeat_interval)
        self._limit = asyncio.Semaphore(concurrency)
        self._lock = asyncio.Lock()
        self.warnings: list[str] = []

    # -- lifecycle -------------------------------------------------------------------------------

    async def start(self) -> RefreshReport:
        report = await self.refresh()
        self._monitor.start()
        return report

    async def stop(self) -> None:
        await self._monitor.stop()
        await asyncio.gather(*(client.close() for client in self._clients.values()), return_exceptions=True)

    async def refresh(self) -> RefreshReport:
        """Run discovery again: connect new servers, reconnect changed ones, close removed ones."""
        async with self._lock:
            specs, warnings = await discover_all(self._sources)
            self.warnings = warnings
            known = {
                e.spec.name: e.spec for e in self._registry.entries() if e.spec.origin != ServerOrigin.CODE
            }
            removed = sorted(set(known) - set(specs))
            added = sorted(n for n in specs if n not in self._registry)
            changed = sorted(n for n in specs if n in known and known[n].fingerprint != specs[n].fingerprint)
            for name in removed:
                await self._remove(name)
            for name in changed:
                await self._disconnect(name, "its configuration changed")
            for name in added + changed:
                await self._register(specs[name])
            await asyncio.gather(*(self._connect(name) for name in added + changed))
            for warning in warnings:
                logger.warning("MCP discovery: %s", warning)
            return RefreshReport(added=added, changed=changed, removed=removed, warnings=warnings)

    async def add_server(self, spec: ServerSpec) -> ServerView:
        """Register a server from code (it overrides any discovered server of the same name)."""
        async with self._lock:
            spec = spec.model_copy(update={"origin": ServerOrigin.CODE})
            if spec.name in self._registry:
                await self._disconnect(spec.name, "replaced")
            await self._register(spec)
        await self._connect(spec.name)
        return self.server(spec.name)

    async def remove_server(self, name: str) -> None:
        async with self._lock:
            await self._remove(name)

    # -- queries ---------------------------------------------------------------------------------

    def servers(self) -> list[ServerView]:
        return [self.server(name) for name in self._registry.names()]

    def server(self, name: str) -> ServerView:
        entry = self._registry.entry(name)
        client = self._clients[name]
        return ServerView(
            name=name,
            origin=entry.spec.origin,
            source=entry.spec.source,
            transport=entry.spec.transport.describe(),
            role=entry.spec.role,
            capability=entry.spec.capability,
            status=client.status,
            info=client.info,
            tools=[t.qualified_name for t in entry.tools],
            health=client.health(),
            error=client.error,
            warnings=[*client.warnings, *entry.warnings],
        )

    def tools(self, server: str | None = None) -> list[MCPTool]:
        return self._registry.tools(server)

    def capabilities(self) -> dict[str, list[str]]:
        return self._registry.capabilities()

    # -- requests --------------------------------------------------------------------------------

    async def call(self, qualified: str, arguments: dict[str, Any] | None = None) -> CallOutcome:
        client, _ = self.router.resolve(qualified)
        before = client.status
        try:
            return await self.router.route(qualified, arguments)
        finally:
            await self._health_changed(client, before)

    async def ping(self, name: str) -> HealthReport:
        self._registry.entry(name)
        client = self._clients[name]
        before = client.status
        with contextlib.suppress(MCPError):  # the failure is recorded in the client's health
            await client.ping()
        await self._health_changed(client, before)
        return client.health()

    async def heartbeat(self) -> None:
        """Ping every usable server; try to reconnect the unavailable ones."""

        async def beat(name: str, client: MCPServerClient) -> None:
            if client.status in USABLE:
                await self.ping(name)
            elif client.status is ServerStatus.UNAVAILABLE and client.spec.role == "connect":
                await self._connect(name)

        await asyncio.gather(*(beat(n, c) for n, c in list(self._clients.items())))

    # -- internals -------------------------------------------------------------------------------

    async def _register(self, spec: ServerSpec) -> None:
        self._registry.put(spec)

        async def notify(kind: str) -> None:
            await self._on_notification(spec.name, kind)

        self._clients[spec.name] = self._factory(spec, notify)
        await self.events.publish(ServerDiscovered(server=spec.name, origin=spec.origin, source=spec.source))

    async def _connect(self, name: str) -> None:
        client = self._clients[name]
        if client.status in (ServerStatus.EXPOSED, ServerStatus.DISABLED):
            return
        previous = client.info.version if client.info else None
        async with self._limit:
            try:
                await client.connect()
            except MCPError as exc:
                self._registry.entry(name).error = str(exc)
                await self.events.publish(ServerConnectionFailed(server=name, error=str(exc)))
                await self._update_tools(name, [])
                return
        assert client.info is not None
        self._registry.entry(name).info, self._registry.entry(name).error = client.info, None
        await self.events.publish(
            ServerConnected(
                server=name,
                version=client.info.version,
                protocol_version=client.info.protocol_version,
                tools=len(client.tools),
            )
        )
        if previous is not None and previous != client.info.version:
            await self.events.publish(
                ServerUpdated(server=name, previous_version=previous, version=client.info.version)
            )
        await self._update_tools(name, client.tools)

    async def _update_tools(self, name: str, tools: list[MCPTool]) -> None:
        added, removed = self._registry.set_tools(name, tools)
        if added or removed:
            await self.events.publish(ToolsChanged(server=name, added=added, removed=removed))

    async def _disconnect(self, name: str, reason: str) -> None:
        client = self._clients.pop(name, None)
        if client is not None:
            await client.close()
            await self.events.publish(ServerDisconnected(server=name, reason=reason))

    async def _remove(self, name: str) -> None:
        await self._disconnect(name, "removed")
        entry = self._registry.remove(name)
        removed = [t.qualified_name for t in entry.tools]
        if removed:
            await self.events.publish(ToolsChanged(server=name, removed=removed))
        await self.events.publish(ServerRemoved(server=name))

    async def _on_notification(self, name: str, kind: str) -> None:
        client = self._clients.get(name)
        if kind != "tools/list_changed" or client is None or not client.session.is_open:
            return
        try:
            client.tools = await client.list_tools()
        except MCPError as exc:
            logger.warning("MCP server %s: tools could not be listed again: %s", name, exc)
            return
        await self._update_tools(name, client.tools)

    async def _health_changed(self, client: MCPServerClient, before: ServerStatus) -> None:
        after = client.status
        if after != before:
            await self.events.publish(
                ServerHealthChanged(
                    server=client.spec.name,
                    previous=before,
                    status=after,
                    latency_ms=client.tracker.latency_ms,
                )
            )


__all__ = ["ClientFactory", "MCPEvent", "MCPManager"]
