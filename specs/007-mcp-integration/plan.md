# Implementation Plan: MCP Integration

**Branch**: `007-mcp-integration` (work on `main`) | **Date**: 2026-12-03 | **Spec**: [spec.md](spec.md)

## Summary

`app/mcp/` becomes the platform's MCP layer:

- **Discovery**: sources give server specifications (project file, personal folder, the platform's own
  servers). The `MCPRegistry` keeps servers, versions, capabilities, tools and health.
- **Sessions**: `MCPSession` keeps one persistent session per server, opened through a `Transport`
  (stdio, HTTP/SSE, WebSocket) and an `Authenticator`. `MCPServerClient` adds timeouts and retries.
- **Health and routing**: `HealthMonitor` pings and scores servers. `MCPRouter` routes qualified tool
  names to sessions; `serializer.py` normalises results.
- **Facade**: `MCPManager` publishes events. `ToolRegistrySync` keeps the tool system in sync, so the
  runtime, the planner and future agents use MCP tools through `ToolManager` only.
- **SDK**: the `mcp` SDK is used only in `app/providers/mcp/` (a connector and a tool-server bridge).
- **Platform servers**: the filesystem, git, terminal, knowledge and memory capabilities are served as
  MCP servers by `app/mcp/servers/`.

Decisions: [research.md](research.md). Diagrams: [diagrams.md](diagrams.md), validated in
[graphify/validation.md](graphify/validation.md).

## Technical Context

**Language/Version**: Python 3.12, `mypy --strict`

**Primary Dependencies**:

- `mcp` (already present), with its stdio, streamable HTTP, SSE and WebSocket clients and its low-level
  server;
- `websockets` declared directly;
- `langchain-mcp-adapters` removed.

**Storage**: none. Configuration lives in `mcp_servers.json` (project) and
`~/.config/ai-software-engineer/mcp.d/*.json` (personal).

**Testing**:

- real MCP servers started as local processes in tests: the existing echo server, extended with a
  slow tool, a crash tool and a tool-list-changed notification;
- the platform's filesystem server over stdio;
- a streamable-HTTP and a WebSocket server on localhost;
- a fake connector for failure cases, and a controllable clock for health.

**Performance Goals**:

- discovery of N servers runs concurrently, so start-up waits for the slowest server, bounded by
  `MCP_CONNECT_TIMEOUT`;
- a call on an open session adds less than 5 ms over the server's own time.

**Constraints**:

- `MCP_REQUEST_TIMEOUT × MCP_MAX_ATTEMPTS + backoff < TOOL_TIMEOUT`, checked at startup;
- the SDK is imported only in `providers/mcp`;
- the tool system, the runtime and the engines do not import `app/mcp`.

**Scale/Scope**:

- about 22 source files in `app/mcp/` and 5 server packages;
- 3 provider files;
- 1 CLI;
- about 12 test files.

## Constitution Check

**PASS with one proposed amendment.**

| Principle | How the design complies | Status |
|---|---|---|
| I. Layers & DI | The MCP layer depends on the tool system (adapters) and on its provider. The tool system, runtime and engines do not depend on it, and the cycle `tools ⇄ providers/mcp` is removed. Everything is wired by `container.py`. | PASS |
| II. OS isolation | The `mcp` SDK, including the server processes it starts over stdio, is imported only in `providers/mcp`. This is made explicit by the amendment and enforced by test. | PASS **after amendment** |
| III. Tools as the only gateway | MCP tools are `ToolAdapter`s in the `ToolRegistry`, and agents still call `ToolManager` only. | PASS |
| IV. Secure by default | Secrets come from the environment only, and literal secrets are refused. MCP tools count as modifying unless the server is trusted. The platform's servers apply the capabilities' own validators. | PASS |
| V. Tests | Real servers over stdio, HTTP and WebSocket on localhost, plus a fake connector. No external network. | PASS |
| VI. Reuse | The existing transports' file format, the tool adapters, the runtime's event bus (moved to `app/utils`) and the capabilities' tools are reused. `langchain-mcp-adapters` is removed. | PASS |

### Proposed constitution amendment (needs approval with this plan)

- **1.3.0 → 1.4.0 (MINOR)**: principle II adds "`providers/mcp/` for the MCP SDK (client sessions over
  every transport, the server processes started for stdio servers, and the bridge that serves the
  platform's tools)". `mcp` becomes importable only there.

## Project Structure

