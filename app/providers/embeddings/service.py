"""The embedding service: how an engine gets vectors, whatever the provider. Shared by the knowledge and
memory engines (it lives here, in the lowest shared layer).

It batches texts, limits concurrent calls, normalises vectors to unit length (so cosine similarity is
a dot product in every store), checks they all have the same dimension, and caches query vectors.
``computed`` counts the texts actually sent to the provider: an unchanged re-index must keep it at 0.
"""

import asyncio
import math
from collections import OrderedDict
from collections.abc import Hashable, Sequence

from app.providers.embeddings.base import EmbeddingProvider, EmbeddingProviderError, Vector


class EmbeddingError(EmbeddingProviderError):
    """Embedding failed (provider error, empty vector, inconsistent dimensions)."""


class QueryCache:
    """A small LRU of query vectors."""

    def __init__(self, max_entries: int = 512) -> None:
        self._max_entries = max_entries
        self._entries: OrderedDict[Hashable, Vector] = OrderedDict()

    def get(self, key: Hashable) -> Vector | None:
        value = self._entries.get(key)
        if value is not None:
            self._entries.move_to_end(key)
        return value

    def put(self, key: Hashable, value: Vector) -> None:
        self._entries[key] = value
        self._entries.move_to_end(key)
        while len(self._entries) > self._max_entries:
            self._entries.popitem(last=False)


class EmbeddingService:
    def __init__(
        self,
        provider: EmbeddingProvider,
        *,
        batch_size: int = 32,
        concurrency: int = 2,
        query_cache: QueryCache | None = None,
    ) -> None:
        self._provider = provider
        self._batch_size = batch_size
        self._semaphore = asyncio.Semaphore(concurrency)
        self._queries = query_cache or QueryCache()
        self.computed = 0

    @property
    def identity(self) -> str:
        """``provider:model``: vectors of different identities are never mixed in one index."""
        return f"{self._provider.name}:{self._provider.model}"

    async def embed_documents(self, texts: Sequence[str]) -> list[Vector]:
        if not texts:
            return []
        batches = [list(texts[i : i + self._batch_size]) for i in range(0, len(texts), self._batch_size)]
        results = await asyncio.gather(*(self._batch(batch) for batch in batches))
        vectors = [vector for batch in results for vector in batch]
        if len({len(v) for v in vectors}) > 1:
            raise EmbeddingError(f"{self.identity} returned vectors of different dimensions")
        return vectors

    async def embed_query(self, text: str) -> Vector:
        cached = self._queries.get((self.identity, text))
        if cached is not None:
            return cached
        try:
            vector = _normalise(await self._provider.embed_query(text))
        except EmbeddingProviderError as exc:
            raise EmbeddingError(str(exc)) from exc
        self._queries.put((self.identity, text), vector)
        return vector

    async def _batch(self, texts: list[str]) -> list[Vector]:
        async with self._semaphore:
            try:
                vectors = await self._provider.embed_documents(texts)
            except EmbeddingProviderError as exc:
                raise EmbeddingError(str(exc)) from exc
        self.computed += len(texts)
        return [_normalise(v) for v in vectors]


def _normalise(vector: Sequence[float]) -> Vector:
    norm = math.sqrt(sum(x * x for x in vector))
    if norm == 0:
        raise EmbeddingError("The embedding provider returned an empty vector")
    return [x / norm for x in vector]
