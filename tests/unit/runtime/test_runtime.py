"""The runtime end to end with fake ports: lifecycle, events, approvals, questions, failures, sessions,
cancellation and overhead (US1, US2, US5, US6; SC-001, SC-004, SC-005)."""

import asyncio
import time

import pytest

from app.runtime import (
    ExecutionNotFound,
    InvalidRequest,
    NotWaiting,
    PlanStatus,
    RuntimeEvent,
    RuntimeState,
    SessionBusy,
    StateChanged,
    TaskOutcome,
)
from tests.unit.runtime.conftest import (
    QUESTION,
    FakeHandler,
    FakePlanSource,
    FakeSource,
    make_runtime,
    plan_of,
    task,
)


def collect(runtime) -> list[RuntimeEvent]:  # type: ignore[no-untyped-def]
    seen: list[RuntimeEvent] = []

    async def keep(event: RuntimeEvent) -> None:
        seen.append(event)

    runtime.events.subscribe(RuntimeEvent, keep)
    return seen


async def test_a_request_runs_end_to_end() -> None:
    handler = FakeHandler()
    runtime = make_runtime(
        plan_of(task("T2", "T1"), task("T1")),  # declared out of order: dependencies decide
        handlers=[handler],
        sources=[
            FakeSource("memory", "memory", "We use JWT"),
            FakeSource("knowledge", "knowledge", "[1] a.py"),
        ],
        notes={"todo": "milk"},
    )
    events = collect(runtime)
    result = await runtime.submit("do the work", session="s1")
    assert result.state is RuntimeState.COMPLETED and handler.ran == ["T1", "T2"]
    assert [t.state for t in result.tasks] == ["completed", "completed"]
    assert "2/2 task(s) done" in result.response and "T1 done" in result.response
    assert [e.type for e in events if not isinstance(e, StateChanged)] == [
        "RequestStarted",
        "MemoryLoaded",
        "KnowledgeRetrieved",
        "PlanCreated",
        "TaskStarted",
        "ToolExecuted",
        "TaskCompleted",
        "TaskStarted",
        "ToolExecuted",
        "TaskCompleted",
        "ExecutionFinished",
    ]
    assert [(e.previous, e.current) for e in events if isinstance(e, StateChanged)] == [
        ("created", "planning"),
        ("planning", "executing"),
        ("executing", "completed"),
    ]
    assert {e.trace_id for e in events} == {result.trace_id} and {e.session_id for e in events} == {"s1"}
    context = handler.contexts[1]
    assert context.memory[0].text == "We use JWT" and context.knowledge[0].text == "[1] a.py"
    assert context.outputs == {"T1": "T1 done"} and len(context.tool_results) == 1


async def test_unavailable_sources_are_warnings() -> None:
    runtime = make_runtime(plan_of(task("T1")), sources=[FakeSource("knowledge", "knowledge", fail=True)])
    result = await runtime.submit("work")
    assert result.state is RuntimeState.COMPLETED and result.warnings == ["knowledge: not indexed"]


async def test_approval_then_continue() -> None:
    handler, notes = FakeHandler(), {}
    runtime = make_runtime(
        plan_of(
            task("T1"),
            task("T2", "T1", modifies=True),
            task("T3", "T2"),
            task("T4"),
            approvals={"T2": "write the note"},
        ),
        handlers=[handler],
        notes=notes,
    )
    events = collect(runtime)
    waiting = await runtime.submit("change things")
    assert waiting.state is RuntimeState.WAITING and handler.ran == ["T1", "T4"]  # independent work first
    assert [(a.task_id, a.action) for a in waiting.pending_approvals] == [("T2", "write the note")]
    assert "Approval needed" in waiting.response
    assert [e.type for e in events][-3:] == ["ApprovalRequested", "StateChanged", "ExecutionWaiting"]
    done = await runtime.resume(waiting.execution_id, approvals={"T2": True})
    assert done.state is RuntimeState.COMPLETED and handler.ran == ["T1", "T4", "T2", "T3"]
    with pytest.raises(NotWaiting):
        await runtime.resume(done.execution_id, approvals={"T2": True})


