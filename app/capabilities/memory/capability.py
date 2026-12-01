"""Assembles the memory capability:

repository (SQLite) ─┐  in-process repository (working memory)
semantic index (shared embeddings + vector store, best effort) ─┼─► stores (5 types) ─► manager
summarizer (LLM ─► extractive) ─► compression policy ──────────┘        ─► retriever ─► MemoryEngine ─► tools
"""

from app.capabilities.base import Capability
from app.capabilities.filesystem import FilesystemService
from app.capabilities.memory.prompts import MEMORY_PROMPT
from app.capabilities.memory.scope import ProjectScopes
from app.capabilities.memory.tool import memory_tools
from app.capabilities.project import ProjectService
from app.config import Settings
from app.memory import (
    MEMORY_TYPES,
    Clock,
    CompressionPolicy,
    ExtractiveSummarizer,
    FallbackSummarizer,
    LLMSummarizer,
    MemoryEngine,
    MemoryManager,
    MemoryRetriever,
    MemoryType,
    MemoryVersion,
    RecallCache,
    SemanticIndex,
    Summarizer,
    SystemClock,
    VectorSemanticIndex,
)
from app.memory.stores import ConversationMemory, ProjectMemory
from app.providers.embeddings import EmbeddingProvider, EmbeddingService, create_embedding_provider
from app.providers.llm import LLMProvider
from app.providers.memorystore import InProcessMemoryRepository, MemoryRepository, lazy_memory_repository
from app.providers.vectorstore import VectorStore, lazy_vector_store


def assemble_memory_engine(
    settings: Settings,
    *,
    repository: MemoryRepository,
    index: SemanticIndex | None = None,
    summarizer: Summarizer | None = None,
    clock: Clock | None = None,
) -> MemoryEngine:
    """The engine from its parts (tests pass their own repository, index, summarizer and clock)."""
    clock = clock or SystemClock()
    version = MemoryVersion()
    working_repository = InProcessMemoryRepository()  # working memory never outlives the process
    repositories = {
        t.type: (working_repository if t.type is MemoryType.WORKING else repository) for t in MEMORY_TYPES
    }
    retriever = MemoryRetriever(
        repositories,
        clock,
        index=index,
        weights=settings.memory_weights,
        cache=RecallCache(version),
        default_k=settings.memory_top_k,
    )
    summarizer = summarizer or ExtractiveSummarizer()
    ttl = {
        MemoryType.WORKING: settings.memory_ttl_working,
        MemoryType.CONVERSATION: settings.memory_ttl_conversation,
        MemoryType.SESSION: settings.memory_ttl_session,
        MemoryType.PROJECT: settings.memory_ttl_project,
        MemoryType.LONG_TERM: settings.memory_ttl_long_term,
    }
    stores = [
        store_type(
            repositories[store_type.type],
            retriever,
            clock=clock,
            version=version,
            index=index,
            summarizer=summarizer,
            ttl_seconds=ttl[store_type.type],
            max_chars=settings.memory_max_content_chars,
        )
        for store_type in MEMORY_TYPES
    ]
    manager = MemoryManager(stores, clock, purge_interval=settings.memory_purge_interval)
    by_type = {s.type: s for s in stores}
    conversation, project = by_type[MemoryType.CONVERSATION], by_type[MemoryType.PROJECT]
    assert isinstance(conversation, ConversationMemory) and isinstance(project, ProjectMemory)
    compression = CompressionPolicy(
        conversation,
        project,
        summarizer,
        max_messages=settings.memory_conversation_max_messages,
        keep_recent=settings.memory_conversation_keep_recent,
    )
    return MemoryEngine(
        manager,
        retriever,
        compression,
        top_k=settings.memory_top_k,
        max_top_k=settings.memory_max_top_k,
        context_chars=settings.memory_context_chars,
    )


def build_memory_engine(
    settings: Settings,
    *,
    llm: LLMProvider | None = None,
    embeddings: EmbeddingProvider | None = None,
    vector_store: VectorStore | None = None,
) -> MemoryEngine:
    """The configured engine: SQLite, the knowledge embedding provider and vector store (all opened on first
    use), and the LLM for summaries with the extractive fallback."""
    index = None
    if settings.memory_semantic:
        service = EmbeddingService(
            embeddings or create_embedding_provider(settings),
            batch_size=settings.knowledge_embedding_batch_size,
            concurrency=settings.knowledge_embedding_concurrency,
        )
        index = VectorSemanticIndex(service, vector_store or lazy_vector_store(settings))
    extractive = ExtractiveSummarizer()
    summarizer: Summarizer = (
        FallbackSummarizer(LLMSummarizer(llm, timeout=settings.memory_summary_timeout), extractive)
        if llm is not None
        else extractive
    )
    return assemble_memory_engine(
        settings, repository=lazy_memory_repository(settings), index=index, summarizer=summarizer
    )


def build_memory_capability(
    engine: MemoryEngine, project: ProjectService, files: FilesystemService
) -> Capability:
    return Capability(
        name="memory", tools=memory_tools(engine, ProjectScopes(project, files)), prompt=MEMORY_PROMPT
    )
