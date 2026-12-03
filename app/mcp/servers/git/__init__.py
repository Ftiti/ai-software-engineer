"""The platform's git capability as an MCP server: `python -m app.mcp.servers.git`."""

from app.mcp.schemas import PlatformServer

DEFINITION = PlatformServer(
    name="git",
    capability="git",
    description="Git of the workspace: status, diff, log, branches, commits (push only when GIT_ALLOW_PUSH)",
)
