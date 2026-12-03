"""The event bus: typed events, matching by type, order, isolation, history round trip (FR-009)."""

import logging

import pytest

from app.runtime import EventBus, RequestStarted, RuntimeEvent, TaskCompleted, TaskFailed
from app.runtime.events import EVENT_TYPES, event_from


async def test_subscribers_receive_their_types_in_order(caplog: pytest.LogCaptureFixture) -> None:
    bus, seen = EventBus(), []

    async def every(event: RuntimeEvent) -> None:
        seen.append(("every", event.type))

    async def done(event: RuntimeEvent) -> None:
        seen.append(("done", event.type))

    async def broken(event: RuntimeEvent) -> None:
        raise RuntimeError("subscriber bug")

    bus.subscribe(RuntimeEvent, every)
    bus.subscribe(TaskCompleted, broken)
    bus.subscribe(TaskCompleted, done)
    with caplog.at_level(logging.ERROR):
        await bus.publish(RequestStarted(execution_id="e", request="r"))
        await bus.publish(TaskCompleted(execution_id="e", task_id="T1"))
    assert seen == [("every", "RequestStarted"), ("every", "TaskCompleted"), ("done", "TaskCompleted")]
    assert "subscriber bug" in caplog.text  # logged, not raised


async def test_unsubscribe() -> None:
    bus, seen = EventBus(), []

    async def collect(event: RuntimeEvent) -> None:
        seen.append(event)

    stop = bus.subscribe(RuntimeEvent, collect)
    stop()
    stop()  # twice is harmless
    await bus.publish(TaskFailed(execution_id="e", task_id="T1", reason="x"))
    assert seen == []


def test_events_round_trip_through_storage() -> None:
    event = TaskFailed(execution_id="e", session_id="s", trace_id="t", task_id="T1", reason="boom")
    assert event_from("TaskFailed", event.model_dump(mode="json")) == event
    assert type(event_from("FutureEvent", {"execution_id": "e"})) is RuntimeEvent
    assert len(EVENT_TYPES) >= 15  # the runtime's 15, plus those other layers register
