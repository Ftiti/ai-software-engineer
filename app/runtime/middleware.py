"""Middleware: code that wraps every operation the runtime dispatches (request, plan, task, tool call).

A middleware receives the :class:`Operation` and ``call_next``; it may observe (logging), measure
(metrics), annotate (tracing), refuse (authorization) or throttle (rate limiting). The chain is ordered by
the composition root; the first middleware is the outermost.
"""

import logging
import time
import uuid
from abc import ABC, abstractmethod
from collections import deque
from collections.abc import Awaitable, Callable, Iterable, Mapping
from contextvars import ContextVar
from dataclasses import dataclass, field, replace
from typing import Any

from app.runtime.context import ExecutionContext
from app.runtime.exceptions import RateLimited, Unauthorized
from app.runtime.schemas import TaskOutcome, WorkTask
from app.runtime.state import OperationKind
from app.tools import ToolRequest, ToolResult, ToolSpec

logger = logging.getLogger("app.runtime")


@dataclass(frozen=True)
class Operation:
    kind: OperationKind
    name: str
    context: ExecutionContext
    task: WorkTask | None = None
    tool: ToolRequest | None = None
    span_id: str = ""
    parent_span_id: str = ""


CallNext = Callable[[Operation], Awaitable[Any]]


class Middleware(ABC):
    @abstractmethod
    async def __call__(self, operation: Operation, call_next: CallNext) -> Any: ...


class MiddlewareChain:
    def __init__(self, middleware: Iterable[Middleware] = ()) -> None:
        self._middleware = list(middleware)

    def add(self, middleware: Middleware) -> None:
        self._middleware.append(middleware)

    @property
    def middleware(self) -> list[Middleware]:
        return list(self._middleware)

    async def run(self, operation: Operation, endpoint: CallNext) -> Any:
        async def step(index: int, current: Operation) -> Any:
            if index == len(self._middleware):
                return await endpoint(current)
            return await self._middleware[index](current, lambda nxt: step(index + 1, nxt))

        return await step(0, operation)


def failed(result: Any) -> bool:
    """Whether an operation's result is a failure (tools and tasks report failures as results)."""
    return (isinstance(result, ToolResult) and not result.ok) or (
        isinstance(result, TaskOutcome) and not result.ok
    )


class LoggingMiddleware(Middleware):
    """Start, end, duration and outcome. Tool arguments are not logged (names only): they may hold
    file content."""

    def __init__(self, log: logging.Logger | None = None) -> None:
        self._log = log or logger

    async def __call__(self, operation: Operation, call_next: CallNext) -> Any:
        started = time.perf_counter()
        where = f"{operation.kind} {operation.name} [{operation.context.execution_id[:8]}]"
        if operation.tool is not None:
            where += f" args={sorted(operation.tool.arguments)}"
        self._log.info("start %s", where)
        try:
            result = await call_next(operation)
        except Exception as exc:
            self._log.warning("error %s after %.0f ms: %s", where, _ms(started), exc)
            raise
        self._log.info("%s %s in %.0f ms", "failed" if failed(result) else "done", where, _ms(started))
        return result


@dataclass
class OperationStats:
    count: int = 0
    failures: int = 0
    total_ms: float = 0.0
    max_ms: float = 0.0


class MetricsMiddleware(Middleware):
    """Counts and times operations per kind and name; :meth:`snapshot` exports them."""

    def __init__(self) -> None:
        self._stats: dict[tuple[str, str], OperationStats] = {}

    async def __call__(self, operation: Operation, call_next: CallNext) -> Any:
        stats = self._stats.setdefault((str(operation.kind), operation.name), OperationStats())
        started = time.perf_counter()
        ok = False
        try:
            result = await call_next(operation)
            ok = not failed(result)
            return result
        finally:
            elapsed = _ms(started)
            stats.count += 1
            stats.failures += not ok
            stats.total_ms += elapsed
            stats.max_ms = max(stats.max_ms, elapsed)

    def snapshot(self) -> dict[str, dict[str, float]]:
        return {
            f"{kind}:{name}": {
                "count": s.count,
                "failures": s.failures,
                "avg_ms": round(s.total_ms / s.count, 2) if s.count else 0.0,
                "max_ms": round(s.max_ms, 2),
            }
            for (kind, name), s in sorted(self._stats.items())
        }


@dataclass(frozen=True)
class Span:
    trace_id: str
    span_id: str
    parent_span_id: str
    kind: str
    name: str
    duration_ms: float
    ok: bool


