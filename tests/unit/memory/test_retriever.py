"""Recall: ranking quality, filters, scope isolation, keyword-only fallback, supersession, cache, speed."""

import time

from app.memory import MemoryKind, MemoryPatch, MemoryQuery, MemoryType, NewMemory
from app.providers.memorystore import InProcessMemoryRepository
from tests.unit.memory.conftest import OTHER_PROJECT, PROJECT, FakeClock

FACTS = [
    ("We use PostgreSQL as the main database", "which database did we choose?"),
    ("Authentication uses JWT tokens signed with RS256", "how are users authenticated with tokens?"),
    ("Tests run with pytest and the coverage must stay above 85 percent", "what is the test coverage rule?"),
    ("Deployment goes through Docker images pushed to the registry", "how do we deploy docker images?"),
    ("The frontend is written in React with TypeScript", "which frontend framework react?"),
    ("Payments are processed through the Stripe gateway", "who processes payments?"),
    ("Logs are shipped to Grafana Loki", "where are the logs shipped?"),
    ("The API follows REST conventions with versioned routes", "what api conventions do we follow?"),
    ("Background jobs run on Celery with Redis as broker", "what runs background jobs?"),
    ("Code style is enforced by ruff and mypy strict", "which code style tools enforce style?"),
]


async def seed(engine) -> dict[str, str]:  # type: ignore[no-untyped-def]
    ids = {}
    for content, _ in FACTS:
        item = await engine.remember(NewMemory(content=content, kind=MemoryKind.DECISION), project=PROJECT)
        ids[content] = item.id
    return ids


async def test_expected_memory_ranks_first_for_90_percent(engine) -> None:  # type: ignore[no-untyped-def]
    ids = await seed(engine)
    await engine.remember(
        NewMemory(content="We use MongoDB as the main database", kind=MemoryKind.DECISION),
        project=OTHER_PROJECT,
    )
    first = 0
    for content, question in FACTS:
        result = await engine.recall(MemoryQuery(text=question, scopes=[PROJECT]))
        assert all(h.item.scope == PROJECT for h in result.hits)  # never another project's memory
        first += result.hits[0].item.id == ids[content]
    assert first / len(FACTS) >= 0.9


async def test_hits_are_explained(engine) -> None:  # type: ignore[no-untyped-def]
    await seed(engine)
    hit = (await engine.recall(MemoryQuery(text="which database did we choose?", scopes=[PROJECT]))).hits[0]
    assert hit.semantic is not None and hit.keyword is not None and 0 < hit.score <= 1
    assert any("database" in r for r in hit.reasons) or hit.reasons


async def test_filters(engine, clock: FakeClock) -> None:  # type: ignore[no-untyped-def]
    old = await engine.remember(
        NewMemory(content="Old note about caching", kind=MemoryKind.NOTE, tags=["perf"]), project=PROJECT
    )
    clock.advance(days=2)
    new = await engine.remember(
        NewMemory(content="New fact about caching", kind=MemoryKind.FACT, tags=["infra"]), project=PROJECT
    )
    pref = await engine.remember(
        NewMemory(
            content="Prefers caching explained simply", type=MemoryType.LONG_TERM, kind=MemoryKind.PREFERENCE
        )
    )

    async def ids(**filters) -> set[str]:  # type: ignore[no-untyped-def]
        return {h.item.id for h in (await engine.recall(MemoryQuery(text="caching", **filters))).hits}

    assert await ids() == {old.id, new.id, pref.id}
    assert await ids(types=[MemoryType.LONG_TERM]) == {pref.id}
    assert await ids(kinds=[MemoryKind.FACT]) == {new.id}
    assert await ids(tags=["perf"]) == {old.id}
    assert await ids(since=clock.now()) == {new.id, pref.id}
    assert await ids(until=clock.now().replace(day=2)) == {old.id}


async def test_empty_query_returns_recent_and_important(engine, clock: FakeClock) -> None:  # type: ignore[no-untyped-def]
    low = await engine.remember(
        NewMemory(content="minor", kind=MemoryKind.NOTE, importance=0.1), project=PROJECT
    )
    clock.advance(hours=1)
    high = await engine.remember(
        NewMemory(content="major", kind=MemoryKind.DECISION, importance=1.0), project=PROJECT
    )
    hits = (await engine.recall(MemoryQuery(scopes=[PROJECT]))).hits
    assert [h.item.id for h in hits] == [high.id, low.id]


