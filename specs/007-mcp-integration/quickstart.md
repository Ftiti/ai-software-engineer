# Quickstart: validate the MCP Integration

```bash
uv run ruff check . && uv run ruff format --check . && uv run mypy && uv run pytest
mkdir -p ~/.config/ai-software-engineer/mcp.d
cat > ~/.config/ai-software-engineer/mcp.d/echo.json <<'JSON'
{"command": "uv", "args": ["run", "python", "tests/fixtures/echo_mcp_server.py"]}
JSON
uv run python scripts/mcp_servers.py servers     # echo: ready, version, tools: echo, fail …
uv run python scripts/mcp_servers.py call echo_echo '{"text": "hello"}'
uv run python scripts/mcp_servers.py export      # use the platform's servers from Claude Desktop / Cursor
```

Expected:

- the echo server is discovered from the folder, with its version and tools;
- killing it makes it `unavailable`; it reconnects on the next heartbeat once it works;
- a literal `Authorization` header in a server file is refused with a message to use `${VAR}`.

Architecture validation:

```bash
graphify update .
$(cat graphify-out/.graphify_python) specs/007-mcp-integration/graphify/validate_design.py --phase implemented
```
