# Implementation Plan: Agent Runtime

**Branch**: `006-agent-runtime` (work on `main`) | **Date**: 2026-12-01 | **Spec**: [spec.md](spec.md)

## Summary

`app/runtime/` becomes the execution engine of the platform:

- `AgentRuntime` (`submit`, `resume`, `cancel`, `get`, `history`) drives every request through a state
  machine: context → memory and knowledge (context sources, in parallel) → plan (plan source) → scheduler →
  dispatcher → task handlers (the LLM tool loop over `ToolManager`) → response.
- Every step publishes typed events, passes through middleware (logging, metrics, tracing, authorization,
  rate limiting) and hooks, and is persisted in an execution record (SQLite, outside the project).
- Modifying tasks wait for the developer's approval.
- The core knows capabilities, engines and agents only through ports; adapters are added to the planning,
  memory, knowledge and project capabilities; the composition root wires them in `build_runtime()`.

Decisions: [research.md](research.md). Diagrams: [diagrams.md](diagrams.md), validated in
[graphify/validation.md](graphify/validation.md).

## Technical Context

**Language/Version**: Python 3.12, `mypy --strict`

**Primary Dependencies**: none new. `asyncio`, Pydantic, LangChain chat models (`bind_tools`), `sqlite3`
(standard library), the existing `ToolManager`, `LLMProvider` and engines.

**Storage**: `~/.local/share/ai-software-engineer/runtime/runtime.db` (Q3).

**Testing**: fake ports (plan source, context sources, handlers), a fake tool-calling chat model, real
`ToolManager` with local tools in `tmp_path`, real SQLite in `tmp_path`. No network.

**Performance Goals**: runtime overhead under 50 ms for a 10-task plan (SC-005).

**Constraints**:

- `RUNTIME_TASK_TIMEOUT` ≥ `TOOL_TIMEOUT`, and `RUNTIME_RESPONSE_TIMEOUT` > 0 (checked at startup);
- the core imports no capability, engine, agent, `sqlite3` or OS provider.

**Scale/Scope**: about 22 source files, 4 adapters, 1 store provider, 1 CLI script, about 11 test files.

## Constitution Check

**PASS with one proposed amendment.**

| Principle | How the design complies | Status |
|---|---|---|
| I. Layers & DI | The runtime is orchestration level and depends on ports. Adapters sit in the capabilities they adapt, and `build_runtime()` in `container.py` wires everything. | PASS |
| II. OS isolation | The history database is opened only in `providers/runtimestore`. `sqlite3` is allowed there by the amendment and enforced by test. | PASS **after amendment** |
| III. Tools as the only gateway | Tasks act on the project only through `ToolManager`. Tools gain a `read_only` flag. | PASS |
| IV. Secure by default | Approvals before every modifying task, read-only enforcement in other tasks, bounded loops and outputs. MCP tools count as modifying. History is owner-only and outside the project. | PASS |
| V. Tests | Fake ports, fake model, real tools and SQLite in `tmp_path`. Every story is tested. | PASS |
| VI. Reuse | Reuses the planner, memory, knowledge, `ToolManager`, `LLMProvider`, the SQLite pattern of the memory store and the project identity. | PASS |

### Proposed constitution amendment (needs approval with this plan)

- **1.2.0 → 1.3.0 (MINOR)**: principle II adds "`providers/runtimestore/` for the execution history".
  `sqlite3` becomes importable in `providers/memorystore` and `providers/runtimestore` only.

## Project Structure

