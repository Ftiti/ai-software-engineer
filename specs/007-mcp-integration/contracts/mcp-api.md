# Contracts: MCP Integration

## In-process API

```python
manager: MCPManager = build_mcp_manager(settings)  # composition root
await manager.start()  # discover, connect concurrently, list tools, publish events
manager.servers()  # list[ServerView]: status, version, capabilities, tools, health
manager.tools(server=None)  # list[MCPTool]
await manager.call("docs_search", {"q": "auth"})  # CallOutcome (router: timeouts, safe retries)
await manager.add_server(spec)  # dynamic registration (origin=code)
await manager.remove_server("docs")
await manager.refresh()  # re-run discovery: added / changed / removed servers
await manager.ping("docs")  # HealthReport
manager.events.subscribe(ToolsChanged, handler)
await manager.stop()  # close every session
```

`ToolRegistrySync(manager, tool_registry)` registers `MCPToolAdapter`s (spec: qualified name, description,
schema, `source="mcp"`, `read_only`) and follows `ToolsChanged`, `ServerConnected`, `ServerRemoved`,
`ServerUnavailable` (tools stay registered while a server reconnects; a call returns a readable error).

## Ports

| Port | Method | Implementations |
|---|---|---|
| `DiscoverySource` | `name`; `async discover() -> list[ServerSpec]` | `PlatformServersSource`, `ConfigFileSource`, `DirectorySource` |
| `Transport` | `type`; `endpoint(credentials) -> Endpoint`; `describe() -> str` | `StdioTransport`, `HttpTransport` (streamable_http, sse), `WebSocketTransport` |
| `Authenticator` | `type`; `async credentials(spec) -> Credentials` | `NoAuth`, `ApiKeyAuth`, `OAuthAuth` (declared) |
| `Connector` (provider) | `open(endpoint, on_notification)` | `SdkConnector`; tests: `FakeConnector` |

Registration: `register_transport(type, factory)`, `register_authenticator(type, factory)`,
`MCPManager(sources=[...])`, a new platform server = a package in `app/mcp/servers/` with a `DEFINITION`.

## CLI (`scripts/mcp_servers.py`)

```bash
uv run python scripts/mcp_servers.py servers            # name, origin, status, version, latency, availability, tools
uv run python scripts/mcp_servers.py tools [server]
uv run python scripts/mcp_servers.py health
uv run python scripts/mcp_servers.py call docs_search '{"q": "auth"}'
uv run python scripts/mcp_servers.py export             # mcpServers snippet for Claude Desktop / Cursor
python -m app.mcp.servers                       # the platform's servers
python -m app.mcp.servers.filesystem [--http --port 8765]
```

## Platform servers

| Server | Capability | Tools (read-only hint) |
|---|---|---|
| `platform-filesystem` | filesystem | list_files ✓, read_file ✓, write_file, create_file, delete_file |
| `platform-git` | git | git_status ✓ … git_commit, git_push (only with `GIT_ALLOW_PUSH`) |
| `platform-terminal` | terminal | run_tests ✓, run_pytest ✓, execute_command … |
| `platform-knowledge` | knowledge | index_project ✓, search_knowledge ✓, retrieve_context ✓, rebuild_index ✓ |
| `platform-memory` | memory | remember ✓, recall ✓, summarize_memory ✓, forget |

Each server applies the capability's own rules (workspace, secrets, whitelists) from the same settings.
