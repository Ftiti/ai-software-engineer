"""The one implementation of the memory interface, shared by every memory type.

A memory type only declares what makes it different: its kinds, how its scope is chosen, its lifetime,
its capacity. Everything else is here: redaction before anything is written, defaults, expiration,
supersession of decisions, best-effort embedding (and retry of pending ones), search and summaries.
"""

import uuid
from collections.abc import Sequence
from datetime import timedelta
from typing import Any, ClassVar

from app.memory.cache import MemoryVersion
from app.memory.clock import Clock
from app.memory.exceptions import InvalidMemory, MemoryNotFound, MemoryStorageUnavailable
from app.memory.privacy import Redactor
from app.memory.retriever import MemoryRetriever, to_item
from app.memory.schemas import (
    MemoryItem,
    MemoryKind,
    MemoryPatch,
    MemoryQuery,
    MemoryType,
    NewMemory,
    RecallResult,
    Summary,
)
from app.memory.store import MemoryStore, SemanticIndex, Summarizer
from app.providers.memorystore import MemoryRecord, MemoryRepository, MemoryStorageError, RecordFilter

DEFAULT_IMPORTANCE: dict[MemoryKind, float] = {
    MemoryKind.DECISION: 0.9,
    MemoryKind.PREFERENCE: 0.8,
    MemoryKind.SUMMARY: 0.7,
    MemoryKind.TASK: 0.7,
    MemoryKind.FACT: 0.6,
    MemoryKind.NOTE: 0.5,
    MemoryKind.MESSAGE: 0.3,
}
PENDING_BATCH = 16


