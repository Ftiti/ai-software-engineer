# Data Model: Knowledge Engine

Pydantic models (`frozen=True, extra="forbid"`) in `app/knowledge/schemas.py`; provider-level dataclasses
in `app/providers/vectorstore/base.py`.

## Enumerations

| Enum | Values |
|---|---|
| `DocumentKind` | `readme`, `changelog`, `architecture`, `design`, `api`, `documentation`, `source`, `test`, `config`, `text` |
| `SearchMode` | `semantic`, `keyword`, `hybrid` |
| `SourceKind` | `project` (implemented), `git_history`, `external` (future) |

## Loading and indexing (`app/knowledge`)

| Entity | Fields | Rules |
|---|---|---|
| `Document` | `id` (= path), `path`, `kind`, `language`, `unit`, `text`, `hash` (sha256), `source: SourceKind` | text decoded UTF-8; size ≤ `KNOWLEDGE_MAX_FILE_BYTES` |
| `Chunk` | `id` (sha256(path + text)[:32]), `document_id`, `text`, `index` (position in document), `section` (heading path or symbol), `start_line`, `end_line`, `metadata: ChunkMetadata` | `len(text) ≤ chunk_size + overlap` |
| `ChunkMetadata` | `path`, `kind`, `language`, `unit`, `section`, `start_line`, `end_line`, `document_hash`, `chunk_hash` | flat scalars only (stores accept them) |
| `IndexReport` | `collection`, `root`, `documents` (seen), `indexed`, `unchanged`, `removed`, `skipped: [{path, reason}]`, `chunks_added`, `chunks_reused`, `embeddings_computed`, `complete: bool`, `duration_seconds`, `warnings` | `complete=False` when the time budget stopped it |
| `IndexStatus` | `collection`, `documents`, `chunks`, `embedding_model`, `vector_store`, `version` | |

## Retrieval (`app/knowledge`)

| Entity | Fields | Rules |
|---|---|---|
| `SearchFilters` | `kinds: list[DocumentKind]`, `languages`, `units`, `path_prefix: str \| None` | empty = no filter |
| `SearchResult` | `rank`, `chunk_id`, `path`, `kind`, `language`, `section`, `start_line`, `end_line`, `text`, `excerpt` (≤ 300 chars), `score` (fused), `semantic_score \| None`, `keyword_score \| None`, `citation` (`path:start-end`) | sorted by `score` desc |
| `SearchResponse` | `query`, `mode`, `results`, `total_candidates`, `collection` | `len(results) ≤ k ≤ KNOWLEDGE_MAX_TOP_K` |
| `ContextBlock` | `query`, `context` (text with `[n] citation` headers), `citations: list[str]`, `characters`, `truncated`, `results` | `characters ≤ max_chars` |

## Provider level (`app/providers`)

| Entity | Fields |
|---|---|
| `EmbeddingProvider` (abstract) | `name`, `model`, `async embed_documents(texts)`, `async embed_query(text)` |
| `VectorRecord` | `id`, `vector: list[float]`, `text`, `metadata: dict[str, str \| int \| float \| bool]` |
| `VectorHit` | `id`, `text`, `metadata`, `score` (cosine similarity or keyword match score) |
| `MetadataFilter` | `equals: dict[str, value]`, `any_of: dict[str, list[value]]`, `prefix: tuple[key, value] \| None` |
| `VectorStore` (abstract) | see research R3 |

## Errors (`app/knowledge/exceptions.py`)

| Error | When |
|---|---|
| `KnowledgeError` | base; readable tool error |
| `NotIndexed` | search before the project was indexed |
| `EmbeddingError` | embedding provider unavailable, timeout, wrong dimension |
| `VectorStoreError` | store unavailable or corrupted |
| `UnsupportedDocument` | no loader / loader's library missing (reported as skipped) |
| `InvalidQuery` | empty query, invalid filter or k |
