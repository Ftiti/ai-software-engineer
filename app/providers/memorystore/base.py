"""Memory storage: where memories persist, behind one contract.

The memory engine only knows :class:`MemoryRepository`. SQLite (default, standard library, full-text
search) and an in-process store implement it; PostgreSQL or Redis could later. Records are flat; times are
timezone-aware UTC ``datetime`` values.
"""

from abc import ABC, abstractmethod
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, ClassVar

MetadataValue = str | int | float | bool


class MemoryStorageError(RuntimeError):
    """The storage is unavailable, corrupted or misconfigured."""


@dataclass(frozen=True)
class MemoryRecord:
    id: str
    type: str
    scope: str
    kind: str
    content: str
    created_at: datetime
    updated_at: datetime
    importance: float = 0.5
    role: str | None = None
    tags: tuple[str, ...] = ()
    metadata: Mapping[str, MetadataValue] = field(default_factory=dict)
    expires_at: datetime | None = None
    superseded_by: str | None = None
    embedded: bool = False


@dataclass(frozen=True)
class RecordFilter:
    types: Sequence[str] = ()
    scopes: Sequence[str] = ()
    kinds: Sequence[str] = ()
    tags: Sequence[str] = ()  # any of
    ids: Sequence[str] = ()
    since: datetime | None = None  # created at or after
    until: datetime | None = None  # created before
    alive_at: datetime | None = None  # exclude records expired at this time
    include_superseded: bool = True
    embedded: bool | None = None

    def matches(self, record: MemoryRecord) -> bool:
        checks = (
            not self.types or record.type in self.types,
            not self.scopes or record.scope in self.scopes,
            not self.kinds or record.kind in self.kinds,
            not self.tags or bool(set(self.tags) & set(record.tags)),
            not self.ids or record.id in self.ids,
            self.since is None or record.created_at >= self.since,
            self.until is None or record.created_at < self.until,
            self.alive_at is None or record.expires_at is None or record.expires_at > self.alive_at,
            self.include_superseded or record.superseded_by is None,
            self.embedded is None or record.embedded == self.embedded,
        )
        return all(checks)


UPDATABLE = frozenset(
    {"content", "tags", "metadata", "importance", "expires_at", "superseded_by", "embedded", "updated_at"}
)


class MemoryRepository(ABC):
    name: ClassVar[str]

    @abstractmethod
    async def add(self, record: MemoryRecord) -> None: ...

    @abstractmethod
    async def get(self, record_id: str) -> MemoryRecord | None: ...

    @abstractmethod
    async def update(self, record_id: str, fields: Mapping[str, Any]) -> MemoryRecord | None:
        """Change ``fields`` (names in :data:`UPDATABLE`); None when the record does not exist."""

    @abstractmethod
    async def delete(self, record_ids: Sequence[str]) -> int: ...

    @abstractmethod
    async def query(
        self, where: RecordFilter, *, oldest_first: bool = False, limit: int | None = None
    ) -> list[MemoryRecord]:
        """Matching records by creation time (newest first unless ``oldest_first``)."""

    @abstractmethod
    async def keyword(self, text: str, where: RecordFilter, limit: int) -> list[tuple[MemoryRecord, float]]:
        """Records matching the words of ``text``, best first, with a positive relevance score."""

    @abstractmethod
    async def count(self, where: RecordFilter) -> int: ...

    @abstractmethod
    async def purge_expired(self, now: datetime) -> list[str]:
        """Delete records expired at ``now``; return their ids."""

    async def close(self) -> None:  # noqa: B027 - optional hook
        """Release resources."""


def check_fields(fields: Mapping[str, Any]) -> None:
    unknown = set(fields) - UPDATABLE
    if unknown:
        raise MemoryStorageError(f"Cannot update {sorted(unknown)}")