_CURRENT_SPAN: ContextVar[str] = ContextVar("runtime_span", default="")


class TracingMiddleware(Middleware):
    """Gives every operation a span id and its parent's, under the execution's trace id; keeps the last
    spans (bounded) for inspection or export."""

    def __init__(self, keep: int = 2000) -> None:
        self.spans: deque[Span] = deque(maxlen=keep)

    async def __call__(self, operation: Operation, call_next: CallNext) -> Any:
        span = uuid.uuid4().hex[:16]
        operation = replace(operation, span_id=span, parent_span_id=_CURRENT_SPAN.get())
        token = _CURRENT_SPAN.set(span)
        started = time.perf_counter()
        ok = False
        try:
            result = await call_next(operation)
            ok = not failed(result)
            return result
        finally:
            _CURRENT_SPAN.reset(token)
            self.spans.append(
                Span(
                    operation.context.trace_id,
                    span,
                    operation.parent_span_id,
                    str(operation.kind),
                    operation.name,
                    round(_ms(started), 2),
                    ok,
                )
            )

    def trace(self, trace_id: str) -> list[Span]:
        return [s for s in self.spans if s.trace_id == trace_id]


@dataclass(frozen=True)
class AuthorizationPolicy:
    denied_tools: frozenset[str] = frozenset()
    allowed_handlers: frozenset[str] | None = None  # None = every registered handler
    read_only_unless_modifying: bool = True  # a task that does not modify the project gets read-only tools

    def refuse_tool(self, task: WorkTask | None, tool: str, spec: ToolSpec | None) -> str | None:
        """Why ``task`` may not call ``tool``, or None when it may."""
        if tool in self.denied_tools:
            return f"Tool {tool!r} is denied by the runtime policy (RUNTIME_DENIED_TOOLS)"
        modifying_allowed = task is not None and task.modifies
        if self.read_only_unless_modifying and not modifying_allowed and not (spec and spec.read_only):
            return (
                f"Tool {tool!r} may change the project, and this task was not approved to change it: "
                "use a read-only tool"
            )
        return None


@dataclass
class AuthorizationMiddleware(Middleware):
    """Refuses tool calls the policy forbids, and tasks routed to a handler that is not allowed."""

    specs: Callable[[], Mapping[str, ToolSpec]]
    policy: AuthorizationPolicy = field(default_factory=AuthorizationPolicy)

    async def __call__(self, operation: Operation, call_next: CallNext) -> Any:
        if operation.kind is OperationKind.TOOL and operation.tool is not None:
            self.check_tool(operation.task, operation.tool.tool_name)
        if operation.kind is OperationKind.TASK and operation.task is not None:
            allowed = self.policy.allowed_handlers
            if allowed is not None and operation.task.handler not in allowed:
                raise Unauthorized(f"Task handler {operation.task.handler!r} is not allowed")
        return await call_next(operation)

    def check_tool(self, task: WorkTask | None, tool: str) -> None:
        reason = self.policy.refuse_tool(task, tool, self.specs().get(tool))
        if reason is not None:
            raise Unauthorized(reason)


class RateLimitMiddleware(Middleware):
    """Token buckets: requests per session and tool calls per execution, per minute (0 = unlimited)."""

    def __init__(
        self,
        requests_per_minute: int,
        tool_calls_per_minute: int,
        *,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._limits = {OperationKind.REQUEST: requests_per_minute, OperationKind.TOOL: tool_calls_per_minute}
        self._clock = clock
        self._buckets: dict[tuple[OperationKind, str], tuple[float, float]] = {}

    async def __call__(self, operation: Operation, call_next: CallNext) -> Any:
        limit = self._limits.get(operation.kind, 0)
        if limit:
            key = (
                operation.context.session_id
                if operation.kind is OperationKind.REQUEST
                else operation.context.execution_id
            )
            self._take(operation.kind, key, limit)
        return await call_next(operation)

    def _take(self, kind: OperationKind, key: str, per_minute: int) -> None:
        now = self._clock()
        rate = per_minute / 60.0
        tokens, last = self._buckets.get((kind, key), (float(per_minute), now))
        tokens = min(float(per_minute), tokens + (now - last) * rate)
        if tokens < 1.0:
            wait = (1.0 - tokens) / rate
            raise RateLimited(f"Too many {kind} operations: retry in {wait:.1f}s", retry_after=wait)
        self._buckets[(kind, key)] = (tokens - 1.0, now)


def _ms(started: float) -> float:
    return (time.perf_counter() - started) * 1000
