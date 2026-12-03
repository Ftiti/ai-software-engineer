# Research: MCP Integration

Each decision: **Decision**, **Rationale**, **Alternatives considered**.

## R1. Two layers: `app/mcp/` (integration) over `app/providers/mcp/` (SDK)

- **Decision**:
  - `app/mcp/` holds the logic and knows no SDK:
    - discovery sources, registry, transports (configuration and validation), authentication;
    - sessions (lifecycle, heartbeat, reconnect), per-server client (retries, timeouts), health, router,
      serializer;
    - the manager, the tool adapters, the events.
  - `app/providers/mcp/` is the only place that imports the `mcp` SDK:
    - a `Connector` opens a protocol session for an `Endpoint` (stdio process, HTTP, SSE, WebSocket) and
      exposes `initialize`, `list_tools`, `call_tool`, `ping` and notifications;
    - a `ToolServer` bridge serves a list of tools as an MCP server.
  - The requested `app/mcp/transports/{stdio,http,websocket}.py` exist. Each validates its configuration,
    applies credentials and builds an `Endpoint`; the provider turns the endpoint into SDK streams.
- **Rationale**:
  - constitution II: the SDK and the processes it starts for stdio servers stay in one audited provider
    package;
  - everything else is testable with a fake connector;
  - amendment 1.4.0 makes the rule explicit.
- **Alternatives**: SDK calls in `app/mcp/transports/`, rejected because they would put OS side effects
  (process launch) outside `providers/`.

## R2. Persistent sessions instead of one session per call

- **Decision**:
  - `MCPSession` owns one protocol session per server, opened by a background task that keeps the SDK's
    context managers in a single task (an anyio requirement) until `close()`. Requests from any task share
    the session (the SDK multiplexes them).
  - States: `closed → connecting → ready → (degraded) → unavailable → connecting …`.
- **Rationale**: the current client opens a process per call (slow, loses server state); heartbeat,
  reconnect and latency need a long-lived session.
- **Alternatives**: a session pool, rejected for now because MCP servers are single-connection by design.

## R3. Discovery: sources, merge, no hardcoded list

- **Decision**: a `DiscoverySource` port with `discover() -> list[ServerSpec]`. There are three sources, by
  increasing precedence:
  - `PlatformServersSource`: the platform's servers, found by scanning the `app.mcp.servers` package. Each
    sub-package declares a `DEFINITION`. These servers are registered with `role=exposed`: listed and
    exportable, never connected by the platform itself (Q1).
  - `ConfigFileSource`: `MCP_CONFIG_PATH`, in the `mcpServers` format.
  - `DirectorySource`: `MCP_CONFIG_DIR/*.json`, one server per file. The file name is the server name, and
    the file holds either a server object or a `mcpServers` map.

  When two sources declare the same name, the higher one wins and a warning names both origins.
  `refresh()` re-runs discovery: new servers connect, removed ones close, and changed ones (a different
  configuration hash) reconnect.

  Tool discovery follows the pagination of `tools/list`. It reacts to the
  `notifications/tools/list_changed` notification, and to a version change after a reconnect.
- **File access**: the provider's `config.py` reads the files (raw JSON plus a fingerprint), because
  reading files is an OS side effect. The sources in `app/mcp/discovery.py` validate and merge what it
  returns.
- **Rationale**: Q2; the same file format as Claude Desktop and Cursor; dynamic registration (FR-003).

## R4. Registry and tool system synchronisation, event driven

- **Decision**:
  - `MCPRegistry` stores server entries: spec, state, info, tools, health. It is pure data plus queries:
    servers, tools, qualified names, capabilities, versions.
  - The `MCPManager` publishes `MCPEvent`s on an event bus. `ToolRegistrySync` subscribes and keeps the
    `ToolRegistry` in sync: it registers the adapters of a ready server's tools, unregisters them when the
    server leaves, and replaces them when its tools change.
  - The generic event bus moves to `app/utils/events.py`, shared by the runtime and MCP, so there is no
    second implementation.
- **Rationale**: "event-driven, no duplicated logic"; the tool system knows nothing about MCP.
- **Alternatives**: the manager writing to the `ToolRegistry` directly, rejected because it couples the
  two and makes other subscribers (CLI, metrics) second-class.

## R5. MCP tools are tool adapters owned by the MCP layer

- **Decision**:
  - `MCPToolAdapter` moves from `app/tools/adapters/mcp.py` to `app/mcp/tools.py`. It routes through the
    `MCPRouter` with the qualified name.
  - The tool system keeps only the `ToolAdapter` contract and the local adapter. This breaks the current
    cycle `app/tools ⇄ app/providers/mcp`.
  - Qualified name: `<server>_<tool>`, normalised to `[a-zA-Z0-9_-]{1,64}`. A collision makes the later
    tool skipped, with a warning.
- **Rationale**: dependencies point inward; the tool system stays independent of any protocol.

## R6. Read-only hints and capability mapping

