"""Vector stores. Import from here; never import a concrete store module directly."""

from app.providers.vectorstore.base import (
    Metadata,
    MetadataFilter,
    MetadataValue,
    VectorHit,
    VectorRecord,
    VectorStore,
    VectorStoreError,
    keyword_score,
)
from app.providers.vectorstore.factory import (
    LazyVectorStore,
    available_stores,
    create_vector_store,
    lazy_vector_store,
    register_store,
)
from app.providers.vectorstore.memory import MemoryVectorStore

__all__ = [
    "LazyVectorStore",
    "MemoryVectorStore",
    "Metadata",
    "MetadataFilter",
    "MetadataValue",
    "VectorHit",
    "VectorRecord",
    "VectorStore",
    "VectorStoreError",
    "available_stores",
    "create_vector_store",
    "keyword_score",
    "lazy_vector_store",
    "register_store",
]
