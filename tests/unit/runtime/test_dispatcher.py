"""Routing: plan source, task handlers by name, tools through the middleware (FR-007)."""

from typing import Any

import pytest

from app.runtime import (
    AuthorizationPolicy,
    Dispatcher,
    ExecutionContext,
    Middleware,
    MiddlewareChain,
    NoHandler,
    Operation,
    TaskOutcome,
    ToolCallRecord,
)
from app.tools import ToolRequest
from tests.unit.runtime.conftest import CATALOG, FakeHandler, FakePlanSource, plan_of, task, tool_manager

CONTEXT = ExecutionContext(execution_id="e", request="r")


class Recorder(Middleware):
    def __init__(self, seen: list[str], label: str) -> None:
        self.seen, self.label = seen, label

    async def __call__(self, operation: Operation, call_next: Any) -> Any:
        self.seen.append(f"{self.label}>{operation.kind}:{operation.name}")
        result = await call_next(operation)
        self.seen.append(f"{self.label}<{operation.kind}")
        return result


def dispatcher(seen: list[str], notes: dict[str, str] | None = None, **options: Any) -> Dispatcher:
    return Dispatcher(
        FakePlanSource(plan_of(task("T1"))),
        tool_manager(notes if notes is not None else {"todo": "buy milk"}),
        handlers=[FakeHandler("fake"), FakeHandler("supervisor")],
        middleware=MiddlewareChain([Recorder(seen, "outer"), Recorder(seen, "inner")]),
        catalog=CATALOG,
        **options,
    )


async def test_operations_go_through_the_middleware_in_order() -> None:
    seen: list[str] = []
    d = dispatcher(seen)
    assert (await d.plan(CONTEXT)).plan_id == "p1"
    assert seen == ["outer>plan:fake_planner", "inner>plan:fake_planner", "inner<plan", "outer<plan"]
    seen.clear()
    result = await d.call_tool(task("T1"), ToolRequest(tool_name="read_note"), CONTEXT)
    assert result.output == "buy milk" and seen[0] == "outer>tool:read_note"


async def test_tasks_are_routed_by_handler_name() -> None:
    seen: list[str] = []
    d = dispatcher(seen)
    records: list[ToolCallRecord] = []

    async def record(call: ToolCallRecord) -> None:
        records.append(call)

    supervised = task("T9", handler="supervisor")
    outcome = await d.run_task(supervised, CONTEXT, d.toolbox(supervised, lambda: CONTEXT, record))
    assert outcome == TaskOutcome(ok=True, output="T9 done") and d.handlers == ["fake", "supervisor"]
    assert "outer>task:T9" in seen and "outer>tool:read_note" in seen  # the handler's tool call too
    assert [(r.task_id, r.tool, r.ok, r.output) for r in records] == [("T9", "read_note", True, "buy milk")]
    with pytest.raises(NoHandler, match="'architect'"):
        await d.run_task(
            task("T2", handler="architect"), CONTEXT, d.toolbox(task("T2"), lambda: CONTEXT, record)
        )


def test_tools_offered_follow_capabilities_and_policy() -> None:
    d = dispatcher([], policy=AuthorizationPolicy(denied_tools=frozenset({"broken"})))
    assert [s.name for s in d.tool_specs(task("T1"))] == ["read_note"]  # read-only task
    assert [s.name for s in d.tool_specs(task("T2", modifies=True))] == ["read_note", "write_note"]
    assert d.tool_specs(task("T3", capabilities=["git"])) == []  # unknown capability: nothing


async def test_toolbox_refuses_tools_it_did_not_offer() -> None:
    notes: dict[str, str] = {}
    d = dispatcher([], notes)
    records: list[ToolCallRecord] = []

    async def record(call: ToolCallRecord) -> None:
        records.append(call)

    box = d.toolbox(task("T1"), lambda: CONTEXT, record)
    refused = await box.call(ToolRequest(tool_name="write_note", arguments={"text": "x" * 3000}))
    assert not refused.ok and "not available for this task" in (refused.error or "") and notes == {}
    assert records[0].arguments == {"text": "<3000 characters>"} and not records[0].ok
