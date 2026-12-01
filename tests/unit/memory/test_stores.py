"""The common interface on every memory type: store, retrieve, update, delete, list, search, summarize."""

import pytest

from app.memory import MemoryKind, MemoryPatch, MemoryQuery, MemoryType, NewMemory
from app.memory.exceptions import InvalidMemory, MemoryNotFound
from tests.unit.memory.conftest import PROJECT, SESSION

CASES = [
    (MemoryType.WORKING, MemoryKind.TASK, "task-7"),
    (MemoryType.CONVERSATION, MemoryKind.MESSAGE, SESSION),
    (MemoryType.SESSION, MemoryKind.NOTE, SESSION),
    (MemoryType.PROJECT, MemoryKind.DECISION, PROJECT),
    (MemoryType.LONG_TERM, MemoryKind.PREFERENCE, "global"),
]


@pytest.mark.parametrize(("memory_type", "kind", "scope"), CASES, ids=[c[0] for c in CASES])
async def test_every_type_implements_the_interface(engine, memory_type, kind, scope) -> None:  # type: ignore[no-untyped-def]
    item = await engine.remember(
        NewMemory(content="Prefer small pull requests", type=memory_type, kind=kind, tags=["x"]),
        session=SESSION,
        project=PROJECT,
        task="task-7",
    )
    assert (item.type, item.kind, item.scope) == (memory_type, kind, scope) and item.embedded
    assert (await engine.get(item.id)).content == "Prefer small pull requests"
    updated = await engine.update(
        item.id, MemoryPatch(content="Prefer very small pull requests", importance=1.0)
    )
    assert updated.content.startswith("Prefer very") and updated.importance == 1.0
    store = engine._manager.store_for(memory_type)
    assert [i.id for i in await store.list(scope)] == [item.id]
    found = await store.search(MemoryQuery(text="pull requests"))
    assert [h.item.id for h in found.hits] == [item.id]
    assert (await store.summarize(scope)).covered == 1
    await engine.forget(item.id)
    with pytest.raises(MemoryNotFound):
        await engine.get(item.id)


async def test_defaults_per_kind_and_validation(engine) -> None:  # type: ignore[no-untyped-def]
    decision = await engine.remember(
        NewMemory(content="We use PostgreSQL", kind=MemoryKind.DECISION), project=PROJECT
    )
    assert decision.importance == 0.9 and decision.expires_at is None
    with pytest.raises(InvalidMemory, match="accepts kinds"):
        await engine.remember(NewMemory(content="x", type=MemoryType.LONG_TERM, kind=MemoryKind.MESSAGE))
    with pytest.raises(InvalidMemory, match="needs a project"):
        await engine.remember(NewMemory(content="We use Redis", kind=MemoryKind.DECISION))
    with pytest.raises(InvalidMemory, match="empty"):
        await engine.remember(NewMemory(content="   ", kind=MemoryKind.NOTE), project=PROJECT)


async def test_working_memory_is_bounded_and_not_persisted(make_engine, tmp_path, clock) -> None:  # type: ignore[no-untyped-def]
    from app.providers.memorystore.sqlite import SqliteMemoryRepository

    engine = make_engine(SqliteMemoryRepository(tmp_path / "db"))
    for i in range(55):
        clock.advance(seconds=1)
        await engine.remember(
            NewMemory(content=f"step {i}", type=MemoryType.WORKING, kind=MemoryKind.TASK), task="t"
        )
    items = await engine._manager.store_for(MemoryType.WORKING).list("t")
    assert len(items) == 50 and items[-1].content == "step 5"  # capacity: the oldest are dropped
    restarted = make_engine(SqliteMemoryRepository(tmp_path / "db"))
    assert await restarted._manager.store_for(MemoryType.WORKING).list("t") == []


async def test_long_content_is_truncated(make_engine, settings) -> None:  # type: ignore[no-untyped-def]
    engine = make_engine(settings_=settings.model_copy(update={"memory_max_content_chars": 50}))
    item = await engine.remember(NewMemory(content="word " * 100, kind=MemoryKind.NOTE), project=PROJECT)
    assert len(item.content) == 50 and item.metadata["truncated"] is True
