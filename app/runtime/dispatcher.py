"""Routing: every operation goes to its handler through the middleware chain.

* plan operations go to the :class:`PlanSource` (the planner today);
* task operations go to the :class:`TaskHandler` named by the task (``tool_loop`` today; the Supervisor
  and specialist agents register their own names later);
* tool operations go to the :class:`ToolManager`, the only gateway to the project (constitution III).

:class:`TaskToolbox` is what a handler receives: the tools its task may use, and a ``call`` that records
every call and reports refusals as tool errors the model can read.
"""

import json
import time
from collections.abc import Awaitable, Callable, Iterable, Mapping, Sequence
from datetime import UTC, datetime
from typing import Any

from app.runtime.context import ExecutionContext
from app.runtime.exceptions import NoHandler, RateLimited, Unauthorized
from app.runtime.middleware import AuthorizationPolicy, MiddlewareChain, Operation
from app.runtime.ports import PlanSource, TaskHandler
from app.runtime.schemas import TaskOutcome, ToolCallRecord, WorkPlan, WorkTask
from app.runtime.state import OperationKind
from app.tools import ToolManager, ToolRequest, ToolResult, ToolSpec


class Dispatcher:
    def __init__(
        self,
        plan_source: PlanSource,
        tools: ToolManager,
        *,
        handlers: Iterable[TaskHandler] = (),
        middleware: MiddlewareChain | None = None,
        catalog: Mapping[str, Sequence[str]] | Callable[[], Mapping[str, Sequence[str]]] | None = None,
        policy: AuthorizationPolicy | None = None,
    ) -> None:
        self._plan_source = plan_source
        self._tools = tools
        self._handlers: dict[str, TaskHandler] = {}
        self.middleware = middleware or MiddlewareChain()
        self._catalog = catalog or {}
        self.policy = policy or AuthorizationPolicy()
        for handler in handlers:
            self.register(handler)

    # -- registration ----------------------------------------------------------------------------

    def register(self, handler: TaskHandler) -> None:
        self._handlers[handler.name] = handler

    @property
    def handlers(self) -> list[str]:
        return sorted(self._handlers)

    def specs_by_name(self) -> dict[str, ToolSpec]:
        return {spec.name: spec for spec in self._tools.list_tools()}

    def tool_specs(self, task: WorkTask) -> list[ToolSpec]:
        """The tools offered to ``task``: those of its capabilities that the policy allows."""
        specs = self.specs_by_name()
        catalog = self._catalog() if callable(self._catalog) else self._catalog  # tools may come and go
        names = dict.fromkeys(name for c in task.capabilities for name in catalog.get(c, ()))
        return [
            specs[name]
            for name in names
            if name in specs and self.policy.refuse_tool(task, name, specs[name]) is None
        ]

    # -- operations ------------------------------------------------------------------------------

    async def around(self, operation: Operation, endpoint: Callable[[Operation], Awaitable[Any]]) -> Any:
        return await self.middleware.run(operation, endpoint)

    async def plan(self, context: ExecutionContext) -> WorkPlan:
        async def endpoint(operation: Operation) -> WorkPlan:
            return await self._plan_source.plan(operation.context)

        operation = Operation(OperationKind.PLAN, self._plan_source.name, context)
        plan: WorkPlan = await self.middleware.run(operation, endpoint)
        return plan

    async def run_task(
        self, task: WorkTask, context: ExecutionContext, toolbox: "TaskToolbox"
    ) -> TaskOutcome:
        handler = self._handlers.get(task.handler)
        if handler is None:
            raise NoHandler(f"No task handler named {task.handler!r} (registered: {self.handlers})")

        async def endpoint(operation: Operation) -> TaskOutcome:
            return await handler.run(task, operation.context, toolbox)

        operation = Operation(OperationKind.TASK, task.id, context, task=task)
        outcome: TaskOutcome = await self.middleware.run(operation, endpoint)
        return outcome

    async def call_tool(self, task: WorkTask, request: ToolRequest, context: ExecutionContext) -> ToolResult:
        async def endpoint(operation: Operation) -> ToolResult:
            assert operation.tool is not None
            return await self._tools.execute(operation.tool)

        operation = Operation(OperationKind.TOOL, request.tool_name, context, task=task, tool=request)
        result: ToolResult = await self.middleware.run(operation, endpoint)
        return result

    def toolbox(
        self,
        task: WorkTask,
        context: Callable[[], ExecutionContext],
        on_call: Callable[[ToolCallRecord], Awaitable[None]],
        *,
        output_chars: int = 4000,
    ) -> "TaskToolbox":
        return TaskToolbox(self, task, context, on_call, self.tool_specs(task), output_chars)


class TaskToolbox:
    """The :class:`~app.runtime.ports.ToolInvoker` of one task."""

    def __init__(
        self,
        dispatcher: Dispatcher,
        task: WorkTask,
        context: Callable[[], ExecutionContext],
        on_call: Callable[[ToolCallRecord], Awaitable[None]],
        offered: list[ToolSpec],
        output_chars: int,
    ) -> None:
        self._dispatcher = dispatcher
        self._task = task
        self._context = context
        self._on_call = on_call
        self._offered = offered
        self._output_chars = output_chars

    def specs(self) -> list[ToolSpec]:
        return list(self._offered)

    async def call(self, request: ToolRequest) -> ToolResult:
        started_at, started = datetime.now(UTC), time.perf_counter()
        names = [spec.name for spec in self._offered]
        if request.tool_name not in names:
            result = ToolResult.failure(
                request, f"Tool {request.tool_name!r} is not available for this task. Available: {names}"
            )
        else:
            try:
                result = await self._dispatcher.call_tool(self._task, request, self._context())
            except (Unauthorized, RateLimited) as exc:
                result = ToolResult.failure(request, str(exc))
        await self._on_call(
            ToolCallRecord(
                task_id=self._task.id,
                call_id=request.call_id,
                tool=request.tool_name,
                arguments=_bounded(request.arguments),
                ok=result.ok,
                output=render(result.output, self._output_chars) if result.ok else "",
                error=result.error,
                started_at=started_at,
                duration_ms=int((time.perf_counter() - started) * 1000),
            )
        )
        return result


def render(output: Any, limit: int) -> str:
    """A tool output as text for a model or a record, cut at ``limit`` characters."""
    text = output if isinstance(output, str) else json.dumps(output, default=str, ensure_ascii=False)
    if len(text) > limit:
        return text[:limit] + f"\n… [truncated: {len(text) - limit} more characters]"
    return text


def _bounded(arguments: dict[str, Any], limit: int = 2000) -> dict[str, Any]:
    """Arguments kept in the history; large values (file contents) are summarized."""
    return {
        key: (f"<{len(value)} characters>" if isinstance(value, str) and len(value) > limit else value)
        for key, value in arguments.items()
    }
