# Research: Knowledge Engine

Phase 0 of the plan. Each decision lists what was chosen, why, and what was rejected.

## R1. Layers and where each part lives

- **Decision**:
  - `app/knowledge/` — the engine (the sprint's layout): `engine.py`, `indexer.py`, `retriever.py`,
    `chunker.py`, `embeddings.py`, `ranking.py`, `metadata.py`, `cache.py`, `loaders/`, `prompts.py`,
    `schemas.py`, `exceptions.py`, plus `sources.py` (R4 port).
  - **Provider contracts and vendor implementations** — in `app/providers/` (the existing placeholders):
    - `providers/embeddings/`: `base.py` (`EmbeddingProvider`), `ollama.py`, `openai.py`, `gemini.py`,
      `factory.py`;
    - `providers/vectorstore/`: `base.py` (`VectorStore`, `VectorRecord`, `VectorHit`, `MetadataFilter`),
      `chroma.py`, `qdrant.py`, `memory.py` (dependency-free reference store), `factory.py`.
  - `app/capabilities/knowledge/` — thin capability: tools, the project document source adapter, assembly.
  - The empty placeholder `app/rag/` is removed (superseded by `app/knowledge/`).
- **Rationale**:
  - constitution I/II: vendor SDKs and their storage belong to providers, and providers depend on nothing
    above them;
  - Sprint 7 (R2) set the same rule: a provider's contract lives in `providers/<name>/base.py`;
  - the sprint's `knowledge/vectorstores/{base,chroma,qdrant}.py` is therefore mapped to
    `providers/vectorstore/{base,chroma,qdrant}.py` (Complexity Tracking).
- **Constitution amendment (MINOR, 1.0.0 → 1.1.0), submitted with this plan**: principle II becomes
  "`providers/llm/` for LLM SDKs, `providers/embeddings/` for embedding SDKs, `providers/vectorstore/`
  for vector database SDKs and their on-disk index"; the architecture test's vendor list grows
  accordingly (`chromadb`, `qdrant_client` only in `providers/vectorstore`; embedding classes of
  `langchain_ollama`/`langchain_openai`/`langchain_google_genai` also allowed in `providers/embeddings`).

## R2. Embedding abstraction

- **Decision**: `EmbeddingProvider` (async `embed_documents(texts) -> list[vector]`, `embed_query(text)`,
  properties `name`, `model`, `dimension` discovered on first call). Implementations wrap LangChain
  embedding classes: `OllamaEmbeddings` (default model `nomic-embed-text`, local), `OpenAIEmbeddings`
  (`text-embedding-3-small`), `GoogleGenerativeAIEmbeddings` (`models/text-embedding-004`). A registry +
  `create_embedding_provider(settings)` chooses by `KNOWLEDGE_EMBEDDING_PROVIDER`, like the LLM factory;
  new providers register themselves. Calls are bounded by `KNOWLEDGE_EMBEDDING_TIMEOUT`.
- **`knowledge/embeddings.py`**: `EmbeddingService` — batching (`KNOWLEDGE_EMBEDDING_BATCH_SIZE`),
  bounded concurrency, normalisation (unit vectors → cosine = dot product), query-embedding cache.
- **Rationale**: provider independence (NFR-001); LangChain already has the vendor adapters and is a
  dependency; the async API keeps the loop free (NFR-003).

## R3. Vector store abstraction

- **Decision**: `VectorStore` (async): `ensure(collection, dimension)`, `upsert(collection, records)`,
  `delete(collection, ids | filter)`, `search(collection, vector, k, filter)`,
  `keyword_search(collection, terms, k, filter)`, `documents(collection) -> {document_id: hash}`,
  `existing(collection, ids)`, `drop(collection)`, `count`. `MetadataFilter` is a small neutral language
  (`eq`, `in`, `prefix`) each store translates.
  - **Chroma** (default): `PersistentClient(path)`, cosine space; keyword search via `where_document`
    `$contains` on each term, scored by term matches.
  - **Qdrant**: `QdrantClient(path=...)` local mode (or `url` for a server); cosine; payload full-text
    index on the chunk text for keyword search.
  - **Memory**: numpy store for tests and as a dependency-free fallback.
  Synchronous SDK calls run in worker threads.
- **Collections**: one per (project root, embedding provider + model): name =
  `kb_<sha256(root absolute path)[:12]>_<model slug>`. Changing model ⇒ another collection (US4-2).
- **Rationale**: the application depends on the abstraction only (sprint rule); both stores run locally
  without a server, so tests use the real thing (constitution V).
- **Alternative rejected**: LangChain's `VectorStore` classes — they hide keyword search, filters and
  document hashes behind differing APIs, and would leak LangChain types into the engine.

## R4. Reading the project: reuse, no duplicated logic

- **Decision**: a `DocumentSource` port in `app/knowledge/sources.py` (`async files(path) -> SourceSnapshot`
  with root, files `(path, size)`, units; `async read(path) -> str`). The adapter
  `ProjectDocumentSource` (capability) reuses:
  - the **Project Understanding scanner** for discovery (gitignore, vendored folders, budget) through a
    new public `ProjectService.files(path)`;
  - the **FilesystemService** for reading (secrets invisible, size limits);
  - **Code Intelligence** for code structure (R5).
  Future sources (Git history, external docs) implement the same port.
- **Rationale**: "no duplicated indexing logic"; one set of workspace rules for every capability.

## R5. Chunking

- **Decision**: `Chunker` with per-format strategies, all bounded by `KNOWLEDGE_CHUNK_SIZE` (1,500 chars)
  and `KNOWLEDGE_CHUNK_OVERLAP` (200):
  - Markdown: split by headings, keep the heading path ("Architecture > Tool system") as section metadata;
    long sections split by paragraphs;
  - source code: one chunk per top-level definition (class, function) using the line ranges of a
    `CodeStructure` port (adapter over `CodeIntelligenceService.analyze_file`); module header separate; long
    definitions split by lines; languages without a parser → line windows with overlap;
  - text: paragraphs merged up to the size.
  Chunk id = sha256(model-independent: path + text)[:32] so identical content at the same place is reused.
- **Rationale**: structure-aware chunks retrieve better than fixed windows; Code Intelligence parsing is
  reused, not duplicated.

## R6. Incremental indexing

- **Decision**: every chunk stores `document_id` (path) and `document_hash` (sha256 of the text). On index:
  1. list documents of the source and of the store;
  2. unchanged hash → skip; removed path → delete its chunks; added/changed → chunk, then embed only chunk
     ids the store does not already have (`existing`), upsert, delete stale chunk ids of that document.
  A document is written atomically per document (delete stale + upsert in one batch after its embeddings
  succeed). `rebuild_index` drops the collection first.
- **Rationale**: SC-002 (0 embeddings when unchanged), consistency on failure (edge case).
- **Revised after the real run** (see graphify/validation.md): a single 88 KB README needed more than
  `TOOL_TIMEOUT` of CPU embeddings, so per-document atomicity blocked indexing for good. Chunks are now
  written batch by batch with an empty (pending) document hash; the document gets its hash only when
  its last chunk is written, so it is never taken for indexed early, and the next call reuses the
  written chunks.

## R7. Retrieval and ranking

- **Decision**: `Retriever`:
  - semantic: query embedding (cached) → `search(k × 4 candidates)`;
  - keyword: query terms (identifiers kept whole, stop words removed) → `keyword_search`;
  - hybrid (default): **Reciprocal Rank Fusion** (k=60) of both lists, then `ranking.py` applies:
    kind weights (documentation slightly preferred for "how/why" questions is *not* guessed; weights are
    configuration, default 1.0), duplicate removal (same text hash), minimum fused score, top-k.
  - each result explains itself: semantic rank/score, keyword rank/score, fused score.
- **Rationale**: RRF is robust and needs no score calibration between stores (FR-010, FR-012).

## R8. Context assembly

- **Decision**: `retrieve_context(query, k, max_chars)` returns ordered blocks
  `[n] path:lines (section)` + text, adding results until the budget (`KNOWLEDGE_CONTEXT_CHARS`, 6,000) is
  reached; truncated flag. Prompt text in `prompts.py`.

## R9. Caching

- **Decision**: `cache.py`: LRU for query embeddings (key: model + query) and search results (key: index
  version + query + filters + mode + k). The **index version** changes on every write, so cached results
  never outlive the index (NFR-004).

## R10. Asynchrony and scale

- **Decision**: everything is `async`; vector store SDK calls and file reads run in threads; embeddings in
  batches with a semaphore (`KNOWLEDGE_EMBEDDING_CONCURRENCY`, 2). Indexing streams documents (no whole
  corpus in memory); limits `KNOWLEDGE_MAX_FILE_BYTES` (512 KB) and the project scanner's file budget.

## R11. Planner integration

- **Decision**: `knowledge` joins the planner's known capabilities and the default capabilities of
  `analyze` and `inspect` tasks. In-process, agents call `KnowledgeEngine.retrieve_context()`; feeding
  knowledge into the planner's own interpretation is left to the Supervisor sprint (documented).

## R12. Settings and dependencies

- **Settings**: `KNOWLEDGE_ENABLED` (true), `KNOWLEDGE_EMBEDDING_PROVIDER` (ollama),
  `KNOWLEDGE_EMBEDDING_MODEL` (provider default), `KNOWLEDGE_EMBEDDING_TIMEOUT` (40 s, below
  `TOOL_TIMEOUT`), `KNOWLEDGE_EMBEDDING_BATCH_SIZE` (8), `KNOWLEDGE_EMBEDDING_CONCURRENCY` (1) (lowered from 32/2 after the
  real run on a CPU, see graphify/validation.md),
  `KNOWLEDGE_VECTOR_STORE` (chroma), `KNOWLEDGE_INDEX_DIR` (`~/.cache/ai-software-engineer/knowledge`),
  `KNOWLEDGE_QDRANT_URL` (unset = local mode), `KNOWLEDGE_CHUNK_SIZE` (1500), `KNOWLEDGE_CHUNK_OVERLAP`
  (200), `KNOWLEDGE_MAX_FILE_BYTES` (524288), `KNOWLEDGE_TOP_K` (8), `KNOWLEDGE_MAX_TOP_K` (50),
  `KNOWLEDGE_CONTEXT_CHARS` (6000), `KNOWLEDGE_MIN_SCORE` (0.0).
- **Dependencies** (Q1): optional extras `chroma = ["chromadb>=1.0"]`, `qdrant = ["qdrant-client>=1.12"]`,
  both added to the dev group so tests run on both. Without either installed, `KNOWLEDGE_VECTOR_STORE`
  falls back to the memory store with a warning.
- **Long indexing vs tool timeout**: a first index of a big project with a local model can exceed
  `TOOL_TIMEOUT`. `index_project` indexes within a time budget (`KNOWLEDGE_INDEX_BUDGET`, 40 s after the real run: one batch can run past the budget) and
  returns a partial report ("call again to continue"); because indexing is incremental, each call resumes
  where the previous stopped.
