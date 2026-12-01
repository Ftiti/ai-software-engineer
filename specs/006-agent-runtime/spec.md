# Feature Specification: Agent Runtime

**Feature Branch**: `006-agent-runtime` (work happens on `main`; the spec directory name is independent)

**Created**: 2026-12-01

**Status**: Draft, awaiting the owner's approval (Clarification Q4)

**Input**: User description: "Sprint 12 — Agent Runtime. A production-ready runtime that orchestrates the
complete lifecycle of every AI request: receive a request, create an execution context, load memories,
retrieve knowledge, invoke the planner, schedule execution, call tools, manage execution state, persist
execution history and return the final response. It coordinates the Planner, Memory, Knowledge Engine,
Tool Manager and, later, MCP, the Supervisor and the specialist agents. It contains no business logic: it
only orchestrates. Execution context, runtime states (CREATED, PLANNING, EXECUTING, WAITING, COMPLETED,
FAILED, CANCELLED), events, middleware (logging, metrics, tracing, authorization, rate limiting), a
scheduler and a dispatcher."

## User Scenarios & Testing *(mandatory)*

The "user" is the developer talking to the platform, and the components that will sit on top of the
runtime (the Supervisor and the specialist agents of the next sprints).

### User Story 1 - A request runs end to end (Priority: P1)

The developer sends a request ("explain how the tools are registered", "add a health endpoint"). The
runtime gathers what the platform remembers and knows about the project, has the request planned, runs the
plan's tasks in dependency order with the tools they need, and answers with a final response that says
what was done.

**Why this priority**: this is the platform's main loop; nothing else is usable by a developer without it.

**Independent Test**: run a request whose plan contains only reading tasks; check the order of the steps,
the tool calls, the final state (completed) and the response.

**Acceptance Scenarios**:

1. **Given** a request and a project, **When** it is submitted, **Then** the runtime goes through
   created → planning → executing → completed, and the response cites the tasks done.
2. **Given** memories and indexed knowledge for the project, **Then** they are loaded before planning and
   given to the tasks.
3. **Given** a plan with dependencies, **Then** no task starts before the tasks it depends on are done.
4. **Given** memory or knowledge is unavailable (not indexed, provider down), **Then** the request still
   runs, with a warning.

---

### User Story 2 - The developer approves every change (Priority: P1)

A task that changes the project (writing files, committing, installing) never runs without the developer's
approval (Clarification Q1). The runtime stops in the *waiting* state, says what will change, and continues
only when the developer answers. A refused task is skipped, and so are the tasks that depend on it.

**Why this priority**: the agent executes text produced by a model; the constitution makes this
non-negotiable.

**Independent Test**: a plan with a modifying task; check the runtime waits, nothing is written, then
approve (task runs) or refuse (task and its dependants skipped).

**Acceptance Scenarios**:

1. **Given** a task that requires approval, **When** it becomes ready, **Then** the runtime waits and lists
   the pending approvals with what each will change.
2. **Given** the developer approves, **When** execution resumes, **Then** the task runs; **given** they
   refuse, **Then** the task and its dependants are skipped and the response says so.
3. **Given** a task that does not require approval, **Then** it can only use tools that do not change the
   project, even if the model asks for another one.
4. **Given** the planner has blocking questions, **Then** the runtime waits for the answers and plans again
   with them.

---

### User Story 3 - Tasks are executed with tools chosen by the LLM (Priority: P1)

For each task, the LLM receives the task, the gathered context and the tools of the capabilities the task
needs, then calls tools until the task is done or a limit is reached (Clarification Q2).

**Independent Test**: a fake model that calls two tools, then answers; check calls, results, limits and
errors returned to the model.

**Acceptance Scenarios**:

1. **Given** a task needing the filesystem, **Then** only filesystem tools are offered to the model.
2. **Given** a tool fails, **Then** the error is given back to the model, which may recover.
3. **Given** the model exceeds the tool-call limit or the task time limit, **Then** the task fails with a
   readable reason, and its dependants are skipped.

---

### User Story 4 - Execution history survives and can resume (Priority: P2)

Every execution (request, context summary, plan, task states, tool calls, events, response) is stored
outside the project (Clarification Q3). A waiting execution can be resumed later, even after the platform
restarted; past executions of a session can be listed.

**Independent Test**: start an execution that waits for approval, restart the runtime on the same storage,
approve, check it completes.

### User Story 5 - Observe and extend without changing the runtime (Priority: P2)

Every step publishes an event (request started, memory loaded, knowledge retrieved, plan created, approval
requested, tool executed, task completed or failed, execution finished or failed or cancelled). Middleware
wraps every operation (logging, metrics, tracing, authorization, rate limiting). Hooks let extensions enrich
or veto a step. Context sources, task handlers (the future Supervisor and agents) and middleware are added
by registration only.

**Independent Test**: subscribe to events, add a middleware and a hook, register a second task handler;
check order, isolation (a failing subscriber does not break execution) and routing.

### User Story 6 - Cancel (Priority: P3)

The developer can cancel a running or waiting execution; it stops at the next safe point, the running task
is interrupted, and the execution ends cancelled.

### Edge Cases

- A request that is not software engineering → the planner refuses it; the execution fails with the
  planner's reason.
