"""Ollama embeddings (local, offline). Default model: ``nomic-embed-text``
(install it once with ``ollama pull nomic-embed-text``)."""

from langchain_core.embeddings import Embeddings
from langchain_ollama import OllamaEmbeddings

from app.providers.embeddings.base import LangChainEmbeddingProvider


class OllamaEmbeddingProvider(LangChainEmbeddingProvider):
    name = "ollama"
    default_model = "nomic-embed-text"

    def __init__(self, model: str | None = None, *, base_url: str, timeout: float | None = None) -> None:
        super().__init__(model, timeout=timeout)
        self._base_url = base_url

    def _create(self) -> Embeddings:
        return OllamaEmbeddings(model=self.model, base_url=self._base_url)