async def test_refusal_skips_the_task_and_its_dependants() -> None:
    handler = FakeHandler()
    runtime = make_runtime(
        plan_of(task("T1", modifies=True), task("T2", "T1"), task("T3")), handlers=[handler]
    )
    waiting = await runtime.submit("change things")
    result = await runtime.resume(waiting.execution_id, approvals={"T1": False, "T9": True})
    assert result.state is RuntimeState.COMPLETED and handler.ran == ["T3"]
    assert {t.task_id: (t.state, t.error) for t in result.tasks} == {
        "T1": ("rejected", "refused by the developer"),
        "T2": ("skipped", "depends on T1, which rejected"),
        "T3": ("completed", None),
    }
    assert "refused by the developer" in result.response
    assert "Approvals for unknown tasks were ignored: ['T9']" in result.warnings


async def test_questions_then_answers_re_plan() -> None:
    source = FakePlanSource(
        plan_of(status=PlanStatus.NEEDS_CLARIFICATION, questions=[QUESTION]),
        lambda context: plan_of(task("T1")) if context.answers == {"Q1": "SQLite"} else plan_of(),
    )
    runtime = make_runtime(plan_source=source)
    waiting = await runtime.submit("store users")
    assert waiting.state is RuntimeState.WAITING and [q.id for q in waiting.questions] == ["Q1"]
    assert "Which database?" in waiting.response
    with pytest.raises(InvalidRequest, match="Give approvals"):
        await runtime.resume(waiting.execution_id)
    done = await runtime.resume(waiting.execution_id, answers={"Q1": "SQLite"})
    assert done.state is RuntimeState.COMPLETED and source.contexts[-1].answers == {"Q1": "SQLite"}


@pytest.mark.parametrize("status", [PlanStatus.REJECTED, PlanStatus.INVALID])
async def test_unplannable_requests_fail_readably(status: PlanStatus) -> None:
    runtime = make_runtime(plan_of(status=status, errors=["it is not software engineering"]))
    result = await runtime.submit("bake a cake")
    assert result.state is RuntimeState.FAILED and "not software engineering" in (result.error or "")
    assert result.response.startswith("The request could not be completed")


async def test_a_failed_task_skips_dependants_but_not_independent_work() -> None:
    def behaviour(t, context, tools):  # type: ignore[no-untyped-def]
        if t.id == "T1":
            raise RuntimeError("handler bug")
        return TaskOutcome(ok=True, output="ok")

    runtime = make_runtime(
        plan_of(task("T1"), task("T2", "T1"), task("T3")), handlers=[FakeHandler(behaviour=behaviour)]
    )
    result = await runtime.submit("work")
    assert result.state is RuntimeState.FAILED and result.error == "Task(s) failed: T1"
    assert [(t.task_id, t.state) for t in result.tasks] == [
        ("T1", "failed"),
        ("T2", "skipped"),
        ("T3", "completed"),
    ]
    assert "Unexpected error: handler bug" in (result.tasks[0].error or "")


async def test_unknown_handler_fails_the_task() -> None:
    runtime = make_runtime(plan_of(task("T1", handler="architect")))
    result = await runtime.submit("work")
    assert "No task handler named 'architect'" in (result.tasks[0].error or "")


async def test_new_handlers_plug_in_by_registration() -> None:
    supervisor = FakeHandler("supervisor")
    runtime = make_runtime(plan_of(task("T1", handler="supervisor"), task("T2")))
    runtime.dispatcher.register(supervisor)
    assert (await runtime.submit("work")).state is RuntimeState.COMPLETED and supervisor.ran == ["T1"]


