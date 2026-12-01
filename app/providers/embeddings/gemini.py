"""Google Gemini embeddings. Default model: ``models/text-embedding-004``. Needs ``GOOGLE_API_KEY``."""

from langchain_core.embeddings import Embeddings
from pydantic import SecretStr

from app.providers.embeddings.base import EmbeddingProviderError, LangChainEmbeddingProvider, import_optional


class GeminiEmbeddingProvider(LangChainEmbeddingProvider):
    name = "gemini"
    default_model = "models/text-embedding-004"

    def __init__(
        self, model: str | None = None, *, api_key: SecretStr | None, timeout: float | None = None
    ) -> None:
        super().__init__(model, timeout=timeout)
        self._api_key = api_key

    def _create(self) -> Embeddings:
        if self._api_key is None:
            raise EmbeddingProviderError("GOOGLE_API_KEY is required for Gemini embeddings")
        embeddings_class = import_optional("langchain_google_genai", "GoogleGenerativeAIEmbeddings", "gemini")
        embeddings: Embeddings = embeddings_class(model=self.model, google_api_key=self._api_key)
        return embeddings
