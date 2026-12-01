"""OpenAI embeddings. Default model: ``text-embedding-3-small``. Needs ``OPENAI_API_KEY``."""

from langchain_core.embeddings import Embeddings
from pydantic import SecretStr

from app.providers.embeddings.base import EmbeddingProviderError, LangChainEmbeddingProvider, import_optional


class OpenAIEmbeddingProvider(LangChainEmbeddingProvider):
    name = "openai"
    default_model = "text-embedding-3-small"

    def __init__(
        self, model: str | None = None, *, api_key: SecretStr | None, timeout: float | None = None
    ) -> None:
        super().__init__(model, timeout=timeout)
        self._api_key = api_key

    def _create(self) -> Embeddings:
        if self._api_key is None:
            raise EmbeddingProviderError("OPENAI_API_KEY is required for OpenAI embeddings")
        embeddings_class = import_optional("langchain_openai", "OpenAIEmbeddings", "openai")
        embeddings: Embeddings = embeddings_class(model=self.model, api_key=self._api_key)
        return embeddings
