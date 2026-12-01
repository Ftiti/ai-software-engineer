"""The Knowledge Engine: the one entry point agents use to index a project and retrieve knowledge.

    index(path)            source snapshot ─► Indexer (incremental, time budget) ─► IndexReport
    rebuild(path)          drop the project's collection, then index
    search(query, ...)     Retriever (semantic + keyword, filters, ranking) ─► SearchResponse
    retrieve_context(...)  the best results as a cited block within a character budget
    status(path)           what is indexed

Each project gets one collection per embedding model (``kb_<project>_<model>``): vectors of different
models are never mixed, and switching model simply means indexing again.
"""

import re
from collections.abc import Awaitable
from typing import TypeVar

from app.knowledge.cache import IndexVersions
from app.knowledge.embeddings import KnowledgeEmbeddingService
from app.knowledge.exceptions import InvalidQuery, NotIndexed, VectorStoreUnavailable
from app.knowledge.indexer import Indexer
from app.knowledge.prompts import CONTEXT_ENTRY, CONTEXT_HEADER, NO_CONTEXT
from app.knowledge.retriever import Retriever
from app.knowledge.schemas import (
    ContextBlock,
    IndexReport,
    IndexStatus,
    SearchFilters,
    SearchMode,
    SearchResponse,
    SearchResult,
)
from app.knowledge.sources import DocumentSource
from app.providers.vectorstore import VectorStore, VectorStoreError

MAX_QUERY_CHARS = 1000
T = TypeVar("T")


class KnowledgeEngine:
    def __init__(
        self,
        source: DocumentSource,
        indexer: Indexer,
        retriever: Retriever,
        store: VectorStore,
        embeddings: KnowledgeEmbeddingService,
        versions: IndexVersions,
        *,
        top_k: int = 8,
        max_top_k: int = 50,
        context_chars: int = 6000,
        index_budget: float | None = None,
    ) -> None:
        self._source = source
        self._indexer = indexer
        self._retriever = retriever
        self._store = store
        self._embeddings = embeddings
        self._versions = versions
        self._top_k = top_k
        self._max_top_k = max_top_k
        self._context_chars = context_chars
        self._index_budget = index_budget
        self._indexed: set[str] = set()  # collections indexed in this session, even if empty

    # -- Indexing --------------------------------------------------------------------------------

    async def index(self, path: str = ".") -> IndexReport:
        snapshot = await self._source.snapshot(path)
        collection = self.collection_name(snapshot.project_id)
        report = await self._indexer.index(collection, snapshot, budget=self._index_budget)
        if report.indexed or report.removed:
            self._versions.bump(collection)
        self._indexed.add(collection)
        if not report.indexed and not report.unchanged and report.complete:
            report = report.model_copy(
                update={"warnings": [*report.warnings, "Nothing indexable in the project"]}
            )
        return report

    async def rebuild(self, path: str = ".") -> IndexReport:
        _, collection = await self._locate(path)
        await self._call(self._store.drop(collection))
        self._versions.bump(collection)
        return await self.index(path)

    async def status(self, path: str = ".") -> IndexStatus:
        root, collection = await self._locate(path)
        exists = await self._call(self._store.exists(collection))
        chunks = await self._call(self._store.count(collection)) if exists else 0
        documents = len(await self._call(self._store.values(collection, "path", "path"))) if exists else 0
        return IndexStatus(
            collection=collection,
            root=root,
            indexed=exists or collection in self._indexed,
            documents=documents,
            chunks=chunks,
            embedding_model=self._embeddings.identity,
            vector_store=self._store.name,
        )

    # -- Retrieval -------------------------------------------------------------------------------

    async def search(
        self,
        query: str,
        *,
        k: int | None = None,
        mode: SearchMode = SearchMode.HYBRID,
        filters: SearchFilters | None = None,
        path: str = ".",
    ) -> SearchResponse:
        text = query.strip()
        if not text:
            raise InvalidQuery("The query is empty: describe what you are looking for")
        text = text[:MAX_QUERY_CHARS]
        limit = self._top_k if k is None else k
        if not 1 <= limit <= self._max_top_k:
            raise InvalidQuery(f"k must be between 1 and {self._max_top_k} (KNOWLEDGE_MAX_TOP_K)")
        _, collection = await self._locate(path)
        if not await self._call(self._store.exists(collection)):
            if collection in self._indexed:  # indexed, but nothing indexable
                return SearchResponse(
                    query=text, mode=mode, results=[], total_candidates=0, collection=collection
                )
            raise NotIndexed("The project is not indexed yet: call index_project first")
        return await self._retriever.search(collection, text, limit, mode, filters)

    async def retrieve_context(
        self,
        query: str,
        *,
        k: int | None = None,
        max_chars: int | None = None,
        filters: SearchFilters | None = None,
        path: str = ".",
    ) -> ContextBlock:
        budget = self._context_chars if max_chars is None else max_chars
        if budget < 200:
            raise InvalidQuery("max_chars must be at least 200")
        response = await self.search(query, k=k, filters=filters, path=path)
        context = CONTEXT_HEADER.format(query=response.query)
        used: list[SearchResult] = []
        citations: list[str] = []
        for result in response.results:
            section = f" ({result.section})" if result.section else ""
            entry = CONTEXT_ENTRY.format(
                number=len(used) + 1, citation=result.citation, section=section, text=result.text
            )
            if len(context) + len(entry) > budget:
                continue  # a smaller, lower-ranked result may still fit
            context += entry
            used.append(result)
            citations.append(result.citation)
        if not used:
            context = NO_CONTEXT.format(query=response.query)
        return ContextBlock(
            query=response.query,
            context=context,
            citations=citations,
            characters=len(context),
            truncated=len(used) < len(response.results),
            results=used,
        )

    # -- Internals -------------------------------------------------------------------------------

    def collection_name(self, project_id: str) -> str:
        model = re.sub(r"[^a-z0-9]+", "-", self._embeddings.identity.lower()).strip("-")[:40]
        return f"kb_{project_id[:12]}_{model}"

    async def _locate(self, path: str) -> tuple[str, str]:
        root, project_id = await self._source.project_id(path)
        return root, self.collection_name(project_id)

    @staticmethod
    async def _call(operation: Awaitable[T]) -> T:
        try:
            return await operation
        except VectorStoreError as exc:
            raise VectorStoreUnavailable(f"The vector store failed: {exc}") from exc
