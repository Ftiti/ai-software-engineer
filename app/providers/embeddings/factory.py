"""Chooses the embedding provider from the settings. Register new providers with :func:`register_provider`."""

from collections.abc import Callable

from app.config import Settings
from app.providers.embeddings.base import EmbeddingProvider, EmbeddingProviderError
from app.providers.embeddings.gemini import GeminiEmbeddingProvider
from app.providers.embeddings.ollama import OllamaEmbeddingProvider
from app.providers.embeddings.openai import OpenAIEmbeddingProvider

ProviderBuilder = Callable[[Settings], EmbeddingProvider]


def _ollama(settings: Settings) -> EmbeddingProvider:
    return OllamaEmbeddingProvider(
        settings.knowledge_embedding_model,
        base_url=settings.ollama_base_url,
        timeout=settings.knowledge_embedding_timeout,
    )


def _openai(settings: Settings) -> EmbeddingProvider:
    return OpenAIEmbeddingProvider(
        settings.knowledge_embedding_model,
        api_key=settings.openai_api_key,
        timeout=settings.knowledge_embedding_timeout,
    )


def _gemini(settings: Settings) -> EmbeddingProvider:
    return GeminiEmbeddingProvider(
        settings.knowledge_embedding_model,
        api_key=settings.google_api_key,
        timeout=settings.knowledge_embedding_timeout,
    )


_REGISTRY: dict[str, ProviderBuilder] = {"ollama": _ollama, "openai": _openai, "gemini": _gemini}


def register_provider(name: str, builder: ProviderBuilder) -> None:
    _REGISTRY[name] = builder


def available_providers() -> list[str]:
    return sorted(_REGISTRY)


def create_embedding_provider(settings: Settings) -> EmbeddingProvider:
    builder = _REGISTRY.get(settings.knowledge_embedding_provider)
    if builder is None:
        raise EmbeddingProviderError(
            f"Unknown embedding provider {settings.knowledge_embedding_provider!r}. "
            f"Available: {', '.join(available_providers())}"
        )
    return builder(settings)
