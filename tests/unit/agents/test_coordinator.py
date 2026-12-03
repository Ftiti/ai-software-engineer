"""One task under the Supervisor: validation, safe retries, budget, failures (FR-005, FR-007, SC-002)."""

import asyncio

from app.agents.base.specialist import AgentResult, Assignment
from app.runtime import EventBus, RuntimeEvent
from tests.unit.agents.conftest import CONTEXT, FakeAgent, NoTools, profile, supervisor, task, team


def events(bus: EventBus) -> list[str]:
    seen: list[str] = []

    async def keep(event: RuntimeEvent) -> None:
        seen.append(f"{event.type}:{getattr(event, 'agent', '')}")

    bus.subscribe(RuntimeEvent, keep)
    return seen


async def test_success_is_validated_and_announced() -> None:
    bus = EventBus()
    seen = events(bus)
    sup = supervisor(team(), bus=bus)
    outcome = await sup.run(task("T1", "analyze"), CONTEXT, NoTools())
    assert outcome.ok and outcome.output == "architect did T1"
    assert seen == [
        "AgentAssigned:architect",
        "AgentStarted:architect",
        "AgentCompleted:architect",
        "CompletionValidated:",
    ]
    record = sup.monitor.records("e1")["T1"]
    assert (record.state, record.agent, len(record.attempts)) == ("succeeded", "architect", 1)


async def test_empty_results_fail_and_modifying_tasks_without_changes_are_unverified() -> None:
    sup = supervisor(
        team(
            architect=lambda a: AgentResult(ok=True, summary="  "),
            coder=lambda a: AgentResult(ok=True, summary="done, I think"),
        )
    )
    empty = await sup.run(task("T1", "analyze"), CONTEXT, NoTools())
    assert not empty.ok and "gave no result" in (empty.error or "")
    claimed = await sup.run(task("T2", "fix", modifies=True), CONTEXT, NoTools())
    assert claimed.ok and sup.monitor.records("e1")["T2"].unverified


async def test_temporary_failure_of_a_read_only_task_is_retried_once_by_another_agent() -> None:
    bus = EventBus()
    seen = events(bus)
    agents = team(
        architect=lambda a: AgentResult(ok=False, error="The LLM failed: connection refused", transient=True)
    )
    sup = supervisor(agents, bus=bus)
    outcome = await sup.run(task("T1", "inspect"), CONTEXT, NoTools())
    assert outcome.ok and outcome.output.endswith("did T1")
    retried_by = agents["reviewer"].assignments or agents["tester"].assignments or agents["coder"].assignments
    assert retried_by[0].attempt == 2 and "connection refused" in retried_by[0].previous_errors[0]
    assert "TaskRetried:" + retried_by[0].agent in seen
    record = sup.monitor.records("e1")["T1"]
    assert [a.state for a in record.attempts] == ["failed", "succeeded"] and record.attempts[0].transient


async def test_never_more_than_the_allowed_attempts() -> None:
    always = lambda a: AgentResult(ok=False, error="request timed out", transient=True)  # noqa: E731
    agents = team(architect=always, reviewer=always, tester=always, coder=always)
    sup = supervisor(agents, max_attempts=2)
    outcome = await sup.run(task("T1", "inspect"), CONTEXT, NoTools())
    assert not outcome.ok and sum(len(a.assignments) for a in agents.values()) == 2
    assert "try again later" in (outcome.error or "")


async def test_modifying_tasks_and_permanent_failures_are_never_retried() -> None:
    agents = team(
        coder=lambda a: AgentResult(ok=False, error="request timed out", transient=True),
        architect=lambda a: AgentResult(ok=False, error="the file does not exist"),
    )
    sup = supervisor(agents)
    write = await sup.run(task("T1", "fix", modifies=True), CONTEXT, NoTools())
    assert not write.ok and len(agents["coder"].assignments) == 1 and not agents["tester"].assignments
    assert "not retried automatically" in (write.error or "")
    assert "not retried" in (sup.monitor.records("e1")["T1"].recommendation or "")
    permanent = await sup.run(task("T2", "analyze"), CONTEXT, NoTools())
    assert not permanent.ok and len(agents["architect"].assignments) == 1


async def test_retries_share_the_task_budget() -> None:
    async def slow(a: Assignment) -> AgentResult:
        await asyncio.sleep(5)
        return AgentResult(ok=True, summary="late")

    agents = team(architect=slow, reviewer=slow)
    sup = supervisor(agents, task_timeout=0.3, max_attempts=5)
    outcome = await sup.run(task("T1", "inspect"), CONTEXT, NoTools())
    assert not outcome.ok  # one timed-out attempt; less than a second left: no other attempt
    assert sum(len(a.assignments) for a in agents.values()) == 1


async def test_no_agent_and_unregistered_agents() -> None:
    sup = supervisor([FakeAgent(profile("reader", "analyze"))])
    outcome = await sup.run(task("T1", "fix", modifies=True), CONTEXT, NoTools())
    assert not outcome.ok and (outcome.error or "").startswith("No agent can do this task")

    agents = team()
    sup = supervisor(agents)
    await sup.registry.unregister("architect")
    assert (await sup.run(task("T2", "analyze"), CONTEXT, NoTools())).ok  # another agent takes it
