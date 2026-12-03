"""One task under the Supervisor: select an agent, delegate, validate the result, retry when it is safe.

Retry policy (owner's decision): only a temporary failure (time, availability) of a task that does not
change the project is retried, once by default, by another capable agent first, within the task's single
time budget. A task that changes the project is never retried automatically: the report recommends.
"""

import asyncio
from dataclasses import dataclass

from app.agents.base.specialist import AgentResult, Assignment
from app.agents.supervisor.dispatcher import Dispatcher
from app.agents.supervisor.exceptions import AgentNotFound
from app.agents.supervisor.monitor import ExecutionMonitor
from app.agents.supervisor.registry import AgentRegistry
from app.agents.supervisor.scheduler import AgentSlots, Deadline
from app.agents.supervisor.schemas import Selection, Skip
from app.agents.supervisor.selector import SelectionStrategy
from app.runtime import ExecutionContext, TaskOutcome, ToolInvoker, WorkTask

MIN_ATTEMPT_SECONDS = 1.0


@dataclass(frozen=True)
class RetryPolicy:
    max_attempts: int = 2

    def should_retry(self, task: WorkTask, result: AgentResult, attempt: int, deadline: Deadline) -> bool:
        return (
            result.transient
            and not task.modifies
            and attempt < self.max_attempts
            and deadline.remaining() >= MIN_ATTEMPT_SECONDS
        )


class Coordinator:
    def __init__(
        self,
        registry: AgentRegistry,
        selector: SelectionStrategy,
        monitor: ExecutionMonitor,
        *,
        dispatcher: Dispatcher | None = None,
        slots: AgentSlots | None = None,
        retry: RetryPolicy | None = None,
        task_timeout: float = 300.0,
    ) -> None:
        self._registry = registry
        self._selector = selector
        self._monitor = monitor
        self._dispatcher = dispatcher or Dispatcher()
        self._slots = slots or AgentSlots()
        self._retry = retry or RetryPolicy()
        self._timeout = task_timeout

    async def run(self, task: WorkTask, context: ExecutionContext, tools: ToolInvoker) -> TaskOutcome:
        deadline = Deadline(self._timeout)
        tried: list[str] = []
        errors: list[str] = []
        previous: str | None = None
        retry_reason = ""
        attempt = 0
        while True:
            attempt += 1
            choice = await self._select(task, context, tried)
            if isinstance(choice, Skip):
                message = f"No agent can do this task: {choice.reason}"
                await self._monitor.finished(context, task, ok=False, notes=[message])
                return TaskOutcome(ok=False, error=message)
            try:
                agent = self._registry.get(choice.agent)
            except AgentNotFound as exc:  # unregistered meanwhile: choose again
                errors.append(str(exc))
                continue
            assignment = Assignment(
                task=task,
                agent=choice.agent,
                attempt=attempt,
                reason=choice.reason,
                selector=choice.selector,
                deadline=max(deadline.remaining(), 0.001),
                previous_errors=list(errors),
            )
            await self._monitor.assigned(context, assignment, previous, retry_reason)
            async with self._slots.slot(agent.profile):
                await self._monitor.started(context, assignment)
                try:
                    result = await self._dispatcher.dispatch(agent, assignment, context, tools, deadline)
                except asyncio.CancelledError:
                    await self._monitor.cancelled(context, assignment)
                    raise
            result = self._validated(task, result)
            await self._monitor.ended(context, assignment, result)
            if result.ok:
                unverified = task.modifies and not result.changes
                notes = ["no successful change was recorded: check the result"] if unverified else []
                await self._monitor.finished(
                    context,
                    task,
                    ok=True,
                    summary=result.summary,
                    changes=result.changes,
                    unverified=unverified,
                    notes=notes,
                )
                return TaskOutcome(ok=True, output=result.summary)
            tried.append(choice.agent)
            errors.append(f"{choice.agent}: {result.error}")
            if self._retry.should_retry(task, result, attempt, deadline):
                previous, retry_reason = choice.agent, f"temporary failure: {result.error}"
                continue
            recommendation = _recommendation(task, result)
            await self._monitor.finished(
                context, task, ok=False, notes=[result.error or "failed"], recommendation=recommendation
            )
            return TaskOutcome(ok=False, error=f"{result.error} ({recommendation})")

    async def _select(self, task: WorkTask, context: ExecutionContext, tried: list[str]) -> Selection | Skip:
        candidates = self._registry.discover(task.kind, task.capabilities, task.modifies)
        fresh = [c for c in candidates if c.agent not in tried]
        return await self._selector.select(task, fresh or candidates, context)

    @staticmethod
    def _validated(task: WorkTask, result: AgentResult) -> AgentResult:
        if result.ok and not result.summary.strip():
            return result.model_copy(
                update={"ok": False, "error": "The agent gave no result", "transient": False}
            )
        return result


def _recommendation(task: WorkTask, result: AgentResult) -> str:
    if task.modifies:
        return "it changes the project, so it was not retried automatically: check the project, then retry"
    if result.transient:
        return "a temporary problem persisted: try again later or raise the time limit"
    return "fix the cause above, then run the request again"
