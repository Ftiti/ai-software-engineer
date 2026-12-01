# Research: Agent Runtime

Each decision: **Decision**, **Rationale**, **Alternatives considered**.

## R1. A plain asynchronous orchestrator, not a LangGraph graph

- **Decision**: `app/runtime/` is plain `asyncio` code: a pipeline of steps driven by a state machine, with
  its own persistence. The existing LangGraph graph (`app/orchestration/`) stays untouched. The Supervisor
  and the specialists (next sprints) plug in as **task handlers**; a handler may itself be a LangGraph
  subgraph.
- **Rationale**:
  - the lifecycle is a plan of tasks with approvals that may wait for days and resume after a restart;
  - a small explicit state machine plus an execution record is simpler to test and to explain;
  - the runtime stays independent of any agent framework.
- **Alternatives**: LangGraph `interrupt()` + checkpointer, rejected for now because it couples the plan
  scheduler, the approvals and the history to the graph format. It can come back behind a handler.

## R2. Ports and adapters: the core knows no capability, engine or agent

- **Decision**: the core declares ports in `app/runtime/ports.py`:
  - `ContextSource` (memory, knowledge; any future source);
  - `PlanSource` (the planner);
  - `TaskHandler` (tool loop; later Supervisor and agents);
  - `ResponseWriter`;
  - `ProjectIdentifier`.

  Adapters live next to what they adapt: `app/capabilities/{planning,memory,knowledge,project}/runtime.py`.
  The composition root wires them in `build_runtime()`.
- **Rationale**: dependencies point inward. Replacing the planner or adding a source changes no core
  file (SC-004). This follows the same pattern as the knowledge engine's `DocumentSource`.
- **Alternatives**:
  - calling engines through their tools (`create_plan`, `recall`): rejected, because typed data would be
    lost and `record_message` is not a tool;
  - importing the engines from the core: rejected, because it violates FR-015.

## R3. The runtime's own plan model (`WorkPlan`)

- **Decision**: the planning adapter maps the planner's `ExecutionPlan` to a `WorkPlan` holding only what
  execution needs: tasks with id, title, description, kind, capabilities, dependencies, modifies,
  requires_approval, targets and validation, plus stages, questions, status and plan id.
- **Rationale**: the future Supervisor can produce or revise a `WorkPlan` without depending on the
  planner's internals.

## R4. Read-only tools and authorization (defense in depth)

- **Decision**:
  - `BaseTool` gains `read_only: ClassVar[bool] = False`. `ToolSpec` gains `read_only: bool = False`.
    Tools that never change the project are marked `True` (listing, reading, analysis, search, git
    status/diff/log/show, project detection, planning, knowledge search, recall).
  - Unknown tools, including MCP tools, stay `False`: the least dangerous default.
  - The `AuthorizationMiddleware` refuses a non-read-only tool call in a task whose `modifies` is false.
    The tool loop also never *offers* such tools to the model.
- **Rationale**: approval protects modifying tasks; read-only enforcement stops a model from changing the
  project in a task the developer did not approve (SC-002).
- **Alternatives**: a name list in the runtime, rejected because it duplicates knowledge that belongs to
  each tool.

## R5. State machine

- **Decision**: `RuntimeState` has 7 states. Allowed transitions:

  | From | To |
  |---|---|
  | CREATED | PLANNING |
  | PLANNING | EXECUTING, WAITING (questions) |
  | EXECUTING | WAITING (approvals), COMPLETED |
  | WAITING | PLANNING (answers), EXECUTING (approvals) |

  Every non-terminal state can also go to FAILED or CANCELLED. COMPLETED, FAILED and CANCELLED are
  terminal.

  `TaskState` has 7 states: PENDING, WAITING_APPROVAL, RUNNING, COMPLETED, FAILED, SKIPPED, REJECTED.

  `lifecycle.py` refuses any other transition (`InvalidTransition`) and publishes `StateChanged`.
- **Rationale**: one table, explicit and tested (SC-001).

## R6. Waiting, approvals and answers

- **Decision**:
  - When ready tasks require approval, the runtime publishes `ApprovalRequested` for each one, persists
    the record, enters WAITING and returns an `ExecutionResult` listing the pending approvals.
  - `resume(execution_id, approvals={"T03": True}, answers={"Q1": "..."})` continues: answers trigger a
    re-plan, approvals continue the execution.
  - A refused task becomes REJECTED and its dependants SKIPPED.
  - Approvals are asked only when a task becomes ready, so the developer sees them in order.
- **Alternatives**:
  - asking every approval up front, rejected because the developer would approve steps whose inputs do
    not exist yet;
  - blocking `input()`, rejected because the runtime is a library; front-ends (CLI, later API) drive
    `resume`.

## R7. Execution history: `providers/runtimestore/` (constitution amendment 1.3.0)

- **Decision**:
  - `ExecutionStore` contract in `providers/runtimestore/base.py` (like `MemoryRepository`): plain
    `StoredExecution` and `StoredEvent` records with JSON payloads, so the provider never imports the
    runtime. Methods: `save`, `load`, `list(session, limit)`, `append_events`, `events`,
    `delete_older_than`. `execution.py` serializes the `ExecutionRecord`.
  - SQLite implementation in `app/providers/runtimestore/sqlite.py`: one `executions` table (id, session,
    state, created/updated, JSON record) and one `events` table.
  - WAL mode, single worker thread, folder `0700`, file `0600`, opened on first use.
  - An in-process store is used for tests.
  - `sqlite3` becomes importable in `providers/memorystore` **and** `providers/runtimestore`
    (architecture test).
