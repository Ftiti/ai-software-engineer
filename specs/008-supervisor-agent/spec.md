# Feature Specification: Supervisor Agent

**Feature Branch**: `008-supervisor-agent` (work happens on `main`; the spec directory name is independent)

**Created**: 2026-12-03

**Status**: Draft, awaiting the owner's approval (Clarification Q5)

**Input**: User description: "Sprint 14 — Supervisor Agent. The first real multi-agent component: a
Supervisor that understands the objective, validates the plan, chooses agents, assigns tasks, monitors
execution, collects results, validates completion, retries when appropriate and produces a final execution
report. An Agent Registry (register, unregister, discover, metadata, capabilities); an extensible selection
strategy (e.g. bug fix → coder → tester → reviewer); delegation with dependencies, sequential and
future-ready parallel execution, retries, cancellation and timeout propagation; monitoring with events. The
Supervisor orchestrates and never modifies project files; specialized agents execute."

## User Scenarios & Testing *(mandatory)*

The user is the developer sending a request to the platform (through the Agent Runtime). The Supervisor
works for them between the plan and the specialized agents.

### User Story 1 - The right agent does each task (Priority: P1)

The developer asks for a change ("fix the login bug"). The plan has tasks: analyze, fix, run the tests,
review. The Supervisor validates the plan and gives each task to the agent made for it:

- the Architect analyzes;
- the Coder fixes;
- the Tester runs the tests;
- the Reviewer reviews.

Each agent works with its own instructions and only the tools it is allowed to use. The developer still
approves every change (Agent Runtime).

**Why this priority**: this is what makes the platform multi-agent.

**Independent Test**: a bug-fix plan with fake agents; check who did which task, in dependency order, and
that a read-only agent never gets a writing tool.

**Acceptance Scenarios**:

1. **Given** a plan, **When** the Supervisor reviews it, **Then** every task has an assigned agent (or a
   readable reason why none fits), and the assignments are announced.
2. **Given** a task of a kind several agents handle, **Then** the best-suited agent is chosen; when it is
   ambiguous, the LLM decides between the candidates (Q3).
3. **Given** a reviewing or analysing agent, **Then** it can only read the project, even if the task says
   otherwise.
4. **Given** the Supervisor itself, **Then** it never calls a tool that changes the project.

---

### User Story 2 - Failures are handled sensibly (Priority: P1)

A task that fails because of a temporary problem (timeout, unavailable model or server) is retried once,
by another capable agent when there is one (Q4). A task that changes the project is never retried without
the developer. A permanent failure is reported with its cause, and dependent tasks are skipped (Agent
Runtime).

**Independent Test**: fake agents that fail with a timeout, then succeed; fail permanently; fail on a
modifying task. Check attempts, agents and report.

**Acceptance Scenarios**:

1. **Given** a read-only task failing with a temporary error, **Then** it is retried once, by another
   agent when one fits, and the retry is announced.
2. **Given** a modifying task failing, **Then** it is not retried; the report recommends what to do.
3. **Given** a permanent error (invalid request, no tool), **Then** no retry.
4. **Given** the task time budget, **Then** every attempt shares it: retries never extend the task beyond its
   limit.
5. **Given** a cancellation, **Then** the running agent stops and no retry starts.

---

### User Story 3 - A consolidated execution report (Priority: P1)

At the end, the developer gets one report:

- the objective;
- per task: agent, result, attempts, duration and tools used;
- what changed (files written through tools);
- failures and their causes, skipped and refused tasks;
- unverified claims;
- the next steps.

It is the Runtime's response, and it is kept in the history.

**Independent Test**: run a plan with mixed outcomes; check the report's structure and text.

---

### User Story 4 - Monitoring (Priority: P2)

Every step of delegation is an event:

- plan reviewed;
- agent assigned;
- agent started, completed or failed;
- task retried;
- completion validated;
- report produced.

A live snapshot tells, per task: state, active agent, duration, attempts and failures.

### User Story 5 - Agents are pluggable (Priority: P2)

Agents are found by the registry. Each agent package declares its profile; nothing is listed in the code.
They can be registered or unregistered while running, and listed with their capabilities. The Supervisor
never creates an agent and knows no specific agent: adding an agent or a selection strategy changes
nothing in the Supervisor.

### Edge Cases

- No agent handles a task kind → the LLM chooses among all agents; if none can (e.g. the task modifies and
  only read-only agents exist), the task fails with "no agent can …".
- The LLM selection is slow, invalid or names an unknown agent → deterministic choice (best score, then
  name), with a warning.
- An agent returns success with an empty report → not validated: the task fails as "no result".
- A modifying task completes without any successful writing tool call → completed but marked unverified in
  the report.
- An agent is unregistered while a task is assigned to it → the task is re-selected.
- An agent crashes (exception) → a failure (permanent), never a crash of the Supervisor.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The Supervisor MUST receive execution requests through the Runtime, inspect the execution
  context and the plan, and validate the plan: every task assignable, dependencies known, and a warning when
  a plan changes code without any verification task.
