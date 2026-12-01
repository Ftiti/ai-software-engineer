# Tasks: Agent Runtime

**Input**: [spec.md](spec.md), [plan.md](plan.md), [research.md](research.md), [data-model.md](data-model.md),
[contracts/runtime-api.md](contracts/runtime-api.md)

Tests are required by the sprint. `[P]` = can run in parallel (different files).

## Phase 1: Setup

- [x] T001 Apply constitution amendment 1.3.0 (`providers/runtimestore/`) in `.specify/memory/constitution.md`
- [x] T002 `RUNTIME_*` settings with startup checks in `app/config/settings.py`; `RUNTIME_` test prefix in `tests/conftest.py`; `.env.example`
- [x] T003 [P] `read_only` flag on `BaseTool` and `ToolSpec` (`app/tools/base.py`, `app/tools/interfaces.py`); mark read-only tools in every capability; test that every local tool declares it consciously (R4)

## Phase 2: Foundational (core model)

- [x] T004 [P] `state.py` (data-model.md `RuntimeState`, `TaskState`, transitions) and `lifecycle.py` + `test_state.py`
- [x] T005 [P] `context.py` (data-model.md `ExecutionContext.*`, `ContextPiece`) with `evolve` + `test_context.py`
- [x] T006 [P] `schemas.py` (data-model.md `WorkPlan`, `WorkTask`, `TaskRun`, `ToolCallRecord`, `ExecutionResult`, `ExecutionRecord`), `exceptions.py`, `ports.py`
- [x] T007 [P] `events.py` (event types, `EventBus`) + `test_events.py` (R8)
- [x] T008 [P] `hooks.py` + `test_hooks.py` (R9)
- [x] T009 `middleware.py`: chain + logging, metrics, tracing, authorization, rate limiting + `test_middleware.py` (R10)

## Phase 3: User Story 1 — a request runs end to end (P1)

- [x] T010 [US1] `scheduler.py` (ready tasks, skip propagation, bounded waves) + `test_scheduler.py` (R11)
- [x] T011 [US1] `dispatcher.py` (handler registry, plan / task / tool operations through middleware) + `test_dispatcher.py`
- [x] T012 [US1] `execution.py` and `session.py` (record, one active execution per session, cancellation token)
- [x] T013 [US1] `runtime.py` pipeline: context, sources in parallel, plan, execute, respond; events at each step
- [x] T014 [US1] `handlers/response.py` (LLM with timeout ► template) and `prompts.py` (R13)
- [x] T015 [US1] `test_runtime.py`: lifecycle and event order (SC-001), dependencies, unavailable sources, overhead under 50 ms for 10 tasks (SC-005)

## Phase 4: User Story 2 — approvals and questions (P1)

- [x] T016 [US2] WAITING for approvals and questions; `resume(approvals, answers)`; refusal ► REJECTED + dependants SKIPPED (R6) + tests in `test_runtime.py`
- [x] T017 [US2] Read-only enforcement: tools offered and authorization middleware (SC-002) + tests

## Phase 5: User Story 3 — the tool loop (P1)

- [x] T018 [US3] `handlers/tool_loop.py`: tool specs of the task's capabilities, LLM ⇄ ToolManager loop, limits, truncation, model without tool support (R12) + `test_tool_loop.py`

## Phase 6: User Story 4 — history and resume (P2)

- [x] T019 [P] [US4] `app/providers/runtimestore/` (base, SQLite with WAL and owner-only folder, in-process, lazy factory) + `test_store.py`
- [x] T020 [US4] Persist records and events; resume after a restart; `history(session)`; storage failure ► warning (SC-003)

## Phase 7: User Story 5 & 6 — extend, observe, cancel (P2/P3)

- [x] T021 [US5] Registration of sources, handlers, middleware, hooks; a second handler routed by `WorkTask.handler` (SC-004)
- [x] T022 [US6] `cancel()` for running and waiting executions + tests

## Phase 8: Adapters and wiring

- [x] T023 [P] `app/capabilities/planning/runtime.py` (`PlannerPlanSource`: ExecutionPlan ► WorkPlan, refusals ► rejected)
- [x] T024 [P] `app/capabilities/memory/runtime.py` (`MemoryContextSource`, `MemoryRecorder`) and `app/capabilities/knowledge/runtime.py` (`KnowledgeContextSource`)
- [x] T025 [P] `app/capabilities/project/runtime.py` (`WorkspaceProjectIdentifier`)
- [x] T026 `build_runtime()` in `app/container.py` (capability ► tool catalog, middleware order) + `test_integration.py` (real planner and tools, fake LLM)
- [x] T027 `scripts/run_request.py` CLI (events, approvals, questions, history, resume)

## Phase 9: Polish

- [x] T028 Architecture tests: runtime layering, `sqlite3` only in the two store providers, only the composition root and adapters import `app.runtime`
- [x] T029 [P] README: runtime architecture, lifecycle, event system, execution context, scheduler, dispatcher; configuration; roadmap
- [x] T030 Real run with Ollama (a tool-calling model); gates; `graphify update .` + `--phase implemented`; record in `graphify/validation.md`

## Dependencies

Setup ► Foundational ► US1 ► (US2, US3) ► US4 ► US5/US6 ► Adapters ► Polish. Within each phase, `[P]` tasks touch
different files.

## Implementation strategy

MVP = Phases 1–3 with fake ports (a request runs end to end). Then approvals and the real tool loop, then
persistence, then the adapters that connect the real engines.
