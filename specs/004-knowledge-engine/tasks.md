---
description: "Task list for the Knowledge Engine"
---

# Tasks: Knowledge Engine

**Input**: spec.md, plan.md, research.md, data-model.md, contracts/knowledge-tools.md, quickstart.md

**Tests**: requested by the sprint (chunking, embeddings, indexing, retrieval, ranking, metadata filtering,
vector store abstraction). Deterministic fake embeddings; real local Chroma and Qdrant; no network.

**Gate**: implementation starts only after the owner approves spec.md, diagrams.md and the constitution
amendment (plan.md).

## Phase 1: Setup

- [x] T001 Apply the approved constitution amendment 1.1.0 in `.specify/memory/constitution.md` (plan.md)
- [x] T002 Add optional extras `chroma`, `qdrant` (and dev group) in `pyproject.toml`; `uv lock`; install (R12)
- [x] T003 Add `KNOWLEDGE_*` settings with timeout checks in `app/config/settings.py`; `KNOWLEDGE_` test prefix; `.env.example` (R12)
- [x] T004 [P] Remove the `app/rag/` placeholder (R1)
- [x] T005 [P] Add public `ProjectService.files(path)` in `app/capabilities/project/service.py` with a test (R4)
- [x] T006 [P] Add the `knowledge` capability to `KNOWN_CAPABILITIES` and to analyze/inspect defaults in `app/planning/` (R11); update planning tests

## Phase 2: Providers (blocking)

- [x] T007 Create `EmbeddingProvider` and the registry/factory in `app/providers/embeddings/base.py`, `factory.py` (data-model.md `EmbeddingProvider`)
- [x] T008 [P] Implement Ollama, OpenAI, Gemini adapters in `app/providers/embeddings/` (R2)
- [x] T009 Create `VectorStore`, `VectorRecord`, `VectorHit`, `MetadataFilter` and factory in `app/providers/vectorstore/base.py`, `factory.py` (data-model.md provider level)
- [x] T010 [P] Implement `MemoryVectorStore` in `app/providers/vectorstore/memory.py`
- [x] T011 [P] Implement `ChromaVectorStore` in `app/providers/vectorstore/chroma.py` (R3)
- [x] T012 [P] Implement `QdrantVectorStore` in `app/providers/vectorstore/qdrant.py` (R3)
- [x] T013 Contract tests run on memory, Chroma and Qdrant in `tests/unit/knowledge/test_vectorstores.py`; adapter/factory tests in `test_embeddings.py`; the index folder is created with owner-only permissions (SEC-002)

## Phase 3: Core foundation

- [x] T014 [P] `exceptions.py`, `schemas.py` (data-model.md `Document.*`, `Chunk.*`, `ChunkMetadata.*`, `IndexReport.complete`, `SearchResult.*`, `SearchResponse.results` ≤ k, `ContextBlock.characters` ≤ max_chars)
- [x] T015 [P] `metadata.py`: classification rules and filters (data-model.md `DocumentKind`, `SearchFilters.*`)
- [x] T016 [P] `sources.py` ports (R4)
- [x] T017 Loaders `loaders/base.py`, `markdown.py`, `source_code.py`, `text.py`, prepared `pdf.py`, `html.py`, `docx.py` (FR-003)
- [x] T018 `chunker.py` (R5)
- [x] T019 `embeddings.py` EmbeddingService and `cache.py` (R2, R9)
- [x] T020 Fakes and fixtures in `tests/unit/knowledge/fakes.py`, `conftest.py`; tests `test_loaders.py`, `test_metadata.py`, `test_chunker.py`

## Phase 4: User Story 1 - Index a project (P1)

- [x] T021 [US1] `indexer.py` (incremental, atomic per document, time budget) (R6, R12)
- [x] T022 [US1] `engine.py` index / rebuild / status (collection naming R3)
- [x] T023 [US1] Tests `test_indexer.py`: full, incremental (changed/added/removed), 0 embeddings when unchanged (SC-002), rebuild, budget, secrets never read (SC-003), failure keeps consistency

## Phase 5: User Stories 2 and 3 - Search and context (P1)

- [x] T024 [US2] `ranking.py` (RRF, weights, de-duplication, threshold, explanations) (R7)
- [x] T025 [US2] `retriever.py` (semantic, keyword, hybrid, filters, caches) (R7, R9)
- [x] T026 [US3] Context assembly in `engine.py` with `prompts.py` (R8)
- [x] T027 [US2] Tests `test_ranking.py`, `test_retriever.py`: modes, filters, top-k, de-duplication, quality ≥ 90% on the sample questions (SC-001), not indexed error, context budget, search under 1 s excluding the query embedding (NFR-005)

## Phase 6: Capability and integration

- [x] T028 `app/capabilities/knowledge/` (tools, source adapters, prompt, assembly); register in `app/container.py`
- [x] T029 Tests `test_tools.py`: 4 tools via ToolManager, errors, registration

## Phase 7: User Stories 4 and 5 (P2/P3)

- [x] T030 [US4] Same index+search scenario on Chroma and Qdrant; model change uses a new collection
- [x] T031 [US5] Custom loader registered without engine change

## Phase 8: Polish

- [x] T032 Architecture tests (vendor SDK locations per amendment; knowledge core layering)
- [x] T033 [P] `knowledge` demo in `scripts/test_tools.py`; real run with Ollama `nomic-embed-text`
- [x] T034 [P] README: Knowledge Engine, indexing pipeline, retrieval pipeline, embeddings, vector store abstraction, integration with the Planner and future agents; roadmap
- [x] T035 Quality gates; `graphify update .` + `--phase implemented`; record in `graphify/validation.md`

## Dependencies

Setup → Providers → Core → US1 → US2/US3 → Capability → US4/US5 → Polish.
