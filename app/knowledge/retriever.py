"""Retrieval: answer a query with the most relevant chunks of a collection.

Semantic search finds chunks with the same meaning; keyword search finds exact identifiers and rare
words the embedding may blur ("ToolRegistry", "SIGTERM"). Hybrid (default) runs both on ``4 * k``
candidates and fuses them (:mod:`ranking`). Results are cached per index version.
"""

import re
from collections.abc import Mapping

from app.knowledge.cache import IndexVersions, LRUCache
from app.knowledge.embeddings import KnowledgeEmbeddingService
from app.knowledge.exceptions import VectorStoreUnavailable
from app.knowledge.metadata import END, KIND, LANGUAGE, PATH, SECTION, START, to_filter
from app.knowledge.ranking import Ranked, fuse, rank
from app.knowledge.schemas import DocumentKind, SearchFilters, SearchMode, SearchResponse, SearchResult
from app.providers.vectorstore import VectorHit, VectorStore, VectorStoreError

CANDIDATE_FACTOR = 4
EXCERPT_CHARS = 300
MAX_TERMS = 12
_TOKEN = re.compile(r"[A-Za-z_][\w.-]*\w|\w{2,}")
STOP_WORDS = frozenset(
    [
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "by",
        "can",
        "do",
        "does",
        "for",
        "from",
        "has",
        "have",
        "how",
        "i",
        "in",
        "is",
        "it",
        "of",
        "on",
        "or",
        "the",
        "this",
        "to",
        "use",
        "used",
        "what",
        "when",
        "where",
        "which",
        "who",
        "why",
        "with",
        "le",
        "la",
        "les",
        "un",
        "une",
        "des",
        "du",
        "de",
        "et",
        "est",
        "que",
        "qui",
        "quoi",
        "comment",
        "pour",
        "dans",
        "par",
        "sur",
        "avec",
        "il",
        "elle",
        "ce",
        "cette",
    ]
)


def query_terms(query: str) -> list[str]:
    """Keyword terms of a query: identifiers kept whole, stop words and one-letter words removed."""
    terms = [t.strip(".-") for t in _TOKEN.findall(query)]
    return list(dict.fromkeys(t for t in terms if len(t) > 1 and t.lower() not in STOP_WORDS))[:MAX_TERMS]


class Retriever:
    def __init__(
        self,
        embeddings: KnowledgeEmbeddingService,
        store: VectorStore,
        *,
        versions: IndexVersions,
        min_score: float = 0.0,
        weights: Mapping[str, float] | None = None,
        cache: LRUCache[SearchResponse] | None = None,
    ) -> None:
        self._embeddings = embeddings
        self._store = store
        self._versions = versions
        self._min_score = min_score
        self._weights = weights
        self._cache = cache or LRUCache(256)

    async def search(
        self, collection: str, query: str, k: int, mode: SearchMode, filters: SearchFilters | None
    ) -> SearchResponse:
        key = (
            collection,
            self._versions.get(collection),
            query,
            k,
            mode,
            filters and filters.model_dump_json(),
        )
        cached = self._cache.get(key)
        if cached is not None:
            return cached
        where = to_filter(filters)
        terms = query_terms(query)
        wanted = k * CANDIDATE_FACTOR
        semantic: list[VectorHit] = []
        keyword: list[VectorHit] = []
        try:
            if mode is not SearchMode.KEYWORD:
                vector = await self._embeddings.embed_query(query)
                semantic = await self._store.search(collection, vector, wanted, where)
            if mode is not SearchMode.SEMANTIC and terms:
                keyword = await self._store.keyword_search(collection, terms, wanted, where)
        except VectorStoreError as exc:
            raise VectorStoreUnavailable(f"The vector store failed: {exc}") from exc
        candidates = fuse(semantic, keyword, mode)
        ranked = rank(candidates, k, min_score=self._min_score, weights=self._weights)
        response = SearchResponse(
            query=query,
            mode=mode,
            results=[_result(position, r, terms) for position, r in enumerate(ranked, start=1)],
            total_candidates=len(candidates),
            collection=collection,
        )
        self._cache.put(key, response)
        return response


def _result(position: int, ranked: Ranked, terms: list[str]) -> SearchResult:
    meta = ranked.hit.metadata
    path, start, end = str(meta.get(PATH, "")), int(meta.get(START, 1)), int(meta.get(END, 1))
    kind = str(meta.get(KIND, "text"))
    return SearchResult(
        rank=position,
        chunk_id=ranked.hit.id,
        path=path,
        kind=DocumentKind(kind) if kind in DocumentKind.__members__.values() else DocumentKind.TEXT,
        language=str(meta.get(LANGUAGE)) or None,
        section=str(meta.get(SECTION, "")),
        start_line=start,
        end_line=end,
        text=ranked.hit.text,
        excerpt=excerpt(ranked.hit.text, terms),
        score=ranked.score,
        semantic_score=None if ranked.semantic_score is None else round(ranked.semantic_score, 4),
        keyword_score=None if ranked.keyword_score is None else round(ranked.keyword_score, 4),
        citation=f"{path}:{start}-{end}",
    )


def excerpt(text: str, terms: list[str]) -> str:
    """Up to 300 characters, starting near the first query term found."""
    flat = " ".join(text.split())
    lowered = flat.lower()
    position = min((i for t in terms if (i := lowered.find(t.lower())) >= 0), default=0)
    start = max(0, position - 60)
    snippet = flat[start : start + EXCERPT_CHARS]
    return ("…" if start else "") + snippet + ("…" if start + EXCERPT_CHARS < len(flat) else "")
