"""The common interface of every memory type, and the ports the stores depend on.

:class:`MemoryStore` is what the sprint asks every memory type to implement: store, retrieve, update,
delete, search, summarize (and list). :class:`SemanticIndex` and :class:`Summarizer` are ports: the engine
depends on them, the composition root plugs the implementations (vectors from the knowledge providers,
the LLM).
"""

from abc import ABC, abstractmethod
from collections.abc import Sequence
from dataclasses import dataclass
from typing import ClassVar, Protocol

from app.memory.schemas import (
    MemoryItem,
    MemoryKind,
    MemoryPatch,
    MemoryQuery,
    MemoryType,
    NewMemory,
    RecallResult,
    Summary,
    SummaryMethod,
)


class MemoryStore(ABC):
    type: ClassVar[MemoryType]

    @abstractmethod
    async def store(self, new: NewMemory, scope: str) -> MemoryItem: ...

    @abstractmethod
    async def retrieve(self, memory_id: str) -> MemoryItem: ...

    @abstractmethod
    async def update(self, memory_id: str, patch: MemoryPatch) -> MemoryItem: ...

    @abstractmethod
    async def delete(self, memory_id: str) -> None: ...

    @abstractmethod
    async def search(self, query: MemoryQuery) -> RecallResult: ...

    @abstractmethod
    async def summarize(self, scope: str) -> Summary: ...

    @abstractmethod
    async def list(
        self, scope: str, *, kinds: Sequence[MemoryKind] = (), limit: int | None = None
    ) -> list[MemoryItem]: ...


class SemanticIndex(Protocol):
    async def index(self, items: Sequence[MemoryItem]) -> set[str]:
        """Embed and store ``items``; return the ids actually embedded (best effort: never raises)."""
        ...

    async def search(
        self,
        text: str,
        types: Sequence[MemoryType],
        scopes: Sequence[str],
        kinds: Sequence[MemoryKind],
        k: int,
    ) -> list[tuple[str, float]]:
        """``(memory id, similarity 0..1)``, best first. Raises ``SemanticUnavailable`` when it cannot."""
        ...

    async def remove(self, ids: Sequence[str], memory_type: MemoryType) -> None: ...


class SemanticUnavailable(Exception):
    """Semantic recall is not possible right now (embedding provider down): keyword recall continues."""


@dataclass(frozen=True)
class SummaryText:
    text: str
    method: SummaryMethod
    warnings: tuple[str, ...] = ()


class Summarizer(Protocol):
    async def summarize(self, items: Sequence[MemoryItem], previous: str | None = None) -> SummaryText:
        """A summary of ``items`` (continuing ``previous`` when given)."""
        ...