```text
app/mcp/                              # NEW: the MCP layer (no SDK, no capability, no runtime import)
├── __init__.py
├── manager.py        # MCPManager: start, stop, refresh, add/remove server, servers, tools, call, health
├── registry.py       # MCPRegistry: server entries (spec, status, info, tools, health), queries
├── discovery.py      # DiscoverySource port; ConfigFileSource, DirectorySource, PlatformServersSource; merge
├── session.py        # MCPSession: open, close, reconnect, heartbeat, state, notifications
├── client.py         # MCPServerClient: one server: initialize/version check, list tools, call, ping (timeouts, retries)
├── router.py         # MCPRouter: qualified tool name -> server client
├── health.py         # HealthTracker (latency, availability, status), HealthMonitor (heartbeat), RetryPolicy
├── authentication.py # Authenticator port; NoAuth, ApiKeyAuth, OAuth (declared); secret reference checks
├── transport.py      # Transport abstraction + registry; parse the mcpServers entry
├── transports/
│   ├── stdio.py  http.py  websocket.py
├── serializer.py     # arguments and results
├── events.py         # MCPEvent types (bus from app/utils/events.py)
├── tools.py          # MCPToolAdapter, ToolRegistrySync
├── schemas.py        # ServerSpec, ServerInfo, MCPTool, HealthReport, ServerStatus, ...
├── exceptions.py
├── prompts.py        # capability prompt for MCP tools
└── servers/
    ├── base.py       # PlatformServer definition + runner (reuses build_components)
    ├── __main__.py   # list the platform's servers
    └── filesystem/ git/ terminal/ knowledge/ memory/   # __init__.py (DEFINITION) + __main__.py

app/providers/mcp/                    # REWRITTEN: the only home of the mcp SDK
├── __init__.py
├── connector.py      # Endpoint, ProtocolSession, Connector, SdkConnector (stdio, streamable HTTP, SSE, WebSocket)
├── server.py         # ToolServer bridge: serve tools as an MCP server
└── config.py         # read raw server files (mcp_servers.json, mcp.d/*.json): the only file access of MCP

app/utils/events.py                   # NEW: generic EventBus (moved from app/runtime/events.py)
app/runtime/events.py                 # uses the shared bus
app/tools/adapters/mcp.py             # REMOVED (moved to app/mcp/tools.py)
app/container.py                      # build_mcp_manager(); build_tool_manager uses it; dynamic catalog
app/runtime/dispatcher.py             # catalog may be a callable (tools added at run time)
app/config/settings.py, .env.example, mcp_servers.example.json, pyproject.toml, README.md
.specify/memory/constitution.md       # amendment 1.4.0
scripts/mcp_servers.py                        # NEW: servers | tools | health | call | export | refresh

tests/unit/mcp/
├── conftest.py            # fake connector, specs, clock, server scripts
├── test_transport.py      # parsing, short forms, validation, endpoints, registration
├── test_authentication.py # none, api key (header/env), literal secret refused, missing env, oauth declared, masking
├── test_discovery.py      # sources, precedence, conflicts, platform servers found by scanning, refresh diff
├── test_registry.py       # register/unregister, tools, qualified names, collisions, capabilities, versions
├── test_session.py        # open/close/reconnect/timeout/heartbeat, states, notifications
├── test_health.py         # latency, availability, degraded/unavailable, retry policy
├── test_router.py         # routing, retries only when safe, serializer
├── test_manager.py        # start, events, dynamic add/remove, tool registry sync, version constraint
├── test_servers.py        # platform filesystem server over stdio: list, read, refusal, read-only hints
└── test_transports_real.py# echo server over stdio, streamable HTTP and WebSocket (localhost)
tests/unit/test_architecture.py       # mcp SDK only in providers/mcp; layering of app/mcp
```

## Implementation Phases

1. **Setup**:
   - amendment, settings, dependencies;
   - move the event bus;
   - remove the tool-system MCP adapter.
2. **Provider**: connector (4 transports) and the tool-server bridge.
3. **Core**: schemas, exceptions, transports, authentication, serializer, health, events.
4. **US1**: discovery, registry, session, client, router, manager, tool adapters, sync.
5. **US2–US3**: refresh, notifications, heartbeat, reconnect, retries.
6. **US4**: authentication paths.
7. **US5**: platform servers.
8. **US6**: CLI and export.
9. **Wiring and polish**:
   - container and runtime catalog;
   - architecture tests;
   - README;
   - Graphify `--phase implemented`;
   - real run;
   - gates.

## Complexity Tracking

| Addition | Why Needed | Simpler Alternative Rejected Because |
|---|---|---|
| `app/mcp/` beside `providers/mcp/` | logic testable without the SDK; SDK and processes confined (constitution II) | everything in `providers/` would put discovery, routing and health in the OS layer |
| persistent sessions + heartbeat task | health, latency, reconnect, notifications | per-call sessions start a process per call and cannot detect a dead server |
| `app/utils/events.py` | MCP and runtime both publish events | a second bus duplicates logic |
| `ToolRegistrySync` | dynamic tools without coupling the manager to the tool registry | direct writes make every other observer second-class |
| `servers/` packages | Q1, served from existing tools | hand-written MCP servers would duplicate the tools |
