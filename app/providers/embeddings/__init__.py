"""Embedding providers. Import from here; never import a concrete provider module directly."""

from app.providers.embeddings.base import (
    EmbeddingProvider,
    EmbeddingProviderError,
    LangChainEmbeddingProvider,
    Vector,
)
from app.providers.embeddings.factory import available_providers, create_embedding_provider, register_provider
from app.providers.embeddings.service import EmbeddingError, EmbeddingService, QueryCache

__all__ = [
    "EmbeddingError",
    "EmbeddingProvider",
    "EmbeddingProviderError",
    "EmbeddingService",
    "LangChainEmbeddingProvider",
    "QueryCache",
    "Vector",
    "available_providers",
    "create_embedding_provider",
    "register_provider",
]
