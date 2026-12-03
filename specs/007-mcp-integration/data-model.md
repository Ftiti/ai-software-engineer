# Data Model: MCP Integration

Pydantic models (`frozen=True`) in `app/mcp/schemas.py`; provider records in
`app/providers/mcp/connector.py` (plain dataclasses, no app import).

## Enumerations

| Enum | Values |
|---|---|
| `ServerStatus` | `discovered`, `connecting`, `ready`, `degraded`, `unavailable`, `closed`, `disabled`, `exposed` (a platform server, not connected) |
| `ServerOrigin` | `platform`, `config_file`, `config_dir`, `code` |
| `TransportType` | `stdio`, `streamable_http`, `sse`, `websocket` |
| `AuthType` | `none`, `api_key`, `oauth` |

## Configuration (`schemas.py`, `transport.py`, `authentication.py`)

| Entity | Fields | Rules |
|---|---|---|
| `AuthSpec` | `type`; `env` (variable name), `header` (default `Authorization`), `scheme` (default `Bearer`, empty = raw), `env_as` (stdio: variable name given to the server); `oauth` options (declared) | no literal secret |
| `ServerSpec` | `name` (normalised), `origin`, `source` (file path or package), `transport` (`TransportConfig`), `enabled`, `auth: AuthSpec`, `min_version`, `connect_timeout`, `request_timeout`, `max_attempts`, `trust_read_only_hints`, `capability` (default `mcp`), `max_tools` (default 128), `tags`, `role` (`connect` \| `exposed`), `fingerprint` (hash of the configuration) | names `[a-zA-Z0-9_-]{1,40}` |
| `TransportConfig` | `StdioConfig(command, args, env, cwd)` \| `HttpConfig(type: streamable_http\|sse, url, headers)` \| `WebSocketConfig(url, headers)` | `${VAR}` references only for sensitive values |

File format (`mcpServers` map, or one server object per file in `mcp.d/`):

```json
{"mcpServers": {"docs": {"url": "https://docs.example.com/mcp",
  "auth": {"type": "api_key", "env": "DOCS_TOKEN"},
  "capability": "knowledge", "minVersion": "1.2", "trustReadOnlyHints": true, "timeout": 20}}}
```

## Runtime state

| Entity | Fields |
|---|---|
| `ServerInfo` | `name`, `version`, `protocol_version`, `capabilities: list[str]` (`tools`, `resources`, `prompts`, `logging`, `completions`), `instructions` |
| `MCPTool` | `server`, `name`, `qualified_name`, `description`, `input_schema`, `read_only`, `annotations: dict` |
| `HealthReport` | `status`, `latency_ms` (last), `latency_avg_ms` (EWMA), `availability` (0–1, window 50), `consecutive_failures`, `last_ok`, `last_error`, `checked_at` |
| `ServerEntry` (registry) | `spec`, `status`, `info: ServerInfo \| None`, `tools: list[MCPTool]`, `health: HealthReport`, `error`, `warnings` |
| `ServerView` | what `servers()` returns: entry without credentials, plus `transport.describe()` |
| `Credentials` | `headers`, `env` (masked repr; never stored) |
| `CallOutcome` | `text`, `is_error`, `structured: dict \| None`, `attempts`, `duration_ms` |

## Provider level (`providers/mcp/connector.py`)

| Entity | Fields |
|---|---|
| `Endpoint` | `transport` (str), `command`, `args`, `env`, `cwd`, `url`, `headers` |
| `ProtocolSession` (protocol) | `initialize() -> RawServerInfo`, `list_tools(cursor) -> RawToolPage`, `call_tool(name, args, timeout) -> RawResult`, `ping()` |
| `RawServerInfo` / `RawTool` / `RawToolPage` / `RawResult` | plain data from the protocol (content parts as dicts) |
| `Connector` | `open(endpoint, on_notification) -> AsyncContextManager[ProtocolSession]` |
| `ToolServer` | `serve(name, version, instructions, tools: list[ServedTool], transport)`; `ServedTool(name, description, input_schema, read_only, call)` |

## Events (`events.py`)

| Event | Fields |
|---|---|
| `ServerDiscovered` | `server`, `origin`, `source` |
| `ServerConnected` | `server`, `version`, `protocol_version`, `tools` |
| `ServerDisconnected` | `server`, `reason` |
| `ServerConnectionFailed` | `server`, `error` |
| `ServerUpdated` | `server`, `previous_version`, `version` |
| `ServerRemoved` | `server` |
| `ToolsChanged` | `server`, `added`, `removed` |
| `ServerHealthChanged` | `server`, `previous`, `status`, `latency_ms` |

## Errors (`exceptions.py`)

`MCPError` (base, readable) · `ServerNotFound` · `ToolNotFound` · `ServerUnavailable` · `MCPTimeout` ·
`InvalidServerConfig` · `AuthenticationError` · `AuthenticationUnavailable` · `IncompatibleServer`
(version) · `ToolCallError` (the tool answered an error).

## Session lifecycle

`closed → connecting → ready ⇄ degraded → unavailable → (backoff) connecting …`; `close()` from any state →
`closed`. A disabled server stays `disabled`; a platform server is `exposed`.
