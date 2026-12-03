"""MCP events, published on the shared bus (:mod:`app.utils.events`): the tool system's synchronisation,
the CLI and any observer react to servers and tools changing, without the manager calling them."""

from datetime import UTC, datetime

from pydantic import BaseModel, ConfigDict, Field

from app.mcp.schemas import ServerStatus
from app.utils.events import EventBus


class MCPEvent(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    server: str
    at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    @property
    def type(self) -> str:
        return type(self).__name__


class ServerDiscovered(MCPEvent):
    origin: str
    source: str


class ServerConnected(MCPEvent):
    version: str
    protocol_version: str
    tools: int


class ServerDisconnected(MCPEvent):
    reason: str


class ServerConnectionFailed(MCPEvent):
    error: str


class ServerUpdated(MCPEvent):
    previous_version: str
    version: str


class ServerRemoved(MCPEvent):
    pass


class ToolsChanged(MCPEvent):
    added: list[str] = Field(default_factory=list)
    removed: list[str] = Field(default_factory=list)


class ServerHealthChanged(MCPEvent):
    previous: ServerStatus
    status: ServerStatus
    latency_ms: float | None = None


class MCPEventBus(EventBus[MCPEvent]):
    """The MCP layer's bus."""
