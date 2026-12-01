"""Recall: the memories most relevant to a query, ranked and explained.

Candidates come from keyword search (full-text, bm25) and semantic search (embeddings), both
restricted by the query's filters, living memories only. Each candidate is scored::

    score = w_semantic·semantic + w_keyword·keyword + w_recency·recency + w_importance·importance

* keyword: bm25 normalised to 0..1 among the candidates;
* recency: ``0.5 ** (age / half-life)``, the half-life depending on the memory type;
* superseded memories (only when asked for) count for 30%.

Every hit lists the parts of its score. When the embedding provider is down, recall continues on
keywords, with a warning; semantic neighbours below ``MIN_SIMILARITY`` are ignored. With no text,
the most recent and important memories are returned.
"""

from collections.abc import Mapping, Sequence
from datetime import datetime, timedelta

from app.memory.cache import RecallCache
from app.memory.clock import Clock
from app.memory.exceptions import MemoryStorageUnavailable
from app.memory.schemas import MemoryHit, MemoryItem, MemoryQuery, MemoryType, RecallResult
from app.memory.store import SemanticIndex, SemanticUnavailable
from app.providers.memorystore import MemoryRecord, MemoryRepository, MemoryStorageError, RecordFilter

CANDIDATE_FACTOR = 4
SUPERSEDED_FACTOR = 0.3
MIN_SIMILARITY = 0.2  # below this, a semantic neighbour is noise, not a candidate
DEFAULT_WEIGHTS = {"semantic": 0.45, "keyword": 0.25, "recency": 0.15, "importance": 0.15}
HALF_LIVES: dict[MemoryType, timedelta] = {
    MemoryType.WORKING: timedelta(hours=1),
    MemoryType.CONVERSATION: timedelta(days=1),
    MemoryType.SESSION: timedelta(days=3),
    MemoryType.PROJECT: timedelta(days=90),
    MemoryType.LONG_TERM: timedelta(days=365),
}


def to_item(record: MemoryRecord) -> MemoryItem:
    return MemoryItem(
        id=record.id,
        type=MemoryType(record.type),
        scope=record.scope,
        kind=record.kind,
        content=record.content,
        role=record.role,
        tags=list(record.tags),
        metadata=dict(record.metadata),
        importance=record.importance,
        created_at=record.created_at,
        updated_at=record.updated_at,
        expires_at=record.expires_at,
        superseded_by=record.superseded_by,
        embedded=record.embedded,
    )


class MemoryRetriever:
    def __init__(
        self,
        repositories: Mapping[MemoryType, MemoryRepository],
        clock: Clock,
        *,
        index: SemanticIndex | None = None,
        weights: Mapping[str, float] | None = None,
        cache: RecallCache | None = None,
        default_k: int = 8,
    ) -> None:
        self._repositories = repositories
        self._clock = clock
        self._index = index
        self._weights = {**DEFAULT_WEIGHTS, **(weights or {})}
        self._cache = cache
        self._default_k = default_k

    async def recall(self, query: MemoryQuery) -> RecallResult:
        key = query.model_dump_json()
        if self._cache is not None and (cached := self._cache.get(key)) is not None:
            return cached
        k = query.k or self._default_k
        types = list(query.types) or list(self._repositories)
        now = self._clock.now()
        where = RecordFilter(
            types=[str(t) for t in types],
            scopes=query.scopes,
            kinds=[str(kind) for kind in query.kinds],
            tags=query.tags,
            since=query.since,
            until=query.until,
            alive_at=now,
            include_superseded=query.include_superseded,
        )
        warnings: list[str] = []  # transient problems: the result is not cached
        notes: list[str] = []  # permanent configuration notes
        records: dict[str, MemoryRecord] = {}
        keyword: dict[str, float] = {}
        semantic: dict[str, float] = {}
        try:
            for repository in self._unique(types):
                if query.text.strip():
                    for record, score in await repository.keyword(query.text, where, k * CANDIDATE_FACTOR):
                        records[record.id] = record
                        keyword[record.id] = score
                else:
                    for record in await repository.query(where, limit=k * CANDIDATE_FACTOR):
                        records[record.id] = record
            if query.text.strip() and self._index is None:
                notes.append("Semantic recall is disabled (MEMORY_SEMANTIC=false), keywords only")
            if query.text.strip() and self._index is not None:
                try:
                    found = await self._index.search(
                        query.text, types, query.scopes, query.kinds, k * CANDIDATE_FACTOR
                    )
                except SemanticUnavailable as exc:
                    warnings.append(f"Semantic recall unavailable, keywords only: {exc}")
                    found = []
                semantic = {memory_id: score for memory_id, score in found if score >= MIN_SIMILARITY}
                missing = [i for i in semantic if i not in records]
                for repository in self._unique(types):
                    if missing:
                        for record in await repository.query(_with_ids(where, missing)):
                            records[record.id] = record
        except MemoryStorageError as exc:
            raise MemoryStorageUnavailable(f"The memory storage failed: {exc}") from exc

        best_keyword = max(keyword.values(), default=0.0) or 1.0
        hits = [
            self._hit(
                record,
                semantic.get(record.id),
                keyword.get(record.id, 0.0) / best_keyword,
                now,
                bool(keyword),
            )
            for record in records.values()
            if record.id in keyword or record.id in semantic or not query.text.strip()
        ]
        hits.sort(key=lambda h: (-h.score, -h.item.created_at.timestamp(), h.item.id))
        result = RecallResult(
            query=query.text, hits=hits[:k], total_candidates=len(hits), warnings=notes + warnings
        )
        if self._cache is not None and not warnings:
            self._cache.put(key, result)
        return result

    def _hit(
        self, record: MemoryRecord, semantic: float | None, keyword: float, now: datetime, keyword_used: bool
    ) -> MemoryHit:
        item = to_item(record)
        age = max(timedelta(0), now - item.created_at)
        recency = round(0.5 ** (age / HALF_LIVES[item.type]), 4)
        w = self._weights
        score = w["semantic"] * (semantic or 0.0) + w["keyword"] * keyword + w["recency"] * recency
        score += w["importance"] * item.importance
        reasons = []
        if semantic:
            reasons.append(f"similar meaning ({semantic:.2f})")
        if keyword:
            reasons.append(f"matching words ({keyword:.2f})")
        reasons.append(f"recency {recency:.2f}")
        reasons.append(f"importance {item.importance:.2f}")
        if item.superseded_by:
            score *= SUPERSEDED_FACTOR
            reasons.append(f"superseded by {item.superseded_by}")
        return MemoryHit(
            item=item,
            score=round(score, 4),
            semantic=None if semantic is None else round(semantic, 4),
            keyword=round(keyword, 4) if keyword_used else None,
            recency=recency,
            importance=item.importance,
            reasons=reasons,
        )

    def _unique(self, types: Sequence[MemoryType]) -> list[MemoryRepository]:
        seen: dict[int, MemoryRepository] = {}
        for memory_type in types:
            repository = self._repositories[memory_type]
            seen.setdefault(id(repository), repository)
        return list(seen.values())


def _with_ids(where: RecordFilter, ids: Sequence[str]) -> RecordFilter:
    values = {name: getattr(where, name) for name in where.__dataclass_fields__}
    return RecordFilter(**{**values, "ids": list(ids)})
