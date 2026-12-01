# Data Model: Memory Engine

Pydantic models (`frozen=True, extra="forbid"`) in `app/memory/schemas.py`; repository records in
`app/providers/memorystore/base.py`. Times are timezone-aware UTC.

## Enumerations

| Enum | Values |
|---|---|
| `MemoryType` | `working`, `conversation`, `session`, `project`, `long_term` |
| `MemoryKind` | `message`, `decision`, `fact`, `preference`, `note`, `summary`, `task` |
| `SummaryMethod` | `llm`, `extractive` |

## Core models

| Entity | Fields | Rules |
|---|---|---|
| `MemoryItem` | `id` (uuid4 hex), `type`, `scope` (session id / project id / `"global"` / task id), `kind`, `content`, `role` (`user` \| `assistant` \| `agent:<name>` \| None), `tags: list[str]`, `metadata: dict[str, str \| int \| float \| bool]`, `importance` 0–1, `created_at`, `updated_at`, `expires_at \| None`, `superseded_by \| None`, `embedded: bool` | content ≤ `MEMORY_MAX_CONTENT_CHARS` after redaction; kind allowed by the type |
| `NewMemory` | `content`, `type`, `kind`, `scope \| None`, `role`, `tags`, `metadata`, `importance \| None`, `ttl_seconds \| None`, `subject \| None` | input of `store` |
| `MemoryPatch` | `content`, `tags`, `metadata`, `importance`, `expires_at`, `superseded_by` (all optional) | input of `update` |
| `MemoryQuery` | `text` (may be empty), `types`, `scopes`, `kinds`, `tags`, `since`, `until`, `k`, `include_superseded` (false) | k ≤ `MEMORY_MAX_TOP_K` |
| `MemoryHit` | `item`, `score`, `semantic`, `keyword`, `recency`, `importance`, `reasons: list[str]` | sorted by score |
| `RecallResult` | `query`, `hits`, `total_candidates`, `warnings` | |
| `Summary` | `type`, `scope`, `text`, `method`, `covered: int`, `warnings` | |
| `CompressionReport` | `scope`, `summarized`, `kept`, `decisions_saved`, `method` | |
| `MemoryContext` | `context` (text), `sections: dict[str, int]` (characters per section), `citations`, `characters`, `truncated` | characters ≤ max_chars |

## Repository level (`providers/memorystore/base.py`)

| Entity | Fields |
|---|---|
| `MemoryRecord` | flat columns of `MemoryItem` (metadata and tags as JSON) |
| `RecordFilter` | `types`, `scopes`, `kinds`, `tags`, `since`, `until`, `alive_at` (exclude expired), `include_superseded`, `ids` |
| `MemoryRepository` (abstract, async) | `add`, `get`, `update`, `delete`, `query(filter, order, limit)`, `keyword(text, filter, limit) -> [(record, bm25)]`, `count`, `purge_expired(now) -> ids`, `close` |

## Errors (`app/memory/exceptions.py`)

| Error | When |
|---|---|
| `MemoryEngineError` | base; readable tool error (not `MemoryError`, a Python built-in) |
| `MemoryNotFound` | unknown id (or expired) |
| `InvalidMemory` | empty content, kind not allowed for the type, bad importance, bad query |
| `MemoryStorageError` | repository unavailable or corrupted |
| `SummarizationError` | both summarizers failed (only for an explicit summarize; compression keeps the messages) |

## Lifecycle

`stored (embedded or pending) → updated* → (superseded) → expired → purged`, or `→ compressed into a
summary → deleted` for old conversation messages.
