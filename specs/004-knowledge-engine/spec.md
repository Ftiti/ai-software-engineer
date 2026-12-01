# Feature Specification: Knowledge Engine

**Feature Branch**: `004-knowledge-engine` (work happens on `main`; the spec directory name is independent)

**Created**: 2026-11-30

**Status**: Approved (2026-11-30), including the constitution amendment 1.1.0

**Input**: User description: "Sprint 10 — Knowledge Engine. A centralized knowledge layer providing semantic
search and contextual knowledge to every future agent; not just RAG. Multiple knowledge sources: project
documentation, source code, Markdown, README, API documentation, architecture and design documents,
changelog; Git history and external documentation later. Indexing, chunking, embedding generation,
semantic search, hybrid search, metadata filtering, incremental indexing. Embedding abstraction (Ollama,
OpenAI, Gemini, future providers); vector store abstraction (ChromaDB, Qdrant); loaders for Markdown, source
code and plain text, interfaces for PDF, HTML and DOCX. Tools: index_project, search_knowledge,
retrieve_context, rebuild_index. Scalable, pluggable, provider independent, cacheable, asynchronous."

## User Scenarios & Testing *(mandatory)*

The "user" is an agent (today the single agent and the Planner; later the Supervisor, Architect, Coder,
Tester and Reviewer) working for the developer. The engine works for every kind of project.

### User Story 1 - Index a project (Priority: P1)

The agent asks the engine to index the project. The engine reads the project's documentation and source
code (never its secrets), splits them into meaningful pieces, computes their embeddings and stores them in a
local index outside the project. A report says what was indexed.

**Why this priority**: nothing can be searched before it is indexed.

**Independent Test**: index a sample project with documentation and code in several languages; check the
report, the pieces created and that secret files were never read.

**Acceptance Scenarios**:

1. **Given** a project with a README, architecture notes, a changelog, API docs and source files, **When**
   indexed, **Then** each file becomes pieces tagged with its kind (readme, architecture, changelog, api,
   source...), language, unit and location (section or symbol, lines).
2. **Given** an indexed project where 1 file changed, 1 was added and 1 was deleted, **When** indexed
   again, **Then** only those 3 are processed: unchanged files are not re-read for embedding, deleted files
   leave the index.
3. **Given** `.env`, keys or other secret files, **Then** they are never read nor indexed.
4. **Given** the developer asks to rebuild, **Then** the index is erased and built again from scratch.
5. **Given** a file the engine cannot read (binary, too large, unsupported format such as PDF without its
   extra), **Then** it is skipped and listed in the report; indexing continues.

---

### User Story 2 - Find relevant knowledge (Priority: P1)

The agent asks a question in natural language ("how are tools registered?", "where is the retry policy?")
and receives the most relevant pieces, ranked, each with its source, location, score and a short excerpt.

**Why this priority**: retrieval is the engine's purpose; with Story 1 it is the MVP.

**Independent Test**: on an indexed sample, ask questions whose answers are in known files and check those
files rank first.

**Acceptance Scenarios**:

1. **Given** an indexed project, **When** the agent searches "how are tools registered", **Then** the
   pieces describing tool registration rank above unrelated pieces.
2. **Given** a search by exact identifier ("ToolRegistry"), **When** hybrid search is used, **Then** pieces
   containing the identifier are found even if their meaning is far from the query wording.
3. **Given** filters (only documentation, only Python, only one unit or folder), **Then** only matching
   pieces are returned.
4. **Given** a number of results k, **Then** at most k pieces are returned, best first, without duplicates
   of the same text.
5. **Given** a project not yet indexed, **Then** the agent is told to index it first.

---

### User Story 3 - Context for an agent (Priority: P1)

An agent preparing a plan or a change asks for context about a topic and receives a ready-to-use context
block (within a size budget) with citations it can quote.

**Why this priority**: this is how the Planner and future agents consume knowledge.

**Independent Test**: request context for a topic with a character budget; check the budget, ordering and
citations.

**Acceptance Scenarios**:

1. **Given** a query and a budget, **When** context is retrieved, **Then** the block contains the best
   pieces in rank order, each introduced by its citation (path, lines), within the budget.
2. **Given** the Planner plans a change, **Then** it can name the knowledge capability in its analysis and
   inspection tasks.

---

### User Story 4 - Swap providers (Priority: P2)

The developer chooses the embedding provider (Ollama local by default, OpenAI, Gemini) and the vector store
(Chroma by default, Qdrant) by configuration only.

**Why this priority**: provider independence is required, but defaults work out of the box.

**Independent Test**: run the same indexing and search with each vector store and with fake embeddings;
results are equivalent.

**Acceptance Scenarios**:

1. **Given** `KNOWLEDGE_VECTOR_STORE=qdrant`, **Then** the engine works unchanged on Qdrant.
2. **Given** another embedding model, **Then** a separate index is used (vectors of different models are
   never mixed) and the developer is told to index.

---

### User Story 5 - Extend sources and formats (Priority: P3)

A developer of the agent adds a loader (e.g. PDF when its library is installed) or a future source (Git
history, external docs) without changing the engine.

**Independent Test**: register a custom loader in a test; its documents are indexed and searchable.

### Edge Cases

- Embedding service unreachable or slow → indexing stops with a clear error after a timeout; the index stays
  consistent (no half-written document).
- Very large project → indexing is batched, bounded in concurrency and file count; progress is reported.
- Empty project or nothing indexable → empty index, report says so; searches return no result (not an
  error).
