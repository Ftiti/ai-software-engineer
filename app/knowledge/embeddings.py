"""The embedding service is shared by the knowledge and memory engines and lives in
:mod:`app.providers.embeddings.service`. The knowledge engine uses it through this thin subclass,
:class:`KnowledgeEmbeddingService`, which turns provider failures into the engine's own
:class:`EmbeddingError` (a readable tool error)."""

from collections.abc import Sequence

from app.knowledge.exceptions import EmbeddingError
from app.providers.embeddings import EmbeddingProviderError, Vector
from app.providers.embeddings import EmbeddingService as SharedEmbeddingService


class KnowledgeEmbeddingService(SharedEmbeddingService):
    async def embed_documents(self, texts: Sequence[str]) -> list[Vector]:
        try:
            return await super().embed_documents(texts)
        except EmbeddingProviderError as exc:
            raise EmbeddingError(str(exc)) from exc

    async def embed_query(self, text: str) -> Vector:
        try:
            return await super().embed_query(text)
        except EmbeddingProviderError as exc:
            raise EmbeddingError(str(exc)) from exc


__all__ = ["KnowledgeEmbeddingService"]
