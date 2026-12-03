# Data Model: Supervisor Agent

Pydantic models (`frozen=True, extra="forbid"`): the shared contract in `app/agents/base/specialist.py`;
the Supervisor's models and events in `app/agents/supervisor/schemas.py`.

## Shared agent contract (`base/specialist.py`)

| Entity | Fields | Rules |
|---|---|---|
| `AgentProfile` | `name` (`[a-z][a-z0-9_]*`), `role`, `description`, `handles: list[str]` (task kinds), `capabilities: list[str]`, `may_modify: bool`, `model: str \| None`, `max_concurrency: int ≥ 1` (1), `version` | unique name in the registry |
| `Assignment` | `task: WorkTask`, `agent: str`, `attempt: int ≥ 1`, `reason: str`, `selector: rules \| llm \| fallback`, `deadline: float` (monotonic seconds), `previous_errors: list[str]` | |
| `AgentResult` | `ok: bool`, `summary: str`, `error: str \| None`, `transient: bool`, `tool_calls: int`, `changes: list[str]` (paths written), `notes: list[str]` | |
| `SpecialistAgent` (protocol) | `profile`; `async run(assignment, context, tools) -> AgentResult` | |

## Supervisor (`supervisor/schemas.py`)

| Entity | Fields |
|---|---|
| `Candidate` | `agent: str`, `score: int`, `reasons: list[str]` |
| `Selection` | `agent: str`, `reason: str`, `selector`, `candidates: list[Candidate]` |
| `AttemptState` (enum) | `assigned`, `running`, `succeeded`, `failed`, `timed_out`, `cancelled` |
| `AttemptRecord` | `attempt`, `agent`, `selector`, `state`, `started_at`, `finished_at`, `duration_ms`, `error`, `transient` |
| `TaskRecord` | `task_id`, `title`, `kind`, `modifies`, `state` (`pending` \| `running` \| `succeeded` \| `failed` \| `skipped` \| `rejected` \| `cancelled`), `agent` (last), `attempts: list[AttemptRecord]`, `summary`, `changes`, `unverified: bool`, `validation: list[str]`, `recommendation` |
| `ExecutionReport` | `execution_id`, `objective`, `plan_id`, `outcome` (`completed` \| `failed` \| `cancelled`), `tasks: list[TaskRecord]`, `changes`, `failures`, `retries: int`, `unverified: list[str]`, `warnings`, `next_steps`, `duration_ms`, `agents_used` |
| `MonitorSnapshot` | `execution_id`, `tasks: dict[str, TaskRecord]`, `active: dict[str, str]` (task → agent), `started_at` |

## Events (subclasses of `RuntimeEvent`, stored in the history)

| Event | Fields |
|---|---|
| `PlanReviewed` | `assignments: dict[str, str]`, `warnings: list[str]` |
| `AgentAssigned` | `task_id`, `agent`, `attempt`, `selector`, `reason` |
| `AgentStarted` | `task_id`, `agent`, `attempt` |
| `AgentCompleted` | `task_id`, `agent`, `attempt`, `duration_ms`, `tool_calls` |
| `AgentFailed` | `task_id`, `agent`, `attempt`, `error`, `transient` |
| `TaskRetried` | `task_id`, `attempt`, `agent`, `previous_agent`, `reason` |
| `CompletionValidated` | `task_id`, `ok`, `unverified`, `notes` |
| `ReportProduced` | `outcome`, `tasks`, `failures`, `retries` |
| `AgentRegistered` / `AgentUnregistered` | `agent` (execution id `"registry"`) |

## Errors (`supervisor/exceptions.py`)

`SupervisorError` (base, readable) · `NoAgentAvailable` · `AgentNotFound` · `AgentAlreadyRegistered` ·
`AssignmentFailed`.

## Attempt lifecycle

`assigned → running → succeeded | failed | timed_out | cancelled`; a failed or timed-out attempt may lead to
a new `assigned` attempt (retry policy) while the task budget lasts.
