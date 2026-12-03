"""Monitoring: live snapshot, events, typed history (FR-006)."""

import asyncio

from app.agents.base.specialist import AgentResult, Assignment
from app.agents.supervisor import AgentAssigned, TaskRetried
from app.runtime.events import event_from
from tests.unit.agents.conftest import CONTEXT, NoTools, supervisor, task, team


async def test_snapshot_shows_the_active_agent() -> None:
    started, release = asyncio.Event(), asyncio.Event()

    async def wait(a: Assignment) -> AgentResult:
        started.set()
        await release.wait()
        return AgentResult(ok=True, summary="done")

    sup = supervisor(team(tester=wait))
    run = asyncio.create_task(sup.run(task("T3", "verify"), CONTEXT, NoTools()))
    await started.wait()
    live = sup.monitor.snapshot("e1")
    assert live.active == {"T3": "tester"} and live.tasks["T3"].state == "running"
    assert live.tasks["T3"].attempts[0].state == "running"
    release.set()
    await run
    done = sup.monitor.snapshot("e1")
    assert done.active == {} and done.tasks["T3"].attempts[0].duration_ms >= 0
    assert sup.monitor.snapshot("unknown").tasks == {}


def test_supervisor_events_come_back_typed_from_the_history() -> None:
    event = TaskRetried(
        execution_id="e",
        task_id="T1",
        attempt=2,
        agent="reviewer",
        previous_agent="architect",
        reason="temporary failure",
    )
    assert event_from("TaskRetried", event.model_dump(mode="json")) == event
    assigned = AgentAssigned(execution_id="e", task_id="T1", agent="coder", attempt=1, selector="rules")
    assert type(event_from("AgentAssigned", assigned.model_dump(mode="json"))) is AgentAssigned
