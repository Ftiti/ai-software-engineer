# Implementation Plan: Knowledge Engine

**Branch**: `004-knowledge-engine` (work on `main`) | **Date**: 2026-11-30 | **Spec**: [spec.md](spec.md)

## Summary

`app/knowledge/` is the knowledge layer:

- **Indexing**: loaders turn project files into typed documents, the chunker splits them by structure, and
  `EmbeddingService` embeds the chunks (batched, cached, asynchronous). `Indexer` writes them to a
  `VectorStore`, incrementally.
- **Retrieval**: `Retriever` combines semantic and keyword search (hybrid, reciprocal rank fusion), applies
  metadata filters, and `ranking.py` orders, de-duplicates and explains the results.
- **Facade**: `KnowledgeEngine` exposes index, search, context and rebuild.
- **Providers**: the vendors (Ollama/OpenAI/Gemini embeddings, Chroma/Qdrant/memory stores) live in
  `app/providers/embeddings` and `app/providers/vectorstore`, behind abstractions.
- **Reuse**: the project is read through a `DocumentSource` port whose adapter reuses the Project
  Understanding scanner, the Filesystem capability and Code Intelligence.
- **Tools and planner**: 4 tools; the planner learns the `knowledge` capability.

Decisions: [research.md](research.md). Diagrams: [diagrams.md](diagrams.md), validated in
[graphify/validation.md](graphify/validation.md).

## Technical Context

**Language/Version**: Python 3.12 (uv), `mypy --strict`

**Primary Dependencies**:

- existing: LangChain embedding classes (`langchain-ollama`, `-openai`, `-google-genai`) and numpy;
- **new optional extras**: `chromadb` and `qdrant-client` (Q1), both added to the dev group.

**Storage**: vector index under `~/.cache/ai-software-engineer/knowledge/` (Q2), one collection per
(project, embedding model).

**Testing**:

- a deterministic fake embedding provider (hashed bag of words, so similar texts give similar vectors);
- real Chroma and Qdrant (local mode) in `tmp_path`, plus the memory store;
- no network.

**Performance Goals**:

- search under 1 s excluding the query embedding;
- an unchanged re-index computes 0 embeddings;
- bounded memory: documents are streamed.

**Constraints**:

- `KNOWLEDGE_EMBEDDING_TIMEOUT` and `KNOWLEDGE_INDEX_BUDGET` stay below `TOOL_TIMEOUT` (checked at
  startup);
- the core imports no capability, tool or OS module.

**Scale/Scope**: 4 tools, 3 implemented loaders + 3 prepared, 3 embedding providers, 3 vector stores;
about 30 source files and 10 test files.

## Constitution Check

*Gate before Phase 0 and after Phase 1: **PASS with one proposed amendment** (see below).*

| Principle | How the design complies | Status |
|---|---|---|
| I. Layers & composition root | The core depends on ports and on the provider abstractions. The capability adapts the project. One block is added to `container.py`. | PASS |
| II. OS isolation | The vector store SDKs and the on-disk index are in `providers/vectorstore`, and the embedding SDKs in `providers/embeddings`. The core uses no `os`, `pathlib` or vendor import. | PASS **after amendment** |
| III. Tool system | 4 `AsyncCapabilityTool`s with readable errors. | PASS |
| IV. Secure by default | Files are read through the workspace rules (secrets never indexed). The index is outside the workspace with owner-only permissions. Indexing never writes to the project. | PASS |
| V. Tests | Real Chroma and Qdrant locally, deterministic fake embeddings. Every story is covered. | PASS |
| VI. Simplicity & reuse | File discovery reuses the project scanner, reading reuses the filesystem service, code chunks reuse Code Intelligence, and settings and factories follow the LLM layer's pattern. | PASS |

### Proposed constitution amendment (needs the owner's approval with this plan)

- **Version 1.0.0 → 1.1.0 (MINOR).** Principle II currently lists `providers/llm/` as the only home of
  vendor SDKs. It becomes:

  > `providers/llm/` for LLM SDKs, `providers/embeddings/` for embedding SDKs,
  > `providers/vectorstore/` for vector database SDKs and the index they persist.

- **Architecture test update**:
  - `chromadb` and `qdrant_client` are importable only in `providers/vectorstore`;
  - LangChain embedding packages are importable in `providers/llm` and `providers/embeddings`.

## Project Structure

