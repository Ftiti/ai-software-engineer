"""Scheduling: readiness, skip propagation, waves (FR-004)."""

import pytest

from app.runtime import Scheduler, TaskRun, TaskState
from tests.unit.runtime.conftest import plan_of, task

PLAN = plan_of(task("T1"), task("T2", "T1"), task("T3", "T1"), task("T4", "T2", "T3"), task("T5"))


def runs(**states: TaskState) -> dict[str, TaskRun]:
    return {t.id: TaskRun(task_id=t.id, state=states.get(t.id, TaskState.PENDING)) for t in PLAN.tasks}


def test_ready_tasks_wait_for_their_dependencies() -> None:
    assert [t.id for t in Scheduler.ready(PLAN, runs())] == ["T1", "T5"]
    done = runs(T1=TaskState.COMPLETED, T5=TaskState.RUNNING)
    assert [t.id for t in Scheduler.ready(PLAN, done)] == ["T2", "T3"]
    half = runs(T1=TaskState.COMPLETED, T2=TaskState.COMPLETED, T3=TaskState.WAITING_APPROVAL)
    assert [t.id for t in Scheduler.ready(PLAN, half)] == ["T5"]  # T4 still waits for T3


@pytest.mark.parametrize("cause", [TaskState.FAILED, TaskState.REJECTED, TaskState.SKIPPED])
def test_blocked_propagates_transitively(cause: TaskState) -> None:
    blocked = Scheduler.blocked(PLAN, runs(T1=cause))
    assert blocked == {
        "T2": f"depends on T1, which {cause}",
        "T3": f"depends on T1, which {cause}",
        "T4": "depends on T2, which skipped",
    }


def test_finished_and_waves() -> None:
    assert not Scheduler.finished(runs(T1=TaskState.COMPLETED))
    assert Scheduler.finished(runs(**dict.fromkeys(["T1", "T2", "T3", "T4", "T5"], TaskState.SKIPPED)))
    assert [[t.id for t in w] for w in Scheduler(2).waves(PLAN.tasks)] == [["T1", "T2"], ["T3", "T4"], ["T5"]]
    with pytest.raises(ValueError):
        Scheduler(0)
