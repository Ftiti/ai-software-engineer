# Research: Supervisor Agent

Each decision: **Decision**, **Rationale**, **Alternatives considered**.

## R1. The Supervisor plugs into the Runtime's ports; it does not re-implement it (Q2)

- **Decision**: the Supervisor connects to the Runtime through three existing extension points.

  | Runtime port | Supervisor part | What it does |
  |---|---|---|
  | Hook `after_planning` | `SupervisorAgent.review_plan` | validates the plan, assigns an agent to every task (sets `WorkTask.handler = "supervisor"`), announces the assignments |
  | `TaskHandler` named `supervisor` | `SupervisorAgent.run` → `Coordinator` | selects, delegates, monitors, retries, validates one task |
  | `ResponseWriter` | `SupervisorReporter` | the final execution report |

  The Runtime keeps:
  - the scheduler (dependencies, waves, parallelism);
  - the approvals (a modifying task waits for the developer);
  - cancellation, the history and the events.
- **Rationale**:
  - no duplicated logic;
  - the Runtime's guarantees, approvals above all, stay where they are tested;
  - the Supervisor is one handler and one hook, so the Runtime does not change.
- **Alternatives**: a Supervisor that takes the whole plan and schedules it itself, rejected because it
  duplicates the Runtime's scheduler, approvals and cancellation (Q2 B).

## R2. A shared agent contract, outside the Supervisor

- **Decision**: `app/agents/base/specialist.py` defines the contract shared by every specialized agent:
  - `AgentProfile`: name, role, description, `handles` (task kinds), capabilities, `may_modify`, model,
    `max_concurrency`, version;
  - `Assignment`;
  - `AgentResult`;
  - the `SpecialistAgent` protocol: `profile`, `async run(assignment, context, tools) -> AgentResult`.

  `ToolLoopSpecialist` is the generic implementation over the Runtime's `ToolLoopHandler`, with the agent's
  own system prompt and model.
- **Rationale**: the Supervisor depends on the contract, never on an agent, and agents never depend on the
  Supervisor. Graphify and architecture tests check both directions.

## R3. Specialized agents: real but light (Q1)

| Agent | Package | Handles (task kinds) | May modify | Instructions |
|---|---|---|---|---|
| Architect | `app/agents/architect/` | analyze, inspect, design | no | understand structure, cite files, propose designs, never edit |
| Coder | `app/agents/coder/` | implement, fix, migrate, configure, document | yes | read before writing, minimal changes, follow conventions, report files changed |
| Tester | `app/agents/tester/` | test, verify | yes (tests only, by instructions) | write and run tests, report commands and results |
| Reviewer | `app/agents/reviewer/` | review, report | no | inspect diffs and code, list problems by severity, never edit |

- Each package declares `PROFILE` and `PROMPT`. The registry finds them by scanning `app.agents`; no list
  exists in the code.
- `max_concurrency` is 1 by default.
- The model comes from `AGENT_MODELS` (`{"coder": "llama3.1:8b"}`), and defaults to `RUNTIME_LLM_MODEL`.
- An agent that may not modify gets only read-only tools. Its `AgentToolbox` filters what is offered and
  refuses any other call. This enforcement comes on top of the Runtime's own (defense in depth).

## R4. Agent Registry

- **Decision**: `AgentRegistry`:
  - `register(agent)` and `unregister(name)`;
  - `get(name)`, `profiles()`, `capabilities()` (capability → agents);
  - `discover(kind=, capabilities=, modifies=)`: candidates with a score.

  Agents are built by a factory in the composition root: `discover_agents(package, build)` scans the
  packages and builds each agent with the LLM and settings. The Supervisor receives the registry and never
  creates agents. Changes publish `AgentRegistered` and `AgentUnregistered`.

## R5. Selection strategy: rules, then LLM (Q3)

- **Decision**: `SelectionStrategy` protocol: `async select(task, candidates, context) -> Selection |
  None`.
  - **`RuleSelector`** scores each candidate:
    - +100 when the agent handles the task kind;
    - +10 per capability of the task the agent declares;
    - excluded if the task modifies and the agent may not.

    It returns a choice only when one candidate has the strictly best score.
  - **`LLMSelector`** is asked only when the rules tie or find nobody:
    - it receives the task and the candidates (all agents when none handles the kind), and answers JSON
      `{"agent", "reason"}` within `SUPERVISOR_LLM_TIMEOUT`;
    - the answer is validated: the agent must be known and allowed to modify if needed.
  - **`FallbackSelection`**: the best score, then the name; the deterministic last resort, with a warning.
  - **`CompositeSelector([rules, llm, fallback])`** is the default. The order and the strategies are
    replaceable.
