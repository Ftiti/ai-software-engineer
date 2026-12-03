"""The platform's terminal capability as an MCP server: `python -m app.mcp.servers.terminal`."""

from app.mcp.schemas import PlatformServer

DEFINITION = PlatformServer(
    name="terminal",
    capability="terminal",
    description="Commands of the workspace: tests and whitelisted commands, no shell, clean environment",
)