- **FR-002**: An Agent Registry MUST register, unregister, discover (by task kind, capability, permission),
  give metadata and list the capabilities of agents. Agents MUST be found automatically from their packages.
- **FR-003**: A selection strategy MUST choose an agent per task:
  - rules first (task kind, capabilities, permission to modify);
  - the LLM only when the rules give several equally good agents or none (Q3).

  Strategies MUST be replaceable and composable.
- **FR-004**: Delegation MUST respect dependencies and the Runtime's approvals, run sequentially by default
  and in parallel when configured, propagate the task's time budget and cancellation, and limit concurrent
  tasks per agent.
- **FR-005**: Retries MUST follow a policy:
  - only temporary failures;
  - another capable agent first;
  - bounded attempts within the task budget;
  - never for a task that changes the project (Q4).
- **FR-006**: Monitoring MUST track per task: state, active agent, start, end, duration, attempts, failures,
  and publish typed events that are stored in the execution history.
- **FR-007**: The Supervisor MUST validate completion: a non-empty result; for modifying tasks, evidence of
  a successful change, or an "unverified" flag.
- **FR-008**: The Supervisor MUST produce a final execution report: structured, and as text through the LLM
  with a template fallback.
- **FR-009**: The Supervisor MUST NOT modify project files: it calls no modifying tool, and its own tool
  access is read-only.
- **FR-010**: Specialized agents (Architect, Coder, Tester, Reviewer) MUST each have their own
  instructions, the kinds of tasks they handle, their permission to modify and an optional model, and MUST
  reuse the Runtime's tool loop (Q1).

### Non-Functional Requirements

- **NFR-001 (Decoupling)**: the Supervisor imports no specific agent, capability, engine or MCP; specific
  agents do not import the Supervisor; the Runtime does not import agents (architecture tests, Graphify).
- **NFR-002 (Reuse)**: the Runtime keeps scheduling, approvals, cancellation, history and events; the
  Supervisor adds selection, delegation, retries, validation and reporting (Q2).
- **NFR-003 (Extensible)**: a new agent is one package with a profile; a new strategy is one class.
- **NFR-004 (Observable)**: every delegation step is an event in the history; a snapshot is available.
- **NFR-005 (Quality)**: tested with fake agents and a fake LLM; overhead per task under 10 ms excluding
  agents.

### Key Entities

- **Agent profile**: name, role, description, task kinds handled, capabilities, may modify, model,
  maximum concurrent tasks, version.
- **Assignment**: task, chosen agent, reason, selector (rules or LLM), attempt, deadline.
- **Agent result**: success, summary, tool calls, changes, error, temporary or not.
- **Task record**: state, agents tried, attempts, durations, failures, validation notes.
- **Execution report**: objective, plan, task records, changes, failures, warnings, next steps, totals.

## Success Criteria *(mandatory)*

- **SC-001**: In a bug-fix scenario, the analyze, fix, test and review tasks are done by Architect, Coder,
  Tester and Reviewer, in dependency order, with 0 writing tool offered to read-only agents.
- **SC-002**: 100% of temporary failures on read-only tasks get exactly one retry (another agent when
  possible); 0 modifying task is retried automatically.
- **SC-003**: The report lists every task with its agent, outcome and attempts, and matches the Runtime's
  task states.
- **SC-004**: Adding a fake agent package or a new strategy requires no change in the Supervisor (shown
  by tests).
- **SC-005**: 0 modifying tool calls made by the Supervisor itself.

## Constraints

- Constitution I: agents act through the tool system; the Supervisor plugs into the Runtime's ports
  (task handler, hook, response writer). Constitution IV: approvals stay in the Runtime.

## Assumptions

- The Planner's task kinds are the vocabulary of selection (analyze, inspect, design, implement, fix,
  migrate, configure, test, verify, review, document, report).
- Each specialist runs one task at a time by default; parallelism is a configuration.
- Agents may use MCP tools exactly like local tools (they come through the Tool Manager).

## Clarifications

### Session 2026-12-03

- Q1: Specialized agents? → A: real but light agents (Coder, Tester, Reviewer, Architect…), each with its own
  prompt and allowed tools, reusing the Runtime's tool loop.
- Q2: Where does the Supervisor plug in? → A: inside the Runtime: it reviews the plan, assigns an agent per
  task, delegates and monitors (retries, timeouts) and writes the final report; scheduling and approvals
  stay in the Runtime.
- Q3: Agent selection? → A: rules first (task kind → agent); the LLM only when several agents fit or none.
- Q4: Retries? → A: automatic once for temporary failures, with another agent when possible; never for a task
  that changes the project without the developer.
- Q5: Review gate? → A: stop after the specification and diagrams for approval before coding.
