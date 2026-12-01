"""SQLite memory repository (default): one file, ACID, full-text search (FTS5, bm25), WAL mode.

Calls run in a worker thread on one connection guarded by a lock, so writes from several agents are
serialized and the event loop never blocks. The folder is owner-only: memories hold the developer's
conversations and decisions.
"""

import asyncio
import json
import re
import sqlite3
from collections.abc import Callable, Mapping, Sequence
from datetime import datetime
from pathlib import Path
from typing import Any, TypeVar

from app.providers.memorystore.base import (
    MemoryRecord,
    MemoryRepository,
    MemoryStorageError,
    RecordFilter,
    check_fields,
)

T = TypeVar("T")
_WORD = re.compile(r"\w+")
COLUMNS = (
    "id",
    "type",
    "scope",
    "kind",
    "content",
    "role",
    "tags",
    "metadata",
    "importance",
    "created_at",
    "updated_at",
    "expires_at",
    "superseded_by",
    "embedded",
)
SCHEMA = """
CREATE TABLE IF NOT EXISTS memories (
    id TEXT PRIMARY KEY, type TEXT NOT NULL, scope TEXT NOT NULL, kind TEXT NOT NULL, content TEXT NOT NULL,
    role TEXT, tags TEXT NOT NULL DEFAULT '[]', metadata TEXT NOT NULL DEFAULT '{}', importance REAL NOT NULL,
    created_at TEXT NOT NULL, updated_at TEXT NOT NULL, expires_at TEXT, superseded_by TEXT,
    embedded INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS memories_scope ON memories (type, scope, created_at);
CREATE INDEX IF NOT EXISTS memories_expiry ON memories (expires_at);
CREATE VIRTUAL TABLE IF NOT EXISTS memories_fts USING fts5(
    content, content='memories', content_rowid='rowid', tokenize='unicode61 remove_diacritics 2'
);
CREATE TRIGGER IF NOT EXISTS memories_ai AFTER INSERT ON memories BEGIN
    INSERT INTO memories_fts(rowid, content) VALUES (new.rowid, new.content);
END;
CREATE TRIGGER IF NOT EXISTS memories_ad AFTER DELETE ON memories BEGIN
    INSERT INTO memories_fts(memories_fts, rowid, content) VALUES ('delete', old.rowid, old.content);
END;
CREATE TRIGGER IF NOT EXISTS memories_au AFTER UPDATE OF content ON memories BEGIN
    INSERT INTO memories_fts(memories_fts, rowid, content) VALUES ('delete', old.rowid, old.content);
    INSERT INTO memories_fts(rowid, content) VALUES (new.rowid, new.content);
END;
"""


def _time(value: datetime | None) -> str | None:
    return None if value is None else value.isoformat(timespec="microseconds")


