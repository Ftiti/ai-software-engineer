"""The Supervisor inside the real Runtime: bug-fix scenario, approvals kept, report, events (US1-US3)."""

from pathlib import Path

from app.agents.supervisor import PlanReviewed
from app.config import Settings
from app.container import build_runtime
from app.runtime import (
    AgentRuntime,
    AuthorizationPolicy,
    Dispatcher,
    EventBus,
    HookPoint,
    MiddlewareChain,
    PlanStatus,
    RuntimeEvent,
    RuntimeState,
    WorkPlan,
)
from tests.conftest import FakeProvider, make_settings
from tests.unit.agents.conftest import supervisor, task, team
from tests.unit.runtime.conftest import CATALOG, FakePlanSource, ScriptedToolModel, tool_manager

BUG_FIX = WorkPlan(
    plan_id="p1",
    status=PlanStatus.READY,
    goal="fix the login bug",
    tasks=[
        task("T1", "analyze"),
        task("T2", "fix", "T1", modifies=True),
        task("T3", "verify", "T2"),
        task("T4", "review", "T3"),
    ],
    approvals={"T2": "edit app/login.py"},
)


def runtime_with(sup, plan: WorkPlan, bus: EventBus) -> AgentRuntime:  # type: ignore[no-untyped-def]
    dispatcher = Dispatcher(
        FakePlanSource(plan),
        tool_manager({}),
        handlers=[sup],
        middleware=MiddlewareChain(),
        catalog=CATALOG,
        policy=AuthorizationPolicy(),
    )
    runtime = AgentRuntime(dispatcher, response_writer=sup.reporter, bus=bus)
    runtime.hooks.register(HookPoint.AFTER_PLANNING, sup.review_plan)
    return runtime


async def test_bug_fix_through_the_runtime_with_approval() -> None:
    bus, seen = EventBus(), []

    async def keep(event: RuntimeEvent) -> None:
        seen.append(event)

    bus.subscribe(RuntimeEvent, keep)
    agents = team()
    sup = supervisor(agents, bus=bus)
    runtime = runtime_with(sup, BUG_FIX, bus)
    waiting = await runtime.submit("fix the login bug")
    assert waiting.state is RuntimeState.WAITING and [a.task_id for a in waiting.pending_approvals] == ["T2"]
    assert not agents["coder"].assignments  # the developer approves first (the Runtime keeps approvals)
    reviewed = next(e for e in seen if isinstance(e, PlanReviewed))
    assert reviewed.assignments == {"T1": "architect", "T2": "coder", "T3": "tester", "T4": "reviewer"}

    done = await runtime.resume(waiting.execution_id, approvals={"T2": True})
    assert done.state is RuntimeState.COMPLETED
    assert [(n, [a.task.id for a in agent.assignments]) for n, agent in sorted(agents.items())] == [
        ("architect", ["T1"]),
        ("coder", ["T2"]),
        ("reviewer", ["T4"]),
        ("tester", ["T3"]),
    ]
    assert "4/4 task(s) succeeded" in done.response and "Changed: app/login.py" in done.response
    assert "| T3 verify T3 | tester | succeeded | 1 |" in done.response
    types = [e.type for e in seen]
    assert types.index("AgentCompleted") < types.index("ExecutionFinished")
    assert types.count("AgentAssigned") == 4 and types[-2:] == ["StateChanged", "ExecutionFinished"]
    assert "ReportProduced" in types


async def test_refused_change_and_plan_warnings() -> None:
    bus = EventBus()
    agents = team()
    sup = supervisor(agents, bus=bus)
    plan = BUG_FIX.model_copy(update={"tasks": BUG_FIX.tasks[:2]})  # no verification task
    runtime = runtime_with(sup, plan, bus)
    waiting = await runtime.submit("fix the login bug")
    assert any("no test, verification or review" in w for w in waiting.warnings)
    done = await runtime.resume(waiting.execution_id, approvals={"T2": False})
    assert done.state is RuntimeState.COMPLETED and not agents["coder"].assignments
    assert "| T2 fix T2 | - | rejected |" in done.response


async def test_the_composition_root_wires_the_supervisor(tmp_path: Path) -> None:
    settings: Settings = make_settings(
        fs_workspace_root=tmp_path,
        planning_use_llm=False,
        memory_enabled=False,
        knowledge_enabled=False,
        runtime_store="memory",
        mcp_enabled=False,
    )
    runtime = await build_runtime(settings, llm=FakeProvider(ScriptedToolModel(script=None)))
    assert "supervisor" in runtime.dispatcher.handlers and "tool_loop" in runtime.dispatcher.handlers
    await runtime.close()
