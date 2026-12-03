"""The MCP layer from the terminal: servers, tools, health, calls, and the platform's servers for other
MCP clients.

Usage:
    uv run python scripts/mcp_servers.py servers            # status, version, latency, availability, tools
    uv run python scripts/mcp_servers.py tools [server]
    uv run python scripts/mcp_servers.py health             # ping every connected server
    uv run python scripts/mcp_servers.py call echo_echo '{"text": "hello"}'
    uv run python scripts/mcp_servers.py export             # mcpServers snippet for Claude Desktop / Cursor

Servers come from MCP_CONFIG_PATH (project), MCP_CONFIG_DIR (one file per server) and the platform.
"""

import argparse
import asyncio
import json
import sys

from app.config import get_settings
from app.container import build_mcp_manager
from app.mcp import MCPError, MCPEvent, MCPManager, ServerStatus


async def show_event(event: MCPEvent) -> None:
    print(f"  · {event.type} {event.server}", file=sys.stderr)


def servers(manager: MCPManager) -> None:
    for view in manager.servers():
        info = (
            f"{view.info.name} {view.info.version} (MCP {view.info.protocol_version})" if view.info else "-"
        )
        health = view.health
        latency = f"{health.latency_ms:.0f} ms" if health.latency_ms is not None else "-"
        availability = f"{health.availability:.0%}" if health.availability is not None else "-"
        print(f"{view.name:22} {view.status:11} {view.origin:11} {info}")
        print(f"{'':22} {view.transport}")
        print(
            f"{'':22} capability={view.capability} latency={latency} availability={availability} "
            f"tools={len(view.tools)}"
        )
        for problem in [view.error, *view.warnings]:
            if problem:
                print(f"{'':22} ! {problem}")
    for warning in manager.warnings:
        print(f"warning: {warning}")


def export(manager: MCPManager) -> None:
    platform = {
        v.name: {"command": v.transport.split(": ", 1)[1].split(" ")[0], "args": v.transport.split(" ")[2:]}
        for v in manager.servers()
        if v.status is ServerStatus.EXPOSED
    }
    print(json.dumps({"mcpServers": platform}, indent=2))
    print(
        '\n# Add FS_WORKSPACE_ROOT (and other settings) in an "env" block to point a server at a project.',
        file=sys.stderr,
    )


async def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("command", choices=["servers", "tools", "health", "call", "export"])
    parser.add_argument("args", nargs="*")
    args = parser.parse_args(argv[1:])
    manager = build_mcp_manager(get_settings())
    manager.events.subscribe(MCPEvent, show_event)
    await manager.start()
    try:
        if args.command == "servers":
            servers(manager)
        elif args.command == "tools":
            for tool in manager.tools(args.args[0] if args.args else None):
                flag = "read-only" if tool.read_only else "modifying"
                print(f"{tool.qualified_name:40} {flag:9} {tool.description[:80]}")
        elif args.command == "health":
            for view in manager.servers():
                if view.status in (ServerStatus.READY, ServerStatus.DEGRADED, ServerStatus.UNAVAILABLE):
                    report = await manager.ping(view.name)
                    print(
                        f"{view.name:22} {report.status:11} latency={report.latency_ms} ms "
                        f"availability={report.availability} failures={report.consecutive_failures}"
                    )
        elif args.command == "call":
            if not args.args:
                parser.error("call needs a tool name and optional JSON arguments")
            arguments = json.loads(args.args[1]) if len(args.args) > 1 else {}
            outcome = await manager.call(args.args[0], arguments)
            print(outcome.text)
            return 1 if outcome.is_error else 0
        else:
            export(manager)
        return 0
    except MCPError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    finally:
        await manager.stop()


if __name__ == "__main__":
    sys.exit(asyncio.run(main(sys.argv)))
