"""The agent runtime: runs every request through its whole lifecycle, and only orchestrates.

::

    submit ─► context (CREATED) ─► memory + knowledge sources (in parallel)
           ─► PLANNING: plan source ─► questions? WAITING ─► resume(answers) ─► PLANNING
           ─► EXECUTING: scheduler ─► ready tasks ─► approval needed? WAITING ─► resume(approvals)
                         dispatcher ─► task handler (LLM ⇄ ToolManager) ─► outputs
           ─► response writer ─► COMPLETED | FAILED      (CANCELLED at any safe point)

Every step publishes an event, goes through the middleware chain (via the dispatcher) and hooks, and the
record is saved when the execution waits or ends. The runtime holds no business logic: planning, memory,
knowledge and task execution are ports implemented elsewhere and injected by the composition root.
"""

import asyncio
import logging
import uuid
from collections import OrderedDict
from collections.abc import Awaitable, Callable, Mapping, Sequence
from datetime import UTC, datetime
from typing import TypeVar

from app.runtime.context import ContextPiece, ExecutionContext
from app.runtime.dispatcher import Dispatcher, render
from app.runtime.events import (
    ApprovalRequested,
    EventBus,
    ExecutionCancelled,
    ExecutionFailed,
    ExecutionFinished,
    ExecutionWaiting,
    KnowledgeRetrieved,
    MemoryLoaded,
    PlanCreated,
    RequestStarted,
    RuntimeEvent,
    TaskCompleted,
    TaskFailed,
    TaskSkipped,
    TaskStarted,
    ToolExecuted,
)
from app.runtime.exceptions import (
    ExecutionNotFound,
    HistoryUnavailable,
    InvalidRequest,
    NotWaiting,
    RuntimeEngineError,
    SourceUnavailable,
    Vetoed,
)
from app.runtime.execution import EventJournal, Execution, ExecutionHistory, ExecutionRecord
from app.runtime.handlers.response import TemplateResponseWriter
from app.runtime.hooks import HookPoint, Hooks
from app.runtime.lifecycle import Lifecycle
from app.runtime.middleware import Operation
from app.runtime.ports import ContextSource, ProjectIdentifier, ResponseWriter
from app.runtime.scheduler import Scheduler
from app.runtime.schemas import (
    ExecutionResult,
    ExecutionSummary,
    PlanStatus,
    TaskRun,
    ToolCallRecord,
    WorkTask,
)
from app.runtime.session import CancellationToken, Cancelled, SessionManager
from app.runtime.state import TERMINAL_STATES, OperationKind, RuntimeState, TaskState

logger = logging.getLogger(__name__)
T = TypeVar("T")
KEEP_EXECUTIONS = 256  # executions kept in memory (all of them are in the history when it is enabled)


