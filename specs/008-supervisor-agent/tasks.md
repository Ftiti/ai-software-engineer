# Tasks: Supervisor Agent

**Input**: [spec.md](spec.md), [plan.md](plan.md), [research.md](research.md), [data-model.md](data-model.md),
[contracts/supervisor-api.md](contracts/supervisor-api.md)

Tests are required by the sprint. `[P]` = can run in parallel (different files).

## Phase 1: Setup

- [x] T001 `SUPERVISOR_*` and `AGENT_*` settings in `app/config/settings.py`; `SUPERVISOR_`/`AGENT_` test prefixes; `.env.example`
- [x] T002 [P] `ToolLoopHandler(system_prompt=...)` in `app/runtime/handlers/tool_loop.py`; `register_event_type` in `app/runtime/events.py`

## Phase 2: Foundational — the shared contract and the agents

- [x] T003 `app/agents/base/specialist.py` (data-model.md `AgentProfile.*`, `Assignment.*`, `AgentResult.*`; `SpecialistAgent`, `ToolLoopSpecialist`, `AgentToolbox`) and `base/discovery.py`
- [x] T004 [P] `architect/`, `coder/`, `tester/`, `reviewer/` packages: `PROFILE` + `PROMPT` + `test_specialists.py`

## Phase 3: User Story 1 — the right agent per task (P1)

- [x] T005 [US1] `supervisor/schemas.py`, `exceptions.py`, `prompts.py` (data-model.md `TaskRecord`, `ExecutionReport`, events)
- [x] T006 [US1] `registry.py` + `test_registry.py` (register, unregister, discovery, scoring, capabilities, events)
- [x] T007 [US1] `selector.py` + `test_selector.py` (rules, LLM on ties/none, validated answers, fallback, custom strategy)
- [x] T008 [US1] `scheduler.py` (`Deadline`, `AgentSlots`, plan assignment pass) and `dispatcher.py` + `test_dispatcher.py`
- [x] T009 [US1] `agent.py` (`review_plan` hook, `run` handler) and `coordinator.py` (select → dispatch → validate)

## Phase 4: User Story 2 — failures and retries (P1)

- [x] T010 [US2] retry policy in `coordinator.py` (temporary only, other agent first, never modifying, shared budget, cancellation) + `test_coordinator.py` (SC-002)

## Phase 5: User Story 3 — the report (P1)

- [x] T011 [US3] `reporter.py` (structured report, LLM narrative + table, template fallback) + `test_reporter.py` (SC-003)

## Phase 6: User Stories 4–5 — monitoring and pluggability (P2)

- [x] T012 [US4] `monitor.py` (snapshot, events in the Runtime's history) + `test_monitor.py`
- [x] T013 [US5] agents found by scanning; register/unregister while running; a fake agent package and a custom strategy without Supervisor change (SC-004)

## Phase 7: Wiring and polish

- [x] T014 `app/container.py`: discover agents, build the registry and the Supervisor, wire handler, hook and writer in `build_runtime`; `scripts/run_request.py` prints supervisor events
- [x] T015 `test_supervisor.py`: bug-fix scenario through the real Runtime (approvals kept, SC-001, SC-005), failures, cancellation
- [x] T016 Architecture tests: supervisor ⇄ specialists decoupling, Runtime free of agents, agents free of capabilities/MCP/OS
- [x] T017 [P] README: Supervisor responsibilities, Agent Registry, delegation strategy, execution lifecycle, monitoring model, diagrams; configuration; roadmap
- [x] T018 Real run (Ollama); gates; `graphify update .` + `--phase implemented`; record in `graphify/validation.md`
