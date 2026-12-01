# Data Model: Agent Runtime

Pydantic models (`frozen=True, extra="forbid"`) in `app/runtime/schemas.py` and `app/runtime/context.py`;
events in `app/runtime/events.py`. Times are timezone-aware UTC.

## Enumerations (`state.py`)

| Enum | Values |
|---|---|
| `RuntimeState` | `created`, `planning`, `executing`, `waiting`, `completed`, `failed`, `cancelled` |
| `TaskState` | `pending`, `waiting_approval`, `running`, `completed`, `failed`, `skipped`, `rejected` |
| `OperationKind` | `request`, `plan`, `task`, `tool` |
| `HookPoint` | `before_planning`, `after_planning`, `before_task`, `after_task`, `before_response` |

## Execution context (`context.py`)

| Field | Type | Rules |
|---|---|---|
| `execution_id` | str (uuid4 hex) | the request id |
| `session_id` | str | default `"default"` |
| `project_path` | str | relative to the workspace, default `"."` |
| `project_id` | str \| None | from the `ProjectIdentifier` |
| `request` | str | 1..`RUNTIME_MAX_REQUEST_CHARS` |
| `state` | `RuntimeState` | |
| `plan` | `WorkPlan \| None` | |
| `memory` | tuple[`ContextPiece`, ...] | from memory sources |
| `knowledge` | tuple[`ContextPiece`, ...] | from knowledge sources |
| `tool_results` | tuple[`ToolCallRecord`, ...] | every tool call, in order |
| `answers` | dict[str, str] | answers to the planner's questions |
| `approvals` | dict[str, bool] | task id → approved |
| `metadata` | dict[str, str \| int \| float \| bool] | trace id, hooks' additions |
| `warnings` | tuple[str, ...] | |
| `created_at` | datetime | |
| `version` | int ≥ 1 | +1 at each `evolve` |

`ContextPiece`: `source` (e.g. `memory`, `knowledge`), `kind` (`memory` \| `knowledge`), `text`,
`citations: list[str]`, `characters`.

## Plans and tasks (`schemas.py`)

| Entity | Fields |
|---|---|
| `WorkTask` | `id`, `title`, `description`, `kind` (free text, e.g. `implement`), `capabilities: list[str]`, `depends_on: list[str]`, `modifies: bool`, `requires_approval: bool`, `targets`, `validation`, `handler` (default `"tool_loop"`) |
| `WorkPlan` | `plan_id`, `status` (`ready` \| `needs_clarification` \| `invalid` \| `rejected`), `goal`, `tasks`, `stages: list[list[str]]`, `questions: list[PlanQuestion]`, `approvals: dict[str, str]` (task → action), `errors`, `warnings`, `source` (e.g. `planner`) |
| `PlanQuestion` | `id`, `text`, `suggestions`, `blocking` |
| `ToolCallRecord` | `task_id`, `call_id`, `tool`, `arguments` (secrets never stored: arguments summarized when larger than 2,000 chars), `ok`, `output` (truncated), `error`, `started_at`, `duration_ms` |
| `TaskRun` | `task_id`, `state: TaskState`, `output: str`, `error`, `tool_calls: int`, `started_at`, `finished_at`, `attempt` |
| `TaskOutcome` | returned by a handler: `output`, `ok`, `error`, `tool_calls: list[ToolCallRecord]` |
| `ApprovalRequest` | `task_id`, `title`, `action` (what will change), `capabilities` |
| `ExecutionResult` | `execution_id`, `session_id`, `state`, `response` (text, may be empty while waiting), `pending_approvals: list[ApprovalRequest]`, `questions: list[PlanQuestion]`, `tasks: list[TaskRun]`, `warnings`, `trace_id` |
| `ExecutionRecord` | `context` (latest), `tasks: dict[str, TaskRun]`, `events: list[RuntimeEvent]` (persisted separately), `response`, `error`, `updated_at` |
| `ExecutionSummary` | `execution_id`, `session_id`, `request` (first 200 chars), `state`, `created_at`, `updated_at` |

## Operations (`middleware.py`, `dispatcher.py`)

`Operation`: `kind: OperationKind`, `name` (handler, task id or tool name), `context: ExecutionContext`,
`task: WorkTask | None`, `tool: ToolRequest | None`, `span_id`, `parent_span_id`.

## Events (`events.py`)

Base `RuntimeEvent`: `type` (class name), `execution_id`, `session_id`, `trace_id`, `at`, `data` (subclass
fields). Subclasses and their fields:

| Event | Fields |
|---|---|
| `RequestStarted` | `request`, `project_path` |
| `StateChanged` | `previous`, `current` |
| `MemoryLoaded` | `pieces`, `characters`, `warnings` |
| `KnowledgeRetrieved` | `pieces`, `characters`, `warnings` |
| `PlanCreated` | `plan_id`, `status`, `tasks`, `source` |
| `ApprovalRequested` | `task_id`, `action` |
| `TaskStarted` | `task_id`, `handler` |
| `ToolExecuted` | `task_id`, `tool`, `ok`, `duration_ms` |
| `TaskCompleted` / `TaskFailed` / `TaskSkipped` | `task_id`, `reason` (failed/skipped) |
| `ExecutionWaiting` | `approvals`, `questions` |
| `ExecutionFinished` | `state` (completed), `duration_ms` |
| `ExecutionFailed` | `error` |
| `ExecutionCancelled` | `reason` |

## Errors (`exceptions.py`)

| Error | When |
|---|---|
| `RuntimeEngineError` | base, readable |
| `InvalidTransition` | a transition not in the state machine |
| `ExecutionNotFound` | unknown id |
| `NotWaiting` | resume of an execution that is not waiting |
| `SessionBusy` | a second active execution in a session |
| `RateLimited` | rate limit exceeded (with seconds to wait) |
| `Unauthorized` | refused by the authorization middleware |
| `Vetoed` | a hook refused a step |
| `NoHandler` | no task handler registered under the task's handler name |
| `HistoryUnavailable` | storage failure (execution continues with a warning) |

## Lifecycle

`created → planning → (waiting ⇄ planning)* → executing → (waiting ⇄ executing)* → completed | failed`,
and `→ cancelled` from any non-terminal state; task: `pending → (waiting_approval →) running → completed |
failed`, or `→ rejected | skipped`.
