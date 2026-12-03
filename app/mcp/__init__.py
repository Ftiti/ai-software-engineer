"""The MCP layer: discover, connect to and use MCP servers through one abstraction.

manager.py ─► discovery.py (sources) · registry.py · router.py ─► client.py ─► session.py
           ─► health.py (heartbeat, retries) · events.py (bus) ─► tools.py (ToolRegistrySync)
session.py ─► transport.py (+ transports/) · authentication.py ─► app/providers/mcp (the SDK)
servers/: the platform's capabilities served as MCP servers.
"""

from app.mcp.authentication import (
    ApiKeyAuth,
    AuthenticationLayer,
    Authenticator,
    AuthSpec,
    Credentials,
    NoAuth,
    OAuthAuth,
    register_authenticator,
)
from app.mcp.client import MCPServerClient
from app.mcp.discovery import (
    ConfigFileSource,
    DirectorySource,
    Discovered,
    DiscoverySource,
    PlatformServersSource,
    discover_all,
    spec_from_entry,
)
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
from app.mcp.exceptions import (
    AuthenticationError,
    AuthenticationUnavailable,
    IncompatibleServer,
    InvalidArguments,
    InvalidServerConfig,
    MCPError,
    MCPTimeout,
    ServerNotFound,
    ServerUnavailable,
    ToolCallError,
    ToolNotFound,
)
from app.mcp.health import HealthMonitor, HealthTracker, RetryPolicy
from app.mcp.manager import ClientFactory, MCPManager
from app.mcp.prompts import MCP_PROMPT
from app.mcp.registry import MCPRegistry
from app.mcp.router import MCPRouter
from app.mcp.schemas import (
    CallOutcome,
    HealthReport,
    MCPTool,
    PlatformServer,
    RefreshReport,
    ServerInfo,
    ServerOrigin,
    ServerSpec,
    ServerStatus,
    ServerView,
)
from app.mcp.session import MCPSession
from app.mcp.tools import MCPToolAdapter, ToolRegistrySync
from app.mcp.transport import Transport, parse_transport, register_transport
from app.mcp.transports import HttpTransport, StdioTransport, WebSocketTransport

__all__ = [
    "MCP_PROMPT",
    "ApiKeyAuth",
    "AuthSpec",
    "AuthenticationError",
    "AuthenticationLayer",
    "AuthenticationUnavailable",
    "Authenticator",
    "CallOutcome",
    "ClientFactory",
    "ConfigFileSource",
    "Credentials",
    "DirectorySource",
    "Discovered",
    "DiscoverySource",
    "HealthMonitor",
    "HealthReport",
    "HealthTracker",
    "HttpTransport",
    "IncompatibleServer",
    "InvalidArguments",
    "InvalidServerConfig",
    "MCPError",
    "MCPEvent",
    "MCPEventBus",
    "MCPManager",
    "MCPRegistry",
    "MCPRouter",
    "MCPServerClient",
    "MCPSession",
    "MCPTimeout",
    "MCPTool",
    "MCPToolAdapter",
    "NoAuth",
    "OAuthAuth",
    "PlatformServer",
    "PlatformServersSource",
    "RefreshReport",
    "RetryPolicy",
    "ServerConnected",
    "ServerConnectionFailed",
    "ServerDisconnected",
    "ServerDiscovered",
    "ServerHealthChanged",
    "ServerInfo",
    "ServerNotFound",
    "ServerOrigin",
    "ServerRemoved",
    "ServerSpec",
    "ServerStatus",
    "ServerUnavailable",
    "ServerUpdated",
    "ServerView",
    "StdioTransport",
    "ToolCallError",
    "ToolNotFound",
    "ToolRegistrySync",
    "ToolsChanged",
    "Transport",
    "WebSocketTransport",
    "discover_all",
    "parse_transport",
    "register_authenticator",
    "register_transport",
    "spec_from_entry",
]
