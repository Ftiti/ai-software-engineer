"""The MCP SDK provider (constitution 1.4.0): protocol sessions over stdio, streamable HTTP, SSE and
WebSocket (``connector.py``), the bridge that serves tools as an MCP server (``server.py``) and the reading
of server files (``config.py``). The MCP layer (``app/mcp``) knows only these contracts."""

from app.providers.mcp.config import (
    ConfigFileError,
    ServerFile,
    environment_variable,
    read_server_dir,
    read_server_file,
)
from app.providers.mcp.connector import (
    ConnectionFailed,
    Connector,
    ConnectorError,
    Endpoint,
    Notify,
    ProtocolFailure,
    ProtocolSession,
    RawResult,
    RawServerInfo,
    RawTool,
    RawToolPage,
    RequestTimeout,
    SdkConnector,
    SessionClosed,
)
from app.providers.mcp.server import ServedTool, ToolServer

__all__ = [
    "ConfigFileError",
    "ConnectionFailed",
    "Connector",
    "ConnectorError",
    "Endpoint",
    "Notify",
    "ProtocolFailure",
    "ProtocolSession",
    "RawResult",
    "RawServerInfo",
    "RawTool",
    "RawToolPage",
    "RequestTimeout",
    "SdkConnector",
    "ServedTool",
    "ServerFile",
    "SessionClosed",
    "ToolServer",
    "environment_variable",
    "read_server_dir",
    "read_server_file",
]
