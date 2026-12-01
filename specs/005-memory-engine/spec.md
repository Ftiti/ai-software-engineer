# Feature Specification: Memory Engine

**Feature Branch**: `005-memory-engine` (work happens on `main`; the spec directory name is independent)

**Created**: 2026-12-01

**Status**: Approved (2026-12-01), including the constitution amendment 1.2.0

**Input**: User description: "Sprint 11 — Memory Engine. A production-ready Memory Engine providing contextual
memory to every future agent, with multiple scopes: working, conversation, session, project and long-term
memory, all behind a common interface supporting store, retrieve, update, delete, summarize and search, with
metadata, expiration, persistence and embeddings for semantic recall. It must remember conversations and
project decisions, summarize long histories, retrieve relevant memories, compress old conversations and
support semantic retrieval. Scalable, provider independent, asynchronous, pluggable, cacheable."

## User Scenarios & Testing *(mandatory)*

The "user" is an agent (today the single agent, the Planner; later the Supervisor and the specialists)
working for the developer. Memory belongs to the developer's machine (Clarification Q1).

### User Story 1 - Remember and recall (Priority: P1)

An agent stores what matters (a message, a decision, a fact, a preference) in the right scope and later
recalls the memories relevant to what it is doing, ranked, with why each was recalled.

**Why this priority**: memory has no value until it can be written and found again.

**Independent Test**: store memories of each type; recall by keyword, by meaning and by filters; check the
ranking and that nothing leaks between scopes.

**Acceptance Scenarios**:

1. **Given** memories in several types and scopes, **When** an agent recalls "which database did we
   choose?" for a project, **Then** the project decision "We use PostgreSQL" ranks first, and memories of
   other projects never appear.
2. **Given** a memory, **When** it is updated or deleted, **Then** later recalls reflect the change.
3. **Given** filters (types, kinds, tags, time range), **Then** only matching memories are returned.
4. **Given** the same question asked twice with nothing changed, **Then** the second answer comes from the
   cache.

---

### User Story 2 - Remember conversations and summarize them (Priority: P1)

The conversation between the developer and the agents is remembered. When it grows long, older messages are
compressed into a summary (written by the LLM, or by a simple extractive summary when the LLM is too slow —
Clarification Q2), so the recent messages plus the summary always fit in a context budget.

**Why this priority**: long sessions are the norm; without compression context overflows or is lost.

**Independent Test**: append many messages; check compression triggers, the summary replaces the old
messages, decisions found in them are kept in project memory, and the context stays within its budget.

**Acceptance Scenarios**:

1. **Given** a conversation longer than the configured limit, **When** a message is added, **Then** the
   oldest messages (except the most recent ones) are replaced by one summary memory.
2. **Given** compressed messages contained a decision ("we decided to use JWT"), **Then** it is also stored
   as a project decision.
3. **Given** the LLM is unavailable or exceeds its time limit, **Then** an extractive summary is used and a
   warning says so.
4. **Given** a request to summarize a scope, **Then** a short summary of its memories is returned.

---

### User Story 3 - Remember project decisions across sessions (Priority: P1)

Decisions, conventions and facts about a project survive the end of the session and the restart of the
agent; a later session on the same project recalls them.

**Why this priority**: an engineering agent that forgets past decisions repeats mistakes.

**Independent Test**: store project decisions, restart the engine on the same storage, recall them.

**Acceptance Scenarios**:

1. **Given** decisions stored for project P, **When** the engine restarts, **Then** they are recalled for
   P and not for project Q.
2. **Given** a decision superseded by a newer one on the same subject, **Then** the newer ranks first and
   the older is marked superseded.

---

### User Story 4 - Context for an agent (Priority: P2)

An agent asks for its memory context (current task, recent conversation, conversation summary, relevant
project decisions, long-term preferences) as one cited block within a size budget.

**Independent Test**: build context with a budget; check sections, order and budget.

### User Story 5 - Expiration and privacy (Priority: P2)

Short-lived memories expire on their own; secrets never enter memory.

**Acceptance Scenarios**:

1. **Given** default lifetimes (working 1 h, session 7 days, conversation 30 days, project and long-term
   never), **When** a memory expires, **Then** it is no longer recalled and is purged.
2. **Given** a message containing an API key, token, password or private key, **When** stored, **Then** the
   secret is replaced by `[REDACTED]` before anything is written or embedded.

### User Story 6 - Swap and extend (Priority: P3)

Storage, embeddings, summarizer and memory types are replaceable or extensible by configuration or by
registering one implementation.