class SqliteMemoryRepository(MemoryRepository):
    name = "sqlite"

    def __init__(self, directory: Path, filename: str = "memory.db") -> None:
        directory = directory.expanduser()
        directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        directory.chmod(0o700)  # memories hold conversations and decisions: owner only
        self.path = directory / filename
        try:
            self._db = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None)
            self._db.row_factory = sqlite3.Row
            self._db.execute("PRAGMA journal_mode=WAL")
            self._db.executescript(SCHEMA)
        except sqlite3.Error as exc:
            raise MemoryStorageError(f"Cannot open the memory database {self.path}: {exc}") from exc
        self.path.chmod(0o600)
        self._lock = asyncio.Lock()

    async def add(self, record: MemoryRecord) -> None:
        values = self._row(record)
        sql = f"INSERT INTO memories ({', '.join(COLUMNS)}) VALUES ({', '.join('?' * len(COLUMNS))})"
        await self._run(lambda: self._db.execute(sql, values))

    async def get(self, record_id: str) -> MemoryRecord | None:
        rows = await self._run(
            lambda: self._db.execute("SELECT * FROM memories WHERE id = ?", (record_id,)).fetchall()
        )
        return self._record(rows[0]) if rows else None

    async def update(self, record_id: str, fields: Mapping[str, Any]) -> MemoryRecord | None:
        check_fields(fields)
        if fields:
            assignments = ", ".join(f"{name} = ?" for name in fields)
            values = [self._value(name, value) for name, value in fields.items()]
            await self._run(
                lambda: self._db.execute(
                    f"UPDATE memories SET {assignments} WHERE id = ?", (*values, record_id)
                )
            )
        return await self.get(record_id)

    async def delete(self, record_ids: Sequence[str]) -> int:
        if not record_ids:
            return 0
        marks = ", ".join("?" * len(record_ids))
        cursor = await self._run(
            lambda: self._db.execute(f"DELETE FROM memories WHERE id IN ({marks})", tuple(record_ids))
        )
        return cursor.rowcount

    async def query(
        self, where: RecordFilter, *, oldest_first: bool = False, limit: int | None = None
    ) -> list[MemoryRecord]:
        clause, values = self._where(where)
        order = "ASC" if oldest_first else "DESC"
        sql = f"SELECT * FROM memories m {clause} ORDER BY m.created_at {order}, m.id {order}"
        if limit is not None:
            sql += f" LIMIT {int(limit)}"
        rows = await self._run(lambda: self._db.execute(sql, values).fetchall())
        return [self._record(r) for r in rows]

    async def keyword(self, text: str, where: RecordFilter, limit: int) -> list[tuple[MemoryRecord, float]]:
        terms = list(dict.fromkeys(_WORD.findall(text.lower())))
        if not terms:
            return []
        match = " OR ".join(f'"{t}"' for t in terms)  # quoted: user text is never FTS syntax
        clause, values = self._where(where, prefix="AND")
        sql = (
            "SELECT m.*, bm25(memories_fts) AS rank FROM memories_fts "
            "JOIN memories m ON m.rowid = memories_fts.rowid "
            f"WHERE memories_fts MATCH ? {clause} ORDER BY rank LIMIT {int(limit)}"
        )
        rows = await self._run(lambda: self._db.execute(sql, (match, *values)).fetchall())
        return [(self._record(r), round(-float(r["rank"]), 6)) for r in rows]

    async def count(self, where: RecordFilter) -> int:
        clause, values = self._where(where)
        rows = await self._run(
            lambda: self._db.execute(f"SELECT COUNT(*) FROM memories m {clause}", values).fetchall()
        )
        return int(rows[0][0])

    async def purge_expired(self, now: datetime) -> list[str]:
        def run() -> list[str]:
            stamp = _time(now)
            ids = [r[0] for r in self._db.execute("SELECT id FROM memories WHERE expires_at <= ?", (stamp,))]
            self._db.execute("DELETE FROM memories WHERE expires_at <= ?", (stamp,))
            return ids

        return await self._run(run)

    async def close(self) -> None:
        await self._run(self._db.close)

    # -- Internals -------------------------------------------------------------------------------

    def _where(self, where: RecordFilter, prefix: str = "WHERE") -> tuple[str, list[Any]]:
        conditions: list[str] = []
        values: list[Any] = []
        for column, wanted in (
            ("type", where.types),
            ("scope", where.scopes),
            ("kind", where.kinds),
            ("id", where.ids),
        ):
            if wanted:
                conditions.append(f"m.{column} IN ({', '.join('?' * len(wanted))})")
                values += list(wanted)
        if where.tags:
            marks = ", ".join("?" * len(where.tags))
            conditions.append(f"EXISTS (SELECT 1 FROM json_each(m.tags) WHERE value IN ({marks}))")
            values += list(where.tags)
        if where.since is not None:
            conditions.append("m.created_at >= ?")
            values.append(_time(where.since))
        if where.until is not None:
            conditions.append("m.created_at < ?")
            values.append(_time(where.until))
        if where.alive_at is not None:
            conditions.append("(m.expires_at IS NULL OR m.expires_at > ?)")
            values.append(_time(where.alive_at))
        if not where.include_superseded:
            conditions.append("m.superseded_by IS NULL")
        if where.embedded is not None:
            conditions.append("m.embedded = ?")
            values.append(int(where.embedded))
        if not conditions:
            return "", values
        return f"{prefix} {' AND '.join(conditions)}", values

    def _row(self, record: MemoryRecord) -> tuple[Any, ...]:
        return tuple(self._value(name, getattr(record, name)) for name in COLUMNS)

    @staticmethod
    def _value(name: str, value: Any) -> Any:
        if name in ("tags",):
            return json.dumps(list(value))
        if name == "metadata":
            return json.dumps(dict(value), sort_keys=True)
        if name == "embedded":
            return int(bool(value))
        if isinstance(value, datetime):
            return _time(value)
        return value

    @staticmethod
    def _record(row: sqlite3.Row) -> MemoryRecord:
        def when(value: str | None) -> datetime | None:
            return None if value is None else datetime.fromisoformat(value)

        created = when(row["created_at"])
        updated = when(row["updated_at"])
        assert created is not None and updated is not None
        return MemoryRecord(
            id=row["id"],
            type=row["type"],
            scope=row["scope"],
            kind=row["kind"],
            content=row["content"],
            role=row["role"],
            tags=tuple(json.loads(row["tags"])),
            metadata=json.loads(row["metadata"]),
            importance=float(row["importance"]),
            created_at=created,
            updated_at=updated,
            expires_at=when(row["expires_at"]),
            superseded_by=row["superseded_by"],
            embedded=bool(row["embedded"]),
        )

    async def _run(self, operation: Callable[[], T]) -> T:
        async with self._lock:
            try:
                return await asyncio.to_thread(operation)
            except sqlite3.Error as exc:
                raise MemoryStorageError(f"The memory database failed: {exc}") from exc
