"""Assembles the knowledge capability:

project service + filesystem ─► ProjectDocumentSource ─┐
code intelligence ─► CodeIntelligenceStructure ─────────┤
embedding provider ─► EmbeddingService ─────────────────┼─► Indexer, Retriever ─► KnowledgeEngine ─► tools
vector store (created on first use) ────────────────────┘
"""

from app.capabilities.base import Capability
from app.capabilities.code_intelligence import CodeIntelligenceService
from app.capabilities.filesystem import FilesystemService
from app.capabilities.knowledge.prompts import KNOWLEDGE_PROMPT
from app.capabilities.knowledge.source import CodeIntelligenceStructure, ProjectDocumentSource
from app.capabilities.knowledge.tool import knowledge_tools
from app.capabilities.project import ProjectService
from app.config import Settings
from app.knowledge import (
    Chunker,
    Indexer,
    IndexVersions,
    KnowledgeEmbeddingService,
    KnowledgeEngine,
    LoaderRegistry,
    Retriever,
    default_loaders,
)
from app.providers.embeddings import EmbeddingProvider, create_embedding_provider
from app.providers.vectorstore import VectorStore, lazy_vector_store


def build_knowledge_engine(
    settings: Settings,
    *,
    project: ProjectService,
    files: FilesystemService,
    code: CodeIntelligenceService | None = None,
    embeddings: EmbeddingProvider | None = None,
    store: VectorStore | None = None,
    loaders: LoaderRegistry | None = None,
) -> KnowledgeEngine:
    """``embeddings`` and ``store`` default to the configured ones (the store opens on first use)."""
    source = ProjectDocumentSource(project, files)
    store = store or lazy_vector_store(settings)
    service = KnowledgeEmbeddingService(
        embeddings or create_embedding_provider(settings),
        batch_size=settings.knowledge_embedding_batch_size,
        concurrency=settings.knowledge_embedding_concurrency,
    )
    versions = IndexVersions()
    indexer = Indexer(
        source,
        loaders or default_loaders(),
        Chunker(settings.knowledge_chunk_size, settings.knowledge_chunk_overlap),
        service,
        store,
        code=CodeIntelligenceStructure(code) if code is not None else None,
        max_file_bytes=settings.knowledge_max_file_bytes,
        batch=settings.knowledge_embedding_batch_size,
    )
    retriever = Retriever(service, store, versions=versions, min_score=settings.knowledge_min_score)
    return KnowledgeEngine(
        source,
        indexer,
        retriever,
        store,
        service,
        versions,
        top_k=settings.knowledge_top_k,
        max_top_k=settings.knowledge_max_top_k,
        context_chars=settings.knowledge_context_chars,
        index_budget=settings.knowledge_index_budget,
    )


def build_knowledge_capability(engine: KnowledgeEngine) -> Capability:
    return Capability(name="knowledge", tools=knowledge_tools(engine), prompt=KNOWLEDGE_PROMPT)