### Edge Cases

- Embedding service unavailable → memories are still stored and keyword recall works; semantic recall
  resumes once embeddings are available (pending memories are embedded later).
- Storage unavailable or corrupted → readable error; nothing half written.
- Concurrent writes from several agents → serialized, no lost update.
- Very large memory content → truncated to a configured size, with a warning.
- Empty query → most recent and most important memories of the scope.
- Clock: expiration uses timezone-aware UTC times.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: Five memory types MUST implement one interface: working (current task, process only),
  conversation (messages of a session), session (state and notes of a session), project (decisions,
  conventions, facts of a project), long-term (developer preferences and lessons, across projects).
- **FR-002**: The interface MUST offer store, retrieve (by id), update, delete, search and summarize, plus
  listing by scope.
- **FR-003**: Every memory MUST carry: type, scope key (session or project), kind (message, decision, fact,
  preference, note, summary, task), content, metadata (tags, role, source), importance, creation and update
  times, optional expiration.
- **FR-004**: Memories MUST persist across restarts (except working memory) in local storage outside the
  project (Clarification Q1).
- **FR-005**: Each memory type MUST have a default lifetime; expired memories MUST NOT be returned and MUST be
  purged.
- **FR-006**: Recall MUST combine semantic similarity (embeddings), keyword matching, recency and importance
  into one explained ranking, with filters (types, kinds, tags, time range) and top-k.
- **FR-007**: Conversations MUST be compressed when they exceed a configured size: old messages become a
  summary memory; recent messages are kept.
- **FR-008**: Summaries MUST be written by the LLM within a time limit, with an extractive fallback
  (Clarification Q2).
- **FR-009**: Decisions found during compression and decisions stored explicitly MUST be kept as project
  memories; a newer decision on the same subject supersedes the older.
- **FR-010**: The engine MUST build a context block for an agent within a character budget.
- **FR-011**: Secrets MUST be redacted before storage and embedding.
- **FR-012**: The engine MUST be usable in-process by agents and orchestration, and through tools
  `remember`, `recall`, `forget`, `summarize_memory`.

### Non-Functional Requirements

- **NFR-001 (Provider independent)**: storage, embeddings and summarizer are behind abstractions; the
  defaults are SQLite (standard library), the Knowledge Engine's embedding providers and vector store, and
  the configured LLM.
- **NFR-002 (Asynchronous)**: no operation blocks the event loop.
- **NFR-003 (Pluggable)**: a new memory type, store or summarizer is one class and one registration.
- **NFR-004 (Cacheable)**: recall results cached until the memory changes; embeddings reused.
- **NFR-005 (Scalable)**: 100,000 memories per database; recall under 300 ms excluding the query
  embedding; bounded working memory.
- **NFR-006 (Quality)**: typed, linted, tested with fake embeddings and a fake LLM; no network.

### Key Entities

- **Memory item**: id, type, scope key, kind, content, metadata, importance, timestamps, expiration,
  superseded flag, embedding state.
- **Memory query**: text, types, scope, kinds, tags, time range, k.
- **Memory hit**: item, scores (semantic, keyword, recency, importance, final), reasons.
- **Summary**: scope, text, covered items, method (llm or extractive).
- **Memory context**: sections (task, recent conversation, summary, decisions, preferences), citations,
  size.

## Success Criteria *(mandatory)*

- **SC-001**: In the test scenarios, the expected memory ranks first for at least 90% of recall questions.
- **SC-002**: 0 secrets stored in the test suite.
- **SC-003**: After compression, a 500-message conversation yields context within its budget and keeps every
  decision it contained.
- **SC-004**: Project memories survive a restart and never leak to another project.
- **SC-005**: Expired memories are never returned.

## Constraints

- The memory core imports no capability, tool, graph or agent; storage lives in `app/providers/`
  (constitution II; an amendment is proposed in plan.md).

## Assumptions

- One developer per machine; no multi-user access control.
- Time is UTC; durations are configurable.
- Integration into the LangGraph graph (automatic conversation recording) belongs to the agent-loop sprint;
  this sprint provides the engine and its tools.

## Clarifications

### Session 2026-12-01

- Q1: Where is memory stored? → A: outside the project, in `~/.local/share/ai-software-engineer/memory/`.
- Q2: How are long conversations summarized? → A: by the LLM, with an extractive fallback when it fails or is
  too slow.
- Q3: Review gate? → A: stop after the specification and diagrams for approval before coding.
- Not asked (rule): secrets are never stored (redaction).
