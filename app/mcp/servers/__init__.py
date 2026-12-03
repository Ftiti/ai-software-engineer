"""The platform's capabilities as MCP servers. Every sub-package declaring a ``DEFINITION`` is found by
:class:`~app.mcp.discovery.PlatformServersSource` (no list in the code) and runs with
``python -m app.mcp.servers.<name>``. Adding one = a package with a ``DEFINITION`` and a ``__main__``."""
