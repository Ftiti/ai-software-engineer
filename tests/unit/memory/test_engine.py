"""The engine facade: persistence across restart, isolation, context assembly (US3, US4, SC-004)."""

import pytest

from app.memory import MemoryKind, MemoryQuery, MemoryType, NewMemory
from app.memory.exceptions import InvalidMemory, MemoryNotFound
from app.providers.memorystore.sqlite import SqliteMemoryRepository
from tests.unit.memory.conftest import OTHER_PROJECT, PROJECT, SESSION, FakeClock


async def test_project_memory_survives_a_restart_and_never_leaks(make_engine, tmp_path) -> None:  # type: ignore[no-untyped-def]
    first = make_engine(SqliteMemoryRepository(tmp_path / "db"))
    decision = await first.remember(
        NewMemory(content="We use PostgreSQL as the database", kind=MemoryKind.DECISION), project=PROJECT
    )
    await first.remember(
        NewMemory(content="We use MongoDB as the database", kind=MemoryKind.DECISION), project=OTHER_PROJECT
    )

    restarted = make_engine(SqliteMemoryRepository(tmp_path / "db"))
    hits = (await restarted.recall(MemoryQuery(text="which database?", scopes=[PROJECT]))).hits
    assert [h.item.id for h in hits] == [decision.id]
    assert (await restarted.get(decision.id)).content == "We use PostgreSQL as the database"


async def test_unknown_id_and_bad_queries(engine) -> None:  # type: ignore[no-untyped-def]
    with pytest.raises(MemoryNotFound):
        await engine.get("nope")
    with pytest.raises(MemoryNotFound):
        await engine.forget("nope")
    with pytest.raises(InvalidMemory, match="at most"):
        await engine.recall(MemoryQuery(text="x", k=1000))
    with pytest.raises(InvalidMemory, match="at least 200"):
        await engine.context("x", max_chars=50)


async def test_context_has_cited_sections_within_budget(engine, clock: FakeClock) -> None:  # type: ignore[no-untyped-def]
    await engine.remember(
        NewMemory(content="Implement the login endpoint", type=MemoryType.WORKING, kind=MemoryKind.TASK),
        task=SESSION,
    )
    for i in range(3):
        clock.advance(seconds=1)
        await engine.record_message(SESSION, "user", f"please add login step {i}")
    await engine.remember(
        NewMemory(content="Authentication uses JWT tokens", kind=MemoryKind.DECISION), project=PROJECT
    )
    await engine.remember(
        NewMemory(
            content="Explain login changes in French", type=MemoryType.LONG_TERM, kind=MemoryKind.PREFERENCE
        )
    )
    context = await engine.context("login authentication", session=SESSION, project=PROJECT, task=SESSION)
    text = context.context
    assert text.index("Implement the login") < text.index("step 0") < text.index("JWT") < text.index("French")
    assert text.index("step 0") < text.index("step 2")  # recent conversation in chronological order
    assert len(context.citations) == 6 and context.citations[0].startswith("m1=")
    assert context.characters == len(text) <= 4000 and not context.truncated

    small = await engine.context("login", session=SESSION, project=PROJECT, task=SESSION, max_chars=300)
    assert small.characters <= 300 and small.truncated


async def test_empty_context(engine) -> None:  # type: ignore[no-untyped-def]
    context = await engine.context("anything", session="unknown")
    assert context.context == "No memory is relevant yet." and context.citations == []