class BaseMemoryStore(MemoryStore):
    kinds: ClassVar[frozenset[MemoryKind]]
    scope_rule: ClassVar[str]  # "task", "session", "project" or "global": how the manager picks the scope
    capacity: ClassVar[int | None] = None  # max living memories per scope (oldest dropped first)

    def __init__(
        self,
        repository: MemoryRepository,
        retriever: MemoryRetriever,
        *,
        clock: Clock,
        version: MemoryVersion,
        redactor: Redactor | None = None,
        index: SemanticIndex | None = None,
        summarizer: Summarizer | None = None,
        ttl_seconds: int = 0,
        max_chars: int = 8000,
    ) -> None:
        self.repository = repository
        self._retriever = retriever
        self._clock = clock
        self._version = version
        self._redactor = redactor or Redactor()
        self._index = index
        self._summarizer = summarizer
        self._ttl = ttl_seconds
        self._max_chars = max_chars

    # -- Interface -------------------------------------------------------------------------------

    async def store(self, new: NewMemory, scope: str) -> MemoryItem:
        if new.kind not in self.kinds:
            allowed = ", ".join(sorted(self.kinds))
            raise InvalidMemory(f"{self.type} memory accepts kinds {allowed}, not {new.kind!r}")
        content, redacted = self._redact(new.content)
        if not content.strip():
            raise InvalidMemory("The memory is empty")
        metadata: dict[str, Any] = {}
        for key, value in new.metadata.items():
            if isinstance(value, str):
                value, count = self._redact(value)
                redacted += count
            metadata[key] = value
        if new.subject:
            metadata["subject"] = new.subject.strip().lower()
        if redacted:
            metadata["redacted"] = redacted
        if len(content) > self._max_chars:
            content = content[: self._max_chars - 1] + "…"
            metadata["truncated"] = True
        now = self._clock.now()
        ttl = self._ttl if new.ttl_seconds is None else new.ttl_seconds
        record = MemoryRecord(
            id=uuid.uuid4().hex,
            type=str(self.type),
            scope=scope,
            kind=str(new.kind),
            content=content,
            role=new.role,
            tags=tuple(dict.fromkeys(new.tags)),
            metadata=metadata,
            importance=new.importance if new.importance is not None else DEFAULT_IMPORTANCE[new.kind],
            created_at=now,
            updated_at=now,
            expires_at=now + timedelta(seconds=ttl) if ttl else None,
        )
        await self._call(self.repository.add(record))
        if new.kind is MemoryKind.DECISION and new.subject:
            await self._supersede(record)
        await self._enforce_capacity(scope)
        item = await self._embed(to_item(record))
        self._version.bump()
        return item

    async def retrieve(self, memory_id: str) -> MemoryItem:
        record = await self._call(self.repository.get(memory_id))
        if record is None or record.type != self.type or self._expired(record):
            raise MemoryNotFound(f"No {self.type} memory {memory_id!r}")
        return to_item(record)

    async def update(self, memory_id: str, patch: MemoryPatch) -> MemoryItem:
        current = await self.retrieve(memory_id)
        fields: dict[str, Any] = {k: v for k, v in patch.model_dump(exclude_unset=True).items()}
        if "content" in fields:
            fields["content"], _ = self._redact(fields["content"])
            fields["embedded"] = False
        fields["updated_at"] = self._clock.now()
        record = await self._call(self.repository.update(memory_id, fields))
        assert record is not None
        item = to_item(record)
        if "content" in fields:
            item = await self._embed(item)
        self._version.bump()
        return item if "content" in fields else item.model_copy(update={"embedded": current.embedded})

    async def delete(self, memory_id: str) -> None:
        await self.retrieve(memory_id)
        await self.delete_many([memory_id])

    async def delete_many(self, memory_ids: Sequence[str]) -> int:
        deleted: int = await self._call(self.repository.delete(list(memory_ids)))
        if self._index is not None:
            await self._index.remove(list(memory_ids), self.type)
        self._version.bump()
        return deleted

    async def search(self, query: MemoryQuery) -> RecallResult:
        return await self._retriever.recall(query.model_copy(update={"types": [self.type]}))

    async def summarize(self, scope: str) -> Summary:
        from app.memory.summarizer import ExtractiveSummarizer

        items = list(reversed(await self.list(scope)))  # chronological
        summarizer = self._summarizer or ExtractiveSummarizer()
        text = await summarizer.summarize(items)
        return Summary(
            type=self.type,
            scope=scope,
            text=text.text,
            method=text.method,
            covered=len(items),
            warnings=list(text.warnings),
        )

    async def list(
        self, scope: str, *, kinds: Sequence[MemoryKind] = (), limit: int | None = None
    ) -> list[MemoryItem]:
        where = RecordFilter(
            types=[str(self.type)], scopes=[scope], kinds=[str(k) for k in kinds], alive_at=self._clock.now()
        )
        return [to_item(r) for r in await self._call(self.repository.query(where, limit=limit))]

    async def embed_pending(self, limit: int = PENDING_BATCH) -> int:
        """Embed memories stored while the embedding provider was unavailable."""
        if self._index is None:
            return 0
        where = RecordFilter(types=[str(self.type)], embedded=False, alive_at=self._clock.now())
        pending = [
            to_item(r) for r in await self._call(self.repository.query(where, oldest_first=True, limit=limit))
        ]
        done = await self._index.index(pending)
        for memory_id in done:
            await self._call(self.repository.update(memory_id, {"embedded": True}))
        return len(done)

    # -- Internals -------------------------------------------------------------------------------

    async def _embed(self, item: MemoryItem) -> MemoryItem:
        if self._index is None:
            return item
        if item.id in await self._index.index([item]):
            await self._call(self.repository.update(item.id, {"embedded": True}))
            await self.embed_pending()  # the provider works again: catch up
            return item.model_copy(update={"embedded": True})
        return item

    async def _supersede(self, record: MemoryRecord) -> None:
        where = RecordFilter(
            types=[str(self.type)],
            scopes=[record.scope],
            kinds=[str(MemoryKind.DECISION)],
            include_superseded=False,
        )
        for older in await self._call(self.repository.query(where)):
            if older.id != record.id and older.metadata.get("subject") == record.metadata.get("subject"):
                await self._call(self.repository.update(older.id, {"superseded_by": record.id}))

    async def _enforce_capacity(self, scope: str) -> None:
        if self.capacity is None:
            return
        living = await self._call(
            self.repository.query(RecordFilter(types=[str(self.type)], scopes=[scope]), oldest_first=True)
        )
        overflow = [r.id for r in living[: max(0, len(living) - self.capacity)]]
        if overflow:
            await self.delete_many(overflow)

    def _expired(self, record: MemoryRecord) -> bool:
        return record.expires_at is not None and record.expires_at <= self._clock.now()

    def _redact(self, text: str) -> tuple[str, int]:
        return self._redactor.redact(text)

    @staticmethod
    async def _call(operation: Any) -> Any:
        try:
            return await operation
        except MemoryStorageError as exc:
            raise MemoryStorageUnavailable(f"The memory storage failed: {exc}") from exc


MemoryTypeClass = type[BaseMemoryStore]
__all__ = ["DEFAULT_IMPORTANCE", "BaseMemoryStore", "MemoryType", "MemoryTypeClass"]
