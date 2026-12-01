"""Knowledge tools: thin wrappers around the :class:`KnowledgeEngine`.

Error translation and serialisation come from :class:`app.capabilities.base.AsyncCapabilityTool`.
"""

from typing import Any, TypeVar

from pydantic import BaseModel, ConfigDict, Field

from app.capabilities.base import AsyncCapabilityTool
from app.knowledge import KnowledgeEngine, SearchFilters, SearchMode
from app.knowledge.exceptions import KnowledgeError
from app.knowledge.schemas import DocumentKind
from app.tools import BaseTool

InputT = TypeVar("InputT", bound=BaseModel)
PathField = Field(
    default=".", description="Project folder (or a folder inside it), relative to the workspace."
)


class _Request(BaseModel):
    model_config = ConfigDict(extra="forbid")


class IndexRequest(_Request):
    path: str = PathField


class SearchRequest(_Request):
    query: str = Field(description="What you are looking for, in natural language or with exact identifiers.")
    k: int | None = Field(default=None, ge=1, description="Number of results (default KNOWLEDGE_TOP_K).")
    mode: SearchMode = Field(
        default=SearchMode.HYBRID, description="hybrid (meaning + exact words), semantic or keyword."
    )
    kinds: list[DocumentKind] = Field(default_factory=list, description="Only these document kinds.")
    languages: list[str] = Field(default_factory=list, description="Only these languages, e.g. ['Python'].")
    units: list[str] = Field(default_factory=list, description="Only these project units, e.g. ['backend'].")
    path_prefix: str | None = Field(
        default=None, description="Only files under this folder, e.g. 'app/tools'."
    )
    path: str = PathField

    def filters(self) -> SearchFilters | None:
        filters = SearchFilters(
            kinds=self.kinds, languages=self.languages, units=self.units, path_prefix=self.path_prefix
        )
        return filters if filters != SearchFilters() else None


class ContextRequest(SearchRequest):
    max_chars: int | None = Field(
        default=None,
        ge=200,
        description="Maximum size of the context block (default KNOWLEDGE_CONTEXT_CHARS).",
    )


class KnowledgeTool(AsyncCapabilityTool[InputT]):
    errors = (KnowledgeError,)

    def __init__(self, engine: KnowledgeEngine) -> None:
        self._engine = engine


class IndexProjectTool(KnowledgeTool[IndexRequest]):
    name = "index_project"
    read_only = True
    description = (
        "Index the project's documentation and source code for search_knowledge and retrieve_context. "
        "Incremental: only changed files are processed. If 'complete' is false, call it again to continue."
    )
    input_model = IndexRequest

    async def _arun(self, params: IndexRequest) -> BaseModel:
        return await self._engine.index(params.path)


class SearchKnowledgeTool(KnowledgeTool[SearchRequest]):
    name = "search_knowledge"
    read_only = True
    description = (
        "Search the indexed project (docs and code) for relevant passages, ranked, with path, lines and "
        "score. Filter by kinds (readme, architecture, api, source, test...), languages, units or folder."
    )
    input_model = SearchRequest

    async def _arun(self, params: SearchRequest) -> BaseModel:
        return await self._engine.search(
            params.query, k=params.k, mode=params.mode, filters=params.filters(), path=params.path
        )


class RetrieveContextTool(KnowledgeTool[ContextRequest]):
    name = "retrieve_context"
    read_only = True
    description = (
        "Get a ready-to-use context block about a topic: the most relevant passages with citations "
        "([n] path:lines), within max_chars. Use it before planning or changing code."
    )
    input_model = ContextRequest

    async def _arun(self, params: ContextRequest) -> BaseModel:
        return await self._engine.retrieve_context(
            params.query, k=params.k, max_chars=params.max_chars, filters=params.filters(), path=params.path
        )


class RebuildIndexTool(KnowledgeTool[IndexRequest]):
    name = "rebuild_index"
    read_only = True
    description = (
        "Erase the project's index and index everything again (e.g. after changing the embedding model)."
    )
    input_model = IndexRequest

    async def _arun(self, params: IndexRequest) -> BaseModel:
        return await self._engine.rebuild(params.path)


TOOL_CLASSES: tuple[type[KnowledgeTool[Any]], ...] = (
    IndexProjectTool,
    SearchKnowledgeTool,
    RetrieveContextTool,
    RebuildIndexTool,
)


def knowledge_tools(engine: KnowledgeEngine) -> list[BaseTool[Any]]:
    return [tool_class(engine) for tool_class in TOOL_CLASSES]
