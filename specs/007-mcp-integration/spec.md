# Feature Specification: MCP Integration

**Feature Branch**: `007-mcp-integration` (work happens on `main`; the spec directory name is independent)

**Created**: 2026-12-03

**Status**: Draft, awaiting the owner's approval (Clarification Q5)

**Input**: User description: "Sprint 13 — MCP Integration. Make the Model Context Protocol the standard way
for the platform to communicate with external tools and services: server, capability and tool discovery,
dynamic registration, session management, request routing, response handling, timeouts, retries,
authentication, health checks and server versioning, over stdio, HTTP and WebSocket transports behind one
abstraction. MCP servers for the platform's own filesystem, git, terminal, knowledge and memory. The Runtime,
Planner, Supervisor and future agents use tools through one abstraction, without architectural changes. No
hardcoded servers, no duplicated logic, event-driven."

## User Scenarios & Testing *(mandatory)*

The users are the developer (who declares MCP servers and watches their health), the platform's runtime and
future agents (which call tools), and external MCP clients (Claude Desktop, Cursor…) that may use the
platform's own capabilities.

### User Story 1 - Declared servers are discovered and their tools become usable (Priority: P1)

The developer declares MCP servers in the project file or in a personal folder (one file per server). At
start-up the platform discovers them, connects to each, learns its version and capabilities, lists its tools
and registers them next to the local tools. A task of the runtime can then use them like any other tool.

**Why this priority**: this is the purpose of MCP: new capabilities without new code.

**Independent Test**: declare a test server (stdio) in a temporary folder; start; check the server, its
version, its capabilities and its tools are registered and that a tool call returns the server's answer.

**Acceptance Scenarios**:

1. **Given** servers in `mcp_servers.json` and in `~/.config/ai-software-engineer/mcp.d/` (Q2), **When** the
   platform starts, **Then** every enabled server is discovered with its origin, and none is written in the
   code.
2. **Given** a reachable server, **Then** its name, version, protocol version, capabilities (tools,
   resources, prompts) and tools are known.
3. **Given** an unreachable server, **Then** the others still work and its status says why.
4. **Given** a server requiring a minimum version that it does not meet, **Then** it is not used and the
   reason is reported.
5. **Given** a tool of an MCP server, **When** a task calls it, **Then** the call is routed to that server's
   session and the result comes back as a tool result (errors included).

---

### User Story 2 - Servers come and go without restarting (Priority: P1)

Servers can be added, changed or removed while the platform runs (a file added or edited, a server that
announces its tool list changed, a server registered by code). Tools appear and disappear accordingly.
Every change is announced as an event.

**Independent Test**: add a server file, refresh, check its tools appear; remove it, check they disappear;
make a server announce a tool list change, check the list is updated.

---

### User Story 3 - Sessions stay healthy (Priority: P1)

Sessions are kept open, checked by a heartbeat, timed out, and re-opened when they break, with a retry
strategy. Each server has a status (connecting, ready, degraded, unavailable, closed), a latency and an
availability, visible to the developer.

**Independent Test**: kill a server process; check the status becomes unavailable, the next call reconnects
(or fails readably within the time limit), and the health report shows latency and availability.

**Acceptance Scenarios**:

1. **Given** an idle session, **Then** it is pinged at the heartbeat interval and its latency recorded.
2. **Given** a broken session, **Then** it is re-opened with exponential backoff, up to a limit.
3. **Given** a slow server, **Then** each request ends at its time limit with a readable error.
4. **Given** a failed tool call, **Then** it is retried only when that is safe: the request never reached the
   server, or the tool is read-only.

---

### User Story 4 - Authentication (Priority: P2)

Local servers need no authentication. Remote servers can use an API key or token, read from an environment
variable and never written in a file (Q3). The authentication layer is pluggable: OAuth and enterprise
schemes plug in later.

**Acceptance Scenarios**:

1. **Given** a server with an API key from `DOCS_TOKEN`, **Then** the key is sent as configured (header for
   HTTP/WebSocket, environment for stdio) and never appears in logs, events or status.
2. **Given** a configuration that writes a secret literally (an `Authorization` header value), **Then** it is
   refused with a message telling how to use an environment variable.
3. **Given** a missing environment variable, **Then** that server is unavailable with a readable reason.
4. **Given** OAuth configured, **Then** it is recognised and reported as not available yet.

---

### User Story 5 - The platform's capabilities as MCP servers (Priority: P2)

The platform's filesystem, git, terminal, knowledge and memory capabilities can be run as MCP servers (stdio),
so external MCP clients use them with the same safety rules. They reuse the existing tools (no duplication)
and are found automatically (no hardcoded list). The runtime keeps using the local tools directly (Q1).

**Independent Test**: start the filesystem server as a subprocess and talk to it with the platform's own MCP
client: tools listed, read-only hints present, a read works, a secret file is refused.

### User Story 6 - Observe and extend (Priority: P3)

The developer lists servers, tools and health from the command line, and can print a configuration snippet
to use the platform's servers in another MCP client. A new transport, authentication scheme or discovery
source is one class and one registration.

### Edge Cases

