"""The platform's memory capability as an MCP server: `python -m app.mcp.servers.memory`."""

from app.mcp.schemas import PlatformServer

DEFINITION = PlatformServer(
    name="memory",
    capability="memory",
    description="Memory of the platform: remember, recall, forget, summarize (secrets redacted)",
)
