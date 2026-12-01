"""Execution history: the store contract on SQLite and in-process; resume after a restart (US4, SC-003)."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from app.providers.runtimestore import (
    ExecutionStore,
    InProcessExecutionStore,
    StoredEvent,
    StoredExecution,
    StoreError,
)
from app.providers.runtimestore.sqlite import SqliteExecutionStore
from app.runtime import RuntimeState
from tests.unit.runtime.conftest import FakeHandler, make_runtime, plan_of, task

T0 = datetime(2026, 12, 1, 9, tzinfo=UTC)


def stored(execution_id: str, session: str = "s1", minutes: int = 0) -> StoredExecution:
    when = T0 + timedelta(minutes=minutes)
    return StoredExecution(execution_id, session, "completed", "req", T0, when, '{"x": 1}')


@pytest.fixture(params=["sqlite", "memory"])
def any_store(request: pytest.FixtureRequest, tmp_path: Path) -> ExecutionStore:
    return SqliteExecutionStore(tmp_path / "rt") if request.param == "sqlite" else InProcessExecutionStore()


async def test_store_contract(any_store: ExecutionStore) -> None:
    await any_store.save(stored("a", minutes=1))
    await any_store.save(stored("b", minutes=3))
    await any_store.save(stored("c", session="s2", minutes=2))
    await any_store.save(StoredExecution("a", "s1", "failed", "req", T0, T0 + timedelta(minutes=5), "{}"))
    assert (await any_store.load("a")) == StoredExecution(
        "a", "s1", "failed", "req", T0, T0 + timedelta(minutes=5), "{}"
    )
    assert await any_store.load("zzz") is None
    assert [e.id for e in await any_store.recent("s1")] == ["a", "b"]
    assert [e.id for e in await any_store.recent(None, limit=2)] == ["a", "b"]
    events = [
        StoredEvent("b", "TaskCompleted", T0, '{"n": 1}'),
        StoredEvent("b", "TaskFailed", T0, '{"n": 2}'),
    ]
    await any_store.append_events("b", events[:1])
    await any_store.append_events("b", events[1:])
    assert await any_store.events("b") == events
    assert await any_store.delete_older_than(T0 + timedelta(minutes=2, seconds=30)) == 1  # "c"
    assert await any_store.load("c") is None and await any_store.events("c") == []
    await any_store.close()


def test_sqlite_is_owner_only(tmp_path: Path) -> None:
    store = SqliteExecutionStore(tmp_path / "rt")
    assert (tmp_path / "rt").stat().st_mode & 0o777 == 0o700
    assert store.path.stat().st_mode & 0o777 == 0o600


async def test_a_waiting_execution_resumes_after_a_restart(tmp_path: Path) -> None:
    plan = plan_of(task("T1"), task("T2", "T1", modifies=True))
    first = make_runtime(plan, store=SqliteExecutionStore(tmp_path / "rt"))
    waiting = await first.submit("change things", session="s1")
    assert waiting.state is RuntimeState.WAITING

    handler = FakeHandler()
    restarted = make_runtime(plan, store=SqliteExecutionStore(tmp_path / "rt"), handlers=[handler])
    done = await restarted.resume(waiting.execution_id, approvals={"T2": True})
    assert done.state is RuntimeState.COMPLETED and handler.ran == ["T2"]  # T1 is not run again
    assert done.tasks[0].output == "T1 done"
    history = await restarted.history("s1")
    assert [(h.execution_id, h.state) for h in history] == [(waiting.execution_id, RuntimeState.COMPLETED)]
    types = [e.type for e in await restarted.events_of(waiting.execution_id)]
    assert types[0] == "RequestStarted" and "ExecutionWaiting" in types and types[-1] == "ExecutionFinished"
    record = await restarted.get(waiting.execution_id)
    assert record.context.approvals == {"T2": True} and len(record.context.tool_results) == 2


async def test_storage_failure_is_a_warning() -> None:
    class Broken(InProcessExecutionStore):
        async def save(self, execution: StoredExecution) -> None:
            raise StoreError("disk full")

    result = await make_runtime(plan_of(task("T1")), store=Broken()).submit("work")
    assert result.state is RuntimeState.COMPLETED
    assert result.warnings == [
        "The execution history could not be saved: disk full (the execution is kept in memory only)"
    ]