class AgentRuntime:
    def __init__(
        self,
        dispatcher: Dispatcher,
        *,
        sources: Sequence[ContextSource] = (),
        response_writer: ResponseWriter | None = None,
        history: ExecutionHistory | None = None,
        bus: EventBus | None = None,
        hooks: Hooks | None = None,
        sessions: SessionManager | None = None,
        scheduler: Scheduler | None = None,
        project: ProjectIdentifier | None = None,
        max_request_chars: int = 4000,
        output_chars: int = 4000,
    ) -> None:
        self.dispatcher = dispatcher
        self.events = bus or EventBus()
        self.hooks = hooks or Hooks()
        self._sources = list(sources)
        self._writer = response_writer or TemplateResponseWriter()
        self._history = history
        self._sessions = sessions or SessionManager()
        self._scheduler = scheduler or Scheduler()
        self._project = project
        self._lifecycle = Lifecycle(self.events)
        self._max_request_chars = max_request_chars
        self._output_chars = output_chars
        self._executions: OrderedDict[str, Execution] = OrderedDict()
        self._journal = EventJournal()
        self.events.subscribe(RuntimeEvent, self._journal)
        self._closers: list[Callable[[], Awaitable[None]]] = []

    def register_source(self, source: ContextSource) -> None:
        self._sources.append(source)

    def on_close(self, closer: Callable[[], Awaitable[None]]) -> None:
        """Run ``closer`` when the runtime closes (flush background work, release resources)."""
        self._closers.append(closer)

    async def close(self) -> None:
        for closer in self._closers:
            await closer()
        if self._history is not None:
            await self._history.close()

    # -- public API ------------------------------------------------------------------------------

    async def submit(self, request: str, *, session: str = "default", path: str = ".") -> ExecutionResult:
        text = request.strip()
        if not text:
            raise InvalidRequest("The request is empty")
        warnings: tuple[str, ...] = ()
        if len(text) > self._max_request_chars:
            text = text[: self._max_request_chars]
            warnings = (f"The request was cut to {self._max_request_chars} characters",)
        execution_id = uuid.uuid4().hex
        context = ExecutionContext(
            execution_id=execution_id,
            session_id=session,
            project_path=path,
            request=text,
            metadata={"trace_id": uuid.uuid4().hex},
            warnings=warnings,
        )
        token = self._sessions.begin(session, execution_id)
        try:
            operation = Operation(OperationKind.REQUEST, "submit", context)
            result: ExecutionResult = await self.dispatcher.around(
                operation, lambda op: self._start(Execution(op.context), token)
            )
            return result
        finally:
            self._sessions.end(session, execution_id)

    async def resume(
        self,
        execution_id: str,
        *,
        approvals: Mapping[str, bool] | None = None,
        answers: Mapping[str, str] | None = None,
    ) -> ExecutionResult:
        """Continue a waiting execution: ``answers`` to the planner's questions re-plan it; ``approvals``
        (task id → approved) let it go on."""
        execution = await self._load(execution_id)
        context = execution.context
        if context.state is not RuntimeState.WAITING:
            raise NotWaiting(f"Execution {execution_id} is {context.state}, not waiting")
        if not approvals and not answers:
            raise InvalidRequest("Give approvals (task id → yes/no) or answers (question id → text)")
        token = self._sessions.begin(context.session_id, execution_id)
        try:
            operation = Operation(OperationKind.REQUEST, "resume", context)

            async def proceed(op: Operation) -> ExecutionResult:
                if answers:
                    execution.update(answers={**context.answers, **answers})
                    return await self._guarded_plan_and_run(execution, token)
                return await self._continue(execution, dict(approvals or {}), token)

            result: ExecutionResult = await self.dispatcher.around(operation, proceed)
            return result
        finally:
            self._sessions.end(context.session_id, execution_id)

    async def cancel(self, execution_id: str, reason: str = "cancelled by the developer") -> ExecutionResult:
        token = self._sessions.token(execution_id)
        if token is not None:  # running: interrupted at the next safe point
            token.cancel(reason)
            return self._executions[execution_id].result()
        execution = await self._load(execution_id)
        if execution.context.state in TERMINAL_STATES:
            raise NotWaiting(f"Execution {execution_id} is already {execution.context.state}")
        return await self._cancelled(execution, reason)

    async def get(self, execution_id: str) -> ExecutionRecord:
        return (await self._load(execution_id)).record()

    async def history(self, session: str | None = None, limit: int = 20) -> list[ExecutionSummary]:
        if self._history is not None:
            return await self._history.recent(session, limit)
        found = [e for e in self._executions.values() if session is None or e.context.session_id == session]
        found.sort(key=lambda e: e.context.created_at, reverse=True)
        return [
            ExecutionSummary(
                execution_id=e.id,
                session_id=e.context.session_id,
                request=e.context.request[:200],
                state=e.context.state,
                created_at=e.context.created_at,
                updated_at=e.context.created_at,
            )
            for e in found[:limit]
        ]

    async def events_of(self, execution_id: str) -> list[RuntimeEvent]:
        """The stored events of an execution (empty without a history)."""
        return await self._history.events(execution_id) if self._history is not None else []

    # -- pipeline --------------------------------------------------------------------------------

    async def _start(self, execution: Execution, token: CancellationToken) -> ExecutionResult:
        self._keep(execution)
        try:
            if self._project is not None:
                try:
                    project_id = await token.guard(self._project.identify(execution.context.project_path))
                except RuntimeEngineError:
                    raise
                except Exception as exc:  # an invalid path, outside the workspace
                    raise InvalidRequest(str(exc)) from exc
                execution.update(project_id=project_id)
            await self._publish(
                execution,
                RequestStarted,
                request=execution.context.request,
                project_path=execution.context.project_path,
                project_id=execution.context.project_id,
            )
            await self._gather(execution, token)
        except Cancelled as exc:
            return await self._cancelled(execution, str(exc))
        except RuntimeEngineError as exc:
            return await self._failed(execution, str(exc))
        return await self._guarded_plan_and_run(execution, token)

    async def _gather(self, execution: Execution, token: CancellationToken) -> None:
        """Every context source at once; an unavailable source is a warning, not a failure."""

        async def load(source: ContextSource) -> ContextPiece | str:
            try:
                return await source.load(execution.context)
            except SourceUnavailable as exc:
                return f"{source.name}: {exc}"
            except Exception as exc:
                logger.exception("Context source %s failed", source.name)
                return f"{source.name} failed: {exc}"

        results = await token.guard(_gather_all([load(s) for s in self._sources]))
        loaded = list(zip(self._sources, results, strict=True))
        for kind, event in (("memory", MemoryLoaded), ("knowledge", KnowledgeRetrieved)):
            if not any(source.kind == kind for source in self._sources):
                continue
            pieces = [r for s, r in loaded if s.kind == kind and isinstance(r, ContextPiece)]
            warnings = [r for s, r in loaded if s.kind == kind and isinstance(r, str)]
            execution.update(**{kind: tuple(pieces)})
            execution.warn(*warnings)
            characters = sum(p.characters for p in pieces)
            await self._publish(
                execution, event, pieces=len(pieces), characters=characters, warnings=warnings
            )
        others = [r for s, r in loaded if s.kind not in ("memory", "knowledge")]
        extra = [r for r in others if isinstance(r, ContextPiece)]
        if extra:  # any other kind of source is given to tasks with the knowledge
            execution.update(knowledge=(*execution.context.knowledge, *extra))
        execution.warn(*[r for r in others if isinstance(r, str)])

    async def _guarded_plan_and_run(self, execution: Execution, token: CancellationToken) -> ExecutionResult:
        try:
            return await self._plan_and_run(execution, token)
        except Cancelled as exc:
            return await self._cancelled(execution, str(exc))
        except (RuntimeEngineError, Vetoed) as exc:
            return await self._failed(execution, str(exc))
        except Exception as exc:  # a bug or an unexpected provider error: the execution ends readable
            logger.exception("Execution %s failed", execution.id)
            return await self._failed(execution, f"Unexpected error: {exc}")

    async def _plan_and_run(self, execution: Execution, token: CancellationToken) -> ExecutionResult:
        await self._transition(execution, RuntimeState.PLANNING)
        execution.context = await self.hooks.run(HookPoint.BEFORE_PLANNING, execution.context)
        plan = await token.guard(self.dispatcher.plan(execution.context))
        execution.update(plan=plan, warnings=(*execution.context.warnings, *plan.warnings))
        await self._publish(
            execution,
            PlanCreated,
            plan_id=plan.plan_id,
            status=str(plan.status),
            tasks=len(plan.tasks),
            source=plan.source,
        )
        execution.context = await self.hooks.run(HookPoint.AFTER_PLANNING, execution.context)
        if plan.status is PlanStatus.NEEDS_CLARIFICATION:
            await self._transition(execution, RuntimeState.WAITING)
            questions = [q for q in plan.questions if q.id not in execution.context.answers]
            message = "Questions before planning:\n" + "\n".join(f"- {q.id}: {q.text}" for q in questions)
            execution.response = message
            await self._publish(
                execution, ExecutionWaiting, questions=[q.id for q in questions], message=message
            )
            return await self._save_and_result(execution)
        if plan.status is not PlanStatus.READY:
            reason = "; ".join(plan.errors) or f"the plan is {plan.status}"
            return await self._failed(execution, f"The request cannot be executed: {reason}")
        execution.tasks = {task.id: TaskRun(task_id=task.id) for task in plan.tasks}
        await self._transition(execution, RuntimeState.EXECUTING)
        return await self._execute(execution, token)

    async def _continue(
        self, execution: Execution, approvals: dict[str, bool], token: CancellationToken
    ) -> ExecutionResult:
        try:
            waiting = {i for i, r in execution.tasks.items() if r.state is TaskState.WAITING_APPROVAL}
            unknown = sorted(set(approvals) - set(execution.tasks))
            if unknown:
                execution.warn(f"Approvals for unknown tasks were ignored: {unknown}")
            execution.update(
                approvals={
                    **execution.context.approvals,
                    **{k: v for k, v in approvals.items() if k not in unknown},
                }
            )
            for task_id in waiting:
                execution.set_run(task_id, state=TaskState.PENDING)
            await self._transition(execution, RuntimeState.EXECUTING)
            return await self._execute(execution, token)
        except Cancelled as exc:
            return await self._cancelled(execution, str(exc))
        except (RuntimeEngineError, Vetoed) as exc:
            return await self._failed(execution, str(exc))

    async def _execute(self, execution: Execution, token: CancellationToken) -> ExecutionResult:
        plan = execution.context.plan
        assert plan is not None
        while True:
            token.check()
            for task_id, reason in self._scheduler.blocked(plan, execution.tasks).items():
                execution.set_run(task_id, state=TaskState.SKIPPED, error=reason)
                await self._publish(execution, TaskSkipped, task_id=task_id, reason=reason)
            ready = self._scheduler.ready(plan, execution.tasks)
            approvals = execution.context.approvals
            refused = [t for t in ready if t.requires_approval and approvals.get(t.id) is False]
            for task in refused:
                execution.set_run(task.id, state=TaskState.REJECTED, error="refused by the developer")
                await self._publish(
                    execution, TaskSkipped, task_id=task.id, reason="refused by the developer"
                )
            if refused:
                continue  # their dependants become blocked
            runnable = [t for t in ready if not t.requires_approval or approvals.get(t.id) is True]
            if runnable:
                for wave in self._scheduler.waves(runnable):
                    await _gather_all([self._run_task(execution, task, token) for task in wave])
                continue
            if ready:  # only tasks waiting for the developer's approval are left
                return await self._wait_for_approvals(execution, ready)
            break
        return await self._finish(execution, token)

    async def _wait_for_approvals(self, execution: Execution, tasks: list[WorkTask]) -> ExecutionResult:
        plan = execution.context.plan
        assert plan is not None
        for task in tasks:
            execution.set_run(task.id, state=TaskState.WAITING_APPROVAL)
            action = plan.approvals.get(task.id) or task.description or task.title
            await self._publish(
                execution, ApprovalRequested, task_id=task.id, title=task.title, action=action
            )
        await self._transition(execution, RuntimeState.WAITING)
        message = "Approval needed:\n" + "\n".join(
            f"- {t.id} {t.title}: {plan.approvals.get(t.id) or t.description}" for t in tasks
        )
        execution.response = message
        await self._publish(execution, ExecutionWaiting, approvals=[t.id for t in tasks], message=message)
        return await self._save_and_result(execution)

    async def _run_task(self, execution: Execution, task: WorkTask, token: CancellationToken) -> None:
        execution.set_run(task.id, state=TaskState.RUNNING, started_at=_now())
        await self._publish(execution, TaskStarted, task_id=task.id, title=task.title, handler=task.handler)
        calls = 0

        async def record(call: ToolCallRecord) -> None:
            nonlocal calls
            calls += 1
            execution.update(tool_results=(*execution.context.tool_results, call))
            await self._publish(
                execution,
                ToolExecuted,
                task_id=task.id,
                tool=call.tool,
                ok=call.ok,
                duration_ms=call.duration_ms,
                error=call.error,
            )

        try:
            context = await self.hooks.run(HookPoint.BEFORE_TASK, execution.context)
            toolbox = self.dispatcher.toolbox(
                task, lambda: execution.context, record, output_chars=self._output_chars
            )
            outcome = await token.guard(self.dispatcher.run_task(task, context, toolbox))
            ok, output, error = outcome.ok, outcome.output, outcome.error
        except Cancelled:
            execution.set_run(
                task.id, state=TaskState.FAILED, error="cancelled", finished_at=_now(), tool_calls=calls
            )
            raise
        except (RuntimeEngineError, Vetoed) as exc:
            ok, output, error = False, "", str(exc)
        except Exception as exc:  # a handler bug must not take the runtime down
            logger.exception("Task %s failed", task.id)
            ok, output, error = False, "", f"Unexpected error: {exc}"
        execution.set_run(
            task.id,
            state=TaskState.COMPLETED if ok else TaskState.FAILED,
            output=render(output, self._output_chars) if output else "",
            error=None if ok else (error or "the task failed"),
            tool_calls=calls,
            finished_at=_now(),
        )
        if output:
            execution.update(outputs={**execution.context.outputs, task.id: execution.tasks[task.id].output})
        if ok:
            await self._publish(execution, TaskCompleted, task_id=task.id)
        else:
            await self._publish(execution, TaskFailed, task_id=task.id, reason=error or "the task failed")
        execution.context = await self.hooks.run(HookPoint.AFTER_TASK, execution.context)

    async def _finish(self, execution: Execution, token: CancellationToken) -> ExecutionResult:
        execution.context = await self.hooks.run(HookPoint.BEFORE_RESPONSE, execution.context)
        runs = [execution.tasks[t.id] for t in execution.context.plan.tasks] if execution.context.plan else []
        written = await token.guard(self._writer.write(execution.context, runs))
        execution.response = written.text
        if written.warnings:
            execution.warn(*written.warnings)
        failed = [r.task_id for r in runs if r.state is TaskState.FAILED]
        if failed:
            execution.error = f"Task(s) failed: {', '.join(failed)}"
            await self._transition(execution, RuntimeState.FAILED)
            await self._publish(
                execution, ExecutionFailed, error=execution.error, response=execution.response
            )
        else:
            await self._transition(execution, RuntimeState.COMPLETED)
            duration = int((_now() - execution.context.created_at).total_seconds() * 1000)
            await self._publish(
                execution, ExecutionFinished, duration_ms=duration, response=execution.response
            )
        return await self._save_and_result(execution)

    # -- endings and helpers ---------------------------------------------------------------------

    async def _failed(self, execution: Execution, error: str) -> ExecutionResult:
        if execution.context.state not in TERMINAL_STATES:
            execution.error = error
            execution.response = f"The request could not be completed: {error}"
            await self._transition(execution, RuntimeState.FAILED)
            await self._publish(execution, ExecutionFailed, error=error, response=execution.response)
        return await self._save_and_result(execution)

    async def _cancelled(self, execution: Execution, reason: str) -> ExecutionResult:
        if execution.context.state not in TERMINAL_STATES:
            for task_id, run in execution.tasks.items():
                if run.state in (TaskState.PENDING, TaskState.WAITING_APPROVAL):
                    execution.set_run(task_id, state=TaskState.SKIPPED, error="execution cancelled")
            execution.error = reason
            execution.response = f"Cancelled: {reason}"
            await self._transition(execution, RuntimeState.CANCELLED)
            await self._publish(execution, ExecutionCancelled, reason=reason)
        return await self._save_and_result(execution)

    async def _transition(self, execution: Execution, target: RuntimeState) -> None:
        execution.context = await self._lifecycle.transition(execution.context, target)

    async def _publish(self, execution: Execution, event_type: type[RuntimeEvent], **data: object) -> None:
        context = execution.context
        await self.events.publish(
            event_type.model_validate(
                {
                    "execution_id": context.execution_id,
                    "session_id": context.session_id,
                    "trace_id": context.trace_id,
                    **data,
                }
            )
        )

    async def _save_and_result(self, execution: Execution) -> ExecutionResult:
        self._keep(execution)
        events = self._journal.drain(execution.id)
        if self._history is not None:
            try:
                await self._history.save(execution.record(), events)
            except HistoryUnavailable as exc:
                logger.warning("%s", exc)
                execution.warn(f"{exc} (the execution is kept in memory only)")
        return execution.result()

    async def _load(self, execution_id: str) -> Execution:
        if execution_id in self._executions:
            return self._executions[execution_id]
        record = await self._history.load(execution_id) if self._history is not None else None
        if record is None:
            raise ExecutionNotFound(f"No execution {execution_id!r}")
        execution = Execution.from_record(record)
        self._keep(execution)
        return execution

    def _keep(self, execution: Execution) -> None:
        self._executions[execution.id] = execution
        self._executions.move_to_end(execution.id)
        while len(self._executions) > KEEP_EXECUTIONS:
            self._executions.popitem(last=False)


async def _gather_all(awaitables: Sequence[Awaitable[T]]) -> list[T]:
    return list(await asyncio.gather(*awaitables))


def _now() -> datetime:
    return datetime.now(UTC)


__all__ = ["AgentRuntime"]
