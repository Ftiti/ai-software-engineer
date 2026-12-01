"""Models of the knowledge engine: documents, chunks, index reports, search results, context blocks."""

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class _Model(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class DocumentKind(StrEnum):
    README = "readme"
    CHANGELOG = "changelog"
    ARCHITECTURE = "architecture"
    DESIGN = "design"
    API = "api"
    DOCUMENTATION = "documentation"
    SOURCE = "source"
    TEST = "test"
    CONFIG = "config"
    TEXT = "text"


class SearchMode(StrEnum):
    SEMANTIC = "semantic"
    KEYWORD = "keyword"
    HYBRID = "hybrid"


class SourceKind(StrEnum):
    PROJECT = "project"
    GIT_HISTORY = "git_history"  # future source
    EXTERNAL = "external"  # future source


class Document(_Model):
    id: str
    path: str
    kind: DocumentKind
    language: str | None = None
    unit: str = "."
    text: str
    hash: str
    source: SourceKind = SourceKind.PROJECT


class Chunk(_Model):
    id: str
    document_id: str
    text: str
    index: int
    section: str = ""
    start_line: int
    end_line: int


class SkippedFile(_Model):
    path: str
    reason: str


class IndexReport(_Model):
    collection: str
    root: str
    documents: int = Field(description="Files the source offered")
    indexed: int = Field(description="Documents added or updated")
    unchanged: int = 0
    removed: int = 0
    ignored: int = Field(default=0, description="Files no loader handles (images, lock files...)")
    skipped: list[SkippedFile] = Field(default_factory=list)
    chunks_added: int = 0
    chunks_reused: int = Field(default=0, description="Chunks kept without a new embedding")
    embeddings_computed: int = 0
    complete: bool = Field(description="False when the time budget stopped indexing: call again to continue")
    duration_seconds: float = 0.0
    warnings: list[str] = Field(default_factory=list)


class IndexStatus(_Model):
    collection: str
    root: str
    indexed: bool
    documents: int
    chunks: int
    embedding_model: str
    vector_store: str


class SearchFilters(_Model):
    kinds: list[DocumentKind] = Field(default_factory=list, description="Only these document kinds")
    languages: list[str] = Field(default_factory=list, description="Only these languages, e.g. ['Python']")
    units: list[str] = Field(default_factory=list, description="Only these project units, e.g. ['backend']")
    path_prefix: str | None = Field(
        default=None, description="Only files under this folder, e.g. 'app/tools'"
    )


class SearchResult(_Model):
    rank: int
    chunk_id: str
    path: str
    kind: DocumentKind
    language: str | None
    section: str
    start_line: int
    end_line: int
    text: str
    excerpt: str
    score: float = Field(description="Final score, higher is better")
    semantic_score: float | None = None
    keyword_score: float | None = None
    citation: str = Field(description="path:start-end, to quote the source")


class SearchResponse(_Model):
    query: str
    mode: SearchMode
    results: list[SearchResult]
    total_candidates: int
    collection: str


class ContextBlock(_Model):
    query: str
    context: str
    citations: list[str]
    characters: int
    truncated: bool = Field(description="Results were left out to respect max_chars")
    results: list[SearchResult]
