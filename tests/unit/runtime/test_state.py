"""The state machine and the lifecycle (FR-003, SC-001)."""

import pytest

from app.runtime import EventBus, ExecutionContext, InvalidTransition, Lifecycle, RuntimeEvent, StateChanged
from app.runtime.state import TERMINAL_STATES, TRANSITIONS, RuntimeState, can_transition

S = RuntimeState


def test_transition_table() -> None:
    assert can_transition(S.CREATED, S.PLANNING) and not can_transition(S.CREATED, S.EXECUTING)
    assert can_transition(S.PLANNING, S.WAITING) and can_transition(S.WAITING, S.PLANNING)
    assert can_transition(S.EXECUTING, S.WAITING) and can_transition(S.WAITING, S.EXECUTING)
    assert not can_transition(S.PLANNING, S.COMPLETED)  # a plan is executed before it completes
    for state in set(S) - TERMINAL_STATES:
        assert {S.FAILED, S.CANCELLED} <= TRANSITIONS[state]
    for state in TERMINAL_STATES:
        assert TRANSITIONS[state] == frozenset()


async def test_lifecycle_enforces_and_announces() -> None:
    bus, seen = EventBus(), []

    async def collect(event: RuntimeEvent) -> None:
        seen.append(event)

    bus.subscribe(StateChanged, collect)
    lifecycle = Lifecycle(bus)
    context = ExecutionContext(execution_id="e1", request="hello", metadata={"trace_id": "t1"})
    planning = await lifecycle.transition(context, S.PLANNING)
    assert planning.state is S.PLANNING and planning.version == 2 and context.state is S.CREATED
    assert seen == [
        StateChanged(execution_id="e1", trace_id="t1", previous=S.CREATED, current=S.PLANNING, at=seen[0].at)
    ]
    with pytest.raises(InvalidTransition, match="from planning to completed"):
        await lifecycle.transition(planning, S.COMPLETED)
    done = await lifecycle.transition(planning, S.CANCELLED)
    with pytest.raises(InvalidTransition):
        await lifecycle.transition(done, S.PLANNING)
