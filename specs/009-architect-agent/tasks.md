# Tasks: Architect Agent

**Input**: [spec.md](spec.md), [plan.md](plan.md), [research.md](research.md), [data-model.md](data-model.md),
[contracts/architect-api.md](contracts/architect-api.md)

Tests are required. `[P]` = can run in parallel (different files).

## Phase 1: Setup

- [x] T001 Constitution amendment 1.5.0 (`providers/documents/`) in `.specify/memory/constitution.md`
- [x] T002 `ARCHITECT_*` and `DOCUMENTS_*` settings; `ARCHITECT_`/`DOCUMENTS_` test prefixes; `.env.example`
- [x] T003 [P] `app/providers/documents/` (DocumentStore: owner-only folder, slugged names, size limit) and `app/capabilities/documents/` (`save_document`, `list_documents`, read-only, Redactor) + `tests/unit/documents/test_documents.py`
- [x] T004 [P] `dependency_graph` tool in Code Intelligence (data-model.md `GraphNode.*`, `GraphEdge.*`, `DependencyGraph.*`) + `tests/unit/code_intelligence/test_dependency_graph.py`
- [x] T005 `AgentBuildContext` + `build_agent` hook in `app/agents/base/`; the Supervisor's `review_plan` equips tasks with their agent's capabilities (+ tests)

## Phase 2: User Story 1 — the architecture report (P1)

- [x] T006 [US1] `schemas.py`, `exceptions.py`, `prompts.py` (data-model.md entities)
- [x] T007 [US1] `analyzer.py` (FactGatherer: tools, coverage notes) + `test_analyzer.py` (SC-004)
- [x] T008 [US1] `dependency_analyzer.py` (components, SCC cycles, metrics, public API, impact) + `test_dependency_analyzer.py` (SC-005)
- [x] T009 [US1] `smell_detector.py` (7 smells, patterns) + `test_smell_detector.py` (SC-001)

## Phase 3: User Story 2 — the technical design (P1)

- [x] T010 [US2] `estimator.py` + `test_estimator.py`
- [x] T011 [US2] `strategist.py` (sequence, migration, rollback, risks, criteria) + `test_strategist.py`
- [x] T012 [US2] `designer.py` (LLM JSON, text, failure → template) + `test_designer.py` (SC-002)

## Phase 4: User Stories 3–4 — keep, share, delegate (P2)

- [x] T013 [US3] `reporter.py` (Markdown, save_document, remember) + `test_reporter.py`
- [x] T014 [US4] `agent.py` pipeline + `__init__.py` (`build_agent`) + `test_agent.py` through the Supervisor and the Runtime (SC-003)

## Phase 5: Polish

- [x] T015 `app/container.py`: documents capability, agent factories; architecture tests (architect decoupling, documents provider home)
- [x] T016 [P] README: Architect Agent (analysis, design, deliverables, smells, coverage), documents capability, configuration, roadmap, diagrams
- [x] T017 Real run on this repository; gates; `graphify update .` + `--phase implemented`; `graphify/validation.md`
