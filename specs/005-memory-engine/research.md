# Research: Memory Engine

Phase 0 of the plan. Each decision lists what was chosen, why, and what was rejected.

## R1. Layers and homes

- **Decision**:
  - `app/memory/` — the engine (the sprint's layout): `engine.py`, `manager.py`, `store.py`,
    `retriever.py`, `summarizer.py`, `compression.py`, `embeddings.py`, `cache.py`, `schemas.py`,
    `exceptions.py`, `prompts.py`, `stores/` (`base.py`, `working.py`, `conversation.py`, `session.py`,
    `project.py`, `long_term.py`), plus `privacy.py` (R9) and `clock.py` (R10).
  - **Persistence provider** — `app/providers/memorystore/`: `base.py` (`MemoryRepository`, the storage
    contract), `sqlite.py` (default, standard library), `memory.py` (in-process, for working memory and
    tests), `factory.py`.
  - `app/capabilities/memory/` — thin capability: 4 tools, scope resolution (project identity), assembly.
- **Rationale**: a database file is an OS side effect, so it belongs to providers (constitution II). The
  core stays testable without disk. This mirrors the Knowledge Engine.
- **Constitution amendment (MINOR, 1.1.0 → 1.2.0), submitted with this plan**: principle II adds
  "`providers/memorystore/` for the memory database". `sqlite3` becomes importable only there
  (architecture test).
- **Deviation**: `stores/conversation.py` is added; the sprint lists Conversation Memory as a type but not
  as a file.

## R2. The common interface (FR-001/002)

- **Decision**: `MemoryStore` (abstract, `store.py`), implemented once by `BaseMemoryStore`
  (`stores/base.py`) over a `MemoryRepository` and an optional `SemanticIndex`:
  - `store`, `retrieve`, `update`, `delete`, `search`, `summarize` and `list` — all `async`;
  - each memory type is a small subclass that declares its `type`, its default lifetime, its allowed
    kinds, its scope rule (session, project, global, task) and its capacity.
  - working memory uses the in-process repository (lost at restart, by design); the other types use the
    persistent one.
- **Rationale**: one implementation of the behaviour, five declarative types (SOLID, NFR-003).

## R3. Persistence: SQLite

- **Decision**: one database file, `~/.local/share/ai-software-engineer/memory/memory.db`, in a 0700
  folder. The table `memories` has these columns: id, type, scope, kind, content, metadata (JSON),
  importance, created/updated/expires (ISO UTC), superseded_by, embedded. An FTS5 virtual table indexes
  the content for keyword search.
  - Calls run in a worker thread with one connection guarded by a lock (serialized writes, no lost
    update).
  - WAL mode is on.
  - The repository contract is neutral, so PostgreSQL or Redis could implement it later.
- **Rationale**: SQLite is in the standard library (no new dependency), ACID, fast to 100k+ rows, and has
  full-text search (FTS5, available here).
- **Alternatives rejected**:
  - LangGraph's `BaseStore`/checkpointers: they keep graph state, have no expiration, keyword ranking or
    supersession, and would tie the engine to the graph. They remain the graph's short-term checkpoint
    mechanism (agent-loop sprint).
  - JSON files: no concurrency, no search.

## R4. Semantic recall: reuse the Knowledge Engine's providers

- **Decision**:
  - `EmbeddingService` (batching, normalisation, cache) moves from `app/knowledge/embeddings.py` down to
    `app/providers/embeddings/service.py`, and `app/knowledge` re-exports it (constitution VI: shared
    logic in the lowest shared layer).
  - `app/memory/embeddings.py` is the `SemanticIndex`: it embeds memories with that service and stores
    their vectors in the configured `VectorStore` (Chroma by default), one collection per (memory type,
    embedding model) named `mem_<type>_<model>`. Scope and kind live in metadata, so filters apply.
  - Embedding is best-effort: if the service fails, the memory is stored with `embedded=false`, keyword
    recall still works, and pending memories are embedded on the next successful write or by
    `engine.embed_pending()`.
- **Rationale**: no duplicated embedding or vector code; same provider choice as knowledge (NFR-001).

## R5. Recall ranking (FR-006)

- **Decision**: `retriever.py` gathers candidates from keyword search (FTS5, bm25) and semantic search
  (k × 4 each, same filters). It then scores each candidate:
  `final = 0.45·semantic + 0.25·keyword + 0.15·recency + 0.15·importance`.
  - keyword: bm25 normalised to 0..1 within the candidates;
  - recency: `0.5 ^ (age / half-life)`, with a half-life per type (conversation 1 day, session 3 days,
    project 90 days, long-term 365 days);
  - importance: 0..1, given or defaulted per kind (decision 0.9, preference 0.8, summary 0.7, fact 0.6,
    message 0.3).

  Superseded memories get × 0.3; expired ones are excluded. Each hit lists the parts of its score. The
  weights are configuration.
- **Empty query**: the most recent and important memories of the scope.
- **Rationale**: memory differs from documents — when something was said, and how important it is,
  matter as much as similarity (FR-006, SC-001).

## R6. Summaries (FR-008, Q2)

- **Decision**: a `Summarizer` port with two implementations:
  - `LLMSummarizer`: the configured LLM at temperature 0, prompt in `prompts.py`, timeout
    `MEMORY_SUMMARY_TIMEOUT` (40 s, below `TOOL_TIMEOUT`);
  - `ExtractiveSummarizer`: deterministic. It keeps decision and fact sentences (markers such as
    "decided", "we will use", "décidé", "on utilise"), the first user request and the last messages,
    within a size limit.

  `FallbackSummarizer` chains them; the summary records which method produced it, and a warning is given
  on fallback (same pattern as the Planner's interpreter).

## R7. Compression (FR-007, FR-009)

- **Decision**: `compression.py` holds a `CompressionPolicy` with two parameters:
  `MEMORY_CONVERSATION_MAX_MESSAGES` (60) and `MEMORY_CONVERSATION_KEEP_RECENT` (20).
  1. When a conversation scope exceeds the maximum, the messages older than the 20 most recent are
     summarized (R6).
  2. The summary is stored as one `summary` memory (importance 0.7, metadata: covered ids, time range,
     method).
  3. Decisions are extracted (the extractive markers) and stored as project `decision` memories when the
     session is linked to a project.
  4. The covered messages are deleted from conversation memory and from the semantic index.

  Successive compressions summarize the previous summary together with the new old messages
  (rolling summary).
- **Rationale**: SC-003. The rolling summary keeps the context bounded however long the session lasts.

## R8. Supersession (US3)

- **Decision**: a project decision may carry `metadata.subject`. Storing a decision with the same subject
  marks the previous ones `superseded_by=<new id>`. Without a subject, nothing is superseded automatically
  (no guessing). `update` can set it explicitly.

## R9. Privacy (FR-011)

- **Decision**: `privacy.py` holds a redactor applied to content and string metadata **before** storage and
  embedding. It covers:
  - private key blocks;
  - `sk-…`/`sk-proj-…` (OpenAI);
  - `AKIA…` (AWS);
  - `ghp_`/`github_pat_` (GitHub);
  - `xox[bp]-` (Slack);
  - `AIza…` (Google);
  - JWTs (`eyJ…​.…​.…`);
  - `password|passwd|secret|token|api_key = value` assignments;
  - URLs with credentials (`scheme://user:pass@`).

  Matches become `[REDACTED]` and the memory's metadata records `redacted: n`. Patterns are a table
  (pluggable).

## R10. Time and expiration

- **Decision**: an injectable `Clock` (`clock.py`, UTC), so tests control time.
  - Lifetimes come from settings, per type: working 1 h, conversation 30 days, session 7 days, project
    and long-term none.
  - Expiration is checked on every read (expired memories are never returned).
  - Expired memories are purged lazily (at most once per `MEMORY_PURGE_INTERVAL`, 10 min) and by
    `engine.purge_expired()`.

## R11. Context assembly (FR-010)

- **Decision**: `engine.context(agent_query, session, project, max_chars)` assembles, in this order:
  1. working memory of the task;
  2. the conversation summary;
  3. the last messages;
  4. the top project decisions and facts recalled for the query;
  5. long-term preferences.

  Each section is filled within its share of the budget (an unused share is passed on), and each entry is
  cited (`[m<n>] type/kind, date`).

## R12. Tools, scopes and settings

- **Tools**: `remember` (content, type, kind, tags, importance, subject), `recall` (query, types, kinds,
  tags, k), `forget` (id), `summarize_memory` (type, scope).
- **Scopes**: the capability resolves them. The session id comes from the tool call context (default
  `"default"`). The project scope is the project identity, shared with the Knowledge Engine through a new
  public `project_identity(files, root)` in `app/capabilities/project`, extracted from the knowledge
  adapter (no duplicated hashing).
- **Settings**:
  - `MEMORY_ENABLED` (true), `MEMORY_DIR` (`~/.local/share/ai-software-engineer/memory`),
    `MEMORY_BACKEND` (sqlite | memory);
  - lifetimes `MEMORY_TTL_WORKING` / `_CONVERSATION` / `_SESSION` / `_PROJECT` / `_LONG_TERM` (seconds;
    0 = never);
  - `MEMORY_CONVERSATION_MAX_MESSAGES` (60), `MEMORY_CONVERSATION_KEEP_RECENT` (20);
  - `MEMORY_SUMMARY_TIMEOUT` (40), `MEMORY_SEMANTIC` (true), `MEMORY_MAX_CONTENT_CHARS` (8000);
  - `MEMORY_CONTEXT_CHARS` (4000), `MEMORY_TOP_K` (8), `MEMORY_PURGE_INTERVAL` (600);
  - `MEMORY_WEIGHTS` (JSON).