```text
app/knowledge/                        # NEW: the engine (no capability, tool, OS or vendor import)
├── __init__.py
├── engine.py          # KnowledgeEngine: index, rebuild, search, retrieve_context, status
├── indexer.py         # Indexer: incremental, atomic per document, time budget
├── retriever.py       # Retriever: semantic, keyword, hybrid (RRF), filters
├── ranking.py         # fusion, weights, de-duplication, thresholds, explanations
├── chunker.py         # Chunker: markdown / code (CodeStructure port) / text strategies
├── embeddings.py      # EmbeddingService: batching, concurrency, normalisation, cache
├── metadata.py        # document classification rules, SearchFilters -> MetadataFilter
├── cache.py           # LRU caches (query embeddings, results), index versioning
├── sources.py         # DocumentSource and CodeStructure ports, SourceSnapshot
├── loaders/
│   ├── base.py        # DocumentLoader, LoaderRegistry
│   ├── markdown.py  source_code.py  text.py      # implemented
│   └── pdf.py  html.py  docx.py                  # prepared interfaces ("unsupported" until installed)
├── prompts.py  schemas.py  exceptions.py

app/providers/embeddings/             # was an empty placeholder
├── __init__.py  base.py (EmbeddingProvider)  factory.py
└── ollama.py  openai.py  gemini.py
app/providers/vectorstore/            # was an empty placeholder
├── __init__.py  base.py (VectorStore, VectorRecord, VectorHit, MetadataFilter)  factory.py
└── chroma.py  qdrant.py  memory.py

app/capabilities/knowledge/           # NEW: thin capability
├── __init__.py  capability.py  tool.py  prompts.py
└── source.py          # ProjectDocumentSource (project scanner + filesystem) + CodeIntelligenceStructure

app/capabilities/project/service.py   # CHANGED: public files(path) (reuse of the scanner)
app/planning/context.py, task.py      # CHANGED: "knowledge" capability (analyze / inspect tasks)
app/rag/                              # REMOVED (empty placeholder)
app/config/settings.py, .env.example, pyproject.toml (extras), container.py
.specify/memory/constitution.md       # CHANGED after approval: amendment 1.1.0

tests/unit/knowledge/
├── conftest.py  fakes.py (deterministic embeddings, sample corpus)
├── test_chunker.py  test_loaders.py  test_metadata.py
├── test_embeddings.py        # service batching/cache + provider factory and adapters (no network)
├── test_vectorstores.py      # the same contract tests on memory, Chroma and Qdrant
├── test_indexer.py           # full, incremental, rebuild, budget, secrets, atomicity
├── test_retriever.py  test_ranking.py   # semantic, keyword, hybrid, filters, ranking, dedup, quality
└── test_tools.py             # 4 tools via ToolManager, errors, registration
tests/unit/test_architecture.py       # CHANGED: vendor and layering rules
```

## Implementation Phases (input for /speckit-tasks)

1. **Setup**:
   - dependencies (extras), settings, constitution amendment;
   - remove `app/rag`;
   - `ProjectService.files()`;
   - planner capability name.
2. **Providers**: embedding abstraction + 3 adapters + factory; vector store abstraction + memory, Chroma,
   Qdrant + factory; contract tests on all stores.
3. **Core foundation**: schemas, exceptions, metadata, sources ports, loaders, chunker, embeddings
   service, cache.
4. **US1**: indexer (incremental, atomic, budget), engine `index` / `rebuild`.
5. **US2/US3**: retriever, ranking, context; engine `search` / `retrieve_context`.
6. **Capability**: tools, adapters, container.
7. **US4/US5**: same scenario on both stores, model change, custom loader.
8. **Polish**:
   - architecture tests;
   - demo script;
   - README;
   - Graphify `--phase implemented`;
   - quality gates.

## Complexity Tracking

| Deviation / addition | Why Needed | Simpler Alternative Rejected Because |
|---|---|---|
| `knowledge/vectorstores/*` mapped to `providers/vectorstore/*`; embedding adapters in `providers/embeddings/` | vendor SDKs and disk storage belong to providers (constitution I/II, Sprint 7 R2) | keeping Chroma/Qdrant in `app/knowledge` would put vendor and OS code in the domain layer |
| `providers/vectorstore/memory.py` | dependency-free fallback and fast unit tests | tests on Chroma only would be slow and need the extra |
| `knowledge/sources.py` | ports to the project (reuse of scanner, filesystem, Code Intelligence) | importing capabilities in the core couples layers |
| `loaders/html.py`, `loaders/docx.py` | the sprint requires prepared interfaces for HTML and DOCX | stuffing three formats in `pdf.py` mixes unrelated loaders |
| time budget on `index_project` | a first index on a local CPU model can exceed `TOOL_TIMEOUT` | unbounded indexing would be cancelled by the tool manager mid-way |
