"""Data of the Supervisor: selections, attempt and task records, the execution report, and its events.

The events are Runtime events: they travel on the Runtime's bus and are stored, typed, in its history.
"""

from datetime import datetime
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.runtime import RuntimeEvent, register_event_type

Selector = Literal["rules", "llm", "fallback"]


class _Model(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Candidate(_Model):
    agent: str
    score: int
    handles_kind: bool
    description: str = ""
    reasons: list[str] = Field(default_factory=list)


class Selection(_Model):
    agent: str
    reason: str
    selector: Selector
    notes: list[str] = Field(default_factory=list)


class Skip(_Model):
    """A strategy's answer when it does not choose (the next strategy is asked)."""

    reason: str


class AttemptState(StrEnum):
    ASSIGNED = "assigned"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    TIMED_OUT = "timed_out"
    CANCELLED = "cancelled"


class AttemptRecord(_Model):
    attempt: int
    agent: str
    selector: Selector
    reason: str = ""
    state: AttemptState
    started_at: datetime | None = None
    finished_at: datetime | None = None
    duration_ms: int = 0
    error: str | None = None
    transient: bool = False
    tool_calls: int = 0


class TaskRecord(_Model):
    task_id: str
    title: str = ""
    kind: str = ""
    modifies: bool = False
    state: str = "pending"  # pending | running | succeeded | failed | skipped | rejected | cancelled
    agent: str | None = None
    attempts: list[AttemptRecord] = Field(default_factory=list)
    summary: str = ""
    changes: list[str] = Field(default_factory=list)
    unverified: bool = False
    validation: list[str] = Field(default_factory=list)
    recommendation: str | None = None

    @property
    def duration_ms(self) -> int:
        return sum(a.duration_ms for a in self.attempts)


class ExecutionReport(_Model):
    execution_id: str
    objective: str
    plan_id: str = ""
    outcome: Literal["completed", "failed"]
    tasks: list[TaskRecord]
    changes: list[str] = Field(default_factory=list)
    failures: list[str] = Field(default_factory=list)
    retries: int = 0
    unverified: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    next_steps: list[str] = Field(default_factory=list)
    agents_used: list[str] = Field(default_factory=list)
    duration_ms: int = 0


class MonitorSnapshot(_Model):
    execution_id: str
    tasks: dict[str, TaskRecord]
    active: dict[str, str] = Field(description="Running task -> agent")


# -- events (stored in the Runtime's history) -----------------------------------------------------


@register_event_type
class PlanReviewed(RuntimeEvent):
    assignments: dict[str, str]
    warnings: list[str] = Field(default_factory=list)


@register_event_type
class AgentAssigned(RuntimeEvent):
    task_id: str
    agent: str
    attempt: int
    selector: str
    reason: str = ""


@register_event_type
class AgentStarted(RuntimeEvent):
    task_id: str
    agent: str
    attempt: int


@register_event_type
class AgentCompleted(RuntimeEvent):
    task_id: str
    agent: str
    attempt: int
    duration_ms: int
    tool_calls: int


@register_event_type
class AgentFailed(RuntimeEvent):
    task_id: str
    agent: str
    attempt: int
    error: str
    transient: bool


@register_event_type
class TaskRetried(RuntimeEvent):
    task_id: str
    attempt: int
    agent: str
    previous_agent: str
    reason: str


@register_event_type
class CompletionValidated(RuntimeEvent):
    task_id: str
    ok: bool
    unverified: bool = False
    notes: list[str] = Field(default_factory=list)


@register_event_type
class ReportProduced(RuntimeEvent):
    outcome: str
    tasks: int
    failures: int
    retries: int


@register_event_type
class AgentRegistered(RuntimeEvent):
    agent: str


@register_event_type
class AgentUnregistered(RuntimeEvent):
    agent: str
