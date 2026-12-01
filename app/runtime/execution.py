"""One execution: its live state, its stored record, and the history that keeps records and events.

The history goes through the ``ExecutionStore`` contract of ``app/providers/runtimestore`` (plain records
with JSON payloads): the runtime never knows the concrete database.
"""

import json
from collections import defaultdict
from collections.abc import Sequence
from datetime import UTC, datetime

from pydantic import BaseModel, ConfigDict, Field

from app.providers.runtimestore import ExecutionStore, StoredEvent, StoredExecution, StoreError
from app.runtime.context import ExecutionContext
from app.runtime.events import RuntimeEvent, event_from
from app.runtime.exceptions import HistoryUnavailable
from app.runtime.schemas import (
    ApprovalRequest,
    ExecutionResult,
    ExecutionSummary,
    PlanStatus,
    TaskRun,
    WorkTask,
)
from app.runtime.state import RuntimeState, TaskState


class ExecutionRecord(BaseModel):
    """What is persisted for one execution (its events are stored next to it)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    context: ExecutionContext
    tasks: dict[str, TaskRun] = Field(default_factory=dict)
    response: str = ""
    error: str | None = None
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class Execution:
    """The live, mutable holder of one run. Its context is replaced (never modified) at each step."""

    def __init__(
        self,
        context: ExecutionContext,
        tasks: dict[str, TaskRun] | None = None,
        *,
        response: str = "",
        error: str | None = None,
    ) -> None:
        self.context = context
        self.tasks: dict[str, TaskRun] = dict(tasks or {})
        self.response = response
        self.error = error

    @classmethod
    def from_record(cls, record: ExecutionRecord) -> "Execution":
        return cls(record.context, record.tasks, response=record.response, error=record.error)

    @property
    def id(self) -> str:
        return self.context.execution_id

    def update(self, **changes: object) -> ExecutionContext:
        self.context = self.context.evolve(**changes)
        return self.context

    def warn(self, *warnings: str) -> None:
        self.context = self.context.warn(*warnings)

    def set_run(self, task_id: str, **changes: object) -> TaskRun:
        run = self.tasks[task_id].model_copy(update=changes)
        self.tasks[task_id] = run
        return run

    def task(self, task_id: str) -> WorkTask:
        assert self.context.plan is not None
        task = self.context.plan.task(task_id)
        assert task is not None
        return task

    def record(self) -> ExecutionRecord:
        return ExecutionRecord(
            context=self.context, tasks=dict(self.tasks), response=self.response, error=self.error
        )

    def result(self) -> ExecutionResult:
        plan = self.context.plan
        waiting = self.context.state is RuntimeState.WAITING
        approvals = [
            ApprovalRequest(
                task_id=task.id,
                title=task.title,
                action=(plan.approvals.get(task.id) if plan else None) or task.description or task.title,
                capabilities=task.capabilities,
            )
            for task in (plan.tasks if plan else [])
            if self.tasks.get(task.id) and self.tasks[task.id].state is TaskState.WAITING_APPROVAL
        ]
        questions = (
            [q for q in plan.questions if q.id not in self.context.answers]
            if waiting and plan and plan.status is PlanStatus.NEEDS_CLARIFICATION
            else []
        )
        return ExecutionResult(
            execution_id=self.id,
            session_id=self.context.session_id,
            state=self.context.state,
            response=self.response,
            pending_approvals=approvals if waiting else [],
            questions=questions,
            tasks=[self.tasks[t.id] for t in (plan.tasks if plan else []) if t.id in self.tasks],
            error=self.error,
            warnings=list(self.context.warnings),
            trace_id=self.context.trace_id,
        )


class EventJournal:
    """Subscriber that keeps each execution's events until they are saved with its record."""

    def __init__(self) -> None:
        self._pending: dict[str, list[RuntimeEvent]] = defaultdict(list)

    async def __call__(self, event: RuntimeEvent) -> None:
        self._pending[event.execution_id].append(event)

    def drain(self, execution_id: str) -> list[RuntimeEvent]:
        return self._pending.pop(execution_id, [])


class ExecutionHistory:
    def __init__(self, store: ExecutionStore) -> None:
        self._store = store

    async def save(self, record: ExecutionRecord, events: Sequence[RuntimeEvent] = ()) -> None:
        context = record.context
        try:
            await self._store.save(
                StoredExecution(
                    id=context.execution_id,
                    session=context.session_id,
                    state=str(context.state),
                    request=context.request[:200],
                    created_at=context.created_at,
                    updated_at=record.updated_at,
                    payload=record.model_dump_json(),
                )
            )
            if events:
                await self._store.append_events(
                    context.execution_id,
                    [
                        StoredEvent(
                            execution_id=e.execution_id,
                            type=e.type,
                            at=e.at,
                            payload=e.model_dump_json(),
                        )
                        for e in events
                    ],
                )
        except StoreError as exc:
            raise HistoryUnavailable(f"The execution history could not be saved: {exc}") from exc

    async def load(self, execution_id: str) -> ExecutionRecord | None:
        try:
            stored = await self._store.load(execution_id)
        except StoreError as exc:
            raise HistoryUnavailable(f"The execution history could not be read: {exc}") from exc
        return None if stored is None else ExecutionRecord.model_validate_json(stored.payload)

    async def recent(self, session: str | None = None, limit: int = 20) -> list[ExecutionSummary]:
        try:
            stored = await self._store.recent(session, limit)
        except StoreError as exc:
            raise HistoryUnavailable(f"The execution history could not be read: {exc}") from exc
        return [
            ExecutionSummary(
                execution_id=s.id,
                session_id=s.session,
                request=s.request,
                state=RuntimeState(s.state),
                created_at=s.created_at,
                updated_at=s.updated_at,
            )
            for s in stored
        ]

    async def close(self) -> None:
        await self._store.close()

    async def events(self, execution_id: str) -> list[RuntimeEvent]:

        try:
            stored = await self._store.events(execution_id)
        except StoreError as exc:
            raise HistoryUnavailable(f"The execution history could not be read: {exc}") from exc
        return [event_from(e.type, json.loads(e.payload)) for e in stored]