- An invalid plan (cycle, too many tasks) → the execution fails with the validation errors.
- A second request in a session that already has an active execution → refused with a readable error.
- Rate limit exceeded → refused before any work, with the time to wait.
- The model cannot call tools (some local models) → the task fails with a message saying which models can.
- A tool result larger than the configured size → truncated before it is given to the model.
- An event subscriber or a metrics middleware fails → logged; execution continues.
- Storage unavailable → the execution still runs; a warning says history is not saved.
- Resume of an unknown, finished or non-waiting execution → readable error.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The runtime MUST run the pipeline: receive → context → memory → knowledge → plan → schedule →
  dispatch tasks (tools, LLM) → response, publishing an event at each step.
- **FR-002**: The execution context MUST hold: request id, session id, project id and path, the request,
  the current plan, the current state, tool results, memory, knowledge and metadata. It MUST be immutable:
  every change produces a new version.
- **FR-003**: The runtime MUST support the states CREATED, PLANNING, EXECUTING, WAITING, COMPLETED, FAILED,
  CANCELLED and refuse any transition not in the state machine.
- **FR-004**: Tasks MUST run only after their dependencies completed; a failed, refused or skipped task
  MUST skip its dependants. Parallel execution MUST be possible by configuration (default: one at a time).
- **FR-005**: A task that requires approval MUST NOT run before the developer approves it (Q1).
- **FR-006**: A task that does not modify the project MUST only be able to use read-only tools.
- **FR-007**: The dispatcher MUST route each operation to its handler (planner, tool loop; later
  Supervisor and agents) through the middleware chain; handlers are registered, not hard-coded.
- **FR-008**: The default task handler MUST let the LLM choose and call tools of the task's capabilities,
  within a tool-call limit and a time limit (Q2).
- **FR-009**: Events MUST be typed, published on an in-process bus, persisted in the history, and a
  failing subscriber MUST NOT affect the execution.
- **FR-010**: Middleware MUST be able to observe, time, trace, refuse (authorization) and throttle (rate
  limiting) every request, task and tool call.
- **FR-011**: Hooks MUST let extensions enrich the context or veto a step at defined lifecycle points.
- **FR-012**: Execution history MUST be persisted outside the project (Q3); waiting executions MUST be
  resumable after a restart; executions MUST be listable by session.
- **FR-013**: Executions MUST be cancellable.
- **FR-014**: The request and the final response MUST be recorded in the session's conversation memory.
- **FR-015**: The runtime core MUST NOT depend on any capability, engine or agent: it knows them through
  ports implemented by adapters and injected by the composition root.

### Non-Functional Requirements

- **NFR-001 (Independent)**: architecture tests and Graphify rules prove the core imports no capability,
  engine (planning, knowledge, memory), agent or OS provider.
- **NFR-002 (Asynchronous)**: no blocking call on the event loop.
- **NFR-003 (Extensible)**: a new context source, task handler, middleware, hook or event subscriber is one
  class and one registration.
- **NFR-004 (Observable)**: every execution has a trace id; metrics count and time requests, tasks and
  tools.
- **NFR-005 (Safe)**: approvals, read-only enforcement, workspace rules of the tools, bounded loops and
  outputs.
- **NFR-006 (Quality)**: typed, linted, tested with fake models and fake ports; no network.

### Key Entities

- **Execution context**: immutable snapshot described in FR-002, with a version number.
- **Work plan**: the runtime's view of a plan: tasks (id, title, description, kind, capabilities, depends
  on, modifies, requires approval), questions, status.
- **Task run**: state of one task (pending, waiting approval, running, completed, failed, skipped,
  rejected), tool calls, output, error, timings.
- **Execution record**: context + task runs + events + response; what is persisted.
- **Runtime event**: type, execution id, time, trace id, data.
- **Approval request**: task, action that will change the project.

## Success Criteria *(mandatory)*

- **SC-001**: In tests, 100% of executions follow only allowed state transitions and publish the events of
  every step in order.
- **SC-002**: 0 modifying tool calls happen without an approval in the test suite (including when a fake
  model asks for one in a read-only task).
- **SC-003**: A waiting execution resumes after a restart of the runtime with no loss of state.
- **SC-004**: Replacing the planner, a context source or the task handler by a fake requires no change in
  the runtime core (shown by the tests).
- **SC-005**: Runtime overhead (excluding the LLM, tools and engines) stays under 50 ms for a 10-task plan.

## Constraints

- Constitution I (layers): the runtime sits at the orchestration level; capabilities and engines are
  adapted to its ports. Constitution II: execution history is a database, so an amendment adds
  `providers/runtimestore/` (see plan.md).
- Constitution III: tasks act on the project only through `ToolManager`.

## Assumptions

- One developer per machine; authorization means policies on operations (which tools, which tasks), not
  user accounts.
- The existing LangGraph graph stays as the chat entry point until the Supervisor sprint; the Supervisor and
  the specialists will plug into the runtime as task handlers.
- MCP tools are treated as modifying unless they say otherwise (least dangerous default).

## Clarifications

### Session 2026-12-01

- Q1: Tasks that change the project? → A: the runtime waits (WAITING) and asks the developer before each
  one; it continues after the answer.
- Q2: How does a task become tool calls? → A: the LLM chooses tools among the task's capabilities, with a
  limit on calls.
- Q3: Where is execution history kept? → A: SQLite outside the project
  (`~/.local/share/ai-software-engineer/runtime/`), so a waiting execution can resume after a restart.
- Q4: Review gate? → A: stop after the specification and diagrams for approval before coding.
