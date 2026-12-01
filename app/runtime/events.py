"""Runtime events and the in-process event bus.

Components react to what the runtime does without being called by it: the history journal, the
conversation recorder, the CLI and, later, metrics export or a web UI subscribe to events. Subscribers run
in order; an exception in one is logged and ignored, never fatal to the execution.
"""

import logging
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.runtime.state import RuntimeState

logger = logging.getLogger(__name__)


class RuntimeEvent(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    execution_id: str
    session_id: str = "default"
    trace_id: str = ""
    at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    @property
    def type(self) -> str:
        return type(self).__name__


class RequestStarted(RuntimeEvent):
    request: str
    project_path: str = "."
    project_id: str | None = None


class StateChanged(RuntimeEvent):
    previous: RuntimeState
    current: RuntimeState


class MemoryLoaded(RuntimeEvent):
    pieces: int
    characters: int
    warnings: list[str] = Field(default_factory=list)


class KnowledgeRetrieved(RuntimeEvent):
    pieces: int
    characters: int
    warnings: list[str] = Field(default_factory=list)


class PlanCreated(RuntimeEvent):
    plan_id: str
    status: str
    tasks: int
    source: str


class ApprovalRequested(RuntimeEvent):
    task_id: str
    title: str
    action: str


class TaskStarted(RuntimeEvent):
    task_id: str
    title: str
    handler: str


class ToolExecuted(RuntimeEvent):
    task_id: str
    tool: str
    ok: bool
    duration_ms: int
    error: str | None = None


class TaskCompleted(RuntimeEvent):
    task_id: str


class TaskFailed(RuntimeEvent):
    task_id: str
    reason: str


class TaskSkipped(RuntimeEvent):
    task_id: str
    reason: str


class ExecutionWaiting(RuntimeEvent):
    approvals: list[str] = Field(default_factory=list, description="Task ids waiting for approval")
    questions: list[str] = Field(default_factory=list, description="Question ids waiting for an answer")
    message: str = ""


class ExecutionFinished(RuntimeEvent):
    duration_ms: int
    response: str = ""


class ExecutionFailed(RuntimeEvent):
    error: str
    response: str = ""


class ExecutionCancelled(RuntimeEvent):
    reason: str = ""


EVENT_TYPES: dict[str, type[RuntimeEvent]] = {
    cls.__name__: cls
    for cls in (
        RequestStarted,
        StateChanged,
        MemoryLoaded,
        KnowledgeRetrieved,
        PlanCreated,
        ApprovalRequested,
        TaskStarted,
        ToolExecuted,
        TaskCompleted,
        TaskFailed,
        TaskSkipped,
        ExecutionWaiting,
        ExecutionFinished,
        ExecutionFailed,
        ExecutionCancelled,
    )
}


def event_from(type_name: str, data: dict[str, Any]) -> RuntimeEvent:
    """Rebuild a stored event (unknown types come back as a plain :class:`RuntimeEvent`)."""
    cls = EVENT_TYPES.get(type_name, RuntimeEvent)
    fields = set(cls.model_fields)
    return cls.model_validate({k: v for k, v in data.items() if k in fields})


Subscriber = Callable[[RuntimeEvent], Awaitable[None]]


class EventBus:
    def __init__(self) -> None:
        self._subscribers: list[tuple[type[RuntimeEvent], Subscriber]] = []

    def subscribe(self, event_type: type[RuntimeEvent], subscriber: Subscriber) -> Callable[[], None]:
        """Receive events of ``event_type`` and its subclasses (``RuntimeEvent`` = every event).
        Returns a function that unsubscribes."""
        entry = (event_type, subscriber)
        self._subscribers.append(entry)

        def unsubscribe() -> None:
            if entry in self._subscribers:
                self._subscribers.remove(entry)

        return unsubscribe

    async def publish(self, event: RuntimeEvent) -> None:
        for event_type, subscriber in list(self._subscribers):
            if not isinstance(event, event_type):
                continue
            try:
                await subscriber(event)
            except Exception:  # a subscriber never breaks an execution
                logger.exception("Event subscriber %r failed on %s", subscriber, event.type)
