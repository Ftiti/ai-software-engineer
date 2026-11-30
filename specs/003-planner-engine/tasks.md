---
description: "Task list for the Planner Engine"
---

# Tasks: Planner Engine

**Input**: Design documents from `specs/003-planner-engine/`: plan.md, spec.md, research.md,
data-model.md, contracts/planning-tools.md, quickstart.md

**Tests**: requested by the sprint (feature, bug fix, migration planning, invalid requests, dependency
resolution, scheduling, strategy selection). A fake LLM is used; no network.

**Gate**: implementation starts only after the owner approves spec.md and diagrams.md (Clarification Q3).

## Format: `[ID] [P?] [Story] Description`

## Phase 1: Setup

- [x] T001 Add `PLANNING_*` settings (R12) in `app/config/settings.py`; add `PLANNING_` to `tests/conftest.py` prefixes; document them in `.env.example`
- [x] T002 [P] Remove the placeholder `app/orchestration/planner.py` (R1)

## Phase 2: Foundational

- [x] T003 [P] Create the error hierarchy in `app/planning/exceptions.py` (data-model.md Errors)
- [x] T004 [P] Create `WorkKind`, `Question`, `RequestAnalysis`, `PlanContext`, `Estimate`, `Risk`, `Approval`, `Stage`, `ExecutionPlan`, `ValidationIssue`, `ValidationReport` in `app/planning/schemas.py` (data-model.md `RequestAnalysis.confidence`, `Question.id`, `Estimate.min_minutes`/`max_minutes`, `ExecutionPlan.status`, `ExecutionPlan.tasks` ≤ `PLANNING_MAX_TASKS`, `ValidationReport.valid`)
- [x] T005 [P] Create `TaskKind`, `TaskDraft`, `Task`, `Dependency` in `app/planning/task.py` (data-model.md `Task.requires_approval` ⇐ `Task.modifies`, `Task.id`)
- [x] T006 Implement `TaskGraph` (DAG, predecessors/successors, cycle detection, transitive reduction) in `app/planning/task_graph.py` (R6)
- [x] T007 [P] Implement the `ContextProvider` port and `CapabilityCatalog` in `app/planning/context.py` (R4, R11; data-model.md `PlanContext.*`)
- [x] T008 [P] Tests for the task graph in `tests/unit/planning/test_task_graph.py`
- [x] T009 Create fake-LLM helpers and sample contexts in `tests/unit/planning/conftest.py` and `samples.py`

## Phase 3: User Story 1 - Turn a request into a plan (P1) 🎯 MVP

- [x] T010 [US1] Implement `DependencyResolver` (declared + implied rules, unknown refs, cycles) in `app/planning/dependency_resolver.py` (data-model.md `Dependency.reason`)
- [x] T011 [US1] Implement `Scheduler` (deterministic topological order, stages, critical path) in `app/planning/scheduler.py` (data-model.md `Stage.tasks`)
- [x] T012 [P] [US1] Implement `Estimator` in `app/planning/estimator.py` (R7; data-model.md `Estimate.*`)
- [x] T013 [P] [US1] Implement `PlanValidator` in `app/planning/validator.py` (R9; data-model.md `ValidationReport.*`, `Task.requires_approval`)
- [x] T014 [US1] Implement `PlanningStrategy` + `StrategyRegistry` in `app/planning/strategy/base.py`
- [x] T015 [P] [US1] Implement strategies `software_engineering.py`, `feature.py`, `bug_fix.py`, `refactoring.py`, `migration.py`, `documentation.py` and `default_strategies()` in `app/planning/strategy/` (R5)
- [x] T016 [US1] Implement `RuleBasedInterpreter`, `LLMRequestInterpreter` (temperature 0, JSON schema, validation, one retry), `FallbackInterpreter` and the interpretation cache in `app/planning/interpreter.py`, with prompts in `app/planning/prompts.py` (R2)
- [x] T017 [US1] Implement `Planner` (guard, context, interpret, strategy, resolve, schedule, estimate, risks, approvals, validate, deterministic `plan_id`) in `app/planning/planner.py` (R8, R10)
- [x] T018 [US1] Implement the planning capability (`tool.py` with 5 tools, `context.py` adapter + `PlanStore`, `prompts.py`, `capability.py`) in `app/capabilities/planning/`; register it in `app/container.py`
- [x] T019 [P] [US1] Tests: dependency resolution in `tests/unit/planning/test_dependency_resolver.py`
- [x] T020 [P] [US1] Tests: scheduling in `tests/unit/planning/test_scheduler.py`
- [x] T021 [P] [US1] Tests: estimator and validator in `tests/unit/planning/test_estimator.py`, `test_validator.py`
- [x] T022 [P] [US1] Tests: strategy selection + feature, bug fix, migration, refactoring, documentation plans in `tests/unit/planning/test_strategies.py`
- [x] T023 [US1] Tests: end-to-end planning, determinism, approvals, nothing executed, plan built in under 1 s excluding the LLM (NFR-006) in `tests/unit/planning/test_planner.py`

## Phase 4: User Story 2 - Ask before guessing (P1)

- [x] T024 [US2] Questions/answers loop, assumptions, suggestions from context, invalid requests in `app/planning/planner.py` and `interpreter.py`
- [x] T025 [US2] Tests: interpreter (parse, validation, retry, fallback, rules, questions) and invalid requests in `tests/unit/planning/test_interpreter.py`

## Phase 5: User Story 3 - Understand and check a plan (P2)

- [x] T026 [US3] `explain`, `estimate`, `validate` of stored or given plans in `app/planning/planner.py` and the tools
- [x] T027 [US3] Tests: the 5 tools through `ToolManager`, plan store, errors in `tests/unit/planning/test_tools.py`

## Phase 6: User Story 4 - Plans adapted to the real project (P2)

- [x] T028 [US4] Context-aware targets and commands in strategies; `ProjectContextProvider` built from the Project Model in `app/capabilities/planning/context.py`
- [x] T029 [US4] Tests: same request on two different project contexts; no context → generic plan + lower confidence (in `test_planner.py`)

## Phase 7: User Story 5 - Extend planning (P3)

- [x] T030 [US5] Test: a custom strategy registered without Planner changes (in `test_strategies.py`)

## Phase 8: Polish

- [x] T031 Architecture tests: planning imports no capability, tool, orchestration or OS provider; pure modules import no provider, in `tests/unit/test_architecture.py`
- [x] T032 [P] `planning` demo in `scripts/test_tools.py`
- [x] T033 [P] README: Planner Engine, strategies, execution plans, task graph, integration with the future Supervisor; roadmap
- [x] T034 Quality gates; `graphify update .` + `validate_design.py --phase implemented`; record results in `graphify/validation.md`

## Dependencies & Execution Order

Phase 1 → Phase 2 → US1 → (US2, US3, US4, US5) → Polish. Inside US1: T010/T011 need T006; T017 needs
T010–T016; T018 needs T017.

## Implementation Strategy

MVP = Setup + Foundation + US1 (a validated plan from a request). US2 adds the clarification loop, US3
explanation and validation of given plans, US4 project-aware plans, US5 extensibility proof.
