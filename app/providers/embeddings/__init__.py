"""Embedding providers. Import from here; never import a concrete provider module directly."""

from app.providers.embeddings.base import (
    EmbeddingProvider,
    EmbeddingProviderError,
    LangChainEmbeddingProvider,
    Vector,
)
from app.providers.embeddings.factory import available_providers, create_embedding_provider, register_provider

__all__ = [
    "EmbeddingProvider",
    "EmbeddingProviderError",
    "LangChainEmbeddingProvider",
    "Vector",
    "available_providers",
    "create_embedding_provider",
    "register_provider",
]