async def test_one_running_execution_per_session_and_empty_requests() -> None:
    started, release = asyncio.Event(), asyncio.Event()

    async def slow(t, context, tools):  # type: ignore[no-untyped-def]
        started.set()
        await release.wait()
        return TaskOutcome(ok=True, output="ok")

    runtime = make_runtime(plan_of(task("T1")), handlers=[FakeHandler(behaviour=slow)])
    first = asyncio.create_task(runtime.submit("long work", session="s"))
    await started.wait()
    with pytest.raises(SessionBusy, match="already runs"):
        await runtime.submit("more", session="s")
    other = asyncio.create_task(runtime.submit("elsewhere", session="t"))
    release.set()
    assert (await first).state is (await other).state is RuntimeState.COMPLETED
    assert (await runtime.submit("now free", session="s")).state is RuntimeState.COMPLETED
    with pytest.raises(InvalidRequest, match="empty"):
        await runtime.submit("   ")


async def test_cancel_a_running_execution() -> None:
    started = asyncio.Event()

    async def forever(t, context, tools):  # type: ignore[no-untyped-def]
        started.set()
        await asyncio.sleep(60)

    runtime = make_runtime(plan_of(task("T1"), task("T2", "T1")), handlers=[FakeHandler(behaviour=forever)])
    events = collect(runtime)
    running = asyncio.create_task(runtime.submit("work"))
    await started.wait()
    execution_id = events[0].execution_id
    await runtime.cancel(execution_id)
    result = await running
    assert (
        result.state is RuntimeState.CANCELLED and result.response == "Cancelled: cancelled by the developer"
    )
    assert [(t.task_id, t.state) for t in result.tasks] == [("T1", "failed"), ("T2", "skipped")]
    assert events[-1].type == "ExecutionCancelled"


async def test_cancel_a_waiting_execution() -> None:
    runtime = make_runtime(plan_of(task("T1", modifies=True)))
    waiting = await runtime.submit("change")
    cancelled = await runtime.cancel(waiting.execution_id, "changed my mind")
    assert cancelled.state is RuntimeState.CANCELLED and cancelled.tasks[0].state == "skipped"
    with pytest.raises(NotWaiting, match="already cancelled"):
        await runtime.cancel(waiting.execution_id)
    with pytest.raises(ExecutionNotFound):
        await runtime.cancel("nope")


async def test_parallel_waves() -> None:
    running, peak = 0, 0

    async def measure(t, context, tools):  # type: ignore[no-untyped-def]
        nonlocal running, peak
        running += 1
        peak = max(peak, running)
        await asyncio.sleep(0.01)
        running -= 1
        return TaskOutcome(ok=True, output="ok")

    runtime = make_runtime(
        plan_of(task("T1"), task("T2"), task("T3")), handlers=[FakeHandler(behaviour=measure)], max_parallel=2
    )
    assert (await runtime.submit("work")).state is RuntimeState.COMPLETED and peak == 2


async def test_runtime_overhead_is_small() -> None:
    """SC-005: a 10-task plan with instant handlers (no LLM, no tool) runs in well under 50 ms."""

    async def instant(t, context, tools):  # type: ignore[no-untyped-def]
        return TaskOutcome(ok=True, output="ok")

    tasks = [task(f"T{i}", *([f"T{i - 1}"] if i else [])) for i in range(10)]
    runtime = make_runtime(plan_of(*tasks), handlers=[FakeHandler(behaviour=instant)])
    await runtime.submit("warm up")
    started = time.perf_counter()
    result = await runtime.submit("work")
    assert result.state is RuntimeState.COMPLETED and time.perf_counter() - started < 0.05


async def test_history_without_a_store() -> None:
    runtime = make_runtime(plan_of(task("T1")))
    result = await runtime.submit("work", session="s1")
    assert [h.execution_id for h in await runtime.history("s1")] == [result.execution_id]
    assert (await runtime.get(result.execution_id)).context.state is RuntimeState.COMPLETED
    assert await runtime.events_of(result.execution_id) == []
