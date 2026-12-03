"""Runs one of the platform's capabilities as an MCP server, for external MCP clients (Claude Desktop,
Cursor…).

The tools are the capability's own tools, built by the composition root from the same settings: the same
workspace, secrets and command rules apply, nothing is rewritten. Each tool declares a read-only hint from
its ``read_only`` flag. Logs go to stderr (stdout carries the protocol in stdio mode).
"""

import argparse
import asyncio
import json
import logging
import sys
from importlib.metadata import PackageNotFoundError, version
from typing import Any

from app.config import Settings, get_settings
from app.container import build_components
from app.mcp.schemas import PlatformServer
from app.providers.mcp import ServedTool, ToolServer
from app.tools import BaseTool
from app.tools.adapters import LocalToolAdapter
from app.tools.interfaces import ToolError

logger = logging.getLogger(__name__)


def platform_version() -> str:
    try:
        return version("ai-software-engineer")
    except PackageNotFoundError:
        return "0.0.0"


def served(tool: BaseTool[Any]) -> ServedTool:
    adapter = LocalToolAdapter(tool)

    async def call(arguments: dict[str, object]) -> tuple[str, bool]:
        try:
            output = await adapter.execute(dict(arguments))
        except ToolError as exc:  # refusals and validation errors: readable for the client
            return str(exc), True
        except Exception as exc:
            logger.exception("Tool %s failed", tool.name)
            return f"{type(exc).__name__}: {exc}", True
        text = output if isinstance(output, str) else json.dumps(output, ensure_ascii=False, default=str)
        return text, False

    return ServedTool(tool.name, tool.description, tool.input_schema, tool.read_only, call)


def build_server(definition: PlatformServer, settings: Settings | None = None) -> ToolServer:
    built = build_components(settings or get_settings())
    capability = next((c for c in built.capabilities if c.name == definition.capability), None)
    if capability is None:
        raise SystemExit(
            f"The {definition.capability} capability is disabled in the configuration: nothing to serve"
        )
    return ToolServer(
        f"platform-{definition.name}",
        platform_version(),
        [served(tool) for tool in capability.tools],
        instructions=capability.prompt,
    )


def main(definition: PlatformServer, argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog=f"python -m app.mcp.servers.{definition.name}", description=definition.description
    )
    parser.add_argument(
        "--http", action="store_true", help="serve streamable HTTP (and WebSocket at /mcp/ws)"
    )
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args(argv)
    logging.basicConfig(stream=sys.stderr, level=logging.WARNING)
    server = build_server(definition)
    asyncio.run(server.run_http(args.host, args.port) if args.http else server.run_stdio())
    return 0