- Two servers expose a tool with the same name → names are qualified by server (`<server>_<tool>`).
- A server name or tool name with characters LLM APIs refuse → normalised, collisions reported.
- A server advertises hundreds of tools → pagination is followed; a configured cap protects the model.
- A server returns images, resources or structured content → turned into text the model can read.
- A server process writes garbage on stdout or exits at once → unavailable with the reason.
- The same server declared in two sources → the most specific source wins, the conflict is reported.
- A tool's read-only hint from an untrusted server → ignored unless the server is trusted in its
  configuration (MCP tools count as modifying by default).

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: Servers MUST be discovered from configurable sources (the project file, a personal folder of
  one file per server, the platform's own servers), never from a list written in the code.
- **FR-002**: For each server the platform MUST know: origin, transport, status, server name and version,
  protocol version, capabilities, tools (with schemas), and metadata (tags, capability it extends).
- **FR-003**: Servers and tools MUST be registrable and unregistrable while the platform runs; the tool
  system MUST stay in sync, and every change MUST be published as an event.
- **FR-004**: Sessions MUST support open, close, reconnect (with backoff), per-request timeouts and a
  heartbeat.
- **FR-005**: Health MUST include ping, status, availability and latency per server.
- **FR-006**: Requests MUST be routed by qualified tool name to the right server session; results MUST be
  normalised into tool results (text, structured content, errors).
- **FR-007**: Retries MUST follow a policy: transient failures only, bounded, with backoff; tool calls are
  retried only when safe.
- **FR-008**: Authentication MUST be pluggable: none (local), API key/bearer token from the environment now;
  OAuth and enterprise schemes declared and reported as unavailable until implemented (Q3).
- **FR-009**: Transports stdio, streamable HTTP, SSE (compatibility) and WebSocket MUST work behind one
  abstraction (Q4).
- **FR-010**: A server MAY declare a minimum version; a server below it MUST NOT be used.
- **FR-011**: The platform's filesystem, git, terminal, knowledge and memory capabilities MUST be runnable as
  MCP servers that reuse the existing tools and declare read-only hints (Q1).
- **FR-012**: The runtime, planner and future agents MUST use MCP tools only through the tool system; an MCP
  server MAY declare which capability it extends, so the runtime offers its tools to the tasks of that
  capability.
- **FR-013**: A command-line tool MUST list servers, tools and health, call a tool, and print a client
  configuration for the platform's servers.

### Non-Functional Requirements

- **NFR-001 (Layering)**: the tool system, the runtime and the engines do not depend on MCP; the MCP SDK is
  used only in its provider package (architecture tests, Graphify).
- **NFR-002 (Asynchronous)**: discovery connects to servers concurrently; nothing blocks the event loop.
- **NFR-003 (Extensible)**: a transport, an authentication scheme, a discovery source or a platform server is
  one class (or package) and one registration.
- **NFR-004 (Secure)**: secrets only from the environment, never logged; MCP tools modifying by default;
  platform servers apply the capabilities' own rules.
- **NFR-005 (Quality)**: tested against real MCP servers over stdio and HTTP in tests (local processes), fake
  transports for failure cases; no network beyond localhost.

### Key Entities

- **Server specification**: name, origin, transport, enabled, authentication reference, minimum version,
  timeouts, retries, trust of read-only hints, capability it extends, tags.
- **Server state**: status, server info (name, version, protocol version, capabilities), tools, health.
- **MCP tool**: server, name, qualified name, description, input schema, read-only, annotations.
- **Health report**: status, latency, availability, failures, last success, last error.
- **MCP event**: server discovered, connected, disconnected, connection failed, updated (version), tools changed,
  health changed.

## Success Criteria *(mandatory)*

- **SC-001**: A server added as a file is usable (its tools callable) without code change or restart.
- **SC-002**: With one of three servers down, 100% of calls to the two others succeed.
- **SC-003**: A broken stdio server is detected within one heartbeat interval and reconnected automatically
  once it works again.
- **SC-004**: 0 secrets in logs, events, status output or files in the test suite.
- **SC-005**: An external MCP client can list and call the platform's filesystem tools, with the same
  refusals (secrets, outside the workspace) as the local tools.

## Constraints

- Constitution II: the MCP SDK (and the server processes it starts over stdio) stays in
  `app/providers/mcp/` (amendment 1.4.0, see plan.md).
- Constitution III: agents act only through `ToolManager`; MCP tools are tool adapters.

## Assumptions

- The `mcpServers` file format (Claude Desktop, Cursor) stays the base format; new keys are optional.
- Resources and prompts of MCP servers are discovered and reported; using them in agents is a later sprint.
- Our own servers are meant for external clients; connecting the platform to itself would duplicate tools.

## Clarifications

### Session 2026-12-03

- Q1: The platform's own servers? → A: real stdio servers reusing the existing tools; the runtime keeps
  calling the local tools directly.
- Q2: Discovery sources? → A: `mcp_servers.json`, one file per server in
  `~/.config/ai-software-engineer/mcp.d/`, and the platform's servers registered automatically.
- Q3: Authentication? → A: local servers and API key/token from an environment variable now; OAuth interface
  prepared, implemented in a later sprint.
- Q4: Transports? → A: stdio, HTTP and WebSocket all working; SSE kept for compatibility.
- Q5: Review gate? → A: stop after the specification and diagrams for approval before coding.
