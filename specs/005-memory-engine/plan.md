# Implementation Plan: Memory Engine

**Branch**: `005-memory-engine` (work on `main`) | **Date**: 2026-12-01 | **Spec**: [spec.md](spec.md)

## Summary

`app/memory/` gives every agent contextual memory.

- **Types**: five memory types (working, conversation, session, project, long-term) share one interface
  (`MemoryStore`), implemented once over a `MemoryRepository` (SQLite by default, in
  `app/providers/memorystore/`) and a `SemanticIndex`. The index reuses the Knowledge Engine's embedding
  service and vector store.
- **Recall**: `MemoryRetriever` ranks memories by meaning, keywords, recency and importance, with
  explanations.
- **Compression and summaries**: `CompressionPolicy` turns old conversation messages into a rolling
  summary and keeps the decisions they contained. `FallbackSummarizer` uses the LLM, with an extractive
  fallback.
- **Facade**: `MemoryEngine` (`remember`, `record_message`, `recall`, `update`, `forget`, `summarize`,
  `context`, `purge_expired`) is reached through `MemoryManager`.
- **Access**: 4 tools, and in-process use.

Decisions: [research.md](research.md). Diagrams: [diagrams.md](diagrams.md), validated in
[graphify/validation.md](graphify/validation.md).

## Technical Context

**Language/Version**: Python 3.12, `mypy --strict`

**Primary Dependencies**: none new. `sqlite3` (standard library) and the existing embeddings, vector store
and LLM providers.

**Storage**: `~/.local/share/ai-software-engineer/memory/memory.db` (Q1) plus vector collections
`mem_<type>_<model>` in the knowledge store.

**Testing**: real SQLite in `tmp_path`, the in-process repository, deterministic fake embeddings (the
Sprint 10 fake), a fake LLM and a controllable clock. No network.

**Performance Goals**: recall under 300 ms excluding the query embedding, on 100k memories.

**Constraints**:

- `MEMORY_SUMMARY_TIMEOUT` is below `TOOL_TIMEOUT` (checked at startup);
- the core imports no capability, tool, graph, agent, `sqlite3` or vendor SDK.

**Scale/Scope**: 4 tools, 5 memory types, 2 repositories, 2 summarizers; about 25 source files and 9
test files.

## Constitution Check

**PASS with one proposed amendment.**

| Principle | How the design complies | Status |
|---|---|---|
| I. Layers & DI | The core depends on ports (repository, semantic index, summarizer, clock) injected by the capability. One block is added to `container.py`. | PASS |
| II. OS isolation | The database file is opened only in `providers/memorystore` (`sqlite3` restricted there by test). | PASS **after amendment** |
| III. Tools | 4 `AsyncCapabilityTool`s, readable errors. | PASS |
| IV. Secure by default | Secrets are redacted before storage and embedding. The memory folder is owner-only and outside the project. Nothing in the project is modified. | PASS |
| V. Tests | Real SQLite, fake embeddings, LLM and clock. Every story is tested. | PASS |
| VI. Reuse | `EmbeddingService` moves to `providers/embeddings` and is shared with knowledge. The vector store, the LLM provider and the project identity (extracted and shared) are reused. | PASS |

### Proposed constitution amendment (needs approval with this plan)

- **1.1.0 → 1.2.0 (MINOR)**: principle II adds "`providers/memorystore/` for the memory database".
  `sqlite3` becomes importable only there (architecture test).

## Project Structure

```text
app/memory/                          # NEW: the engine (no capability, tool, OS or vendor import)
├── __init__.py
├── engine.py        # MemoryEngine facade: remember, record_message, recall, update, forget, summarize, context, purge
├── manager.py       # MemoryManager: registry type -> store, scope rules, lazy purge, compression trigger
├── store.py         # MemoryStore interface + ports: SemanticIndex, Summarizer
├── retriever.py     # MemoryRetriever: candidates (keyword + semantic) -> scored, explained hits
├── summarizer.py    # LLMSummarizer, ExtractiveSummarizer, FallbackSummarizer
├── compression.py   # CompressionPolicy: rolling summary, decision extraction
├── embeddings.py    # VectorSemanticIndex over EmbeddingService + VectorStore (best effort, pending)
├── cache.py         # recall cache keyed by memory version
├── privacy.py       # secret redaction table
├── clock.py         # Clock (UTC), injectable
├── prompts.py  schemas.py  exceptions.py
└── stores/
    ├── base.py      # BaseMemoryStore: the one implementation of the interface
    └── working.py  conversation.py  session.py  project.py  long_term.py   # declarative types

app/providers/memorystore/           # NEW
├── __init__.py  base.py (MemoryRepository, MemoryRecord, RecordFilter)  factory.py
├── sqlite.py        # SQLite + FTS5, WAL, worker thread, owner-only folder
└── memory.py        # in-process repository (working memory, tests)

app/providers/embeddings/service.py  # MOVED from app/knowledge/embeddings.py (shared); knowledge re-exports
app/capabilities/project/identity.py # NEW: project_identity(files, root), extracted from the knowledge adapter
app/capabilities/memory/             # NEW: tool.py, capability.py, prompts.py, scope.py, __init__.py
app/config/settings.py, .env.example, container.py, README.md
.specify/memory/constitution.md      # amendment 1.2.0 after approval

tests/unit/memory/
├── conftest.py  (clock, repositories, fake embeddings, fake LLM)
├── test_repositories.py   # same contract on SQLite and in-process
├── test_stores.py         # interface on the 5 types: store, retrieve, update, delete, list, kinds
├── test_expiration.py     # lifetimes, purge, never returned
├── test_retriever.py      # ranking, filters, semantic, keyword-only fallback, supersession, cache, quality
├── test_summarizer.py     # LLM, fallback on timeout/failure, extractive markers
├── test_compression.py    # rolling summary, decisions to project memory, 500 messages within budget
├── test_privacy.py        # every secret pattern redacted, metadata too
├── test_engine.py         # project memory across restart, isolation, context assembly
└── test_tools.py          # 4 tools via ToolManager, registration, errors
tests/unit/test_architecture.py      # sqlite3 only in providers/memorystore; memory core layering
```

## Implementation Phases

1. **Setup**:
   - amendment, settings;
   - move `EmbeddingService`;
   - extract `project_identity`.
2. **Providers**: repository contract, SQLite, in-process, factory, contract tests.
3. **Core**: schemas, exceptions, clock, privacy, ports, stores (base + 5 types), semantic index, cache.
4. **US1**: retriever and engine recall.
5. **US2**: summarizers, compression.
6. **US3 to US5**: supersession, context, expiration and purge.
7. **Capability**: tools, scope resolution, container.
8. **Polish**:
   - architecture tests;
   - demo;
   - README;
   - Graphify `--phase implemented`;
   - real run (Ollama);
   - gates.

## Complexity Tracking

| Addition | Why Needed | Simpler Alternative Rejected Because |
|---|---|---|
| `providers/memorystore/` (+ amendment) | the database file is an OS side effect (constitution II) | SQLite calls in `app/memory` would put I/O in the domain |
| `stores/conversation.py` | Conversation Memory is a required type | merging it into session memory loses its compression rules |
| `privacy.py`, `clock.py` | secret redaction (rule) and testable expiration | inline regexes and `datetime.now()` scattered through stores |
| `EmbeddingService` moved down | two engines need it (constitution VI) | importing `app/knowledge` from `app/memory` couples two engines |
| `capabilities/project/identity.py` | memory and knowledge share the project identity | duplicating the hashing in both adapters |
