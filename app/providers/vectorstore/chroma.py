"""ChromaDB vector store (default): embedded, persisted on disk, no server.

Install with ``uv sync --extra chroma``. Collections use cosine distance; their vector dimension is
kept in the collection metadata. Chroma's ``$contains`` is case-sensitive, so keyword candidates are
fetched with case variants of each term, then scored with :func:`keyword_score` like every store.
Prefix filters are applied after the search (Chroma has no "starts with" operator).
"""

import asyncio
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any, TypeVar

from app.providers.vectorstore.base import (
    CANDIDATES,
    Metadata,
    MetadataFilter,
    MetadataValue,
    VectorHit,
    VectorRecord,
    VectorStore,
    VectorStoreError,
    keyword_score,
    rank_keyword_hits,
    term_variants,
)

T = TypeVar("T")
KEYWORD_CANDIDATES = 500


class ChromaVectorStore(VectorStore):
    name = "chroma"

    def __init__(self, directory: Path) -> None:
        try:
            import chromadb
            from chromadb.config import Settings as ChromaSettings
        except ImportError as exc:
            raise VectorStoreError("chromadb is not installed: run `uv sync --extra chroma`") from exc
        directory = directory.expanduser()
        directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        directory.chmod(0o700)  # the index holds copies of project text: owner only
        self._client = chromadb.PersistentClient(
            path=str(directory), settings=ChromaSettings(anonymized_telemetry=False)
        )
        self._lock = asyncio.Lock()

    async def ensure(self, collection: str, dimension: int) -> None:
        def run() -> None:
            existing = self._client.get_or_create_collection(
                collection, configuration={"hnsw": {"space": "cosine"}}, metadata={"dimension": dimension}
            )
            stored = (existing.metadata or {}).get("dimension")
            if stored is not None and stored != dimension:
                raise VectorStoreError(f"Collection {collection!r} has dimension {stored}, not {dimension}")

        await self._run(run)

    async def exists(self, collection: str) -> bool:
        return await self._run(lambda: collection in [c.name for c in self._client.list_collections()])

    async def upsert(self, collection: str, records: Sequence[VectorRecord]) -> None:
        if not records:
            return
        await self._run(
            lambda: self._collection(collection).upsert(
                ids=[r.id for r in records],
                embeddings=[r.vector for r in records],
                documents=[r.text for r in records],
                metadatas=[dict(r.metadata) for r in records],
            )
        )

    async def set_metadata(self, collection: str, ids: Sequence[str], values: Metadata) -> None:
        if not ids:
            return

        def run() -> None:
            target = self._collection(collection)
            found = target.get(ids=list(ids), include=["metadatas"])
            merged = [{**_metadata(m), **values} for m in (found["metadatas"] or [])]
            if found["ids"]:
                target.update(ids=found["ids"], metadatas=merged)

        await self._run(run)

    async def delete(self, collection: str, ids: Sequence[str]) -> None:
        if ids:
            await self._run(lambda: self._collection(collection).delete(ids=list(ids)))

    async def search(
        self, collection: str, vector: Sequence[float], k: int, where: MetadataFilter | None = None
    ) -> list[VectorHit]:
        def run() -> list[VectorHit]:
            target = self._collection(collection)
            size = target.count()
            if size == 0:
                return []
            wanted = k * CANDIDATES if where is not None and where.prefix else k
            result = target.query(
                query_embeddings=[list(vector)],
                n_results=min(wanted, size),
                where=_where(where),
                include=["documents", "metadatas", "distances"],
            )
            hits = [
                VectorHit(i, d or "", _metadata(m), 1.0 - float(dist))
                for i, d, m, dist in zip(
                    result["ids"][0],
                    (result["documents"] or [[]])[0],
                    (result["metadatas"] or [[]])[0],
                    (result["distances"] or [[]])[0],
                    strict=True,
                )
            ]
            return [h for h in hits if where is None or where.matches(h.metadata)][:k]

        return await self._run(run)

    async def keyword_search(
        self, collection: str, terms: Sequence[str], k: int, where: MetadataFilter | None = None
    ) -> list[VectorHit]:
        if not terms:
            return []

        def run() -> list[VectorHit]:
            contains: list[dict[str, Any]] = [{"$contains": t} for t in term_variants(terms)]
            document_filter = contains[0] if len(contains) == 1 else {"$or": contains}
            found = self._collection(collection).get(
                where=_where(where),
                where_document=document_filter,
                include=["documents", "metadatas"],
                limit=KEYWORD_CANDIDATES,
            )
            hits = [
                VectorHit(i, d or "", _metadata(m), keyword_score(d or "", terms))
                for i, d, m in zip(
                    found["ids"], found["documents"] or [], found["metadatas"] or [], strict=True
                )
            ]
            return rank_keyword_hits([h for h in hits if where is None or where.matches(h.metadata)], k)

        return await self._run(run)

    async def values(self, collection: str, key: str, value: str) -> dict[str, str]:
        def run() -> dict[str, str]:
            found = self._collection(collection).get(include=["metadatas"])
            return {
                str(m[key]): str(m.get(value, ""))
                for m in (found["metadatas"] or [])
                if m is not None and key in m
            }

        return await self._run(run)

    async def ids_where(self, collection: str, key: str, value: MetadataValue) -> set[str]:
        return await self._run(
            lambda: set(self._collection(collection).get(where={key: value}, include=[])["ids"])
        )

    async def existing(self, collection: str, ids: Sequence[str]) -> set[str]:
        if not ids:
            return set()
        return await self._run(
            lambda: set(self._collection(collection).get(ids=list(ids), include=[])["ids"])
        )

    async def count(self, collection: str) -> int:
        if not await self.exists(collection):
            return 0
        return await self._run(lambda: self._collection(collection).count())

    async def drop(self, collection: str) -> None:
        if await self.exists(collection):
            await self._run(lambda: self._client.delete_collection(collection))

    def _collection(self, collection: str) -> Any:
        try:
            return self._client.get_collection(collection)
        except Exception as exc:  # chromadb raises its own NotFoundError
            raise VectorStoreError(f"Collection {collection!r} does not exist") from exc

    async def _run(self, operation: Callable[[], T]) -> T:
        async with self._lock:  # one SDK call at a time on the shared client
            try:
                return await asyncio.to_thread(operation)
            except VectorStoreError:
                raise
            except Exception as exc:
                raise VectorStoreError(f"Chroma failed: {exc}") from exc


def _where(where: MetadataFilter | None) -> dict[str, Any] | None:
    if where is None:
        return None
    conditions: list[dict[str, Any]] = [{k: v} for k, v in where.equals.items()]
    conditions += [{k: {"$in": list(v)}} for k, v in where.any_of.items()]
    if not conditions:
        return None
    return conditions[0] if len(conditions) == 1 else {"$and": conditions}


def _metadata(raw: Any) -> Metadata:
    return {str(k): v for k, v in (raw or {}).items() if isinstance(v, str | int | float | bool)}