- **Decision**:
  - An MCP tool is read-only only if the server is trusted in its configuration
    (`"trustReadOnlyHints": true`) **and** the tool's `readOnlyHint` annotation is true. Otherwise it
    counts as modifying, the existing safe default.
  - A server may declare `"capability": "knowledge"` (default `"mcp"`). `build_runtime` groups MCP tools
    by that capability in the dispatcher catalog. The catalog becomes dynamic (a callable), so tools added
    later are offered to tasks.
  - The platform's servers set `readOnlyHint` from the tools' `read_only` flag.
- **Rationale**: FR-012 without changing the planner: a server that extends "knowledge" or "git" is used by
  the tasks that already need those capabilities.

## R7. Retries, timeouts and backoff

- **Decision**: `RetryPolicy(max_attempts, base_delay, max_delay, jitter)`, exponential.

  Retryable operations:
  - connect, initialize, `list_tools` and ping;
  - a tool call, only when it failed **before being sent** (no open session, connection refused) or when
    the tool is read-only.

  Never retried:
  - an error answer of the tool (`isError`);
  - a timeout of a modifying tool, because it may have happened.

  Timeouts:
  - `MCP_CONNECT_TIMEOUT` for connect and initialize;
  - `MCP_REQUEST_TIMEOUT` per request, overridable per server;
  - all attempts fit under `TOOL_TIMEOUT`, checked at startup:
    `request_timeout × attempts + backoff < TOOL_TIMEOUT`.
- **Rationale**: FR-007; retrying a write that may have happened would duplicate side effects.

## R8. Health

- **Decision**: a `HealthMonitor` task pings every ready session every `MCP_HEARTBEAT_INTERVAL` (default
  30 s).
  - **Latency**: the last ping and an EWMA.
  - **Availability**: successful pings and calls over attempts, on a sliding window of the last 50.
  - **Status**: `ready`; `degraded` when the latency EWMA exceeds `MCP_DEGRADED_LATENCY_MS` or the last
    request failed; `unavailable` after `MCP_MAX_FAILURES` consecutive failures, which triggers reconnect
    with backoff.

  Every status change publishes `ServerHealthChanged`.

## R9. Authentication

- **Decision**:
  - `Authenticator` port: `credentials(spec) -> Credentials(headers, env)`. Registry by `auth.type`:
    - `none`: local servers, the default;
    - `api_key`: `{"type": "api_key", "env": "DOCS_TOKEN", "header": "Authorization", "scheme": "Bearer"}`,
      sent as a header for HTTP, SSE and WebSocket, and as the environment variable `env` (or `envAs`) for
      stdio;
    - `oauth`: declared, and raises `AuthenticationUnavailable("OAuth is not implemented yet")`.
  - Configuration validation refuses literal values of sensitive headers (`Authorization`, `*-Api-Key`,
    `*Token*`) and of sensitive env keys (`*KEY*`, `*TOKEN*`, `*SECRET*`, `*PASSWORD*`). A `${VAR}`
    reference is required instead, and it is expanded from the environment at connect time.
  - Credentials are never logged, stored in the registry or put in events. `Credentials` has a masked
    `__repr__`.
- **Rationale**: Q3; constitution IV.

## R10. Transports

- **Decision**: `Transport` abstraction: `type`, `validate()`, `endpoint(credentials) -> Endpoint`,
  `describe()` (no secrets). Implementations:
  - `stdio`: command, args, env, cwd;
  - `http`: `streamable_http`, and `sse` for compatibility; url and headers;
  - `websocket`: url and headers.

  `register_transport(type, factory)` adds one. The short form is kept: `command` means stdio, `url` means
  streamable HTTP, `ws://` or `wss://` means WebSocket.
- **Rationale**: Q4; one abstraction for every caller.

## R11. Serializer

- **Decision**:
  - Arguments are validated as JSON-compatible before sending.
  - Results become one text:
    - the content parts: text joined, and images, audio and resources described as
      `[image/png, 2.1 KB]` or `[resource: uri]`;
    - `structuredContent` as compact JSON when there is no part. Servers usually duplicate it as text, and
      the structured value stays available in `CallOutcome.structured`.
  - The result is capped at `MCP_MAX_RESULT_CHARS`. `isError` becomes a `ToolExecutionError` with the
    text.

## R12. The platform's servers

- **Decision**:
  - `app/mcp/servers/<name>/` holds a `DEFINITION = PlatformServer(name, capability, description)` and a
    `__main__.py` (`python -m app.mcp.servers.filesystem`).
  - A shared runner builds the components with the composition root (same settings, same validators),
    takes the capability's tools and serves them with the provider's `ToolServer` over stdio, or
    streamable HTTP with `--http`.
  - Initial servers: filesystem, git, terminal, knowledge, memory. A new one is a package with a
    `DEFINITION`. `scripts/mcp_servers.py export` prints the `mcpServers` snippet for Claude Desktop and Cursor.
- **Rationale**: Q1; no tool is rewritten.

## R13. Dependencies

- **Decision**:
  - use the `mcp` SDK directly, with its stdio, streamable HTTP, SSE and WebSocket clients and its
    low-level server;
  - drop `langchain-mcp-adapters`, used only for `create_session`;
  - declare `websockets`, which the SDK's WebSocket client needs, as a direct dependency.
