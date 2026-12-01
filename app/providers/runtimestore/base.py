"""The execution store contract: where the runtime keeps its history.

Records are plain data with JSON payloads, so this package never imports the runtime (providers depend on
nothing above them). Implementations: SQLite (default, ``sqlite.py``) and in-process (``memory.py``).
"""

from abc import ABC, abstractmethod
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime


class StoreError(Exception):
    """The store is unavailable or corrupted."""


@dataclass(frozen=True)
class StoredExecution:
    id: str
    session: str
    state: str
    request: str
    created_at: datetime
    updated_at: datetime
    payload: str  # JSON


@dataclass(frozen=True)
class StoredEvent:
    execution_id: str
    type: str
    at: datetime
    payload: str  # JSON


class ExecutionStore(ABC):
    name: str = "store"

    @abstractmethod
    async def save(self, execution: StoredExecution) -> None:
        """Insert or replace the execution."""

    @abstractmethod
    async def load(self, execution_id: str) -> StoredExecution | None: ...

    @abstractmethod
    async def recent(self, session: str | None = None, limit: int = 20) -> list[StoredExecution]:
        """Most recently updated first; every session when ``session`` is None."""

    @abstractmethod
    async def append_events(self, execution_id: str, events: Sequence[StoredEvent]) -> None: ...

    @abstractmethod
    async def events(self, execution_id: str) -> list[StoredEvent]:
        """In the order they were appended."""

    @abstractmethod
    async def delete_older_than(self, when: datetime) -> int:
        """Delete executions (and their events) last updated before ``when``; returns how many."""

    async def close(self) -> None:  # noqa: B027 - optional for stores without resources
        """Release resources."""
