"""The memory repository contract, run identically on SQLite (real file) and the in-process store."""

import stat
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from app.providers.memorystore import InProcessMemoryRepository, MemoryRecord, MemoryRepository, RecordFilter
from app.providers.memorystore.base import MemoryStorageError
from app.providers.memorystore.sqlite import SqliteMemoryRepository

T0 = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
REPOSITORIES: dict[str, Callable[[Path], MemoryRepository]] = {
    "sqlite": lambda tmp: SqliteMemoryRepository(tmp / "mem"),
    "memory": lambda _: InProcessMemoryRepository(),
}


@pytest.fixture(params=sorted(REPOSITORIES))
def repo(request: pytest.FixtureRequest, tmp_path: Path) -> MemoryRepository:
    return REPOSITORIES[request.param](tmp_path)


def record(id: str, content: str, *, minutes: int = 0, **fields: object) -> MemoryRecord:
    values: dict[str, object] = {
        "id": id,
        "type": "project",
        "scope": "p1",
        "kind": "decision",
        "content": content,
        "created_at": T0 + timedelta(minutes=minutes),
        "updated_at": T0 + timedelta(minutes=minutes),
    }
    values.update(fields)
    return MemoryRecord(**values)  # type: ignore[arg-type]


async def filled(repo: MemoryRepository) -> MemoryRepository:
    await repo.add(record("a", "We use PostgreSQL for the main database", tags=("db",), importance=0.9))
    await repo.add(record("b", "Authentication uses JWT tokens", minutes=1, tags=("auth",)))
    await repo.add(
        record("c", "Hello, how are you?", minutes=2, type="conversation", scope="s1", kind="message")
    )
    await repo.add(record("d", "Database backups run nightly", minutes=3, scope="p2"))
    return repo


async def test_add_get_update_delete(repo: MemoryRepository) -> None:
    await filled(repo)
    got = await repo.get("a")
    assert got is not None and got.tags == ("db",) and got.importance == 0.9 and got.created_at == T0
    updated = await repo.update(
        "a", {"content": "We use PostgreSQL 16", "metadata": {"subject": "db"}, "embedded": True}
    )
    assert (
        updated is not None
        and updated.content == "We use PostgreSQL 16"
        and updated.metadata == {"subject": "db"}
    )
    assert updated.embedded and await repo.update("nope", {"content": "x"}) is None
    assert await repo.delete(["a", "zz"]) == 1 and await repo.get("a") is None
    with pytest.raises(MemoryStorageError, match="Cannot update"):
        await repo.update("b", {"id": "x"})


async def test_query_filters_and_order(repo: MemoryRepository) -> None:
    await filled(repo)
    assert [r.id for r in await repo.query(RecordFilter(scopes=["p1"]))] == ["b", "a"]  # newest first
    assert [r.id for r in await repo.query(RecordFilter(types=["project"]), oldest_first=True, limit=2)] == [
        "a",
        "b",
    ]
    assert [r.id for r in await repo.query(RecordFilter(tags=["auth", "x"]))] == ["b"]
    assert [r.id for r in await repo.query(RecordFilter(kinds=["message"]))] == ["c"]
    window = RecordFilter(since=T0 + timedelta(minutes=1), until=T0 + timedelta(minutes=3))
    assert {r.id for r in await repo.query(window)} == {"b", "c"}
    assert await repo.count(RecordFilter(types=["project"])) == 3


async def test_keyword_search_is_ranked_and_filtered(repo: MemoryRepository) -> None:
    await filled(repo)
    hits = await repo.keyword("which database do we use?", RecordFilter(scopes=["p1"]), 5)
    assert hits[0][0].id == "a" and all(score > 0 for _, score in hits)
    assert "d" not in {r.id for r, _ in hits}  # another project
    assert await repo.keyword("   ", RecordFilter(), 5) == []
    assert await repo.keyword('"); DROP TABLE memories; --', RecordFilter(), 5) == []  # never FTS syntax


async def test_expiration_and_supersession(repo: MemoryRepository) -> None:
    await filled(repo)
    await repo.add(record("e", "Temporary note", minutes=4, expires_at=T0 + timedelta(hours=1)))
    later = T0 + timedelta(hours=2)
    assert "e" in {r.id for r in await repo.query(RecordFilter(alive_at=T0))}
    assert "e" not in {r.id for r in await repo.query(RecordFilter(alive_at=later))}
    await repo.update("a", {"superseded_by": "b"})
    assert "a" not in {r.id for r in await repo.query(RecordFilter(include_superseded=False))}
    assert await repo.purge_expired(later) == ["e"] and await repo.get("e") is None


async def test_keyword_index_follows_updates_and_deletes(repo: MemoryRepository) -> None:
    await filled(repo)
    await repo.update("b", {"content": "Authentication uses sessions"})
    assert await repo.keyword("JWT", RecordFilter(), 5) == []
    assert [r.id for r, _ in await repo.keyword("sessions", RecordFilter(), 5)] == ["b"]
    await repo.delete(["b"])
    assert await repo.keyword("sessions", RecordFilter(), 5) == []


async def test_sqlite_persists_and_is_private(tmp_path: Path) -> None:
    first = SqliteMemoryRepository(tmp_path / "mem")
    await filled(first)
    await first.close()
    second = SqliteMemoryRepository(tmp_path / "mem")
    assert await second.count(RecordFilter()) == 4
    assert stat.S_IMODE((tmp_path / "mem").stat().st_mode) == 0o700
    assert stat.S_IMODE(second.path.stat().st_mode) == 0o600
