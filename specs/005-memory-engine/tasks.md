---
description: "Task list for the Memory Engine"
---

# Tasks: Memory Engine

**Input**: spec.md, plan.md, research.md, data-model.md, contracts/memory-tools.md

**Tests**: requested (storing, retrieving, summarization, expiration, semantic search, project memory).
Real SQLite in `tmp_path`; fake embeddings, LLM and clock; no network.

**Gate**: implementation starts only after the owner approves spec.md, diagrams.md and the constitution
amendment 1.2.0.

## Phase 1: Setup

- [x] T001 Apply constitution amendment 1.2.0 (`providers/memorystore/`) in `.specify/memory/constitution.md`
- [x] T002 `MEMORY_*` settings with timeout check in `app/config/settings.py`; `MEMORY_` test prefix; `.env.example` (R12)
- [x] T003 [P] Move `EmbeddingService` to `app/providers/embeddings/service.py`; `app/knowledge/embeddings.py` extends it as `KnowledgeEmbeddingService` (readable knowledge errors) (R4)
- [x] T004 [P] Extract `project_identity(files, root)` to `app/capabilities/project/identity.py`; use it in the knowledge adapter (R12)

## Phase 2: Providers

- [x] T005 `MemoryRepository`, `MemoryRecord`, `RecordFilter` in `app/providers/memorystore/base.py` (data-model.md repository level)
- [x] T006 [P] `SqliteMemoryRepository` (FTS5, WAL, worker thread, lock, 0700 folder) in `sqlite.py` (R3)
- [x] T007 [P] `InProcessMemoryRepository` in `memory.py`; factory in `factory.py`
- [x] T008 Repository contract tests on both in `tests/unit/memory/test_repositories.py`, including owner-only folder and persistence across reopen

## Phase 3: Core

- [x] T009 [P] `schemas.py`, `exceptions.py`, `clock.py` (data-model.md `MemoryItem.*`, `NewMemory.*`, `MemoryQuery.k`, `MemoryHit.*`, `MemoryContext.characters` ≤ max_chars)
- [x] T010 [P] `privacy.py` redaction table (R9) + `test_privacy.py`
- [x] T011 `store.py` (interface + ports), `stores/base.py`, five types (R2, R10) + `test_stores.py`
- [x] T012 `embeddings.py` VectorSemanticIndex (best effort, pending) and `cache.py` (R4)

## Phase 4: US1 Remember and recall

- [x] T013 [US1] `retriever.py` scoring, filters, supersession penalty, explanations (R5)
- [x] T014 [US1] `manager.py`, `engine.py` remember / recall / update / forget
- [x] T015 [US1] `test_retriever.py`: ranking quality ≥ 90% (SC-001), filters, semantic vs keyword-only fallback, cache, recall under 300 ms on 10k memories (NFR-005)

## Phase 5: US2 Conversations and summaries

- [x] T016 [US2] `summarizer.py` (LLM with timeout, extractive, fallback) and `prompts.py` (R6) + `test_summarizer.py`
- [x] T017 [US2] `compression.py` rolling summary, decisions to project memory (R7) + `test_compression.py` (500 messages within budget, SC-003)

## Phase 6: US3–US5

- [x] T018 [US3] Supersession by subject (R8); persistence across restart and project isolation in `test_engine.py` (SC-004)
- [x] T019 [US4] `engine.context` (R11) tests in `test_engine.py`
- [x] T020 [US5] Expiration and lazy purge (R10) + `test_expiration.py` (SC-005)

## Phase 7: Capability

- [x] T021 `app/capabilities/memory/` (tools, scope resolution, prompt, assembly); register in `app/container.py` + `test_tools.py`

## Phase 8: Polish

- [x] T022 Architecture tests: `sqlite3` only in `providers/memorystore`; memory core layering
- [x] T023 [P] `memory` demo in `scripts/test_tools.py`; real run (Ollama embeddings + LLM summary)
- [x] T024 [P] README: memory architecture, types, retrieval strategy, compression strategy; roadmap
- [x] T025 Gates; `graphify update .` + `--phase implemented`; record in `graphify/validation.md`
