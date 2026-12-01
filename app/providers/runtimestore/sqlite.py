"""SQLite execution store (default): one owner-only file outside the project, WAL mode.

Calls run in a worker thread on one connection guarded by a lock, so the event loop never blocks and
concurrent executions are serialized.
"""

import asyncio
import sqlite3
from collections.abc import Callable, Sequence
from datetime import datetime
from pathlib import Path
from typing import TypeVar

from app.providers.runtimestore.base import ExecutionStore, StoredEvent, StoredExecution, StoreError

T = TypeVar("T")
SCHEMA = """
CREATE TABLE IF NOT EXISTS executions (
    id TEXT PRIMARY KEY, session TEXT NOT NULL, state TEXT NOT NULL, request TEXT NOT NULL,
    created_at TEXT NOT NULL, updated_at TEXT NOT NULL, payload TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS executions_session ON executions (session, updated_at);
CREATE TABLE IF NOT EXISTS events (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    execution_id TEXT NOT NULL REFERENCES executions (id) ON DELETE CASCADE,
    type TEXT NOT NULL, at TEXT NOT NULL, payload TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS events_execution ON events (execution_id, seq);
"""


def _time(value: datetime) -> str:
    return value.isoformat(timespec="microseconds")


class SqliteExecutionStore(ExecutionStore):
    name = "sqlite"

    def __init__(self, directory: Path, filename: str = "runtime.db") -> None:
        directory = directory.expanduser()
        directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        directory.chmod(0o700)  # requests, plans and tool outputs: owner only
        self.path = directory / filename
        try:
            self._db = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None)
            self._db.row_factory = sqlite3.Row
            self._db.execute("PRAGMA journal_mode=WAL")
            self._db.execute("PRAGMA foreign_keys=ON")
            self._db.executescript(SCHEMA)
        except sqlite3.Error as exc:
            raise StoreError(f"Cannot open the execution history {self.path}: {exc}") from exc
        self.path.chmod(0o600)
        self._lock = asyncio.Lock()

    async def save(self, execution: StoredExecution) -> None:
        values = (
            execution.id,
            execution.session,
            execution.state,
            execution.request,
            _time(execution.created_at),
            _time(execution.updated_at),
            execution.payload,
        )
        sql = (
            "INSERT INTO executions (id, session, state, request, created_at, updated_at, payload) "
            "VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT(id) DO UPDATE SET state = excluded.state, "
            "updated_at = excluded.updated_at, payload = excluded.payload"
        )
        await self._run(lambda: self._db.execute(sql, values))

    async def load(self, execution_id: str) -> StoredExecution | None:
        rows = await self._run(
            lambda: self._db.execute("SELECT * FROM executions WHERE id = ?", (execution_id,)).fetchall()
        )
        return _execution(rows[0]) if rows else None

    async def recent(self, session: str | None = None, limit: int = 20) -> list[StoredExecution]:
        where, values = ("WHERE session = ?", [session]) if session is not None else ("", [])
        sql = f"SELECT * FROM executions {where} ORDER BY updated_at DESC LIMIT ?"
        rows = await self._run(lambda: self._db.execute(sql, (*values, limit)).fetchall())
        return [_execution(row) for row in rows]

    async def append_events(self, execution_id: str, events: Sequence[StoredEvent]) -> None:
        rows = [(execution_id, e.type, _time(e.at), e.payload) for e in events]

        def insert() -> None:
            with self._db:  # one transaction
                self._db.executemany(
                    "INSERT INTO events (execution_id, type, at, payload) VALUES (?, ?, ?, ?)", rows
                )

        await self._run(insert)

    async def events(self, execution_id: str) -> list[StoredEvent]:
        rows = await self._run(
            lambda: self._db.execute(
                "SELECT * FROM events WHERE execution_id = ? ORDER BY seq", (execution_id,)
            ).fetchall()
        )
        return [
            StoredEvent(
                execution_id=r["execution_id"],
                type=r["type"],
                at=datetime.fromisoformat(r["at"]),
                payload=r["payload"],
            )
            for r in rows
        ]

    async def delete_older_than(self, when: datetime) -> int:
        cursor = await self._run(
            lambda: self._db.execute("DELETE FROM executions WHERE updated_at < ?", (_time(when),))
        )
        return int(cursor.rowcount)

    async def close(self) -> None:
        await self._run(self._db.close)

    async def _run(self, operation: Callable[[], T]) -> T:
        async with self._lock:
            try:
                return await asyncio.to_thread(operation)
            except sqlite3.Error as exc:
                raise StoreError(f"The execution history failed: {exc}") from exc


def _execution(row: sqlite3.Row) -> StoredExecution:
    return StoredExecution(
        id=row["id"],
        session=row["session"],
        state=row["state"],
        request=row["request"],
        created_at=datetime.fromisoformat(row["created_at"]),
        updated_at=datetime.fromisoformat(row["updated_at"]),
        payload=row["payload"],
    )
