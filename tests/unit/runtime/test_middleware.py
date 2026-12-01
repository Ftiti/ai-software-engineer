"""Built-in middleware: logging, metrics, tracing, authorization, rate limiting (FR-010)."""

import logging

import pytest

from app.runtime import (
    AuthorizationPolicy,
    LoggingMiddleware,
    MetricsMiddleware,
    RateLimited,
    RateLimitMiddleware,
    RuntimeState,
    TaskOutcome,
    TracingMiddleware,
)
from app.tools import ToolRequest
from tests.unit.runtime.conftest import FakeHandler, make_runtime, plan_of, task


async def test_logging_metrics_and_tracing(caplog: pytest.LogCaptureFixture) -> None:
    metrics, tracing = MetricsMiddleware(), TracingMiddleware()
    runtime = make_runtime(
        plan_of(task("T1"), task("T2", "T1")),
        middleware=[tracing, LoggingMiddleware(), metrics],
        notes={"todo": "secret content"},
    )
    with caplog.at_level(logging.INFO, logger="app.runtime"):
        result = await runtime.submit("work")
    assert result.state is RuntimeState.COMPLETED
    assert "start tool read_note" in caplog.text and "args=['name']" in caplog.text
    assert "secret content" not in caplog.text  # tool arguments and outputs are never logged
    snapshot = metrics.snapshot()
    assert snapshot["request:submit"]["count"] == 1 and snapshot["task:T1"]["failures"] == 0
    assert snapshot["tool:read_note"]["count"] == 2 and snapshot["plan:fake_planner"]["count"] == 1
    spans = tracing.trace(result.trace_id)
    request = next(s for s in spans if s.kind == "request")
    task_span = next(s for s in spans if s.name == "T1")
    tool_span = next(s for s in spans if s.kind == "tool")
    assert task_span.parent_span_id == request.span_id and tool_span.parent_span_id == task_span.span_id
    assert request.parent_span_id == "" and all(s.trace_id == result.trace_id for s in spans)


async def test_metrics_count_failures() -> None:
    metrics = MetricsMiddleware()
    runtime = make_runtime(
        plan_of(task("T1")),
        handlers=[FakeHandler(behaviour=lambda *_: TaskOutcome(ok=False, error="nope"))],
        middleware=[metrics],
    )
    assert (await runtime.submit("work")).state is RuntimeState.FAILED
    assert metrics.snapshot()["task:T1"]["failures"] == 1


async def test_authorization_read_only_denied_tools_and_handlers() -> None:
    async def try_write(t, context, tools):  # type: ignore[no-untyped-def]
        result = await tools.call(ToolRequest(tool_name="write_note", arguments={"text": "x"}))
        return TaskOutcome(ok=result.ok, output="", error=result.error)

    notes: dict[str, str] = {}
    runtime = make_runtime(
        plan_of(task("T1"), task("T2", modifies=True, approval=False)),
        handlers=[FakeHandler(behaviour=try_write)],
        notes=notes,
        policy=AuthorizationPolicy(allowed_handlers=frozenset({"fake"})),
    )
    result = await runtime.submit("work")
    errors = {t.task_id: t.error for t in result.tasks}
    assert "not available for this task" in (errors["T1"] or "")  # never offered to a read-only task
    assert errors["T2"] is None and notes == {"todo": "x"}  # a modifying task may write

    denied = make_runtime(
        plan_of(task("T1", modifies=True, approval=False)),
        handlers=[FakeHandler(behaviour=try_write)],
        policy=AuthorizationPolicy(denied_tools=frozenset({"write_note"})),
    )
    assert "not available" in ((await denied.submit("work")).tasks[0].error or "")

    other = make_runtime(
        plan_of(task("T1", handler="rogue")),
        handlers=[FakeHandler("rogue")],
        policy=AuthorizationPolicy(allowed_handlers=frozenset({"fake"})),
    )
    assert "'rogue' is not allowed" in ((await other.submit("work")).tasks[0].error or "")


async def test_authorization_middleware_blocks_a_direct_call() -> None:
    from app.runtime import AuthorizationMiddleware, ExecutionContext, Operation, OperationKind, Unauthorized

    middleware = AuthorizationMiddleware(lambda: {}, AuthorizationPolicy())
    operation = Operation(
        OperationKind.TOOL,
        "mcp_tool",
        ExecutionContext(execution_id="e", request="r"),
        task=task("T1"),
        tool=ToolRequest(tool_name="mcp_tool"),
    )

    async def endpoint(op: Operation) -> str:
        return "ran"

    with pytest.raises(Unauthorized, match="may change the project"):  # unknown tools count as modifying
        await middleware(operation, endpoint)


async def test_rate_limits() -> None:
    now = [0.0]
    limits = RateLimitMiddleware(2, 1, clock=lambda: now[0])
    runtime = make_runtime(plan_of(task("T1")), middleware=[limits])
    await runtime.submit("one")
    await runtime.submit("two", session="other")  # per session
    second = await runtime.submit("two")
    assert second.state is RuntimeState.COMPLETED
    with pytest.raises(RateLimited, match=r"retry in 30\.0s") as raised:
        await runtime.submit("three")
    assert raised.value.retry_after == pytest.approx(30.0)
    now[0] = 30.0
    assert (await runtime.submit("again")).state is RuntimeState.COMPLETED

    calls = RateLimitMiddleware(0, 1, clock=lambda: now[0])
    runtime = make_runtime(plan_of(task("T1"), task("T2")), middleware=[calls])
    result = await runtime.submit("two tool calls")  # one tool call per minute and execution
    assert [t.state for t in result.tasks] == ["completed", "completed"]
    record = await runtime.get(result.execution_id)
    assert [r.ok for r in record.context.tool_results] == [True, False]
    assert "Too many tool" in (record.context.tool_results[1].error or "")