- **Rationale**: rules make the usual case fast, free and predictable. The LLM only handles the ambiguous
  cases.

## R6. Delegation, timeouts, cancellation, concurrency

- **Decision**: the `Dispatcher` (supervisor) sends an `Assignment` to the chosen agent:
  - **Timeout**: under `asyncio.timeout(deadline)`. The deadline is computed once per task: start +
    `RUNTIME_TASK_TIMEOUT`, or `SUPERVISOR_TASK_TIMEOUT` if lower. All attempts share it.
  - **Cancellation**: a Runtime cancellation propagates as `CancelledError`. It is never swallowed, so no
    retry starts.
  - **Concurrency**: `max_concurrency` per agent is enforced by a semaphore in `scheduler.py`
    (`AgentSlots`). Parallel tasks of the Runtime's waves queue per agent.
  - **Crashes**: an exception of an agent is a permanent failure, never a crash of the Supervisor.

## R7. Retries (Q4)

- **Decision**: `RetryPolicy(max_attempts=SUPERVISOR_MAX_ATTEMPTS (2))`.

  A failure is **temporary** if:
  - the attempt timed out while time remains in the task budget;
  - the LLM or an MCP server was unavailable;
  - a tool timed out.

  It is classified from the agent's result (`transient`) and from error markers.

  A task is retried only if all of these hold:
  - the failure is temporary;
  - the task does not modify the project;
  - an attempt remains;
  - time remains.

  The next attempt goes to the best *other* candidate when one exists, otherwise to the same agent.
  `TaskRetried` is published. A modifying task that fails is reported with a recommendation ("re-run after
  checking …"), never retried.

## R8. Completion validation

- **Decision**: the `Coordinator` validates each result:
  - success needs a non-empty summary;
  - for a modifying task, at least one successful non-read-only tool call (from the agent's records),
    otherwise the task is flagged `unverified`;
  - the task's `validation` criteria are listed in the report for the Tester and the developer, never
    claimed as checked.

  The outcome is published as `CompletionValidated`.

## R9. Monitoring and events

- **Decision**: supervisor events are subclasses of `RuntimeEvent` published on the Runtime's bus:
  - `PlanReviewed`;
  - `AgentAssigned`, `AgentStarted`, `AgentCompleted`, `AgentFailed`;
  - `TaskRetried`;
  - `CompletionValidated`;
  - `ReportProduced`.

  So they reach the history, the CLI and any subscriber with no new mechanism. A
  `register_event_type(cls)` function is added to the Runtime, so stored events come back typed.
  `ExecutionMonitor` keeps a per-execution snapshot (task state, active agent, durations, attempts,
  failures) for the report and for live inspection.
- **Rationale**: event-driven, one bus, one history (no duplication).

## R10. Report

- **Decision**:
  - `ExecutionReport`: objective, plan id, task records, changes (paths from successful writing tool
    calls), failures, retries, unverified tasks, warnings, next steps, totals.
  - `SupervisorReporter` implements the Runtime's `ResponseWriter`. The LLM writes the narrative within a
    time limit, from the structured report. A template is the fallback. The structured part (a table of
    tasks) is always appended, so the facts never depend on the LLM.

## R11. The Supervisor never modifies files

- **Decision**:
  - the Supervisor uses no tool in this sprint: it reads the context, the plan and the agents' results;
  - its prompts are used only for selection and the report;
  - an architecture test checks that `app/agents/supervisor` imports no capability, tool implementation,
    filesystem or terminal provider;
  - every tool access happens inside agents, through the Runtime's toolbox.

## R12. Settings

`SUPERVISOR_ENABLED` (true), `SUPERVISOR_MAX_ATTEMPTS` (2), `SUPERVISOR_LLM_SELECTION` (true),
`SUPERVISOR_LLM_TIMEOUT` (20), `SUPERVISOR_TASK_TIMEOUT` (unset = the Runtime's), `SUPERVISOR_REPORT_LLM`
(true), `AGENT_MODELS` (`{}`), `AGENT_MAX_CONCURRENCY` (1).
