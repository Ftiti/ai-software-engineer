"""Knowledge engine: index a project and retrieve ranked, cited knowledge for every agent.

engine.py ─► indexer.py   (sources.py ports ─► loaders/ ─► chunker.py ─► embeddings.py ─► vector store)
          ─► retriever.py (semantic + keyword ─► ranking.py), cache.py
Providers (embedding services, vector databases) live in app/providers; the engine knows their
abstractions only, and reads the project through the ports of sources.py.
"""

from app.knowledge.cache import IndexVersions, LRUCache
from app.knowledge.chunker import Chunker
from app.knowledge.embeddings import KnowledgeEmbeddingService
from app.knowledge.engine import KnowledgeEngine
from app.knowledge.indexer import Indexer
from app.knowledge.loaders import DocumentLoader, LoaderRegistry, default_loaders
from app.knowledge.retriever import Retriever
from app.knowledge.schemas import (
    ContextBlock,
    Document,
    DocumentKind,
    IndexReport,
    SearchFilters,
    SearchMode,
    SearchResponse,
    SearchResult,
)
from app.knowledge.sources import CodeStructure, DocumentSource, SourceFile, SourceSnapshot, Span

__all__ = [
    "Chunker",
    "CodeStructure",
    "ContextBlock",
    "Document",
    "DocumentKind",
    "DocumentLoader",
    "DocumentSource",
    "IndexReport",
    "IndexVersions",
    "Indexer",
    "KnowledgeEmbeddingService",
    "KnowledgeEngine",
    "LRUCache",
    "LoaderRegistry",
    "Retriever",
    "SearchFilters",
    "SearchMode",
    "SearchResponse",
    "SearchResult",
    "SourceFile",
    "SourceSnapshot",
    "Span",
    "default_loaders",
]
