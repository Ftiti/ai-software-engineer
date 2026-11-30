# Implementation Plan: Planner Engine

**Branch**: `003-planner-engine` (work on `main`) | **Date**: 2026-11-30 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/003-planner-engine/spec.md`

## Summary

A planning core, `app/planning/`, turns a request into a validated `ExecutionPlan`:

1. **Understand**: `interpreter.py` asks the LLM (temperature 0, JSON validated) for a `RequestAnalysis`. It
   falls back to rules when the LLM fails, and asks questions when information is missing.
2. **Context**: `context.py` defines a read-only port to the Project Model.
3. **Plan**: a strategy (`strategy/`) drafts the tasks.
4. **Order**: `dependency_resolver.py` adds the implied dependencies, `task_graph.py` checks the DAG and
   `scheduler.py` orders the tasks into stages and finds the critical path.
5. **Estimate and validate**: `estimator.py` estimates, and `validator.py` checks the plan.

`planner.py` orchestrates the steps; nothing is executed. A thin capability, `app/capabilities/planning/`,
registers 5 tools and adapts the Project Understanding Engine to the context port.

Decisions: [research.md](research.md). Diagrams: [diagrams.md](diagrams.md), validated in
[graphify/validation.md](graphify/validation.md).

## Technical Context

**Language/Version**: Python 3.12 (uv), `mypy --strict`

**Primary Dependencies**: pydantic, the existing `LLMProvider` abstraction (LangChain chat models). No new
package.

**Storage**: in-memory plan store and interpretation cache.

**Testing**: pytest with a fake chat model (`tests/conftest.py`'s `fake_llm`) returning recorded JSON, and
sample Project Models. No network, no LLM.

**Target Platform**: POSIX

**Performance Goals**: plan construction excluding the LLM call in under 1 s; at most 60 tasks.

**Constraints**:

- the core imports neither capabilities, tools, orchestration nor OS providers;
- the LLM is used at temperature 0.

**Scale/Scope**: 5 tools, 6 strategies, about 20 source files and 9 test files.

## Constitution Check

*Gate before Phase 0 and after Phase 1: **PASS** (additions to the sprint's file list are justified
below).*

| Principle | How the design complies | Status |
|---|---|---|
| I. Layers & composition root | `app/planning` depends only on `app/config`, `providers/llm` (abstraction) and its own ports. The capability adapts it. One block is added to `container.py`. | PASS |
| II. OS isolation | No `os`, `pathlib` or `subprocess` in planning. The context is read through the project service via a port. | PASS |
| III. Tool system as the only gateway | Planning never calls the Tool Manager (FR-019, Graphify FORBIDDEN rule). Its tools are ordinary `AsyncCapabilityTool`s. | PASS |
| IV. Secure by default | No execution. Every modifying task requires approval. Request length is bounded. The LLM output is validated. | PASS |
| V. Tests | A fake LLM, sample contexts, and every story covered. The quality gates must pass. | PASS |
| VI. Simplicity & reuse | Reuses `LLMProvider`, `ProjectService`, `AsyncCapabilityTool` and the settings patterns. Strategies are small declarative classes. | PASS |

## Project Structure

### Documentation (this feature)

```text
specs/003-planner-engine/
├── spec.md  plan.md  research.md  data-model.md  quickstart.md  tasks.md
├── checklists/requirements.md
├── contracts/planning-tools.md
├── diagrams.md                 # 8 design diagrams + Graphify as-is diagram
└── graphify/validate_design.py, validation.md
```

### Source Code

```text
app/planning/                          # NEW: planning core (no capability, tool or OS dependency)
├── __init__.py
├── exceptions.py                      # PlanningError, InvalidRequest, InterpretationError, DependencyError, PlanNotFound
├── schemas.py                         # WorkKind, Question, RequestAnalysis, PlanContext, Estimate, Risk, ExecutionPlan, ValidationReport...
├── task.py                            # TaskKind, TaskDraft, Task, Dependency
├── task_graph.py                      # TaskGraph: DAG, cycles, transitive reduction
├── dependency_resolver.py             # declared + implied dependencies
├── scheduler.py                       # topological order, stages, critical path
├── estimator.py                       # complexity, duration, confidence, capabilities
├── validator.py                       # ValidationReport
├── interpreter.py                     # RequestInterpreter port, LLMRequestInterpreter, RuleBasedInterpreter, cache
├── context.py                         # ContextProvider port, CapabilityCatalog
├── planner.py                         # Planner: plan(), analyze(), estimate(), validate(), explain()
├── prompts.py                         # interpreter prompt (JSON schema), explanation template
└── strategy/
    ├── base.py                        # PlanningStrategy, StrategyRegistry
    ├── software_engineering.py        # default strategy
    ├── feature.py  bug_fix.py  refactoring.py  migration.py  documentation.py
    └── __init__.py                    # default_strategies()

app/capabilities/planning/             # NEW: thin capability
├── __init__.py  capability.py  tool.py  prompts.py
└── context.py                         # ProjectContextProvider (adapter over ProjectService) + PlanStore

app/orchestration/planner.py           # REMOVED (placeholder; planning lives in app/planning)
app/config/settings.py                 # CHANGED: PLANNING_* settings
app/container.py                       # CHANGED: + planning capability (LLM provider, project service, catalog)
.env.example                           # CHANGED

tests/unit/planning/                   # NEW
├── conftest.py, samples.py            # fake LLM answers, sample contexts
├── test_interpreter.py                # LLM parse/validate/retry/fallback, rules, questions, invalid requests
├── test_task_graph.py, test_dependency_resolver.py, test_scheduler.py
├── test_estimator.py, test_validator.py
├── test_strategies.py                 # selection + feature, bug fix, migration, refactoring, documentation
├── test_planner.py                    # end to end, determinism, clarification loop, context use, no execution
└── test_tools.py                      # 5 tools via ToolManager, plan store, errors
tests/unit/test_architecture.py        # CHANGED: planning layering rules
```

**Structure Decision**: the sprint's `app/planning/` layout, plus `interpreter.py`, `context.py`, two
strategies and the thin capability (see Complexity Tracking).

## Implementation Phases (input for /speckit-tasks)

1. **Setup**:
   - settings;
   - remove the `orchestration/planner.py` placeholder.
2. **Foundation**: `exceptions`, `schemas`, `task`, `task_graph`, `context` ports.
3. **US1**:
   - strategies;
   - dependency resolver, scheduler, estimator, validator;
   - rule interpreter, then the LLM interpreter;
   - planner, capability and tools, container.
4. **US2**: the questions and answers loop, invalid requests.
5. **US3**: `explain`, `estimate_complexity`, `validate_plan` on a given plan (store).
6. **US4**: project context adapter and context-aware targets and commands.
7. **US5**: test proving a custom strategy can be registered.
8. **Polish**:
   - architecture tests;
   - demo script;
   - README;
   - Graphify `--phase implemented`;
   - quality gates.

## Complexity Tracking

| Addition | Why Needed | Simpler Alternative Rejected Because |
|---|---|---|
| `interpreter.py` | LLM understanding + rule fallback + cache (Q1) behind a port | putting the LLM call in `planner.py` mixes understanding with planning and prevents a fake in tests |
| `context.py` | read-only port to the Project Model (Q2) + capability catalog | importing `ProjectService` would make the core depend on a capability (NFR-003) |
| `strategy/migration.py`, `strategy/documentation.py` | the sprint requires migration and documentation strategies | folding them into `software_engineering.py` hides two required behaviours in a generic class |
| `app/capabilities/planning/` | tools must be registered by a capability | registering tools from `app/planning` would make the core know the Tool System |
