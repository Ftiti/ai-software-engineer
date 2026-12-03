"""The platform's filesystem capability as an MCP server: `python -m app.mcp.servers.filesystem`."""

from app.mcp.schemas import PlatformServer

DEFINITION = PlatformServer(
    name="filesystem",
    capability="filesystem",
    description="Files of the workspace: list, read, write (secrets invisible, outside refused)",
)