```text
app/runtime/                         # NEW: the execution engine (no capability, engine, agent or OS import)
├── __init__.py
├── runtime.py       # AgentRuntime facade: submit, resume, cancel, get, history; the pipeline steps
├── context.py       # ExecutionContext (frozen, versioned, evolve), ContextPiece
├── session.py       # SessionManager: one active execution per session, cancellation tokens
├── execution.py     # Execution: the record of one run (context, task runs, events, response) + persistence calls
├── scheduler.py     # Scheduler: ready tasks, skip propagation, bounded parallel waves
├── dispatcher.py    # Dispatcher: operation -> handler (plan source, task handlers by name) through middleware
├── state.py         # RuntimeState, TaskState, allowed transitions
├── lifecycle.py     # Lifecycle: enforces transitions, publishes StateChanged
├── events.py        # RuntimeEvent types, EventBus (isolated subscribers)
├── hooks.py         # HookPoint, Hooks registry (enrich or veto)
├── middleware.py    # Middleware chain + logging, metrics, tracing, authorization, rate limiting
├── ports.py         # ContextSource, PlanSource, TaskHandler, ToolInvoker, ResponseWriter, ProjectIdentifier
├── handlers/
│   ├── tool_loop.py # ToolLoopHandler: LLM + ToolManager (the default task handler)
│   └── response.py  # LLMResponseWriter, TemplateResponseWriter
├── schemas.py       # WorkPlan, WorkTask, TaskRun, ToolCallRecord, ExecutionResult, ApprovalRequest, ...
├── exceptions.py
└── prompts.py       # task execution prompt, response prompt

app/providers/runtimestore/          # NEW: ExecutionStore implementations
├── __init__.py  base.py (ExecutionStore, StoredExecution, StoredEvent)  factory.py (lazy)  sqlite.py  memory.py

app/capabilities/planning/runtime.py   # NEW: PlannerPlanSource (ExecutionPlan -> WorkPlan)
app/capabilities/memory/runtime.py     # NEW: MemoryContextSource, MemoryRecorder (event subscriber)
app/capabilities/knowledge/runtime.py  # NEW: KnowledgeContextSource
app/capabilities/project/runtime.py    # NEW: WorkspaceProjectIdentifier (shared project identity)
app/tools/base.py, app/tools/interfaces.py   # read_only flag
app/capabilities/*/tool.py             # read-only tools marked
app/container.py                       # build_runtime(); capability -> tool catalog
app/config/settings.py, .env.example, README.md, .specify/memory/constitution.md (1.3.0)
scripts/run_request.py                 # NEW: CLI: submit a request, approve or refuse, answer questions

tests/unit/runtime/
├── conftest.py          # fake ports, fake tool-calling model, runtime factory
├── test_state.py        # transitions, lifecycle events
├── test_context.py      # immutability, evolve, versions
├── test_events.py       # bus, inheritance matching, isolation, ordering
├── test_scheduler.py    # readiness, skip propagation, parallel waves
├── test_dispatcher.py   # routing, registration, middleware order
├── test_middleware.py   # logging, metrics, tracing, authorization, rate limiting
├── test_hooks.py        # enrich, veto
├── test_tool_loop.py    # tool calls, read-only offer, limits, errors, model without tools
├── test_runtime.py      # lifecycle end to end, approvals, questions, failures, cancel, sessions, overhead
├── test_store.py        # SQLite and in-process: save, load, list, resume after restart, permissions
└── test_integration.py  # real planner + tools + memory/knowledge adapters, fake LLM
tests/unit/test_architecture.py        # runtime layering, sqlite3 homes
```

## Implementation Phases

1. **Setup**: amendment, settings, the `read_only` flag on tools.
2. **Core model**: state, lifecycle, context, schemas, events, hooks, middleware, exceptions.
3. **Execution**: scheduler, dispatcher, the tool loop, response writers, runtime and sessions.
4. **Persistence**: `providers/runtimestore`, resume after restart.
5. **Adapters and wiring**: planning, memory, knowledge and project adapters; `build_runtime()`; CLI.
6. **Polish**:
   - architecture tests;
   - README;
   - Graphify `--phase implemented`;
   - real run (Ollama);
   - gates.

## Complexity Tracking

| Addition | Why Needed | Simpler Alternative Rejected Because |
|---|---|---|
| `providers/runtimestore/` (+ amendment) | resumable history is a database (Q3, constitution II) | reusing the memory DB mixes recall items with state machines |
| `ports.py` + 4 adapters | the core must stay independent (FR-015) | importing engines couples the runtime to every business package |
| events + hooks + middleware | observe, extend, wrap: three different needs (R9) | one mechanism would either be unable to veto or force every observer into the call path |
| `read_only` on tools | read-only tasks must not change the project (FR-006) | a list of names in the runtime duplicates tool knowledge |
| `handlers/` sub-package | the tool loop and the response writer are replaceable implementations of ports | putting them in `dispatcher.py` mixes routing and execution |
