"""In-memory vector store (numpy): no dependency, no persistence. Used by tests and as a fallback."""

import asyncio
from collections.abc import Sequence

import numpy as np

from app.providers.vectorstore.base import (
    Metadata,
    MetadataFilter,
    MetadataValue,
    VectorHit,
    VectorRecord,
    VectorStore,
    VectorStoreError,
    keyword_score,
    rank_keyword_hits,
)


class MemoryVectorStore(VectorStore):
    name = "memory"

    def __init__(self) -> None:
        self._collections: dict[str, tuple[int, dict[str, VectorRecord]]] = {}
        self._lock = asyncio.Lock()

    async def ensure(self, collection: str, dimension: int) -> None:
        async with self._lock:
            current = self._collections.get(collection)
            if current is None:
                self._collections[collection] = (dimension, {})
            elif current[0] != dimension:
                raise VectorStoreError(
                    f"Collection {collection!r} has dimension {current[0]}, not {dimension}"
                )

    async def exists(self, collection: str) -> bool:
        return collection in self._collections

    async def upsert(self, collection: str, records: Sequence[VectorRecord]) -> None:
        dimension, stored = self._get(collection)
        for record in records:
            if len(record.vector) != dimension:
                raise VectorStoreError(
                    f"Vector of dimension {len(record.vector)} in a {dimension}-d collection"
                )
            stored[record.id] = record

    async def set_metadata(self, collection: str, ids: Sequence[str], values: Metadata) -> None:
        _, stored = self._get(collection)
        for record_id in ids:
            record = stored.get(record_id)
            if record is not None:
                stored[record_id] = VectorRecord(
                    record.id, record.vector, record.text, {**record.metadata, **values}
                )

    async def delete(self, collection: str, ids: Sequence[str]) -> None:
        _, stored = self._get(collection)
        for record_id in ids:
            stored.pop(record_id, None)

    async def search(
        self, collection: str, vector: Sequence[float], k: int, where: MetadataFilter | None = None
    ) -> list[VectorHit]:
        _, stored = self._get(collection)
        records = [r for r in stored.values() if where is None or where.matches(r.metadata)]
        if not records:
            return []
        matrix = np.array([r.vector for r in records], dtype=np.float64)
        query = np.array(vector, dtype=np.float64)
        norms = np.linalg.norm(matrix, axis=1) * (np.linalg.norm(query) or 1.0)
        scores = matrix @ query / np.where(norms == 0, 1.0, norms)
        order = sorted(range(len(records)), key=lambda i: (-scores[i], records[i].id))[:k]
        return [
            VectorHit(records[i].id, records[i].text, records[i].metadata, float(scores[i])) for i in order
        ]

    async def keyword_search(
        self, collection: str, terms: Sequence[str], k: int, where: MetadataFilter | None = None
    ) -> list[VectorHit]:
        _, stored = self._get(collection)
        hits = [
            VectorHit(r.id, r.text, r.metadata, keyword_score(r.text, terms))
            for r in stored.values()
            if where is None or where.matches(r.metadata)
        ]
        return rank_keyword_hits(hits, k)

    async def values(self, collection: str, key: str, value: str) -> dict[str, str]:
        _, stored = self._get(collection)
        return {str(r.metadata[key]): str(r.metadata[value]) for r in stored.values() if key in r.metadata}

    async def ids_where(self, collection: str, key: str, value: MetadataValue) -> set[str]:
        _, stored = self._get(collection)
        return {r.id for r in stored.values() if r.metadata.get(key) == value}

    async def existing(self, collection: str, ids: Sequence[str]) -> set[str]:
        _, stored = self._get(collection)
        return {i for i in ids if i in stored}

    async def count(self, collection: str) -> int:
        return len(self._get(collection)[1]) if collection in self._collections else 0

    async def drop(self, collection: str) -> None:
        self._collections.pop(collection, None)

    def _get(self, collection: str) -> tuple[int, dict[str, VectorRecord]]:
        found = self._collections.get(collection)
        if found is None:
            raise VectorStoreError(f"Collection {collection!r} does not exist")
        return found
