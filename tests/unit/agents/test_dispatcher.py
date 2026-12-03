"""Delegation of one attempt: deadline, crash containment, cancellation, per-agent slots (FR-004)."""

import asyncio

import pytest

from app.agents.base.specialist import AgentResult, Assignment
from app.agents.supervisor import AgentSlots, Deadline, Dispatcher
from tests.unit.agents.conftest import CONTEXT, FakeAgent, NoTools, profile, task


def assignment(t=None) -> Assignment:  # type: ignore[no-untyped-def]
    return Assignment(task=t or task("T1", "analyze"), agent="a", deadline=5)


async def test_deadline_crash_and_no_time_left() -> None:
    async def slow(a: Assignment) -> AgentResult:
        await asyncio.sleep(5)
        return AgentResult(ok=True, summary="late")

    def crash(a: Assignment) -> AgentResult:
        raise ValueError("bug in agent")

    dispatcher = Dispatcher()
    late = await dispatcher.dispatch(
        FakeAgent(profile("a"), slow), assignment(), CONTEXT, NoTools(), Deadline(0.05)
    )
    assert not late.ok and late.timed_out and late.transient and "did not finish within" in (late.error or "")
    crashed = await dispatcher.dispatch(
        FakeAgent(profile("a"), crash), assignment(), CONTEXT, NoTools(), Deadline(5)
    )
    assert (
        not crashed.ok
        and not crashed.transient
        and "crashed: ValueError: bug in agent" in (crashed.error or "")
    )
    clock = [0.0]
    expired = Deadline(1, clock=lambda: clock[0])
    clock[0] = 2
    none_left = await dispatcher.dispatch(FakeAgent(profile("a")), assignment(), CONTEXT, NoTools(), expired)
    assert not none_left.ok and "No time left" in (none_left.error or "") and expired.remaining() == 0


async def test_cancellation_propagates() -> None:
    started = asyncio.Event()

    async def wait(a: Assignment) -> AgentResult:
        started.set()
        await asyncio.sleep(60)
        return AgentResult(ok=True, summary="never")

    run = asyncio.create_task(
        Dispatcher().dispatch(FakeAgent(profile("a"), wait), assignment(), CONTEXT, NoTools(), Deadline(60))
    )
    await started.wait()
    run.cancel()
    with pytest.raises(asyncio.CancelledError):
        await run


async def test_agent_slots_limit_concurrency() -> None:
    agent = FakeAgent(profile("a").model_copy(update={"max_concurrency": 2}))
    slots = AgentSlots()

    async def use() -> None:
        async with slots.slot(agent.profile):
            agent.running += 1
            agent.peak = max(agent.peak, agent.running)
            await asyncio.sleep(0.01)
            agent.running -= 1

    await asyncio.gather(*(use() for _ in range(5)))
    assert agent.peak == 2