- **Rationale**: Q3; same proven pattern as the memory database; separate file because executions and
  memories have different lifetimes.
- **Alternatives**: storing history in the Memory Engine, rejected because memories are recall items, not
  resumable state machines.

## R8. Events: typed, in process, isolated, persisted

- **Decision**:
  - `RuntimeEvent` subclasses (Pydantic, frozen): RequestStarted, StateChanged, MemoryLoaded,
    KnowledgeRetrieved, PlanCreated, ApprovalRequested, TaskStarted, ToolExecuted, TaskCompleted,
    TaskFailed, TaskSkipped, ExecutionWaiting, ExecutionFinished, ExecutionFailed, ExecutionCancelled.
  - `EventBus.subscribe(event_type, handler)` matches the event type or its parents, so subscribing to
    `RuntimeEvent` receives every event.
  - `publish` awaits subscribers in order. An exception in a subscriber is logged and ignored.
  - Every event is appended to the record (history).
- **Rationale**: components react to the runtime without being called by it. Conversation recording and
  metrics export are subscribers.
- **Alternatives**: fire-and-forget tasks, rejected because ordering would be lost and tests would be
  flaky.

## R9. Events vs hooks vs middleware

| Mechanism | When | Can change the flow? | Example |
|---|---|---|---|
| Event | after something happened | no (observe) | record the conversation, export metrics |
| Hook | at a lifecycle point: before planning, before a task, before the response | yes: return a new context, or raise `Vetoed` | add metadata, forbid a task kind |
| Middleware | around every dispatched operation (request, plan, task, tool call) | yes: refuse, throttle, time, trace | logging, metrics, tracing, authorization, rate limiting |

- **Rationale**: three distinct needs; keeping them separate keeps each simple.

## R10. Built-in middleware

| Middleware | What it does |
|---|---|
| Logging | start, end, duration and outcome of every operation (secrets never logged; arguments summarized) |
| Metrics | counters and duration sums per operation kind and name, plus failures; `snapshot()` |
| Tracing | one trace id per execution, a span id per operation, parent links; stored in event data |
| Authorization | a policy object: read-only enforcement (R4), denied tools (`RUNTIME_DENIED_TOOLS`), allowed task handlers |
| Rate limiting | token bucket per session for requests (`RUNTIME_REQUESTS_PER_MINUTE`) and per execution for tool calls |

The chain is ordered at the composition root.

## R11. Scheduler

- **Decision**:
  - The `Scheduler` computes the *ready* tasks: pending tasks whose dependencies are all COMPLETED. It
    propagates SKIPPED to the dependants of failed, rejected or skipped tasks.
  - The runtime runs the ready tasks in waves, up to `RUNTIME_MAX_PARALLEL` at once (default 1,
    `asyncio.Semaphore`).
  - Approval-requiring ready tasks are set aside until approved.
  - A failed task does not cancel independent tasks. The execution ends FAILED if any task failed,
    COMPLETED otherwise.
- **Rationale**: FR-004; the plan already has stages, but the runtime recomputes readiness from task states
  so that resume and partial failure stay correct.

## R12. The tool loop (default task handler)

- **Decision**:
  - `ToolLoopHandler` builds the messages: the system prompt (`prompts.py`), the task, the context
    (memory, knowledge, outputs of the dependencies) and the tool specs of the task's capabilities. The
    capability → tool names catalog comes from the composition root.
  - It binds those specs to `provider.chat_model(model=RUNTIME_LLM_MODEL)`, then loops: model → tool calls
    → `ToolManager` through the middleware → `ToolMessage` → model, until the model answers without tool
    calls.
  - Limits:
    - `RUNTIME_MAX_TOOL_CALLS` (8) per task;
    - `RUNTIME_TASK_TIMEOUT` (300 s);
    - tool outputs truncated to `RUNTIME_TOOL_OUTPUT_CHARS` (4000).
  - A model without tool support (e.g. `phi3`) → the task fails, and the message suggests a model that
    supports tool calls (`llama3.1:8b`, `mistral`), set with `RUNTIME_LLM_MODEL`.
  - Tasks with no capability (design, report) get no tools: the model answers in text.
- **Rationale**: Q2; this is the "agent tool loop" of the roadmap, in a form the Supervisor reuses.

## R13. The response

- **Decision**: `LLMResponseWriter` writes the final answer from the request, the task outputs and the
  outcome, within `RUNTIME_RESPONSE_TIMEOUT`. If it fails, a deterministic summary is used instead
  (`TemplateResponseWriter`), with a warning.

## R14. Sessions and concurrency

- **Decision**:
  - `SessionManager` keeps one active execution per session (a second request is refused with
    `SessionBusy`). It cancels through an `asyncio.Event` checked between steps plus cancellation of the
    running task.
  - Execution ids are uuid4 hex. Trace ids are uuid4 hex as well.

## R15. Immutable context

- **Decision**: `ExecutionContext` is a frozen Pydantic model. `context.evolve(**changes)` returns a new
  context with `version + 1`. Tool results are a tuple appended by evolution. The runtime holds the
  current version, and the record keeps the latest.
- **Rationale**: hooks and handlers cannot corrupt shared state; every step's input is reproducible.

## R16. Conversation recording

- **Decision**: `MemoryRecorder` (memory adapter) subscribes to `RequestStarted` (user message) and
  `ExecutionFinished` / `ExecutionWaiting` (assistant message) and calls `engine.record_message`, so
  compression and decision extraction of Sprint 11 apply. It is enabled by `RUNTIME_RECORD_CONVERSATION`.
