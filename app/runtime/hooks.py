"""Lifecycle hooks: extension points that may enrich the context or veto a step.

Unlike events (which only observe), a hook is awaited at its point and may return a new version of the
context, or raise :class:`~app.runtime.exceptions.Vetoed` to refuse the step.
"""

from collections import defaultdict
from collections.abc import Awaitable, Callable
from enum import StrEnum

from app.runtime.context import ExecutionContext
from app.runtime.exceptions import RuntimeEngineError


class HookPoint(StrEnum):
    BEFORE_PLANNING = "before_planning"
    AFTER_PLANNING = "after_planning"
    BEFORE_TASK = "before_task"
    AFTER_TASK = "after_task"
    BEFORE_RESPONSE = "before_response"


Hook = Callable[[HookPoint, ExecutionContext], Awaitable[ExecutionContext | None]]


class Hooks:
    def __init__(self) -> None:
        self._hooks: dict[HookPoint, list[Hook]] = defaultdict(list)

    def register(self, point: HookPoint, hook: Hook) -> None:
        self._hooks[point].append(hook)

    async def run(self, point: HookPoint, context: ExecutionContext) -> ExecutionContext:
        """Run the hooks of ``point`` in registration order; each sees the previous one's context."""
        for hook in self._hooks[point]:
            changed = await hook(point, context)
            if changed is None:
                continue
            if changed.execution_id != context.execution_id or changed.state != context.state:
                raise RuntimeEngineError(f"A {point} hook may not change the execution id or its state")
            context = changed
        return context
