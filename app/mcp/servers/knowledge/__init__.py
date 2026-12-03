"""The platform's knowledge capability as an MCP server: `python -m app.mcp.servers.knowledge`."""

from app.mcp.schemas import PlatformServer

DEFINITION = PlatformServer(
    name="knowledge",
    capability="knowledge",
    description="Knowledge of the project: index, hybrid search, cited context",
)
