"""Minimal MCP server over stdio, launched by the MCP integration tests."""

import asyncio

from mcp.server.fastmcp import Context, FastMCP

server = FastMCP("echo-test")


@server.tool()
def echo(text: str) -> str:
    """Return the given text unchanged."""
    return text


@server.tool()
def fail(reason: str) -> str:
    """Always fail with the given reason."""
    raise ValueError(reason)


@server.tool()
async def slow(seconds: float) -> str:
    """Answer after a delay."""
    await asyncio.sleep(seconds)
    return "late"


@server.tool()
async def grow(ctx: Context) -> str:  # type: ignore[type-arg]
    """Add a tool and tell the client that the tool list changed."""

    @server.tool(name="added")
    def added() -> str:
        """A tool added at run time."""
        return "new"

    await ctx.session.send_tool_list_changed()
    return "grown"


@server.tool()
def crash() -> str:
    """Kill the server process (tests reconnection)."""
    import os

    os._exit(1)


if __name__ == "__main__":
    server.run()  # stdio transport
