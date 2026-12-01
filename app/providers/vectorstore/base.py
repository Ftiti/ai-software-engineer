"""Vector stores: where chunk vectors live, behind one interface.

The knowledge engine only knows :class:`VectorStore`. Chroma (default), Qdrant and an in-memory store
implement it; each stores records ``(id, vector, text, metadata)`` in named collections and answers
semantic searches (cosine similarity) and keyword searches (scored the same way by every store with
:func:`keyword_score`, so results do not depend on the store). Metadata filters use the small neutral
language of :class:`MetadataFilter`, which each store translates.

Collection names must be 3-63 characters from ``[a-z0-9_-]``, starting and ending with a letter or
digit (the strictest rule among the supported stores).
"""

import re
from abc import ABC, abstractmethod
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import ClassVar

MetadataValue = str | int | float | bool
Metadata = dict[str, MetadataValue]
CANDIDATES = 4  # filters applied after the search fetch this many times more candidates


class VectorStoreError(RuntimeError):
    """The store is unavailable, misconfigured, or a collection does not match."""


@dataclass(frozen=True)
class VectorRecord:
    id: str
    vector: list[float]
    text: str
    metadata: Metadata


@dataclass(frozen=True)
class VectorHit:
    id: str
    text: str
    metadata: Metadata
    score: float


@dataclass(frozen=True)
class MetadataFilter:
    """``equals``: key == value; ``any_of``: key in values;
    ``prefix``: str(metadata[key]) starts with value."""

    equals: Mapping[str, MetadataValue] = field(default_factory=dict)
    any_of: Mapping[str, Sequence[MetadataValue]] = field(default_factory=dict)
    prefix: tuple[str, str] | None = None

    def __bool__(self) -> bool:
        return bool(self.equals or self.any_of or self.prefix)

    def matches(self, metadata: Mapping[str, MetadataValue]) -> bool:
        if any(metadata.get(k) != v for k, v in self.equals.items()):
            return False
        if any(metadata.get(k) not in values for k, values in self.any_of.items()):
            return False
        if self.prefix is not None:
            key, value = self.prefix
            if not str(metadata.get(key, "")).startswith(value):
                return False
        return True


_WORD = re.compile(r"\w+")


def keyword_score(text: str, terms: Sequence[str]) -> float:
    """Share of the query terms found in ``text`` (case-insensitive), plus a small frequency bonus;
    0 when no term occurs."""
    if not terms:
        return 0.0
    words = [w.lower() for w in _WORD.findall(text)]
    lowered = text.lower()
    found = [t for t in terms if t.lower() in lowered]
    if not found:
        return 0.0
    occurrences = sum(words.count(t.lower()) for t in found)
    return round(len(found) / len(terms) + min(occurrences, 10) * 0.01, 4)


class VectorStore(ABC):
    name: ClassVar[str]

    @abstractmethod
    async def ensure(self, collection: str, dimension: int) -> None:
        """Create the collection if needed; raise ``VectorStoreError`` if it exists with another dimension."""

    @abstractmethod
    async def exists(self, collection: str) -> bool: ...

    @abstractmethod
    async def upsert(self, collection: str, records: Sequence[VectorRecord]) -> None: ...

    @abstractmethod
    async def set_metadata(self, collection: str, ids: Sequence[str], values: Metadata) -> None:
        """Update metadata keys of existing records, keeping their vectors (no re-embedding)."""

    @abstractmethod
    async def delete(self, collection: str, ids: Sequence[str]) -> None: ...

    @abstractmethod
    async def search(
        self, collection: str, vector: Sequence[float], k: int, where: MetadataFilter | None = None
    ) -> list[VectorHit]:
        """The ``k`` records most similar to ``vector`` (cosine similarity, best first)."""

    @abstractmethod
    async def keyword_search(
        self, collection: str, terms: Sequence[str], k: int, where: MetadataFilter | None = None
    ) -> list[VectorHit]:
        """The ``k`` records whose text best matches ``terms`` (:func:`keyword_score`, best first)."""

    @abstractmethod
    async def values(self, collection: str, key: str, value: str) -> dict[str, str]:
        """``{metadata[key]: metadata[value]}`` over every record (e.g. path -> document hash)."""

    @abstractmethod
    async def ids_where(self, collection: str, key: str, value: MetadataValue) -> set[str]:
        """Ids of the records whose ``metadata[key] == value``."""

    @abstractmethod
    async def existing(self, collection: str, ids: Sequence[str]) -> set[str]:
        """The subset of ``ids`` present in the collection."""

    @abstractmethod
    async def count(self, collection: str) -> int: ...

    @abstractmethod
    async def drop(self, collection: str) -> None:
        """Delete the collection and everything in it (no error if absent)."""


def rank_keyword_hits(hits: Sequence[VectorHit], k: int) -> list[VectorHit]:
    return sorted((h for h in hits if h.score > 0), key=lambda h: (-h.score, h.id))[:k]


def term_variants(terms: Sequence[str]) -> list[str]:
    """Case variants for stores whose text match is case-sensitive."""
    return list(dict.fromkeys(v for t in terms for v in (t, t.lower(), t.capitalize(), t.upper())))
