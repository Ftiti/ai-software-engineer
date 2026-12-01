"""Embedding service and providers: batching, normalisation, cache, errors, factory (no network)."""

import asyncio
import math

import pytest

from app.knowledge import KnowledgeEmbeddingService
from app.knowledge.exceptions import EmbeddingError
from app.providers.embeddings import (
    EmbeddingProviderError,
    available_providers,
    create_embedding_provider,
    register_provider,
)
from app.providers.embeddings.gemini import GeminiEmbeddingProvider
from app.providers.embeddings.ollama import OllamaEmbeddingProvider
from app.providers.embeddings.openai import OpenAIEmbeddingProvider
from tests.conftest import make_settings
from tests.unit.knowledge.fakes import FakeEmbeddings


async def test_documents_are_batched_normalised_and_counted() -> None:
    provider = FakeEmbeddings()
    service = KnowledgeEmbeddingService(provider, batch_size=4, concurrency=2)
    vectors = await service.embed_documents([f"text number {i}" for i in range(10)])
    assert provider.calls == [4, 4, 2] and service.computed == 10
    assert all(math.isclose(sum(x * x for x in v), 1.0) for v in vectors)
    assert await service.embed_documents([]) == []


async def test_query_vectors_are_cached() -> None:
    provider = FakeEmbeddings()
    service = KnowledgeEmbeddingService(provider)
    first = await service.embed_query("how are tools registered")
    assert await service.embed_query("how are tools registered") is first
    assert service.identity == "fake:bag-of-words"


async def test_concurrency_is_bounded() -> None:
    running, peak = 0, 0

    class Slow(FakeEmbeddings):
        async def embed_documents(self, texts):  # type: ignore[no-untyped-def, override]
            nonlocal running, peak
            running += 1
            peak = max(peak, running)
            await asyncio.sleep(0.01)
            running -= 1
            return await super().embed_documents(texts)

    await KnowledgeEmbeddingService(Slow(), batch_size=1, concurrency=2).embed_documents(["a b"] * 8)
    assert peak == 2


async def test_provider_errors_become_knowledge_errors() -> None:
    class Broken(FakeEmbeddings):
        async def embed_query(self, text):  # type: ignore[no-untyped-def, override]
            raise EmbeddingProviderError("model not found")

    with pytest.raises(EmbeddingError, match="model not found"):
        await KnowledgeEmbeddingService(Broken()).embed_query("x")


async def test_langchain_providers_time_out_and_report_failures() -> None:
    from langchain_core.embeddings import FakeEmbeddings as LangChainFake

    class Hanging(OllamaEmbeddingProvider):
        def _create(self):  # type: ignore[no-untyped-def]
            fake = LangChainFake(size=8)

            async def never(*_: object) -> list[float]:
                await asyncio.sleep(5)
                return []

            object.__setattr__(fake, "aembed_query", never)
            return fake

    with pytest.raises(EmbeddingProviderError, match=r"did not answer within 0\.05s"):
        await Hanging(base_url="http://localhost:9", timeout=0.05).embed_query("x")
    unreachable = OllamaEmbeddingProvider(base_url="http://127.0.0.1:9", timeout=5)
    with pytest.raises(EmbeddingProviderError, match=r"'ollama' \(nomic-embed-text\) is unavailable"):
        await unreachable.embed_documents(["hello"])


async def test_hosted_providers_need_their_key() -> None:
    with pytest.raises(EmbeddingProviderError, match="OPENAI_API_KEY is required"):
        await OpenAIEmbeddingProvider(api_key=None).embed_query("x")
    with pytest.raises(EmbeddingProviderError, match="GOOGLE_API_KEY is required"):
        await GeminiEmbeddingProvider(api_key=None).embed_query("x")


def test_factory_by_configuration() -> None:
    assert available_providers() == ["gemini", "ollama", "openai"]
    ollama = create_embedding_provider(make_settings())
    assert (ollama.name, ollama.model) == ("ollama", "nomic-embed-text")
    openai = create_embedding_provider(
        make_settings(
            knowledge_embedding_provider="openai", knowledge_embedding_model="text-embedding-3-large"
        )
    )
    assert (openai.name, openai.model) == ("openai", "text-embedding-3-large")
    with pytest.raises(EmbeddingProviderError, match="Unknown embedding provider 'nope'"):
        create_embedding_provider(make_settings(knowledge_embedding_provider="nope"))


def test_a_new_provider_is_one_registration() -> None:
    register_provider("fake", lambda settings: FakeEmbeddings())
    try:
        assert create_embedding_provider(make_settings(knowledge_embedding_provider="fake")).name == "fake"
    finally:
        from app.providers.embeddings import factory

        factory._REGISTRY.pop("fake")  # keep the registry clean for other tests
