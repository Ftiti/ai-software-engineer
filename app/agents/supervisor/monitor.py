"""Execution monitoring: what each task is doing, which agent is active, durations, attempts, failures.

Every change is published as a Supervisor event on the Runtime's bus (so it reaches the history, the CLI
and any subscriber) and kept in a per-execution snapshot used by the report.
"""

from collections import OrderedDict
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from app.agents.base.specialist import AgentResult, Assignment
from app.agents.supervisor.schemas import (
    AgentAssigned,
    AgentCompleted,
    AgentFailed,
    AgentStarted,
    AttemptRecord,
    AttemptState,
    CompletionValidated,
    MonitorSnapshot,
    PlanReviewed,
    ReportProduced,
    TaskRecord,
    TaskRetried,
)
from app.runtime import EventBus, ExecutionContext, RuntimeEvent, WorkTask

KEEP = 128  # executions kept in memory


@dataclass
class _Task:
    record: TaskRecord
    attempts: list[AttemptRecord] = field(default_factory=list)
    active: str | None = None


class ExecutionMonitor:
    def __init__(self, bus: EventBus | None = None) -> None:
        self._bus = bus
        self._executions: OrderedDict[str, dict[str, _Task]] = OrderedDict()

    # -- queries ---------------------------------------------------------------------------------

    def snapshot(self, execution_id: str) -> MonitorSnapshot:
        tasks = self._executions.get(execution_id, {})
        return MonitorSnapshot(
            execution_id=execution_id,
            tasks={task_id: self._record(t) for task_id, t in tasks.items()},
            active={task_id: t.active for task_id, t in tasks.items() if t.active},
        )

    def records(self, execution_id: str) -> dict[str, TaskRecord]:
        return self.snapshot(execution_id).tasks

    # -- updates (each publishes its event) ------------------------------------------------------

    async def plan_reviewed(
        self, context: ExecutionContext, assignments: dict[str, str], warnings: list[str]
    ) -> None:
        tasks = self._tasks(context.execution_id)
        for task in context.plan.tasks if context.plan else []:
            tasks.setdefault(task.id, _Task(_new(task)))
        await self._publish(context, PlanReviewed, assignments=assignments, warnings=warnings)

    async def assigned(
        self, context: ExecutionContext, assignment: Assignment, previous: str | None, retry_reason: str = ""
    ) -> None:
        state = self._task(context, assignment.task)
        state.attempts.append(
            AttemptRecord(
                attempt=assignment.attempt,
                agent=assignment.agent,
                selector=assignment.selector,
                reason=assignment.reason,
                state=AttemptState.ASSIGNED,
            )
        )
        state.record = state.record.model_copy(update={"agent": assignment.agent, "state": "running"})
        if previous is not None:
            await self._publish(
                context,
                TaskRetried,
                task_id=assignment.task.id,
                attempt=assignment.attempt,
                agent=assignment.agent,
                previous_agent=previous,
                reason=retry_reason,
            )
        await self._publish(
            context,
            AgentAssigned,
            task_id=assignment.task.id,
            agent=assignment.agent,
            attempt=assignment.attempt,
            selector=assignment.selector,
            reason=assignment.reason,
        )

    async def started(self, context: ExecutionContext, assignment: Assignment) -> None:
        state = self._task(context, assignment.task)
        state.active = assignment.agent
        self._update_attempt(state, state=AttemptState.RUNNING, started_at=_now())
        await self._publish(
            context,
            AgentStarted,
            task_id=assignment.task.id,
            agent=assignment.agent,
            attempt=assignment.attempt,
        )

    async def ended(self, context: ExecutionContext, assignment: Assignment, result: AgentResult) -> None:
        state = self._task(context, assignment.task)
        state.active = None
        started = state.attempts[-1].started_at or _now()
        finished = _now()
        duration = int((finished - started).total_seconds() * 1000)
        if result.ok:
            outcome = AttemptState.SUCCEEDED
        else:
            outcome = AttemptState.TIMED_OUT if result.timed_out else AttemptState.FAILED
        self._update_attempt(
            state,
            state=outcome,
            finished_at=finished,
            duration_ms=duration,
            error=result.error,
            transient=result.transient,
            tool_calls=result.tool_calls,
        )
        common = {"task_id": assignment.task.id, "agent": assignment.agent, "attempt": assignment.attempt}
        if result.ok:
            await self._publish(
                context, AgentCompleted, duration_ms=duration, tool_calls=result.tool_calls, **common
            )
        else:
            await self._publish(
                context, AgentFailed, error=result.error or "failed", transient=result.transient, **common
            )

    async def cancelled(self, context: ExecutionContext, assignment: Assignment) -> None:
        state = self._task(context, assignment.task)
        state.active = None
        self._update_attempt(state, state=AttemptState.CANCELLED, finished_at=_now())
        state.record = state.record.model_copy(update={"state": "cancelled"})

    async def finished(
        self,
        context: ExecutionContext,
        task: WorkTask,
        *,
        ok: bool,
        summary: str = "",
        changes: list[str] | None = None,
        unverified: bool = False,
        notes: list[str] | None = None,
        recommendation: str | None = None,
    ) -> None:
        state = self._task(context, task)
        state.record = state.record.model_copy(
            update={
                "state": "succeeded" if ok else "failed",
                "summary": summary,
                "changes": list(changes or []),
                "unverified": unverified,
                "recommendation": recommendation,
            }
        )
        await self._publish(
            context,
            CompletionValidated,
            task_id=task.id,
            ok=ok,
            unverified=unverified,
            notes=list(notes or []),
        )

    async def report_produced(
        self, context: ExecutionContext, outcome: str, tasks: int, failures: int, retries: int
    ) -> None:
        await self._publish(
            context, ReportProduced, outcome=outcome, tasks=tasks, failures=failures, retries=retries
        )

    # -- internals -------------------------------------------------------------------------------

    def _tasks(self, execution_id: str) -> dict[str, _Task]:
        tasks = self._executions.setdefault(execution_id, {})
        self._executions.move_to_end(execution_id)
        while len(self._executions) > KEEP:
            self._executions.popitem(last=False)
        return tasks

    def _task(self, context: ExecutionContext, task: WorkTask) -> _Task:
        return self._tasks(context.execution_id).setdefault(task.id, _Task(_new(task)))

    @staticmethod
    def _update_attempt(entry: _Task, **changes: Any) -> None:
        if entry.attempts:
            entry.attempts[-1] = entry.attempts[-1].model_copy(update=changes)

    @staticmethod
    def _record(state: _Task) -> TaskRecord:
        return state.record.model_copy(update={"attempts": list(state.attempts)})

    async def _publish(self, context: ExecutionContext, event: type[RuntimeEvent], **data: Any) -> None:
        if self._bus is None:
            return
        await self._bus.publish(
            event.model_validate(
                {
                    "execution_id": context.execution_id,
                    "session_id": context.session_id,
                    "trace_id": context.trace_id,
                    **data,
                }
            )
        )


def _new(task: WorkTask) -> TaskRecord:
    return TaskRecord(
        task_id=task.id,
        title=task.title,
        kind=task.kind,
        modifies=task.modifies,
        validation=list(task.validation),
    )


def _now() -> datetime:
    return datetime.now(UTC)
