"""Chooses the memory repository from the settings. Register new backends with :func:`register_backend`."""

from collections.abc import Callable, Mapping, Sequence
from datetime import datetime
from typing import Any

from app.config import Settings
from app.providers.memorystore.base import MemoryRecord, MemoryRepository, MemoryStorageError, RecordFilter
from app.providers.memorystore.memory import InProcessMemoryRepository

RepositoryBuilder = Callable[[Settings], MemoryRepository]


def _sqlite(settings: Settings) -> MemoryRepository:
    from app.providers.memorystore.sqlite import SqliteMemoryRepository

    return SqliteMemoryRepository(settings.memory_dir)


_REGISTRY: dict[str, RepositoryBuilder] = {"sqlite": _sqlite, "memory": lambda _: InProcessMemoryRepository()}


def register_backend(name: str, builder: RepositoryBuilder) -> None:
    _REGISTRY[name] = builder


def create_memory_repository(settings: Settings) -> MemoryRepository:
    builder = _REGISTRY.get(settings.memory_backend)
    if builder is None:
        raise MemoryStorageError(
            f"Unknown memory backend {settings.memory_backend!r}. Available: {sorted(_REGISTRY)}"
        )
    return builder(settings)


class LazyMemoryRepository(MemoryRepository):
    """Opens the real repository on first use: assembling the application (and its tests) never creates
    the memory database until a memory is actually stored or recalled."""

    def __init__(self, build: Callable[[], MemoryRepository]) -> None:
        self._build = build
        self._repository: MemoryRepository | None = None

    @property
    def name(self) -> str:  # type: ignore[override]
        return self._target().name

    def _target(self) -> MemoryRepository:
        if self._repository is None:
            self._repository = self._build()
        return self._repository

    async def add(self, record: MemoryRecord) -> None:
        await self._target().add(record)

    async def get(self, record_id: str) -> MemoryRecord | None:
        return await self._target().get(record_id)

    async def update(self, record_id: str, fields: Mapping[str, Any]) -> MemoryRecord | None:
        return await self._target().update(record_id, fields)

    async def delete(self, record_ids: Sequence[str]) -> int:
        return await self._target().delete(record_ids)

    async def query(
        self, where: RecordFilter, *, oldest_first: bool = False, limit: int | None = None
    ) -> list[MemoryRecord]:
        return await self._target().query(where, oldest_first=oldest_first, limit=limit)

    async def keyword(self, text: str, where: RecordFilter, limit: int) -> list[tuple[MemoryRecord, float]]:
        return await self._target().keyword(text, where, limit)

    async def count(self, where: RecordFilter) -> int:
        return await self._target().count(where)

    async def purge_expired(self, now: datetime) -> list[str]:
        return await self._target().purge_expired(now)

    async def close(self) -> None:
        if self._repository is not None:
            await self._repository.close()


def lazy_memory_repository(settings: Settings) -> MemoryRepository:
    """The configured repository, opened on first use."""
    return LazyMemoryRepository(lambda: create_memory_repository(settings))
