"""Semantic index of memories: the shared embedding service and vector store of the providers layer.

One collection per (memory type, embedding model): ``mem_<type>_<model>``, separate from knowledge
indexes. Scope and kind are metadata, so recall filters apply. Indexing is best effort: when the
embedding provider is down, memories are still stored (``embedded=false``) and keyword recall works.
"""

import re
from collections.abc import Sequence

from app.memory.schemas import MemoryItem, MemoryKind, MemoryType
from app.memory.store import SemanticUnavailable
from app.providers.embeddings import EmbeddingProviderError, EmbeddingService
from app.providers.vectorstore import MetadataFilter, VectorRecord, VectorStore, VectorStoreError


class VectorSemanticIndex:
    def __init__(self, embeddings: EmbeddingService, store: VectorStore) -> None:
        self._embeddings = embeddings
        self._store = store

    def collection(self, memory_type: MemoryType) -> str:
        model = re.sub(r"[^a-z0-9]+", "-", self._embeddings.identity.lower()).strip("-")[:40]
        return f"mem_{memory_type.value.replace('_', '-')}_{model}"

    async def index(self, items: Sequence[MemoryItem]) -> set[str]:
        embedded: set[str] = set()
        by_type: dict[MemoryType, list[MemoryItem]] = {}
        for item in items:
            by_type.setdefault(item.type, []).append(item)
        for memory_type, group in by_type.items():
            try:
                vectors = await self._embeddings.embed_documents([i.content for i in group])
                collection = self.collection(memory_type)
                await self._store.ensure(collection, len(vectors[0]))
                await self._store.upsert(
                    collection,
                    [
                        VectorRecord(i.id, v, i.content, {"scope": i.scope, "kind": str(i.kind)})
                        for i, v in zip(group, vectors, strict=True)
                    ],
                )
            except (EmbeddingProviderError, VectorStoreError):
                continue  # best effort: the memory stays pending (embedded=false)
            embedded.update(i.id for i in group)
        return embedded

    async def search(
        self,
        text: str,
        types: Sequence[MemoryType],
        scopes: Sequence[str],
        kinds: Sequence[MemoryKind],
        k: int,
    ) -> list[tuple[str, float]]:
        try:
            vector = await self._embeddings.embed_query(text)
        except EmbeddingProviderError as exc:
            raise SemanticUnavailable(str(exc)) from exc
        where = MetadataFilter(
            any_of={
                **({"scope": list(scopes)} if scopes else {}),
                **({"kind": [str(kind) for kind in kinds]} if kinds else {}),
            }
        )
        found: list[tuple[str, float]] = []
        try:
            for memory_type in types:
                collection = self.collection(memory_type)
                if await self._store.exists(collection):
                    hits = await self._store.search(collection, vector, k, where or None)
                    found += [(h.id, max(0.0, min(1.0, h.score))) for h in hits]
        except VectorStoreError as exc:
            raise SemanticUnavailable(str(exc)) from exc
        return sorted(found, key=lambda pair: -pair[1])[:k]

    async def remove(self, ids: Sequence[str], memory_type: MemoryType) -> None:
        collection = self.collection(memory_type)
        try:
            if ids and await self._store.exists(collection):
                await self._store.delete(collection, list(ids))
        except VectorStoreError:
            pass  # an orphan vector is harmless: recall only returns living memories
