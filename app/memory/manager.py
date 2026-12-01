"""The memory manager: which store holds which memory type, and which scope a memory belongs to.

Scopes follow each type's rule: the task for working memory, the session for conversation and session
memory, the project for project memory, ``"global"`` for long-term memory. The manager also purges
expired memories lazily (at most once per interval), so expired memories never pile up.
"""

from collections.abc import Iterable
from datetime import timedelta

from app.memory.clock import Clock
from app.memory.exceptions import InvalidMemory, MemoryNotFound
from app.memory.schemas import MemoryItem, MemoryType
from app.memory.stores import BaseMemoryStore

GLOBAL_SCOPE = "global"
DEFAULT_SESSION = "default"


class MemoryManager:
    def __init__(self, stores: Iterable[BaseMemoryStore], clock: Clock, *, purge_interval: int = 600) -> None:
        self._stores: dict[MemoryType, BaseMemoryStore] = {}
        for store in stores:
            self.register(store)
        self._clock = clock
        self._purge_interval = timedelta(seconds=purge_interval)
        self._last_purge = clock.now() - self._purge_interval  # purge on first use

    def register(self, store: BaseMemoryStore) -> None:
        self._stores[store.type] = store

    @property
    def stores(self) -> list[BaseMemoryStore]:
        return list(self._stores.values())

    def store_for(self, memory_type: MemoryType) -> BaseMemoryStore:
        store = self._stores.get(memory_type)
        if store is None:
            raise InvalidMemory(f"No {memory_type} memory is configured")
        return store

    def scope_for(
        self, memory_type: MemoryType, *, session: str | None, project: str | None, task: str | None = None
    ) -> str:
        rule = self.store_for(memory_type).scope_rule
        if rule == "global":
            return GLOBAL_SCOPE
        if rule == "project":
            if not project:
                raise InvalidMemory(f"{memory_type} memory needs a project")
            return project
        if rule == "task":
            return task or session or DEFAULT_SESSION
        return session or DEFAULT_SESSION

    async def locate(self, memory_id: str) -> tuple[BaseMemoryStore, MemoryItem]:
        for store in self._stores.values():
            try:
                return store, await store.retrieve(memory_id)
            except MemoryNotFound:
                continue
        raise MemoryNotFound(f"No memory {memory_id!r} (it may have expired or been forgotten)")

    async def maybe_purge(self) -> int:
        now = self._clock.now()
        if now - self._last_purge < self._purge_interval:
            return 0
        return await self.purge_expired()

    async def purge_expired(self) -> int:
        self._last_purge = now = self._clock.now()
        purged = 0
        seen: set[int] = set()
        for store in self._stores.values():
            if id(store.repository) in seen:
                continue
            seen.add(id(store.repository))
            ids = await store.repository.purge_expired(now)
            purged += len(ids)
        return purged
