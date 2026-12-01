"""Qdrant vector store: local mode on disk (default) or a Qdrant server (``KNOWLEDGE_QDRANT_URL``).

Install with ``uv sync --extra qdrant``. Qdrant point ids must be UUIDs, so each record's id is
converted (and kept in the payload). The chunk text has a full-text payload index (word tokenizer,
lowercase; on a Qdrant server — local mode matches text without it) used to fetch keyword candidates,
then scored with :func:`keyword_score` like every store.
Prefix filters are applied after the search.
"""

import asyncio
import uuid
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
)

T = TypeVar("T")
ID_KEY, TEXT_KEY = "_id", "_text"
KEYWORD_CANDIDATES = 500
SCROLL_PAGE = 1000


class QdrantVectorStore(VectorStore):
    name = "qdrant"

    def __init__(self, directory: Path, *, url: str | None = None) -> None:
        try:
            from qdrant_client import QdrantClient, models
        except ImportError as exc:
            raise VectorStoreError("qdrant-client is not installed: run `uv sync --extra qdrant`") from exc
        self._models = models
        self._remote = bool(url)
        if url:
            self._client = QdrantClient(url=url)
        else:
            directory = directory.expanduser()
            directory.mkdir(parents=True, exist_ok=True, mode=0o700)
            directory.chmod(0o700)  # the index holds copies of project text: owner only
            self._client = QdrantClient(path=str(directory))
        self._lock = asyncio.Lock()

    async def ensure(self, collection: str, dimension: int) -> None:
        models = self._models

        def run() -> None:
            if self._client.collection_exists(collection):
                size = self._client.get_collection(collection).config.params.vectors.size  # type: ignore[union-attr]
                if size != dimension:
                    raise VectorStoreError(f"Collection {collection!r} has dimension {size}, not {dimension}")
                return
            self._client.create_collection(
                collection,
                vectors_config=models.VectorParams(size=dimension, distance=models.Distance.COSINE),
            )
            if not self._remote:
                return  # local mode matches text without an index (and ignores payload indexes)
            self._client.create_payload_index(
                collection,
                TEXT_KEY,
                field_schema=models.TextIndexParams(
                    type=models.TextIndexType.TEXT, tokenizer=models.TokenizerType.WORD, lowercase=True
                ),
            )

        await self._run(run)

    async def exists(self, collection: str) -> bool:
        return await self._run(lambda: self._client.collection_exists(collection))

    async def upsert(self, collection: str, records: Sequence[VectorRecord]) -> None:
        if not records:
            return
        points = [
            self._models.PointStruct(
                id=_point_id(r.id), vector=r.vector, payload={**r.metadata, ID_KEY: r.id, TEXT_KEY: r.text}
            )
            for r in records
        ]
        await self._run(lambda: self._client.upsert(collection, points=points))

    async def set_metadata(self, collection: str, ids: Sequence[str], values: Metadata) -> None:
        if ids:
            selector = self._models.PointIdsList(points=[_point_id(i) for i in ids])
            await self._run(
                lambda: self._client.set_payload(collection, payload=dict(values), points=selector)
            )

    async def delete(self, collection: str, ids: Sequence[str]) -> None:
        if ids:
            selector = self._models.PointIdsList(points=[_point_id(i) for i in ids])
            await self._run(lambda: self._client.delete(collection, points_selector=selector))

    async def search(
        self, collection: str, vector: Sequence[float], k: int, where: MetadataFilter | None = None
    ) -> list[VectorHit]:
        wanted = k * CANDIDATES if where is not None and where.prefix else k

        def run() -> list[VectorHit]:
            result = self._client.query_points(
                collection,
                query=list(vector),
                limit=wanted,
                query_filter=self._filter(where),
                with_payload=True,
            )
            hits = [_hit(p.payload, p.score) for p in result.points]
            return [h for h in hits if where is None or where.matches(h.metadata)][:k]

        return await self._run(run)

    async def keyword_search(
        self, collection: str, terms: Sequence[str], k: int, where: MetadataFilter | None = None
    ) -> list[VectorHit]:
        if not terms:
            return []
        models = self._models

        def run() -> list[VectorHit]:
            text_filter = models.Filter(
                should=[
                    models.FieldCondition(key=TEXT_KEY, match=models.MatchText(text=t.lower())) for t in terms
                ],
                must=self._conditions(where),
            )
            points, _ = self._client.scroll(
                collection, scroll_filter=text_filter, limit=KEYWORD_CANDIDATES, with_payload=True
            )
            hits = [_hit(p.payload, 0.0) for p in points]
            scored = [VectorHit(h.id, h.text, h.metadata, keyword_score(h.text, terms)) for h in hits]
            return rank_keyword_hits([h for h in scored if where is None or where.matches(h.metadata)], k)

        return await self._run(run)

    async def values(self, collection: str, key: str, value: str) -> dict[str, str]:
        return {
            str(p[key]): str(p.get(value, "")) for p in await self._payloads(collection, None) if key in p
        }

    async def ids_where(self, collection: str, key: str, value: MetadataValue) -> set[str]:
        flt = self._models.Filter(
            must=[self._models.FieldCondition(key=key, match=self._models.MatchValue(value=value))]
        )
        return {str(p[ID_KEY]) for p in await self._payloads(collection, flt)}

    async def existing(self, collection: str, ids: Sequence[str]) -> set[str]:
        if not ids:
            return set()
        points = await self._run(
            lambda: self._client.retrieve(collection, ids=[_point_id(i) for i in ids], with_payload=[ID_KEY])
        )
        return {str((p.payload or {})[ID_KEY]) for p in points}

    async def count(self, collection: str) -> int:
        if not await self.exists(collection):
            return 0
        return await self._run(lambda: self._client.count(collection, exact=True).count)

    async def drop(self, collection: str) -> None:
        if await self.exists(collection):
            await self._run(lambda: self._client.delete_collection(collection))

    # -- Internals -------------------------------------------------------------------------------

    async def _payloads(self, collection: str, flt: Any) -> list[dict[str, Any]]:
        def run() -> list[dict[str, Any]]:
            payloads: list[dict[str, Any]] = []
            offset = None
            while True:
                points, offset = self._client.scroll(
                    collection, scroll_filter=flt, limit=SCROLL_PAGE, offset=offset, with_payload=True
                )
                payloads += [dict(p.payload or {}) for p in points]
                if offset is None:
                    return payloads

        return await self._run(run)

    def _conditions(self, where: MetadataFilter | None) -> list[Any]:
        if where is None:
            return []
        models = self._models
        conditions: list[Any] = [
            models.FieldCondition(key=k, match=models.MatchValue(value=v)) for k, v in where.equals.items()
        ]
        conditions += [
            models.FieldCondition(key=k, match=models.MatchAny(any=list(v))) for k, v in where.any_of.items()
        ]
        return conditions

    def _filter(self, where: MetadataFilter | None) -> Any:
        conditions = self._conditions(where)
        return self._models.Filter(must=conditions) if conditions else None

    async def _run(self, operation: Callable[[], T]) -> T:
        async with self._lock:  # local mode is not safe for concurrent calls
            try:
                return await asyncio.to_thread(operation)
            except VectorStoreError:
                raise
            except Exception as exc:
                raise VectorStoreError(f"Qdrant failed: {exc}") from exc


def _point_id(record_id: str) -> str:
    """A stable UUID for any record id (Qdrant accepts only UUIDs and integers)."""
    return str(uuid.uuid5(uuid.NAMESPACE_URL, record_id))


def _hit(payload: Any, score: float) -> VectorHit:
    payload = dict(payload or {})
    record_id = str(payload.pop(ID_KEY, ""))
    text = str(payload.pop(TEXT_KEY, ""))
    metadata: Metadata = {k: v for k, v in payload.items() if isinstance(v, str | int | float | bool)}
    return VectorHit(record_id, text, metadata, float(score))