- Query empty or too long → refused / truncated.
- Two projects indexed → separate indexes; searches never mix projects.
- The same text in several files → returned once (best source), others cited.
- File renamed → old path removed, new path indexed (embeddings reused by content).

## Requirements *(mandatory)*

### Functional Requirements

**Sources and loading**

- **FR-001**: The engine MUST index project documentation (Markdown, README, API, architecture, design
  documents, changelog), source code and plain text files, read through the workspace rules (secrets
  invisible, confinement, generated folders and `.gitignore`d files skipped).
- **FR-002**: Each document MUST be classified (readme, changelog, architecture, design, api,
  documentation, source, test, config, text) and tagged with path, language, project unit and size.
- **FR-003**: Loaders MUST be pluggable; Markdown, source code and plain text are implemented; PDF, HTML and
  DOCX loaders have their interface and report "unsupported" until their library is installed. Git history
  and external documentation are future sources behind the same source interface.

**Indexing**

- **FR-004**: Documents MUST be split into chunks that respect structure: Markdown by headings, source code by
  definitions (functions, classes) when the language is understood by Code Intelligence, otherwise by line
  windows with overlap; text by paragraphs; all within a configurable size.
- **FR-005**: Chunk embeddings MUST be generated through the embedding abstraction, in batches,
  asynchronously, with bounded concurrency.
- **FR-006**: Indexing MUST be incremental: only added or changed documents are processed, deleted ones are
  removed, and a chunk whose content was already embedded with the same model is not embedded again.
- **FR-007**: A rebuild MUST erase the project's index and index everything again.
- **FR-008**: Each project and embedding model MUST have its own index; indexes are persisted outside the
  workspace (Clarification Q2).

**Retrieval**

- **FR-009**: Semantic search MUST return the top-k chunks most similar to a query, with score.
- **FR-010**: Hybrid search MUST combine semantic and keyword matching (exact identifiers, rare words) into
  one ranking.
- **FR-011**: Metadata filters MUST restrict results by document kind, language, unit, path prefix.
- **FR-012**: Ranking MUST order results by fused score, drop duplicates and low scores, and explain each
  result (semantic score, keyword score, kind).
- **FR-013**: Context retrieval MUST assemble the best chunks into a cited context block within a budget.

**Integration**

- **FR-014**: Tools `index_project`, `search_knowledge`, `retrieve_context`, `rebuild_index` MUST be
  registered in the Tool System; the engine MUST also be usable in-process by agents.
- **FR-015**: The Planner MUST know the knowledge capability by name and request it for analysis and
  inspection tasks.

### Non-Functional Requirements

- **NFR-001 (Provider independent)**: the engine depends only on an embedding abstraction and a vector store
  abstraction; Ollama, OpenAI, Gemini, Chroma and Qdrant are interchangeable by configuration.
- **NFR-002 (Pluggable)**: loaders, chunkers, embedding providers and vector stores are added by registering
  one implementation.
- **NFR-003 (Asynchronous)**: indexing and search never block the event loop.
- **NFR-004 (Cacheable)**: query embeddings and search results are cached until the index changes;
  embeddings are never recomputed for unchanged content.
- **NFR-005 (Scalable)**: a 2,000-file project indexes with bounded memory; a re-index of an unchanged
  project costs no embedding call; a search answers in under 1 second excluding the embedding call.
- **NFR-006 (Quality)**: typed, linted, tested with deterministic fake embeddings and real local Chroma and
  Qdrant; no network.

### Security Requirements

- **SEC-001**: Only files visible through the workspace rules are read; secrets are never indexed.
- **SEC-002**: The index lives under the user's cache directory with owner-only permissions; it contains
  copies of project text and is documented as such.
- **SEC-003**: Indexing reads only; it never modifies the project.

### Key Entities

- **Document**: source path, kind, language, unit, content hash, text.
- **Chunk**: id (content-based), document, text, position (section/symbol, lines), metadata.
- **Embedding**: vector of a chunk or query, model, dimension.
- **Index**: one per (project, embedding model); documents with their hashes; chunks with vectors.
- **Search result**: chunk, scores (semantic, keyword, fused), rank, excerpt, citation.
- **Context block**: query, cited chunks, size, truncated flag.
- **Index report**: documents seen, indexed, unchanged, removed, skipped (with reasons), chunks added and
  reused, duration.

## Success Criteria *(mandatory)*

- **SC-001**: On the sample corpus, the expected source ranks first for at least 90% of the test questions
  (hybrid search).
- **SC-002**: Re-indexing an unchanged project performs 0 embedding computations.
- **SC-003**: 0 secret files read or indexed in the test suite.
- **SC-004**: Switching vector store (Chroma/Qdrant) or embedding provider needs configuration only, proven
  by tests running the same scenario on both stores.
- **SC-005**: Every tool error is a readable message.

## Constraints

- Vendor SDKs (embedding services, vector databases) live in `app/providers/` (constitution II; see the
  amendment proposed in plan.md).
- The knowledge core imports no capability, tool, graph or agent; it reads the project through ports.

## Assumptions

- Default embeddings: Ollama `nomic-embed-text` (local, offline). Default vector store: Chroma, persisted
  locally; Qdrant in local mode or against a server (Clarification Q1).
- Token counts are approximated by characters (no tokenizer dependency).
- Git history and external documentation are designed for (source interface) but not implemented.

## Clarifications

### Session 2026-11-30

- Q1: Vector stores? → A: install both ChromaDB and Qdrant (optional extras); Chroma is the default.
- Q2: Where is the index stored? → A: outside the project, in `~/.cache/ai-software-engineer/knowledge/`.
- Q3: Review gate? → A: stop after the specification and diagrams for approval before coding.
