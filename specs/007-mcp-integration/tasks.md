# Tasks: MCP Integration

**Input**: [spec.md](spec.md), [plan.md](plan.md), [research.md](research.md), [data-model.md](data-model.md),
[contracts/mcp-api.md](contracts/mcp-api.md)

Tests are required by the sprint. `[P]` = can run in parallel (different files).

## Phase 1: Setup

- [x] T001 Apply constitution amendment 1.4.0 (`providers/mcp/` is the only home of the `mcp` SDK) in `.specify/memory/constitution.md`
- [x] T002 `MCP_*` settings with the timeout check in `app/config/settings.py`; `MCP_` test prefix; `.env.example`; `mcp_servers.example.json` (auth, capability, minVersion)
- [x] T003 [P] Dependencies: drop `langchain-mcp-adapters`, declare `websockets` (`pyproject.toml`, `uv.lock`)
- [x] T004 [P] Move the generic event bus to `app/utils/events.py`; `app/runtime/events.py` uses it (runtime tests unchanged)

## Phase 2: Provider and foundations

- [x] T005 `app/providers/mcp/connector.py`: `Endpoint`, `ProtocolSession`, `Connector`, `SdkConnector` (stdio, streamable HTTP, SSE, WebSocket, notifications) and `config.py` (raw server files + fingerprint)
- [x] T006 [P] `app/providers/mcp/server.py`: `ToolServer` bridge (stdio, streamable HTTP; read-only hints)
- [x] T007 [P] `schemas.py` (data-model.md `ServerSpec.*`, `ServerInfo`, `MCPTool`, `HealthReport`), `exceptions.py`, `events.py`, `prompts.py`
- [x] T008 [P] `transport.py` + `transports/{stdio,http,websocket}.py` (short forms, `${VAR}` expansion, registration) + `test_transport.py`
- [x] T009 [P] `authentication.py` (none, api_key, oauth declared, literal-secret refusal, masking) + `test_authentication.py`
- [x] T010 [P] `serializer.py` and `health.py` (`HealthTracker`, `RetryPolicy`) + `test_health.py`

## Phase 3: User Story 1 — discover and use (P1)

- [x] T011 [US1] `discovery.py`: three sources, merge, precedence, conflicts + `test_discovery.py`
- [x] T012 [US1] `registry.py`: entries, tools, qualified names, collisions, capabilities, versions + `test_registry.py`
- [x] T013 [US1] `session.py` + `client.py`: persistent session, initialize, version check, paginated tools, calls with timeouts + `test_session.py`
- [x] T014 [US1] `router.py` + `tools.py` (`MCPToolAdapter`, `ToolRegistrySync`); remove `app/tools/adapters/mcp.py` + `test_router.py`
- [x] T015 [US1] `manager.py`: start (concurrent), stop, servers, tools, call, events + `test_manager.py`

## Phase 4: User Stories 2–3 — dynamic and healthy (P1)

- [x] T016 [US2] `refresh()`, `add_server`, `remove_server`, tools/list_changed notifications, version change ► `ServerUpdated` (SC-001)
- [x] T017 [US3] `HealthMonitor` heartbeat, reconnect with backoff, degraded/unavailable, safe retries (SC-002, SC-003)

## Phase 5: User Story 4 — authentication (P2)

- [x] T018 [US4] API key over HTTP/WebSocket headers and stdio env; missing variable; no secret in logs, events, status (SC-004)

## Phase 6: User Story 5 — platform servers (P2)

- [x] T019 [US5] `app/mcp/servers/base.py` runner + `filesystem/ git/ terminal/ knowledge/ memory/` packages + `__main__` listing + `test_servers.py` (SC-005)

## Phase 7: User Story 6 — observe (P3)

- [x] T020 [US6] `scripts/mcp_servers.py` (servers, tools, health, call, export); named so it does not shadow the `mcp` package

## Phase 8: Wiring and polish

- [x] T021 `app/container.py`: `build_mcp_manager()`, `build_tool_manager` with `ToolRegistrySync`; dynamic runtime catalog grouped by server capability (`app/runtime/dispatcher.py`)
- [x] T022 `test_transports_real.py`: the echo server over stdio, streamable HTTP and WebSocket on localhost; replace `tests/integration/test_mcp_client.py`, `tests/unit/test_mcp_*.py`
- [x] T023 Architecture tests: `mcp` SDK only in `providers/mcp`; `app/mcp` core layering; tool system free of MCP
- [x] T024 [P] README: MCP architecture, discovery, transports, session lifecycle, security model, extension strategy, diagrams; configuration; roadmap
- [x] T025 Real run (echo + platform filesystem server, Claude-Desktop-style export); gates; `graphify update .` + `--phase implemented`; record in `graphify/validation.md`

## Dependencies

Setup ► Provider and foundations ► US1 ► US2/US3 ► US4 ► US5 ► US6 ► Wiring and polish.
