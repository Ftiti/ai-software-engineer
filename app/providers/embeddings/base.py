"""Embedding providers: text -> vectors, behind one interface.

The knowledge engine only knows :class:`EmbeddingProvider`; which service computes the vectors
(Ollama locally, OpenAI, Gemini, a future provider) is configuration. Implementations built on
LangChain's embedding classes extend :class:`LangChainEmbeddingProvider`, which adds lazy creation,
a timeout and readable errors.
"""

import asyncio
from abc import ABC, abstractmethod
from collections.abc import Sequence
from functools import cached_property
from typing import Any, ClassVar

from langchain_core.embeddings import Embeddings

Vector = list[float]


class EmbeddingProviderError(RuntimeError):
    """The embedding service is unavailable, too slow, misconfigured or answered badly."""


class EmbeddingProvider(ABC):
    name: ClassVar[str]
    default_model: ClassVar[str]

    def __init__(self, model: str | None = None) -> None:
        self._model = model or self.default_model

    @property
    def model(self) -> str:
        return self._model

    @abstractmethod
    async def embed_documents(self, texts: Sequence[str]) -> list[Vector]: ...

    @abstractmethod
    async def embed_query(self, text: str) -> Vector: ...


class LangChainEmbeddingProvider(EmbeddingProvider):
    """A provider backed by a LangChain :class:`Embeddings` implementation."""

    def __init__(self, model: str | None = None, *, timeout: float | None = None) -> None:
        super().__init__(model)
        self._timeout = timeout

    @abstractmethod
    def _create(self) -> Embeddings:
        """Build the vendor client. Validate credentials here, not in ``__init__``."""

    @cached_property
    def _client(self) -> Embeddings:
        return self._create()

    async def embed_documents(self, texts: Sequence[str]) -> list[Vector]:
        vectors: list[Vector] = await self._call(lambda client: client.aembed_documents(list(texts)))
        if len(vectors) != len(texts):
            raise EmbeddingProviderError(
                f"{self.name} returned {len(vectors)} vectors for {len(texts)} texts"
            )
        return vectors

    async def embed_query(self, text: str) -> Vector:
        vector: Vector = await self._call(lambda client: client.aembed_query(text))
        return vector

    async def _call(self, operation: Any) -> Any:
        try:
            return await asyncio.wait_for(operation(self._client), self._timeout)
        except EmbeddingProviderError:
            raise
        except TimeoutError as exc:
            raise EmbeddingProviderError(
                f"The embedding provider '{self.name}' ({self.model}) "
                f"did not answer within {self._timeout:g}s"
            ) from exc
        except Exception as exc:  # network errors, missing model, bad credentials: vendor-specific types
            raise EmbeddingProviderError(
                f"The embedding provider '{self.name}' ({self.model}) is unavailable: {exc}"
            ) from exc


def import_optional(module: str, attribute: str, extra: str) -> Any:
    """Import a vendor class from an optional extra, with an actionable error if missing."""
    try:
        return getattr(__import__(module, fromlist=[attribute]), attribute)
    except ImportError as exc:
        raise EmbeddingProviderError(f"{module} is not installed: run `uv sync --extra {extra}`") from exc