async def test_keyword_only_when_semantic_unavailable(make_engine) -> None:  # type: ignore[no-untyped-def]
    engine = make_engine(semantic=False)
    item = await engine.remember(
        NewMemory(content="We use PostgreSQL", kind=MemoryKind.DECISION), project=PROJECT
    )
    assert not item.embedded
    result = await engine.recall(MemoryQuery(text="postgresql"))
    assert result.hits[0].item.id == item.id and result.hits[0].semantic is None
    assert any("keywords only" in w and "disabled" in w for w in result.warnings)


async def test_pending_memories_are_embedded_later(make_engine, index) -> None:  # type: ignore[no-untyped-def]
    repository = InProcessMemoryRepository()
    offline = make_engine(repository, semantic=False)
    item = await offline.remember(
        NewMemory(content="We deploy on Fridays", kind=MemoryKind.DECISION), project=PROJECT
    )
    online = make_engine(repository)
    assert await online.embed_pending() == 1
    assert (await online.get(item.id)).embedded


async def test_supersession(engine, clock: FakeClock) -> None:  # type: ignore[no-untyped-def]
    old = await engine.remember(
        NewMemory(content="We use MySQL", kind=MemoryKind.DECISION, subject="Database"), project=PROJECT
    )
    clock.advance(days=1)
    new = await engine.remember(
        NewMemory(content="We use PostgreSQL", kind=MemoryKind.DECISION, subject="database"), project=PROJECT
    )
    assert (await engine.get(old.id)).superseded_by == new.id
    hits = (await engine.recall(MemoryQuery(text="which database we use", scopes=[PROJECT]))).hits
    assert [h.item.id for h in hits] == [new.id]
    both = (await engine.recall(MemoryQuery(text="which database we use", include_superseded=True))).hits
    assert [h.item.id for h in both] == [new.id, old.id] and "superseded" in " ".join(both[1].reasons)


async def test_cache_until_memory_changes(engine) -> None:  # type: ignore[no-untyped-def]
    item = await engine.remember(
        NewMemory(content="We use PostgreSQL", kind=MemoryKind.DECISION), project=PROJECT
    )
    first = await engine.recall(MemoryQuery(text="database postgresql"))
    assert await engine.recall(MemoryQuery(text="database postgresql")) is first  # served from the cache
    await engine.update(item.id, MemoryPatch(content="We use PostgreSQL 16"))
    changed = await engine.recall(MemoryQuery(text="database postgresql"))
    assert changed is not first and changed.hits[0].item.content == "We use PostgreSQL 16"
    await engine.forget(item.id)
    assert (await engine.recall(MemoryQuery(text="database postgresql"))).hits == []


async def test_recall_is_fast_on_10k_memories(make_engine, tmp_path) -> None:  # type: ignore[no-untyped-def]
    """NFR-005: recall stays under 300 ms (no query embedding) on 10,000 memories."""
    import json
    import sqlite3

    from app.providers.memorystore.sqlite import SqliteMemoryRepository

    folder = tmp_path / "big"
    seed_engine = make_engine(SqliteMemoryRepository(folder), semantic=False)
    await seed_engine.remember(NewMemory(content="seed", kind=MemoryKind.NOTE), project=PROJECT)
    words = ["alpha", "beta", "gamma", "delta", "epsilon", "zeta", "eta", "theta"]
    now = "2026-12-01T09:00:00+00:00"
    rows = [
        (
            f"bulk{i}",
            "project",
            PROJECT,
            "note",
            f"note {i} about {words[i % 8]} and {words[i * 3 % 8]} service {i % 97}",
            None,
            json.dumps([]),
            json.dumps({}),
            0.5,
            now,
            now,
            None,
            None,
            0,
        )
        for i in range(10_000)
    ]
    with sqlite3.connect(folder / "memory.db") as db:  # bulk load (the test only measures recall)
        db.executemany(f"INSERT INTO memories VALUES ({', '.join('?' * 14)})", rows)
    engine = make_engine(SqliteMemoryRepository(folder), semantic=False)
    await engine.recall(MemoryQuery(text="warm up"))
    started = time.perf_counter()
    result = await engine.recall(MemoryQuery(text="gamma service 42", scopes=[PROJECT], k=10))
    assert time.perf_counter() - started < 0.3 and len(result.hits) == 10
    assert all("gamma" in h.item.content or "42" in h.item.content for h in result.hits)
