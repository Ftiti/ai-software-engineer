"""Expiration: lifetimes per type, never returned once expired, purged (SC-005)."""

from app.memory import MemoryKind, MemoryQuery, MemoryType, NewMemory
from app.memory.exceptions import MemoryNotFound
from tests.unit.memory.conftest import PROJECT, SESSION, FakeClock


async def test_default_lifetimes(engine, clock: FakeClock) -> None:  # type: ignore[no-untyped-def]
    working = await engine.remember(
        NewMemory(content="run tests", type=MemoryType.WORKING, kind=MemoryKind.TASK), task="t"
    )
    session = await engine.remember(
        NewMemory(content="tried pip", type=MemoryType.SESSION, kind=MemoryKind.NOTE), session=SESSION
    )
    project = await engine.remember(NewMemory(content="We use uv", kind=MemoryKind.DECISION), project=PROJECT)
    assert working.expires_at == clock.now() + __import__("datetime").timedelta(hours=1)
    assert session.expires_at is not None and project.expires_at is None

    clock.advance(hours=2)
    import pytest

    with pytest.raises(MemoryNotFound):
        await engine.get(working.id)
    assert (await engine.get(session.id)).id == session.id
    clock.advance(days=8)
    recalled = await engine.recall(MemoryQuery(text="tried pip uv", scopes=[SESSION, PROJECT]))
    assert [h.item.id for h in recalled.hits] == [project.id]  # expired memories are never returned


async def test_custom_lifetime_and_purge(engine, clock: FakeClock) -> None:  # type: ignore[no-untyped-def]
    short = await engine.remember(
        NewMemory(content="temporary fact", kind=MemoryKind.FACT, ttl_seconds=60), project=PROJECT
    )
    kept = await engine.remember(
        NewMemory(content="permanent fact", kind=MemoryKind.FACT, ttl_seconds=0), project=PROJECT
    )
    assert kept.expires_at is None
    clock.advance(minutes=2)
    assert await engine.purge_expired() == 1
    store = engine._manager.store_for(MemoryType.PROJECT)
    assert await store.repository.get(short.id) is None and await store.repository.get(kept.id) is not None


async def test_lazy_purge_runs_at_most_once_per_interval(engine, clock: FakeClock) -> None:  # type: ignore[no-untyped-def]
    note = await engine.remember(
        NewMemory(content="short", kind=MemoryKind.NOTE, ttl_seconds=1), project=PROJECT
    )
    store = engine._manager.store_for(MemoryType.PROJECT)
    clock.advance(seconds=5)
    await engine.recall(MemoryQuery(text="anything"))  # within the interval of the first purge
    assert await store.repository.get(note.id) is not None
    clock.advance(minutes=11)
    await engine.recall(MemoryQuery(text="anything"))
    assert await store.repository.get(note.id) is None
