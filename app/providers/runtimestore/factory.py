"""Chooses the execution store from the settings; the store is opened on first use."""

from collections.abc import Callable, Sequence
from datetime import datetime

from app.config import Settings
from app.providers.runtimestore.base import ExecutionStore, StoredEvent, StoredExecution, StoreError
from app.providers.runtimestore.memory import InProcessExecutionStore

StoreBuilder = Callable[[Settings], ExecutionStore]


def _sqlite(settings: Settings) -> ExecutionStore:
    from app.providers.runtimestore.sqlite import SqliteExecutionStore

    return SqliteExecutionStore(settings.runtime_dir)


_REGISTRY: dict[str, StoreBuilder] = {"sqlite": _sqlite, "memory": lambda _: InProcessExecutionStore()}


def register_store(name: str, builder: StoreBuilder) -> None:
    _REGISTRY[name] = builder


def create_execution_store(settings: Settings) -> ExecutionStore:
    builder = _REGISTRY.get(settings.runtime_store)
    if builder is None:
        raise StoreError(
            f"Unknown execution store {settings.runtime_store!r}. Available: {sorted(_REGISTRY)}"
        )
    return builder(settings)


class LazyExecutionStore(ExecutionStore):
    """Opens the real store on first use: building the application never creates the database."""

    def __init__(self, build: Callable[[], ExecutionStore]) -> None:
        self._build = build
        self._store: ExecutionStore | None = None

    def _target(self) -> ExecutionStore:
        if self._store is None:
            self._store = self._build()
        return self._store

    async def save(self, execution: StoredExecution) -> None:
        await self._target().save(execution)

    async def load(self, execution_id: str) -> StoredExecution | None:
        return await self._target().load(execution_id)

    async def recent(self, session: str | None = None, limit: int = 20) -> list[StoredExecution]:
        return await self._target().recent(session, limit)

    async def append_events(self, execution_id: str, events: Sequence[StoredEvent]) -> None:
        await self._target().append_events(execution_id, events)

    async def events(self, execution_id: str) -> list[StoredEvent]:
        return await self._target().events(execution_id)

    async def delete_older_than(self, when: datetime) -> int:
        return await self._target().delete_older_than(when)

    async def close(self) -> None:
        if self._store is not None:
            await self._store.close()


def lazy_execution_store(settings: Settings) -> ExecutionStore:
    return LazyExecutionStore(lambda: create_execution_store(settings))
