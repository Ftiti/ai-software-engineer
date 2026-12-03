"""``python -m app.mcp.servers``: list the platform's MCP servers and how to start them."""

import asyncio

from app.mcp.discovery import PlatformServersSource


def main() -> None:
    found = asyncio.run(PlatformServersSource().discover())
    for spec in found.specs:
        print(f"{spec.name:22} capability={spec.capability:18} {spec.transport.describe()}")


if __name__ == "__main__":
    main()
