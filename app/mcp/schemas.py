"""Data of the MCP layer: server specifications, server state, tools, health, call outcomes."""

import re
from datetime import datetime
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.mcp.authentication import AuthSpec
from app.mcp.transport import Transport

_INVALID = re.compile(r"[^a-zA-Z0-9_-]")


def normalise_name(name: str, limit: int = 64) -> str:
    """A name every LLM API accepts: ``[a-zA-Z0-9_-]``, at most ``limit`` characters."""
    return _INVALID.sub("_", name)[:limit]


def qualified_name(server: str, tool: str) -> str:
    """``<server>_<tool>``: two servers may expose a tool with the same name."""
    return normalise_name(f"{server}_{tool}")


class ServerStatus(StrEnum):
    DISCOVERED = "discovered"
    CONNECTING = "connecting"
    READY = "ready"
    DEGRADED = "degraded"
    UNAVAILABLE = "unavailable"
    CLOSED = "closed"
    DISABLED = "disabled"
    EXPOSED = "exposed"  # a platform server: listed and exportable, never connected by the platform


USABLE = frozenset({ServerStatus.READY, ServerStatus.DEGRADED})


class ServerOrigin(StrEnum):
    PLATFORM = "platform"
    CONFIG_FILE = "config_file"
    CONFIG_DIR = "config_dir"
    CODE = "code"


ORIGIN_PRECEDENCE = {
    ServerOrigin.PLATFORM: 0,
    ServerOrigin.CONFIG_FILE: 1,
    ServerOrigin.CONFIG_DIR: 2,
    ServerOrigin.CODE: 3,
}


class _Model(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class ServerSpec(_Model):
    model_config = ConfigDict(frozen=True, extra="forbid", arbitrary_types_allowed=True)

    name: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,40}$")
    origin: ServerOrigin = ServerOrigin.CODE
    source: str = "code"
    transport: Transport
    enabled: bool = True
    auth: AuthSpec = Field(default_factory=AuthSpec)
    min_version: str | None = None
    connect_timeout: float | None = Field(default=None, gt=0)
    request_timeout: float | None = Field(default=None, gt=0)
    max_attempts: int | None = Field(default=None, ge=1)
    trust_read_only_hints: bool = False
    capability: str = "mcp"
    max_tools: int | None = Field(default=None, ge=1)
    tags: list[str] = Field(default_factory=list)
    role: Literal["connect", "exposed"] = "connect"
    fingerprint: str = ""


class ServerInfo(_Model):
    name: str
    version: str
    protocol_version: str
    capabilities: list[str] = Field(default_factory=list)
    instructions: str | None = None


class MCPTool(_Model):
    server: str
    name: str
    qualified_name: str
    description: str = ""
    input_schema: dict[str, Any] = Field(default_factory=dict)
    read_only: bool = False
    annotations: dict[str, Any] = Field(default_factory=dict)


class HealthReport(_Model):
    status: ServerStatus
    latency_ms: float | None = None
    latency_avg_ms: float | None = None
    availability: float | None = Field(default=None, ge=0, le=1)
    consecutive_failures: int = 0
    last_ok: datetime | None = None
    last_error: str | None = None
    checked_at: datetime | None = None


class CallOutcome(_Model):
    text: str
    is_error: bool = False
    structured: dict[str, Any] | None = None
    attempts: int = 1
    duration_ms: int = 0


class ServerView(_Model):
    """What the developer and the tools see of a server (never its credentials)."""

    name: str
    origin: ServerOrigin
    source: str
    transport: str
    role: str
    capability: str
    status: ServerStatus
    info: ServerInfo | None = None
    tools: list[str] = Field(default_factory=list)
    health: HealthReport
    error: str | None = None
    warnings: list[str] = Field(default_factory=list)


class PlatformServer(_Model):
    """Declared by each package of ``app/mcp/servers`` (``DEFINITION``)."""

    name: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    capability: str
    description: str


class RefreshReport(_Model):
    added: list[str] = Field(default_factory=list)
    changed: list[str] = Field(default_factory=list)
    removed: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
