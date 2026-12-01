"""The runtime's own data: the plan it executes, task runs, tool call records and results.

The runtime does not use the planner's models: the planning adapter maps an ``ExecutionPlan`` to a
:class:`WorkPlan`, so the future Supervisor can produce or revise plans without depending on the planner.
"""

from datetime import datetime
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.runtime.state import RuntimeState, TaskState

DEFAULT_HANDLER = "tool_loop"


class _Model(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class PlanStatus(StrEnum):
    READY = "ready"
    NEEDS_CLARIFICATION = "needs_clarification"
    INVALID = "invalid"
    REJECTED = "rejected"  # not something the platform can plan (e.g. off topic)


class PlanQuestion(_Model):
    id: str
    text: str
    suggestions: list[str] = Field(default_factory=list)
    blocking: bool = True


class WorkTask(_Model):
    id: str = Field(min_length=1)
    title: str
    description: str = ""
    kind: str = "task"
    capabilities: list[str] = Field(default_factory=list, description="Whose tools the task may use")
    depends_on: list[str] = Field(default_factory=list)
    modifies: bool = Field(description="Changes the project: only then may it use modifying tools")
    requires_approval: bool
    targets: list[str] = Field(default_factory=list)
    validation: list[str] = Field(default_factory=list)
    handler: str = Field(default=DEFAULT_HANDLER, description="Name of the task handler that runs it")


class WorkPlan(_Model):
    plan_id: str
    status: PlanStatus
    goal: str = ""
    tasks: list[WorkTask] = Field(default_factory=list, description="In execution order")
    stages: list[list[str]] = Field(default_factory=list)
    questions: list[PlanQuestion] = Field(default_factory=list)
    approvals: dict[str, str] = Field(default_factory=dict, description="task id -> what will change")
    errors: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    source: str = "planner"

    def task(self, task_id: str) -> WorkTask | None:
        return next((t for t in self.tasks if t.id == task_id), None)


class ToolCallRecord(_Model):
    task_id: str
    call_id: str | None = None
    tool: str
    arguments: dict[str, Any] = Field(default_factory=dict)
    ok: bool
    output: str = ""
    error: str | None = None
    started_at: datetime
    duration_ms: int = Field(ge=0)


class TaskRun(_Model):
    task_id: str
    state: TaskState = TaskState.PENDING
    output: str = ""
    error: str | None = None
    tool_calls: int = 0
    started_at: datetime | None = None
    finished_at: datetime | None = None


class TaskOutcome(_Model):
    """What a task handler returns."""

    ok: bool
    output: str = ""
    error: str | None = None


class ApprovalRequest(_Model):
    task_id: str
    title: str
    action: str = Field(description="What will change if the developer approves")
    capabilities: list[str] = Field(default_factory=list)


class WrittenResponse(_Model):
    text: str
    method: Literal["llm", "template"]
    warnings: list[str] = Field(default_factory=list)


class ExecutionResult(_Model):
    execution_id: str
    session_id: str
    state: RuntimeState
    response: str = ""
    pending_approvals: list[ApprovalRequest] = Field(default_factory=list)
    questions: list[PlanQuestion] = Field(default_factory=list)
    tasks: list[TaskRun] = Field(default_factory=list)
    error: str | None = None
    warnings: list[str] = Field(default_factory=list)
    trace_id: str = ""


class ExecutionSummary(_Model):
    execution_id: str
    session_id: str
    request: str
    state: RuntimeState
    created_at: datetime
    updated_at: datetime
